"""ntfy is the primary story-notification channel; notifications invite review, while production authorization still requires a workspace POST."""

import ipaddress
from urllib.parse import urlsplit, urlunsplit, quote

import httpx
from backend.settings import get_settings
from backend.contracts import NotConfigured


def _public_base(settings) -> str:
    value = settings.public_url.rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise NotConfigured("The mobile workspace address must be an HTTP(S) URL without credentials")
    host = parsed.hostname.lower()
    try:
        address = ipaddress.ip_address(host)
        local = address.is_loopback or address.is_unspecified
    except ValueError:
        local = host == "localhost" or host.endswith(".localhost")
    if not getattr(settings, "ntfy_allow_local_links", False) and (local or parsed.scheme != "https"):
        raise NotConfigured("ntfy requires a mobile-accessible HTTPS workspace URL; ntfy_allow_local_links is only for isolated local tests")
    return value


def build_message(event: dict, source_urls: list[str], revision: int, settings=None) -> tuple[str, dict]:
    cfg = settings or get_settings()
    if not cfg.ntfy_url:
        raise NotConfigured("The primary ntfy notification endpoint is not configured (service URL/topic)")
    parsed = urlsplit(cfg.ntfy_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise NotConfigured("The ntfy address must be an HTTP(S) topic URL without credentials")
    parent, _, topic = parsed.path.rpartition("/")
    if not topic or len(topic) > 64 or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in topic):
        raise NotConfigured("ntfy topic must contain 1–64 letters, digits, underscores, or hyphens")
    endpoint = urlunsplit((parsed.scheme, parsed.netloc, parent + "/", "", ""))
    base = _public_base(cfg)
    event_url = base + "/events/" + quote(str(event["id"]), safe="")
    actions = [{"action": "view", "label": "Review and confirm production", "url": event_url}]
    for source in source_urls:
        url = urlsplit(source)
        if url.scheme in ("http", "https") and url.hostname and not url.username and not url.password:
            actions.append({"action": "view", "label": "View original", "url": source})
            break
    actions.append({"action": "view", "label": "Production queue", "url": base + "/production"})
    score = event.get("score")
    coverage = event.get("score_coverage") or 0
    factors = event.get("factors") or {}
    gap = factors.get("information_gap")
    gap_value = gap.get("value") if isinstance(gap, dict) else gap
    body = "\n".join([
        str(event.get("summary") or "Review the original sources before deciding whether to produce this story."),
        f"Event score: {score if score is not None else 'Unknown'}; score coverage: {coverage:.0%}",
        f"First seen: {event.get('first_seen_at') or 'Unknown'}",
        f"Domestic/international information gap: {gap_value if gap_value is not None else 'Unknown (insufficient data does not mean no domestic coverage)'}",
        f"Event revision: v{revision}; production starts only after sign-in, confirmation, and claiming.",
    ])
    return endpoint, {
        "topic": topic, "title": str(event["title"])[:240], "message": body[:5000],
        "priority": 4, "click": event_url, "actions": actions,
    }


async def notify(event: dict, source_urls: list[str], revision: int):
    cfg = get_settings()
    endpoint, payload = build_message(event, source_urls, revision, cfg)
    headers = {}
    if cfg.ntfy_token:
        headers["Authorization"] = "Bearer " + cfg.ntfy_token
    host = urlsplit(endpoint).hostname
    local = host in ("localhost", "127.0.0.1", "::1")
    async with httpx.AsyncClient(proxy=None if local else cfg.http_proxy, trust_env=False, timeout=15, follow_redirects=False) as client:
        result = await client.post(endpoint, json=payload, headers=headers)
        result.raise_for_status()
        if result.is_redirect:
            raise ValueError("ntfy returned a redirect; credentials were not forwarded to another address")
        data = result.json()
        if not isinstance(data, dict) or not data.get("id") or data.get("topic") != payload["topic"]:
            raise ValueError("ntfy did not return a receipt matching the topic; the send outcome is unknown. Do not resend blindly")
    return {"status": "submitted", "channel": "ntfy", "message_id": data["id"], "revision": revision}
