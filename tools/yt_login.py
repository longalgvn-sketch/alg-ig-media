"""One-time Google login on anh's PC -> YouTube refresh token into GitHub Secrets. Stdlib only.

Usage (Windows):  py tools\\yt_login.py "C:\\Users\\...\\Downloads\\client_secret_XXX.json" [--channel ai_vi]
  --channel ai_vi: the AI channel lives on its own Google account with its own Personal-mode client (Personal mode
  refuses brand channels: 403 client_user_mismatch, 16/12). Sets YT_CLIENT_ID_AI_VI, YT_CLIENT_SECRET_AI_VI,
  YT_REFRESH_TOKEN_AI_VI only; never touches the ALG secrets. Needs --project <project number> (the digits in
  client_secret_<number>-....json) so a wrong JSON is refused.
Flow: OAuth 2.0 for desktop apps, loopback redirect http://127.0.0.1:<random port> (Google keeps loopback for
the Desktop client type), PKCE S256, scopes youtube.upload + youtube.readonly, access_type=offline + prompt=consent
so Google returns a refresh token.
Never prints a secret. If the GitHub CLI (gh) is installed and logged in, it sets YT_CLIENT_ID, YT_CLIENT_SECRET,
YT_REFRESH_TOKEN (or the *_AI_VI three with --channel ai_vi) on longalgvn-sketch/alg-ig-media itself; otherwise it writes them to yt_secrets_PASTE_THEN_DELETE.txt.
"""
import base64
import hashlib
import http.server
import json
import secrets
import shutil
import subprocess
import sys
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPES = "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly"
REPO = "longalgvn-sketch/alg-ig-media"
# Personal-mode project used since 16/12 (client ids are public, not secrets). Any other client JSON is refused,
# so a token is never minted for a client whose id/secret are not the ones stored in GitHub (old gemma-doc-thu mix-up).
EXPECTED_CLIENT_PREFIX = "202450617280-"


def load_client(path):
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    c = d.get("installed")
    if not c:
        raise SystemExit("Tệp này không phải OAuth client loại «Desktop app». Tạo lại client loại Desktop app.")
    return c["client_id"], c["client_secret"]


def auth_url(client_id, redirect, state, challenge):
    q = {"client_id": client_id, "redirect_uri": redirect, "response_type": "code", "scope": SCOPES,
         "access_type": "offline", "prompt": "consent", "state": state,
         "code_challenge": challenge, "code_challenge_method": "S256"}
    return f"{AUTH_URL}?{urllib.parse.urlencode(q)}"


def wait_for_code(state):
    got = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state:
                got["code"] = q.get("code", [""])[0]
                got["error"] = q.get("error", [""])[0]
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write("Xong. Anh đóng tab này và quay lại cửa sổ đen.".encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    return srv, got


def channel_title(access_token):
    """channels.list mine=true: show which channel the login picked BEFORE any secret is saved."""
    req = urllib.request.Request("https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                                 headers={"Authorization": f"Bearer {access_token}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        items = json.loads(r.read().decode()).get("items") or []
    if not items:
        raise SystemExit("Tài khoản/kênh vừa chọn không có kênh YouTube. Không lưu gì.")
    return items[0]["snippet"]["title"]


def main(argv):
    channel = None
    if "--channel" in argv:
        i = argv.index("--channel")
        channel = argv[i + 1] if i + 1 < len(argv) else ""
        argv = argv[:i] + argv[i + 2:]
    project = None
    if "--project" in argv:
        i = argv.index("--project")
        project = argv[i + 1] if i + 1 < len(argv) else ""
        argv = argv[:i] + argv[i + 2:]
    if len(argv) != 2 or (channel is not None and channel not in ("ai_vi",)):
        raise SystemExit(__doc__)
    client_id, client_secret = load_client(argv[1])
    if channel and client_id.startswith(EXPECTED_CLIENT_PREFIX):
        raise SystemExit("Sai tệp JSON: đây là client của kênh ALG. Kênh AI dùng client của tài khoản Google riêng. Không làm gì.")
    if channel and (not project or not project.isdigit() or not client_id.startswith(project + "-")):
        raise SystemExit("Sai tệp JSON: kênh AI cần --project <số dự án> khớp với client trong tệp. Không làm gì.")
    if not channel and not client_id.startswith(EXPECTED_CLIENT_PREFIX):
        raise SystemExit(f"Sai tệp JSON: đây không phải client của dự án Personal mode ({EXPECTED_CLIENT_PREFIX}...). "
                         "Không làm gì. Dùng tệp client_secret_202450617280-....json.")
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    srv, got = wait_for_code(state)
    redirect = f"http://127.0.0.1:{srv.server_port}"
    url = auth_url(client_id, redirect, state, challenge)
    which = f"kênh «{channel}»" if channel else "kênh YouTube của ALG"
    print(f"Trình duyệt sẽ mở trang đăng nhập Google. Chọn tài khoản rồi chọn ĐÚNG {which}, bấm Cho phép.")
    print("(Nếu thấy «Google chưa xác minh ứng dụng này»: bấm Nâng cao -> Đi tới ... -> Tiếp tục. Đây là ứng dụng của chính anh.)")
    webbrowser.open(url)
    while "code" not in got:
        srv.handle_request()
    srv.server_close()
    if got.get("error") or not got.get("code"):
        raise SystemExit(f"Google từ chối: {got.get('error') or 'không có mã'}")
    form = urllib.parse.urlencode({"code": got["code"], "client_id": client_id, "client_secret": client_secret,
                                   "redirect_uri": redirect, "grant_type": "authorization_code",
                                   "code_verifier": verifier}).encode()
    with urllib.request.urlopen(urllib.request.Request(TOKEN_URL, data=form, method="POST"), timeout=60) as r:
        tok = json.loads(r.read().decode())
    title = channel_title(tok.get("access_token", ""))
    print(f"Google đã cho phép cho kênh: «{title}»")
    if input("Đúng kênh này? Gõ y rồi Enter để lưu, phím khác để huỷ: ").strip().lower() != "y":
        raise SystemExit("Đã huỷ, không lưu khoá nào. Chạy lại và chọn đúng kênh.")
    refresh = tok.get("refresh_token")
    if not refresh:
        raise SystemExit("Google không trả refresh token. Vào myaccount.google.com/permissions gỡ quyền ứng dụng rồi chạy lại.")
    if channel:  # channel on its OWN Google account + Personal-mode client: all 3 secrets suffixed, ALG untouched
        sfx = channel.upper()
        values = {f"YT_CLIENT_ID_{sfx}": client_id, f"YT_CLIENT_SECRET_{sfx}": client_secret,
                  f"YT_REFRESH_TOKEN_{channel.upper()}": refresh}
    else:
        values = {"YT_CLIENT_ID": client_id, "YT_CLIENT_SECRET": client_secret, "YT_REFRESH_TOKEN": refresh}
    gh = shutil.which("gh")
    if gh and subprocess.run([gh, "auth", "status"], capture_output=True).returncode == 0:
        for k, v in values.items():
            subprocess.run([gh, "secret", "set", k, "--repo", REPO], input=v.encode(), check=True, capture_output=True)
        print(f"ĐÃ LƯU {len(values)} khoá YouTube vào GitHub Secrets của {REPO}. Không cần dán gì thêm.")
        return 0
    out = Path("yt_secrets_PASTE_THEN_DELETE.txt")
    out.write_text("".join(f"{k}\n{v}\n\n" for k, v in values.items()), encoding="utf-8")
    print(f"Đã ghi {len(values)} khoá vào {out.resolve()}")
    print(f"Dán từng cặp TÊN / GIÁ TRỊ vào https://github.com/{REPO}/settings/secrets/actions/new rồi XOÁ tệp này.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
