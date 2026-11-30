import re
import secrets
import time
from collections import OrderedDict
from datetime import timedelta
from threading import BoundedSemaphore, Lock
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, InvalidHashError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select, delete
from sqlalchemy.exc import IntegrityError
from backend.db import db_session
from backend.models import User, Session, now
from backend.settings import get_settings

router = APIRouter(prefix="/api/auth")
passwords = PasswordHasher()
# 与有效账号无关的恒定校验，减少账号存在性时序差异。
DUMMY_HASH = passwords.hash(secrets.token_urlsafe(24))
# 单进程 API 中最多执行一次高内存密码校验；避免小内存服务器被并发哈希耗尽。
_hash_slot = BoundedSemaphore(1)
_failure_lock = Lock()
_FAILURE_IP_LIMIT = 1024
_failures: OrderedDict[str, list[float]] = OrderedDict()


def _expire_failures(at: float) -> None:
    # 调用方持锁；只保存最近一分钟的失败，且最多记录固定数量的 IP。
    for ip, attempts in list(_failures.items()):
        recent = [t for t in attempts if at - t < 60]
        if recent:
            _failures[ip] = recent
        else:
            del _failures[ip]


def _check_failure_limit(ip: str, at: float) -> None:
    with _failure_lock:
        _expire_failures(at)
        if len(_failures.get(ip, [])) >= 8:
            raise HTTPException(429, "登录尝试过多，请一分钟后重试")


def _record_failure(ip: str, at: float) -> None:
    with _failure_lock:
        _expire_failures(at)
        _failures.setdefault(ip, []).append(at)
        _failures.move_to_end(ip)
        while len(_failures) > _FAILURE_IP_LIMIT:
            _failures.popitem(last=False)


class Login(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=1024)


class Registration(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=3, max_length=100)
    password: str = Field(min_length=12, max_length=1024)
    registration_key: str = Field(min_length=1, max_length=1024, repr=False)

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value):
        if not isinstance(value, str):
            return value
        return value.strip()

    @field_validator("username")
    @classmethod
    def valid_username(cls, value):
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", value):
            raise ValueError("用户名只能使用小写 ASCII 字母、数字、下划线和连字符")
        return value


def _registration_open(settings=None) -> bool:
    settings = settings or get_settings()
    return bool(
        getattr(settings, "registration_enabled", False)
        and getattr(settings, "registration_key_hash", "")
        and not getattr(settings, "shared_key_only", False)
    )


def _check_origin(request: Request, message: str = "请从本站提交") -> None:
    origin = request.headers.get("origin")
    settings = get_settings()
    allowed_origins = {settings.public_url.rstrip("/"), f"https://{request.headers.get('host')}"}
    if not settings.secure_cookies:
        allowed_origins.add(f"http://{request.headers.get('host')}")
    if origin and origin not in allowed_origins:
        raise HTTPException(403, message)


def public_user(user):
    return {"id": user.id, "username": "团队" if get_settings().shared_key_only else user.username, "role": user.role}


def current_user(request: Request):
    token = request.cookies.get("signaldesk_session", "")
    if not token or len(token) > 100:
        raise HTTPException(401, "请先登录")
    with db_session() as session:
        login = session.get(Session, token)
        user = session.get(User, login.user_id) if login and login.expires_at > now() else None
        if not user or not user.active:
            raise HTTPException(401, "会话无效或已过期")
        if request.method not in ("GET", "HEAD", "OPTIONS"):
            csrf = request.headers.get("x-csrf-token", "")
            if not csrf or not secrets.compare_digest(csrf, login.csrf_token):
                raise HTTPException(403, "CSRF 校验失败，请刷新登录状态")
        request.state.csrf_token = login.csrf_token
        return user


def require_editor(user):
    if user.role not in ("editor", "admin"):
        raise HTTPException(403, "需要编辑权限")


def require_admin(user):
    if user.role != "admin":
        raise HTTPException(403, "需要管理员权限")


class KeyLogin(BaseModel):
    key: str = Field(min_length=1, max_length=1024, repr=False)


@router.get("/options")
def options():
    settings = get_settings()
    registration = _registration_open(settings)
    return {
        "login_mode": "key" if getattr(settings, "shared_key_only", False) and not registration else "account",
        "registration_enabled": registration,
    }


@router.post("/login")
def login(data: Login, request: Request, response: Response):
    if get_settings().shared_key_only:
        raise HTTPException(404, "请使用密钥入口")
    _check_origin(request, "请从本站登录")
    return _login(data, request, response)


@router.post("/key")
def key_login(data: KeyLogin, request: Request, response: Response):
    settings = get_settings()
    if not settings.shared_key_only or getattr(settings, "registration_enabled", False):
        raise HTTPException(404, "请使用账号登录")
    _check_origin(request, "请从本站输入密钥")
    return _login(Login(username=settings.shared_key_username, password=data.key), request, response)


@router.post("/register", status_code=201)
def register(data: Registration, request: Request, response: Response):
    settings = get_settings()
    if not getattr(settings, "registration_enabled", False):
        raise HTTPException(404, "注册未开放")
    if getattr(settings, "shared_key_only", False):
        raise HTTPException(424, "注册配置与旧密钥模式冲突")
    registration_key_hash = getattr(settings, "registration_key_hash", "")
    if not registration_key_hash:
        raise HTTPException(424, "注册缺少服务端注册码哈希配置")
    _check_origin(request, "请从本站注册")
    if secrets.compare_digest(data.password.encode("utf-8"), data.registration_key.encode("utf-8")):
        raise HTTPException(422, "新密码不能使用注册码")

    ip = request.client.host if request.client else "unknown"
    at = time.monotonic()
    _check_failure_limit(ip, at)
    if not _hash_slot.acquire(blocking=False):
        raise HTTPException(429, "注册校验繁忙，请稍后重试")
    try:
        with db_session() as session:
            try:
                valid_key = passwords.verify(registration_key_hash, data.registration_key)
            except (VerificationError, InvalidHashError):
                valid_key = False
            if not valid_key:
                _record_failure(ip, at)
                raise HTTPException(401, "注册码不正确")

            admin_hashes = session.scalars(
                select(User.password_hash).where(User.role == "admin", User.active.is_(True))
            )
            for admin_hash in admin_hashes:
                try:
                    admin_uses_key = passwords.verify(admin_hash, data.registration_key)
                except (VerificationError, InvalidHashError):
                    admin_uses_key = False
                if admin_uses_key:
                    raise HTTPException(424, "注册码不能复用管理员登录密码，请先分离密码")

            password_hash = passwords.hash(data.password)
            try:
                user = User(username=data.username, password_hash=password_hash, role="editor", active=True)
                session.add(user)
                session.flush()
            except IntegrityError:
                raise HTTPException(409, "用户名已存在") from None

            with _failure_lock:
                _failures.pop(ip, None)
            return _issue_session(user, session, response)
    finally:
        _hash_slot.release()


def _issue_session(user, session, response):
    token, csrf = secrets.token_urlsafe(40), secrets.token_urlsafe(32)
    session.execute(delete(Session).where(Session.expires_at <= now()))
    session.add(
        Session(
            id=token,
            user_id=user.id,
            csrf_token=csrf,
            expires_at=now() + timedelta(hours=get_settings().session_hours),
        )
    )
    response.set_cookie(
        "signaldesk_session",
        token,
        httponly=True,
        secure=get_settings().secure_cookies,
        samesite="lax",
        path="/",
        max_age=get_settings().session_hours * 3600,
    )
    return {"user": public_user(user), "csrf_token": csrf}


def _login(data: Login, request: Request, response: Response):
    ip = request.client.host if request.client else "unknown"
    at = time.monotonic()
    _check_failure_limit(ip, at)
    if not _hash_slot.acquire(blocking=False):
        raise HTTPException(429, "登录校验繁忙，请稍后重试")
    try:
        with db_session() as session:
            user = session.scalar(select(User).where(User.username == data.username, User.active.is_(True)))
            try:
                valid = passwords.verify(user.password_hash if user else DUMMY_HASH, data.password)
            except (VerificationError, InvalidHashError):
                valid = False
            if not valid or not user:
                _record_failure(ip, at)
                raise HTTPException(401, "密钥不正确" if get_settings().shared_key_only else "用户名或密码不正确")
            with _failure_lock:
                _failures.pop(ip, None)
            return _issue_session(user, session, response)
    finally:
        _hash_slot.release()


@router.get("/me")
def me(request: Request):
    user = current_user(request)
    return {"user": public_user(user), "csrf_token": request.state.csrf_token}


@router.post("/logout")
def logout(request: Request, response: Response):
    current_user(request)
    with db_session() as session:
        session.execute(delete(Session).where(Session.id == request.cookies.get("signaldesk_session")))
    response.delete_cookie("signaldesk_session", path="/")
    return {"ok": True}
