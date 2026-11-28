"""面向公开来源的安全 HTTP 客户端。"""

from __future__ import annotations

import asyncio
import ipaddress
import socket
from dataclasses import dataclass
from typing import Iterable
from urllib.parse import urljoin, urlsplit

import httpx


class UnsafeUrl(ValueError):
    """URL 不是允许访问的公开地址。"""


class HttpFetchError(RuntimeError):
    """来源请求失败，调用方不得把它当作空成功。"""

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
    """仅访问逐跳校验过的公网地址，并支持测试注入 MockTransport。"""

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
            raise UnsafeUrl("仅允许 HTTPS（来源明确声明时才允许 HTTP）")
        if not parts.hostname or parts.username or parts.password:
            raise UnsafeUrl("URL 必须包含主机且不得包含用户凭据")
        if parts.port not in (None, 80, 443) and not allow_private_host:
            raise UnsafeUrl("不允许非标准公网端口")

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
        """验证单个 URL；重定向会再次调用本方法。"""
        if not isinstance(url, str) or len(url) > 4096:
            raise UnsafeUrl("URL 无效或过长")
        parts = urlsplit(url)
        cls._check_scheme(parts, allow_http=allow_http, allow_private_host=allow_private_host)
        host = (parts.hostname or "").rstrip(".").lower()
        allowed = {h.rstrip(".").lower() for h in (allowed_hosts or ())}
        if allowed and host not in allowed:
            raise UnsafeUrl("地址不在来源允许的主机范围内")
        try:
            direct_ip = ipaddress.ip_address(host)
        except ValueError:
            direct_ip = None
        if direct_ip is not None:
            if not cls._is_public_ip(direct_ip) and not allow_private_host:
                raise UnsafeUrl("拒绝访问私有或特殊 IP")
        elif (
            host in {"localhost", "localhost.localdomain"} or host.endswith(".local")
        ) and not allow_private_host:
            raise UnsafeUrl("拒绝访问本地主机")
        elif resolve and not injected_transport and not allow_private_host:
            try:
                addresses = {
                    ipaddress.ip_address(item[4][0])
                    for item in socket.getaddrinfo(
                        host, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM
                    )
                }
            except (OSError, ValueError) as exc:
                raise UnsafeUrl("来源主机无法安全解析") from exc
            if not addresses or any(not cls._is_public_ip(address) for address in addresses):
                raise UnsafeUrl("来源主机解析到私有或特殊 IP")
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
        """执行有限重试和逐跳重定向校验。"""
        if self._client is None:
            raise RuntimeError("客户端必须在 async with 中使用")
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
                                f"来源返回 HTTP {response.status_code}",
                                retryable=True,
                                status_code=response.status_code,
                            )
                        if response.status_code >= 400:
                            raise HttpFetchError(
                                f"来源返回 HTTP {response.status_code}", status_code=response.status_code
                            )
                        if response.status_code in {301, 302, 303, 307, 308}:
                            location = response.headers.get("location")
                            if not location:
                                raise HttpFetchError("来源重定向缺少 Location")
                            if hop >= self.max_redirects:
                                raise HttpFetchError("来源重定向超过限制")
                            try:
                                current = self.validate_url(
                                    urljoin(current, location),
                                    allow_http=allow_http,
                                    allowed_hosts=allowed_hosts,
                                    injected_transport=self._injected_transport,
                                    allow_private_host=allow_private_host,
                                )
                            except UnsafeUrl as exc:
                                raise HttpFetchError("来源重定向地址不安全") from exc
                            break
                        chunks = []
                        size = 0
                        async for chunk in response.aiter_bytes():
                            size += len(chunk)
                            if size > self.max_bytes:
                                raise HttpFetchError("来源响应超过大小限制")
                            chunks.append(chunk)
                        return HttpResponse(current, response.status_code, response.headers, b"".join(chunks))
                except (httpx.HTTPError, OSError) as exc:
                    last_error = exc
                    if attempt < self.retries:
                        await asyncio.sleep(min(2**attempt, 4))
                        continue
                    raise HttpFetchError("来源网络请求失败", retryable=True) from exc
            else:
                if last_error:
                    raise HttpFetchError("来源网络请求失败", retryable=True) from last_error
                raise HttpFetchError("来源请求未返回")
            if response.headers.get("location"):
                continue
        raise HttpFetchError("来源重定向失败")
