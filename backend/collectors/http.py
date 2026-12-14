"""Secure HTTP client for public sources."""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from typing import Iterable
from urllib.parse import urljoin, urlsplit

import httpx


class UnsafeUrl(ValueError):
    """The URL is not an allowed public endpoint."""


class HttpFetchError(RuntimeError):
    """The source request failed; callers must not treat it as an empty successful result."""

    def __init__(self, message: str, retryable: bool = False, status_code: int | None = None) -> None:
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code


@dataclass(frozen=True)
class HttpResponse:
    url: str
    status_code: int
    headers: httpx.Headers
    content: bytes

    @property
    def text(self) -> str:
        return self.content.decode("utf-8", errors="replace")


class PublicHttpClient:
    """Access only public endpoints validated at every hop, with injectable MockTransport for tests."""

    def __init__(
        self,
        *,
        timeout: float = 15.0,
        max_bytes: int = 4 * 1024 * 1024,
        max_redirects: int = 3,
        retries: int = 2,
        transport: httpx.AsyncBaseTransport | None = None,
        proxy: str | None = None,
    ) -> None:
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.max_redirects = max_redirects
        self.retries = max(0, retries)
        self._transport = transport
        self._injected_transport = transport is not None
        self._proxy = proxy
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "PublicHttpClient":
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(self.timeout),
            follow_redirects=False,
            transport=self._transport,
            proxy=None if self._transport is not None else self._proxy,
            trust_env=False,
            headers={"User-Agent": "PublicSourceCollector/1.0"},
        )
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._client is not None:
            await self._client.aclose()
            self._client = None

    @staticmethod
    def _check_scheme(parts, *, allow_http: bool, allow_private_host: bool = False) -> None:
        if parts.scheme not in ({"https", "http"} if allow_http else {"https"}):
            raise UnsafeUrl("Only HTTPS is allowed (HTTP requires an explicit source declaration)")
        if not parts.hostname or parts.username or parts.password:
            raise UnsafeUrl("URLs must include a host and must not contain user credentials")
        if parts.port not in (None, 80, 443) and not allow_private_host:
            raise UnsafeUrl("Nonstandard public ports are not allowed")

    @classmethod
    def validate_url(
        cls,
        url: str,
        *,
        allow_http: bool = False,
        allowed_hosts: Iterable[str] | None = None,
        resolve: bool = True,
        injected_transport: bool = False,
        allow_private_host: bool = False,
    ) -> str:
        """Validate one URL; redirects invoke this method again."""
        if not isinstance(url, str) or len(url) > 4096:
            raise UnsafeUrl("Invalid or excessively long URL")
        parts = urlsplit(url)
        cls._check_scheme(parts, allow_http=allow_http, allow_private_host=allow_private_host)
        host = (parts.hostname or "").rstrip(".").lower()
        allowed = {h.rstrip(".").lower() for h in (allowed_hosts or ())}
        if allowed and host not in allowed:
            raise UnsafeUrl("The address is outside the allowed source hosts")
        try:
            direct_ip = ipaddress.ip_address(host)
        except ValueError:
            direct_ip = None
        if direct_ip is not None:
            if not cls._is_public_ip(direct_ip) and not allow_private_host:
                raise UnsafeUrl("Access to private or special-use IP addresses is denied")
        elif (
            host in {"localhost", "localhost.localdomain"} or host.endswith(".local")
        ) and not allow_private_host:
            raise UnsafeUrl("Access to local hosts is denied")
        elif resolve and not injected_transport and not allow_private_host:
            try:
                addresses = {
                    ipaddress.ip_address(item[4][0])
                    for item in socket.getaddrinfo(
                        host, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM
                    )
                }
            except (OSError, ValueError) as exc:
                raise UnsafeUrl("Cannot safely resolve the source host") from exc
            if not addresses or any(not cls._is_public_ip(address) for address in addresses):
                raise UnsafeUrl("The source host resolves to a private or special-use IP address")
        return url

    @staticmethod
    def _is_public_ip(address: ipaddress._BaseAddress) -> bool:
        return not (
            address.is_private
            or address.is_loopback
            or address.is_link_local
            or address.is_unspecified
            or address.is_multicast
            or address.is_reserved
        )

    async def get(
        self,
        url: str,
        *,
        allow_http: bool = False,
        allowed_hosts: Iterable[str] | None = None,
        headers: dict[str, str] | None = None,
        allow_private_host: bool = False,
    ) -> HttpResponse:
        """Apply bounded retries and validate each redirect hop."""
        if self._client is None:
            raise RuntimeError("The client must be used within async with")
        current = self.validate_url(
            url,
            allow_http=allow_http,
            allowed_hosts=allowed_hosts,
            injected_transport=self._injected_transport,
            allow_private_host=allow_private_host,
        )
        for hop in range(self.max_redirects + 1):
            last_error: Exception | None = None
            for attempt in range(self.retries + 1):
                try:
                    async with self._client.stream("GET", current, headers=headers) as response:
                        if response.status_code == 429 or 500 <= response.status_code <= 599:
                            if attempt < self.retries:
                                await asyncio.sleep(min(2**attempt, 4))
                                continue
                            raise HttpFetchError(
                                f"Source returned HTTP {response.status_code}",
                                retryable=True,
                                status_code=response.status_code,
                            )
                        if response.status_code >= 400:
                            raise HttpFetchError(
                                f"Source returned HTTP {response.status_code}", status_code=response.status_code
                            )
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location:
                                raise HttpFetchError("Source redirect is missing Location")
                            if hop >= self.max_redirects:
                                raise HttpFetchError("Source redirects exceed the limit")
                            try:
                                current = self.validate_url(
                                    urljoin(current, location),
                                    allow_http=allow_http,
                                    allowed_hosts=allowed_hosts,
                                    injected_transport=self._injected_transport,
                                    allow_private_host=allow_private_host,
                                )
                            except UnsafeUrl as exc:
                                raise HttpFetchError("Unsafe source redirect URL") from exc
                            break
                        chunks = []
                        size = 0
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > self.max_bytes:
                                raise HttpFetchError("Source response exceeds the size limit")
                            chunks.append(chunk)
                        return HttpResponse(current, response.status_code, response.headers, b"".join(chunks))
                except (httpx.HTTPError, OSError) as exc:
                    last_error = exc
                    if attempt < self.retries:
                        await asyncio.sleep(min(2**attempt, 4))
                        continue
                    raise HttpFetchError("Source network request failed", retryable=True) from exc
            else:
                if last_error:
                    raise HttpFetchError("Source network request failed", retryable=True) from last_error
                raise HttpFetchError("Source request did not return")
            if response.headers.get("location"):
                continue
        raise HttpFetchError("Source redirect failed")
