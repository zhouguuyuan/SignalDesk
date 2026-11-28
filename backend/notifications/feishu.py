"""飞书应用机器人：长连接优先，Webhook 使用官方签名与加密协议。"""

import asyncio
import base64
import hashlib
import hmac
import json
import os
import time
import httpx
from fastapi import APIRouter, Request, HTTPException
from sqlalchemy import select, text
from backend.settings import get_settings
from backend.contracts import NotConfigured
from backend.db import db_session
from backend.models import Event, Article, EventArticle, User

router = APIRouter()


def signature(value: dict) -> str:
    cfg = get_settings()
    if not cfg.feishu_app_secret:
        raise NotConfigured("未配置飞书应用密钥")
    body = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(cfg.feishu_app_secret.encode(), body, hashlib.sha256).hexdigest()


def action_value(event_id, revision, action):
    value = {"event_id": event_id, "revision": revision, "action": action, "issued_at": int(time.time())}
    return value | {"signature": signature(value)}


def validate_action(value):
    if not isinstance(value, dict):
        raise HTTPException(422, "卡片动作格式错误")
    clean = {k: value.get(k) for k in ("event_id", "revision", "action", "issued_at")}
    if not isinstance(clean["issued_at"], int) or not 0 <= time.time() - clean["issued_at"] <= 86400:
        raise HTTPException(403, "卡片操作已过期，请打开工作台处理")
    if not hmac.compare_digest(str(value.get("signature", "")), signature(clean)):
        raise HTTPException(403, "卡片动作签名错误")
    if clean["action"] not in ("claim", "observe", "ignore"):
        raise HTTPException(422, "未知卡片动作")
    return clean


def handle_action(value, open_id, tenant_key):
    from backend.api.main import claim_event

    data = validate_action(value)
    cfg = get_settings()
    if not cfg.feishu_tenant_key or tenant_key != cfg.feishu_tenant_key:
        raise HTTPException(403, "该飞书租户未获授权")
    with db_session() as session:
        session.execute(text("SET LOCAL lock_timeout = '1500ms'"))
        user = session.scalar(
            select(User).where(
                User.feishu_open_id == open_id, User.feishu_tenant_key == tenant_key, User.active.is_(True)
            )
        )
        if not user or user.role not in ("admin", "editor"):
            raise HTTPException(403, "请管理员先绑定该飞书成员的编辑账号")
        event = session.scalar(select(Event).where(Event.id == data["event_id"]).with_for_update())
        if not event:
            raise HTTPException(404, "事件不存在")
        if event.revision != data["revision"]:
            raise HTTPException(409, "该选题已有更新，请在工作台查看最新信息")
        if data["action"] == "claim":
            return claim_event(session, event.id, user.id)
        if event.owner_id:
            raise HTTPException(409, "事件已认领，不允许通过旧卡片归档")
        event.status = "observing" if data["action"] == "observe" else "archived"
        return {"status": event.status}


async def notify(event_id: str, revision: int) -> dict:
    cfg = get_settings()
    if not all((cfg.feishu_app_id, cfg.feishu_app_secret, cfg.feishu_chat_id)):
        raise NotConfigured("飞书未配置：需要 App ID、App Secret 和目标群 chat_id")
    with db_session() as session:
        event = session.get(Event, event_id)
        if not event:
            raise ValueError("事件不存在")
        if event.revision != revision:
            return {"skipped": "已有更新版本，本通知失效"}
        article = session.scalar(
            select(Article)
            .join(EventArticle, EventArticle.article_id == Article.id)
            .where(EventArticle.event_id == event_id)
            .order_by(Article.discovered_at)
            .limit(1)
        )
        score = "数据不足" if event.score is None else f"{event.score:.0f}"
        title = event.title[:180]
        summary = event.summary[:800]
        first = event.first_seen_at.isoformat()
        coverage = event.score_coverage
        url = article.url if article else ""
    buttons = [
        {
            "tag": "button",
            "text": {"tag": "plain_text", "content": label},
            "type": style,
            "value": action_value(event_id, revision, action),
        }
        for action, label, style in [
            ("claim", "确认制作", "primary"),
            ("observe", "持续追踪", "default"),
            ("ignore", "忽略选题", "default"),
        ]
    ]
    if url.startswith(("https://", "http://")):
        buttons.append({"tag": "button", "text": {"tag": "plain_text", "content": "查看原文"}, "url": url})
    card = {
        "config": {"wide_screen_mode": True},
        "header": {"template": "blue", "title": {"tag": "plain_text", "content": "AI 热点雷达 · " + title}},
        "elements": [
            {
                "tag": "div",
                "text": {
                    "tag": "plain_text",
                    "content": f"评分：{score} / 100 · 数据覆盖：{coverage:.0%}\n首次发现：{first}\n{summary or title}\n国内未采集到报道不代表无人讨论。",
                },
            },
            {"tag": "action", "actions": buttons},
        ],
    }
    async with httpx.AsyncClient(proxy=cfg.http_proxy, timeout=15, trust_env=False) as client:
        auth = await client.post(
            "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal",
            json={"app_id": cfg.feishu_app_id, "app_secret": cfg.feishu_app_secret},
        )
        auth.raise_for_status()
        auth_data = auth.json()
        if auth_data.get("code") != 0:
            raise RuntimeError(f"飞书鉴权失败，错误码 {auth_data.get('code')}")
        result = await client.post(
            "https://open.feishu.cn/open-apis/im/v1/messages",
            params={"receive_id_type": "chat_id"},
            headers={"Authorization": "Bearer " + auth_data["tenant_access_token"]},
            json={
                "receive_id": cfg.feishu_chat_id,
                "msg_type": "interactive",
                "content": json.dumps(card, ensure_ascii=False),
                "uuid": hashlib.sha256(f"{event_id}:{revision}".encode()).hexdigest()[:32],
            },
        )
        result.raise_for_status()
        data = result.json()
        if data.get("code") != 0:
            raise RuntimeError(f"飞书发送失败，错误码 {data.get('code')}")
        return {"message_id": data.get("data", {}).get("message_id")}


def decrypt_payload(raw: bytes):
    cfg = get_settings()
    data = json.loads(raw)
    if "encrypt" in data:
        if not cfg.feishu_encrypt_key:
            raise HTTPException(403, "未配置飞书 Encrypt Key")
        from Crypto.Cipher import AES

        encrypted = base64.b64decode(data["encrypt"], validate=True)
        key = hashlib.sha256(cfg.feishu_encrypt_key.encode()).digest()
        decrypted = AES.new(key, AES.MODE_CBC, encrypted[:16]).decrypt(encrypted[16:])
        pad = decrypted[-1]
        if not 1 <= pad <= 16 or decrypted[-pad:] != bytes([pad]) * pad:
            raise HTTPException(403, "飞书回调解密失败")
        data = json.loads(decrypted[:-pad])
    return data


@router.post("/api/notifications/feishu/callback")
async def webhook(request: Request):
    cfg = get_settings()
    if cfg.feishu_mode != "webhook" or not cfg.feishu_encrypt_key:
        raise HTTPException(404, "Webhook 模式未启用")
    raw = await request.body()
    if len(raw) > 1024 * 1024:
        raise HTTPException(413, "回调过大")
    timestamp = request.headers.get("x-lark-request-timestamp", "")
    nonce = request.headers.get("x-lark-request-nonce", "")
    try:
        if abs(time.time() - int(timestamp)) > 300:
            raise ValueError()
    except ValueError:
        raise HTTPException(403, "回调时间戳无效")
    expected = hashlib.sha256((timestamp + nonce + cfg.feishu_encrypt_key).encode() + raw).hexdigest()
    if not hmac.compare_digest(expected, request.headers.get("x-lark-signature", "")):
        raise HTTPException(403, "飞书来源签名校验失败")
    try:
        data = decrypt_payload(raw)
    except (ValueError, KeyError, IndexError):
        raise HTTPException(403, "回调解密或格式错误")
    if data.get("type") == "url_verification":
        if not cfg.feishu_verification_token or not hmac.compare_digest(
            str(data.get("token", "")), cfg.feishu_verification_token
        ):
            raise HTTPException(403, "飞书 Verification Token 无效")
        return {"challenge": data.get("challenge")}
    event = data.get("event", {})
    operator = event.get("operator", {})
    try:
        await asyncio.to_thread(
            handle_action,
            event.get("action", {}).get("value"),
            operator.get("open_id"),
            data.get("header", {}).get("tenant_key") or operator.get("tenant_key"),
        )
        return {"toast": {"type": "success", "content": "操作已记录，生产任务将异步执行"}}
    except HTTPException as exc:
        return {"toast": {"type": "error", "content": str(exc.detail)}}


def run_long_connection():
    cfg = get_settings()
    if not cfg.feishu_app_id or not cfg.feishu_app_secret or not cfg.feishu_tenant_key:
        raise NotConfigured("飞书长连接需要应用凭据与授权租户")
    import lark_oapi as lark
    from lark_oapi.event.callback.model.p2_card_action_trigger import P2CardActionTriggerResponse

    if cfg.http_proxy:
        os.environ.setdefault("HTTPS_PROXY", cfg.http_proxy)
        os.environ.setdefault("HTTP_PROXY", cfg.http_proxy)

    def callback(data):
        try:
            event = data.event
            operator = event.operator
            tenant = getattr(data.header, "tenant_key", None) or getattr(operator, "tenant_key", None)
            handle_action(event.action.value, operator.open_id, tenant)
            return P2CardActionTriggerResponse({"toast": {"type": "success", "content": "已记录选题决策"}})
        except HTTPException as exc:
            return P2CardActionTriggerResponse({"toast": {"type": "error", "content": str(exc.detail)}})
        except Exception:
            return P2CardActionTriggerResponse(
                {"toast": {"type": "error", "content": "处理失败，请在工作台查看任务"}}
            )

    handler = lark.EventDispatcherHandler.builder("", "").register_p2_card_action_trigger(callback).build()
    lark.ws.Client(
        cfg.feishu_app_id, cfg.feishu_app_secret, event_handler=handler, log_level=lark.LogLevel.WARNING
    ).start()


if __name__ == "__main__":
    run_long_connection()
