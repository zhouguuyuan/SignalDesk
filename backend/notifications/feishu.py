"""Feishu application bot; prefer persistent connections and use official signature and encryption protocols for Webhooks."""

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
        raise NotConfigured("Feishu application credentials are not configured")
    body = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hmac.new(cfg.feishu_app_secret.encode(), body, hashlib.sha256).hexdigest()


def action_value(event_id, revision, action):
    value = {"event_id": event_id, "revision": revision, "action": action, "issued_at": int(time.time())}
    return value | {"signature": signature(value)}


def validate_action(value):
    if not isinstance(value, dict):
        raise HTTPException(422, "Invalid card action format")
    clean = {k: value.get(k) for k in ("event_id", "revision", "action", "issued_at")}
    if not isinstance(clean["issued_at"], int) or not 0 <= time.time() - clean["issued_at"] <= 86400:
        raise HTTPException(403, "The card action has expired; open the workspace to continue")
    if not hmac.compare_digest(str(value.get("signature", "")), signature(clean)):
        raise HTTPException(403, "Invalid card action signature")
    if clean["action"] not in ("claim", "observe", "ignore"):
        raise HTTPException(422, "Unknown card action")
    return clean


def handle_action(value, open_id, tenant_key):
    from backend.api.main import claim_event

    data = validate_action(value)
    cfg = get_settings()
    if not cfg.feishu_tenant_key or tenant_key != cfg.feishu_tenant_key:
        raise HTTPException(403, "This Feishu tenant is not authorized")
    with db_session() as session:
        session.execute(text("SET LOCAL lock_timeout = '1500ms'"))
        user = session.scalar(
            select(User).where(
                User.feishu_open_id == open_id, User.feishu_tenant_key == tenant_key, User.active.is_(True)
            )
        )
        if not user or user.role not in ("admin", "editor"):
            raise HTTPException(403, "Ask an administrator to link this Feishu member to an editor account first")
        event = session.scalar(select(Event).where(Event.id == data["event_id"]).with_for_update())
        if not event:
            raise HTTPException(404, "Event not found")
        if event.revision != data["revision"]:
            raise HTTPException(409, "This story has been updated; view the latest information in the workspace")
        if data["action"] == "claim":
            return claim_event(session, event.id, user.id)
        if event.owner_id:
            raise HTTPException(409, "The event is claimed and cannot be archived through an old card")
        event.status = "observing" if data["action"] == "observe" else "archived"
        return {"status": event.status}


async def notify(event_id: str, revision: int) -> dict:
    cfg = get_settings()
    if not all((cfg.feishu_app_id, cfg.feishu_app_secret, cfg.feishu_chat_id)):
        raise NotConfigured("Feishu is not configured; App ID, App Secret, and the target group chat_id are required")
    with db_session() as session:
        event = session.get(Event, event_id)
        if not event:
            raise ValueError("Event not found")
        if event.revision != revision:
            return {"skipped": "A newer version exists; this notification is obsolete"}
        article = session.scalar(
            select(Article)
            .join(EventArticle, EventArticle.article_id == Article.id)
            .where(EventArticle.event_id == event_id)
            .order_by(Article.discovered_at)
            .limit(1)
        )
        score = "Insufficient data" if event.score is None else f"{event.score:.0f}"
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
            ("claim", "Confirm production", "primary"),
            ("observe", "Keep following", "default"),
            ("ignore", "Ignore story", "default"),
        ]
    ]
    if url.startswith(("https://", "http://")):
        buttons.append({"tag": "button", "text": {"tag": "plain_text", "content": "View original"}, "url": url})
    card = {
        "config": {"wide_screen_mode": True},
        "header": {"template": "blue", "title": {"tag": "plain_text", "content": "AI event radar · " + title}},
        "elements": [
            {
                "tag": "div",
                "text": {
                    "tag": "plain_text",
                    "content": f"Score: {score} / 100 · Data coverage: {coverage:.0%}\nFirst seen: {first}\n{summary or title}\nNo collected domestic coverage does not mean no discussion exists.",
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
            raise RuntimeError(f"Feishu authentication failed, error code {auth_data.get('code')}")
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
            raise RuntimeError(f"Feishu send failed, error code {data.get('code')}")
        return {"message_id": data.get("data", {}).get("message_id")}


def decrypt_payload(raw: bytes):
    cfg = get_settings()
    data = json.loads(raw)
    if "encrypt" in data:
        if not cfg.feishu_encrypt_key:
            raise HTTPException(403, "Feishu Encrypt Key is not configured")
        from Crypto.Cipher import AES

        encrypted = base64.b64decode(data["encrypt"], validate=True)
        key = hashlib.sha256(cfg.feishu_encrypt_key.encode()).digest()
        decrypted = AES.new(key, AES.MODE_CBC, encrypted[:16]).decrypt(encrypted[16:])
        pad = decrypted[-1]
        if not 1 <= pad <= 16 or decrypted[-pad:] != bytes([pad]) * pad:
            raise HTTPException(403, "Feishu callback decryption failed")
        data = json.loads(decrypted[:-pad])
    return data


@router.post("/api/notifications/feishu/callback")
async def webhook(request: Request):
    cfg = get_settings()
    if cfg.feishu_mode != "webhook" or not cfg.feishu_encrypt_key:
        raise HTTPException(404, "Webhook mode is not enabled")
    raw = await request.body()
    if len(raw) > 1024 * 1024:
        raise HTTPException(413, "Callback exceeds the size limit")
    timestamp = request.headers.get("x-lark-request-timestamp", "")
    nonce = request.headers.get("x-lark-request-nonce", "")
    try:
        if abs(time.time() - int(timestamp)) > 300:
            raise ValueError()
    except ValueError:
        raise HTTPException(403, "Invalid callback timestamp")
    expected = hashlib.sha256((timestamp + nonce + cfg.feishu_encrypt_key).encode() + raw).hexdigest()
    if not hmac.compare_digest(expected, request.headers.get("x-lark-signature", "")):
        raise HTTPException(403, "Feishu source signature verification failed")
    try:
        data = decrypt_payload(raw)
    except (ValueError, KeyError, IndexError):
        raise HTTPException(403, "Invalid callback encryption or format")
    if data.get("type") == "url_verification":
        if not cfg.feishu_verification_token or not hmac.compare_digest(
            str(data.get("token", "")), cfg.feishu_verification_token
        ):
            raise HTTPException(403, "Invalid Feishu Verification Token")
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
        return {"toast": {"type": "success", "content": "Action recorded; production tasks will run asynchronously"}}
    except HTTPException as exc:
        return {"toast": {"type": "error", "content": str(exc.detail)}}


def run_long_connection():
    cfg = get_settings()
    if not cfg.feishu_app_id or not cfg.feishu_app_secret or not cfg.feishu_tenant_key:
        raise NotConfigured("Feishu persistent connections require application credentials and an authorized tenant")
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
            return P2CardActionTriggerResponse({"toast": {"type": "success", "content": "Story decision recorded"}})
        except HTTPException as exc:
            return P2CardActionTriggerResponse({"toast": {"type": "error", "content": str(exc.detail)}})
        except Exception:
            return P2CardActionTriggerResponse(
                {"toast": {"type": "error", "content": "Processing failed; inspect the task in the workspace"}}
            )

    handler = lark.EventDispatcherHandler.builder("", "").register_p2_card_action_trigger(callback).build()
    lark.ws.Client(
        cfg.feishu_app_id, cfg.feishu_app_secret, event_handler=handler, log_level=lark.LogLevel.WARNING
    ).start()


if __name__ == "__main__":
    run_long_connection()
