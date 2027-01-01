# -*- coding: utf-8 -*-
"""
GSC 免费 OAuth 桌面授权（零第三方依赖，仅标准库）。

流程：
  1) 读取 credentials/client_secret.json（Google Cloud 桌面客户端下载件）；
  2) 起本地回调服务 127.0.0.1:8765；
  3) 浏览器打开授权页，登录持有 meridianlinens.com GSC 权限的 Google 账号并同意；
  4) 回调拿 code，换 access_token + refresh_token，写入 credentials/gsc_token.json；
  5) 之后 gsc_report.py 用 refresh_token 自动续期，无需重复授权。

scope 仅 webmasters.readonly（只读 Search Console 数据）。
凭证文件不进版本库、不外发。
"""
import json
import secrets
import time
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

BASE = Path(__file__).resolve().parent
CRED = BASE / "credentials"
CRED.mkdir(exist_ok=True)
SECRET_FILE = CRED / "client_secret.json"
TOKEN_FILE = CRED / "gsc_token.json"

try:
    CFG = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    PROXY = CFG.get("proxy", "")
except Exception:
    PROXY = ""

REDIRECT = "http://127.0.0.1:8765/callback"
PORT = 8765
SCOPE = "https://www.googleapis.com/auth/webmasters.readonly"

AUTH_URL = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"

state = secrets.token_urlsafe(16)
result = {}


def load_client():
    if not SECRET_FILE.exists():
        raise SystemExit(f"缺少 {SECRET_FILE}：先在 Google Cloud 创建桌面 OAuth 客户端并下载到此目录。")
    raw = json.loads(SECRET_FILE.read_text(encoding="utf-8"))
    # Google 下载件两种包装：installed / web
    return raw.get("installed") or raw.get("web") or raw


def _opener():
    if PROXY:
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": PROXY, "https": PROXY}))
    return urllib.request.build_opener(urllib.request.ProxyHandler({}))


def post_token(data):
    body = urllib.parse.urlencode(data).encode()
    req = urllib.request.Request(TOKEN_URL, data=body, method="POST",
                                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    with _opener().open(req, timeout=20) as r:
        return json.loads(r.read().decode())


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/callback":
            self.send_response(404); self.end_headers(); return
        qs = urllib.parse.parse_qs(parsed.query)
        if qs.get("state", [None])[0] != state:
            self._reply("授权状态不一致，请重试。"); return
        if "error" in qs:
            result["error"] = qs["error"][0]
            self._reply(f"授权被拒绝：{result['error']}"); return
        code = qs.get("code", [None])[0]
        if not code:
            self._reply("未收到授权码。"); return
        try:
            client = load_client()
            tok = post_token({
                "code": code,
                "client_id": client["client_id"],
                "client_secret": client["client_secret"],
                "redirect_uri": REDIRECT,
                "grant_type": "authorization_code",
            })
            result["token"] = tok
            self._reply("授权成功！可以关闭此页面返回终端。")
        except Exception as e:
            result["error"] = str(e)
            self._reply(f"换 token 失败：{e}")

    def _reply(self, msg):
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write(f"<h2>{msg}</h2>".encode())


def main():
    client = load_client()
    params = {
        "client_id": client["client_id"],
        "redirect_uri": REDIRECT,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    url = AUTH_URL + "?" + urllib.parse.urlencode(params)
    srv = HTTPServer(("127.0.0.1", PORT), Handler)
    print("请在已登录本站 GSC 权限的 Chrome 中打开下面链接并同意只读授权：")
    print(url)

    # 等待回调，最多 300 秒
    for _ in range(300):
        srv.handle_request()
        if result:
            break
    srv.server_close()

    if "error" in result:
        print("失败：", result["error"])
        raise SystemExit(1)
    tok = result.get("token")
    if not tok:
        print("未收到 token。")
        raise SystemExit(1)

    out = {
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "access_token": tok["access_token"],
        "refresh_token": tok.get("refresh_token", ""),
        "expires_at": int(time.time()) + int(tok.get("expires_in", 3600)) - 60,
        "scope": SCOPE,
    }
    TOKEN_FILE.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已保存 token：", TOKEN_FILE)
    print("refresh_token 已持久化，gsc_report.py 可自动续期。")


if __name__ == "__main__":
    main()
