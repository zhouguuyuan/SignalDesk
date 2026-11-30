"""ntfy 的私有登录入口；复用 AMI 会话，不向客户端发放程序凭据。"""
import html
import re

import httpx
from fastapi import APIRouter, HTTPException, Request, Response as ApiResponse
from pydantic import BaseModel, Field
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from backend.api.auth import KeyLogin, Login, current_user, key_login, login
from backend.api import auth

router = APIRouter(prefix="/api/auth/ntfy")

PAGE = """<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>通知中心</title><style>
:root{color-scheme:light dark;font-family:system-ui,sans-serif;background:#f3f5f7;color:#19232e}body{margin:0;min-height:100dvh;display:grid;place-items:center}main{box-sizing:border-box;width:min(420px,calc(100% - 32px));padding:32px;background:#fff;border:1px solid #dce3e9;border-radius:18px}h1{font-size:26px;margin:12px 0}p{color:#586778;line-height:1.6}label{display:block;margin:24px 0 8px}input,button{box-sizing:border-box;width:100%;padding:13px 14px;border-radius:9px;font:inherit}input{border:1px solid #9ba8b6;background:transparent;color:inherit}button{margin-top:18px;background:#126b57;border:0;color:#fff;cursor:pointer}button:disabled{opacity:.6}#error{color:#b62e2e;min-height:24px}.tag{font-size:12px;letter-spacing:2px;color:#126b57}@media(prefers-color-scheme:dark){:root{background:#131b22;color:#e6edf3}main{background:#1c2731;border-color:#374655}p{color:#adbac7}}
</style></head><body><main><span class="tag">团队私有通知</span><h1>输入密钥进入</h1><p>无需账号。使用约定的团队密钥查看通知。</p><form id="form"><label for="key">访问密钥</label><input id="key" name="key" type="password" autocomplete="current-password" maxlength="1024" required autofocus><button id="submit" type="submit">进入通知中心</button><p id="error" role="alert"></p></form></main><script>
document.getElementById('form').addEventListener('submit',async e=>{e.preventDefault();const button=document.getElementById('submit'),error=document.getElementById('error');button.disabled=true;error.textContent='';try{const r=await fetch('/_key/login',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:document.getElementById('key').value})});if(!r.ok){error.textContent=r.status===429?'验证繁忙，请稍后重试。':'密钥不正确，请重试。';return}document.getElementById('key').value='';location.replace('/signaldesk')}catch{error.textContent='暂时无法连接，请稍后重试。'}finally{button.disabled=false}});
</script></body></html>"""


ACCOUNT_PAGE = PAGE.split("</style>", 1)[0] + """</style></head><body><main><span class="tag">团队私有通知</span><h1>登录通知中心</h1><p>使用工作台账号登录。注册码只用于创建账号，不作为登录密码。</p><form id="form"><label for="username">用户名</label><input id="username" name="username" autocomplete="username" maxlength="100" required autofocus><label for="password">密码</label><input id="password" name="password" type="password" autocomplete="current-password" maxlength="1024" required><button id="submit" type="submit">进入通知中心</button><p id="error" role="alert"></p></form>__REGISTER_LINK__</main><script>
 document.getElementById('form').addEventListener('submit',async e=>{e.preventDefault();const button=document.getElementById('submit'),error=document.getElementById('error');button.disabled=true;error.textContent='';try{const r=await fetch('/_key/login',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:document.getElementById('username').value,password:document.getElementById('password').value})});if(!r.ok){error.textContent=r.status===429?'验证繁忙，请稍后重试。':'用户名或密码不正确，请重试。';return}document.getElementById('password').value='';location.replace('/signaldesk')}catch{error.textContent='暂时无法连接，请稍后重试。'}finally{button.disabled=false}});
 </script></body></html>"""


@router.get("/page")
def page():
    cfg = auth.get_settings()
    content = PAGE
    if not cfg.shared_key_only:
        register_link = ""
        if getattr(cfg, "registration_enabled", False) and getattr(cfg, "registration_key_hash", ""):
            target = html.escape(cfg.public_url.rstrip("/") + "/login?register=1", quote=True)
            register_link = f'<p><a href="{target}">凭密钥注册工作台账号</a></p>'
        content = ACCOUNT_PAGE.replace("__REGISTER_LINK__", register_link)
    return HTMLResponse(content, headers={"Cache-Control": "no-store", "X-Frame-Options": "DENY"})


class PortalLogin(BaseModel):
    username: str | None = Field(default=None, max_length=100)
    password: str | None = Field(default=None, max_length=1024, repr=False)
    key: str | None = Field(default=None, max_length=1024, repr=False)


@router.post("/login")
def portal_login(data: PortalLogin, request: Request, response: ApiResponse):
    if auth.get_settings().shared_key_only:
        if not data.key:
            raise HTTPException(422, "请输入访问密钥")
        return key_login(KeyLogin(key=data.key), request, response)
    if not data.username or not data.password:
        raise HTTPException(422, "请输入用户名和密码")
    return login(Login(username=data.username, password=data.password), request, response)


def credentialed_manifest(html: str) -> str:
    """清单需携带同源 Cookie；不公开静态清单，也不改造原生 ntfy 前端。"""
    pattern = r'<link\b[^>]*\brel=[\"\']manifest[\"\'][^>]*>'

    def patch(match):
        tag = match.group(0)
        tag = re.sub(r'\s+crossorigin(?:\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s>]+))?', '', tag, flags=re.I)
        return tag[:-1].rstrip().rstrip('/').rstrip() + ' crossorigin="use-credentials">'

    html, count = re.subn(pattern, patch, html, flags=re.I)
    if count != 1:
        raise HTTPException(502, "ntfy 应用清单入口不符合预期，请检查通知服务版本")
    return html


@router.get("/document")
async def document(request: Request):
    current_user(request)
    # 固定 loopback 地址，不接受调用方传 URL。这里只取原生应用壳，不读取私有消息。
    async with httpx.AsyncClient(proxy=None, trust_env=False, timeout=5, follow_redirects=False) as client:
        try:
            response = await client.get('http://127.0.0.1:8090/signaldesk')
            response.raise_for_status()
        except httpx.HTTPError:
            raise HTTPException(502, "通知应用暂时不可用，请稍后重试") from None
    if response.is_redirect or 'text/html' not in response.headers.get('content-type', ''):
        raise HTTPException(502, "ntfy 未返回应用页面，请检查通知服务配置")
    headers = {key: response.headers[key] for key in (
        'content-security-policy', 'permissions-policy', 'cross-origin-opener-policy',
        'cross-origin-resource-policy') if key in response.headers}
    headers['Cache-Control'] = 'private, no-store'
    return HTMLResponse(credentialed_manifest(response.text), headers=headers)


@router.get("/check")
def check(request: Request):
    try:
        current_user(request)
    except HTTPException as error:
        if error.status_code != 401:
            raise
        return RedirectResponse("/_key", status_code=302, headers={"Cache-Control": "no-store"})
    return Response(status_code=204, headers={"Cache-Control": "no-store"})
