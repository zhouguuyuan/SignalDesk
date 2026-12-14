"""Private ntfy sign-in entry point; reuses workspace sessions without issuing program credentials to the client."""
import html
import re

import httpx
from fastapi import APIRouter, HTTPException, Request, Response as ApiResponse
from pydantic import BaseModel, Field
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from backend.api.auth import KeyLogin, Login, current_user, key_login, login
from backend.api import auth

router = APIRouter(prefix="/api/auth/ntfy")

PAGE = """<!doctype html><html lang="en-US"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Notification center</title><style>
:root{color-scheme:light dark;font-family:system-ui,sans-serif;background:#f3f5f7;color:#19232e}body{margin:0;min-height:100dvh;display:grid;place-items:center}main{box-sizing:border-box;width:min(420px,calc(100% - 32px));padding:32px;background:#fff;border:1px solid #dce3e9;border-radius:18px}h1{font-size:26px;margin:12px 0}p{color:#586778;line-height:1.6}label{display:block;margin:24px 0 8px}input,button{box-sizing:border-box;width:100%;padding:13px 14px;border-radius:9px;font:inherit}input{border:1px solid #9ba8b6;background:transparent;color:inherit}button{margin-top:18px;background:#126b57;border:0;color:#fff;cursor:pointer}button:disabled{opacity:.6}#error{color:#b62e2e;min-height:24px}.tag{font-size:12px;letter-spacing:2px;color:#126b57}@media(prefers-color-scheme:dark){:root{background:#131b22;color:#e6edf3}main{background:#1c2731;border-color:#374655}p{color:#adbac7}}
</style></head><body><main><span class="tag">Private team notifications</span><h1>Enter your key</h1><p>No account needed. Use your team key to view notifications.</p><form id="form"><label for="key">Access key</label><input id="key" name="key" type="password" autocomplete="current-password" maxlength="1024" required autofocus><button id="submit" type="submit">Open notification center</button><p id="error" role="alert"></p></form></main><script>
document.getElementById('form').addEventListener('submit',async e=>{e.preventDefault();const button=document.getElementById('submit'),error=document.getElementById('error');button.disabled=true;error.textContent='';try{const r=await fetch('/_key/login',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:document.getElementById('key').value})});if(!r.ok){error.textContent=r.status===429?'Verification is busy. Please try again later.':'Incorrect key. Please try again.';return}document.getElementById('key').value='';location.replace('/signaldesk')}catch{error.textContent='Cannot connect right now. Please try again later.'}finally{button.disabled=false}});
</script></body></html>"""


ACCOUNT_PAGE = PAGE.split("</style>", 1)[0] + """</style></head><body><main><span class="tag">Private team notifications</span><h1>Sign in to notifications</h1><p>Sign in with your workspace account. Registration keys create accounts; they are not sign-in passwords.</p><form id="form"><label for="username">Username</label><input id="username" name="username" autocomplete="username" maxlength="100" required autofocus><label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" maxlength="1024" required><button id="submit" type="submit">Open notification center</button><p id="error" role="alert"></p></form>__REGISTER_LINK__</main><script>
 document.getElementById('form').addEventListener('submit',async e=>{e.preventDefault();const button=document.getElementById('submit'),error=document.getElementById('error');button.disabled=true;error.textContent='';try{const r=await fetch('/_key/login',{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify({username:document.getElementById('username').value,password:document.getElementById('password').value})});if(!r.ok){error.textContent=r.status===429?'Verification is busy. Please try again later.':'Incorrect username or password. Please try again.';return}document.getElementById('password').value='';location.replace('/signaldesk')}catch{error.textContent='Cannot connect right now. Please try again later.'}finally{button.disabled=false}});
 </script></body></html>"""


@router.get("/page")
def page():
    cfg = auth.get_settings()
    content = PAGE
    if not cfg.shared_key_only:
        register_link = ""
        if getattr(cfg, "registration_enabled", False) and getattr(cfg, "registration_key_hash", ""):
            target = html.escape(cfg.public_url.rstrip("/") + "/login?register=1", quote=True)
            register_link = f'<p><a href="{target}">Create a workspace account with a registration key</a></p>'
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
            raise HTTPException(422, "Enter an access key")
        return key_login(KeyLogin(key=data.key), request, response)
    if not data.username or not data.password:
        raise HTTPException(422, "Enter your username and password")
    return login(Login(username=data.username, password=data.password), request, response)


def credentialed_manifest(html: str) -> str:
    """The manifest requires same-origin cookies; do not expose a public static manifest or modify the native ntfy frontend."""
    pattern = r'<link\b[^>]*\brel=[\"\']manifest[\"\'][^>]*>'

    def patch(match):
        tag = match.group(0)
        tag = re.sub(r'\s+crossorigin(?:\s*=\s*(?:"[^"]*"|\'[^\']*\'|[^\s>]+))?', '', tag, flags=re.I)
        return tag[:-1].rstrip().rstrip('/').rstrip() + ' crossorigin="use-credentials">'

    html, count = re.subn(pattern, patch, html, flags=re.I)
    if count != 1:
        raise HTTPException(502, "Unexpected ntfy manifest entry point; check the notification service version")
    return html


@router.get("/document")
async def document(request: Request):
    current_user(request)
    # Use a fixed loopback endpoint, never a caller-provided URL. Fetch only the native app shell, not private messages.
    async with httpx.AsyncClient(proxy=None, trust_env=False, timeout=5, follow_redirects=False) as client:
        try:
            response = await client.get('http://127.0.0.1:8090/signaldesk')
            response.raise_for_status()
        except httpx.HTTPError:
            raise HTTPException(502, "The notification app is temporarily unavailable; try again later") from None
    if response.is_redirect or 'text/html' not in response.headers.get('content-type', ''):
        raise HTTPException(502, "ntfy did not return an app page; check notification service configuration")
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
