"""ntfy 是选题通知主路；通知只引导查看，制作授权仍由工作台 POST 完成。"""

import ipaddress
from urllib.parse import urlsplit, urlunsplit, quote

import httpx
from backend.settings import get_settings
from backend.contracts import NotConfigured


def _public_base(settings) -> str:
    value = settings.public_url.rstrip("/")
    parsed = urlsplit(value)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise NotConfigured("手机工作台地址须为不含凭据的 HTTP(S) URL")
    host = parsed.hostname.lower()
    try:
        address = ipaddress.ip_address(host)
        local = address.is_loopback or address.is_unspecified
    except ValueError:
        local = host == "localhost" or host.endswith(".localhost")
    if not getattr(settings, "ntfy_allow_local_links", False) and (local or parsed.scheme != "https"):
        raise NotConfigured("ntfy 需要手机可达的 HTTPS 工作台地址；本机隔离测试才可启用 ntfy_allow_local_links")
    return value


def build_message(event: dict, source_urls: list[str], revision: int, settings=None) -> tuple[str, dict]:
    cfg = settings or get_settings()
    if not cfg.ntfy_url:
        raise NotConfigured("未配置 ntfy 主通知地址（服务地址/topic）")
    parsed = urlsplit(cfg.ntfy_url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise NotConfigured("ntfy 地址须为不含凭据的 HTTP(S) topic URL")
    parent, _, topic = parsed.path.rpartition("/")
    if not topic or len(topic) > 64 or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-" for c in topic):
        raise NotConfigured("ntfy topic 须为 1–64 位字母、数字、下划线或连字符")
    endpoint = urlunsplit((parsed.scheme, parsed.netloc, parent + "/", "", ""))
    base = _public_base(cfg)
    event_url = base + "/events/" + quote(str(event["id"]), safe="")
    actions = [{"action": "view", "label": "查看并确认制作", "url": event_url}]
    for source in source_urls:
        url = urlsplit(source)
        if url.scheme in ("http", "https") and url.hostname and not url.username and not url.password:
            actions.append({"action": "view", "label": "查看原文", "url": source})
            break
    actions.append({"action": "view", "label": "生产队列", "url": base + "/production"})
    score = event.get("score")
    coverage = event.get("score_coverage") or 0
    factors = event.get("factors") or {}
    gap = factors.get("information_gap")
    gap_value = gap.get("value") if isinstance(gap, dict) else gap
    body = "\n".join([
        str(event.get("summary") or "请查看原始资料后决定是否制作。"),
        f"热点分：{score if score is not None else '未知'}；评分覆盖：{coverage:.0%}",
        f"首次发现：{event.get('first_seen_at') or '未知'}",
        f"国内外信息差：{gap_value if gap_value is not None else '未知（数据不足不等于国内无人报道）'}",
        f"事件进展：v{revision}；须登录确认并认领后才开始制作。",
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
            raise ValueError("ntfy 返回重定向，未将凭据转发到其他地址")
        data = result.json()
        if not isinstance(data, dict) or not data.get("id") or data.get("topic") != payload["topic"]:
            raise ValueError("ntfy 未返回匹配 topic 的消息回执，发送结果未知，请勿盲目重发")
    return {"status": "submitted", "channel": "ntfy", "message_id": data["id"], "revision": revision}
