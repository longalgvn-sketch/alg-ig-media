# Build a new channel (playbook, verified 18/12/2026)

**Tóm tắt cho anh (5 dòng)**
1. Anh chỉ làm: đăng nhập, mật khẩu, mã SMS/email, xác minh danh tính, bấm đồng ý điều khoản, dán khoá vào GitHub Secrets.
2. Kênh nối qua Buffer (Free 3 kênh/tài khoản) hoặc Zernio (Free 2 kênh); khoá API luôn chọn hạn **1 năm**.
3. Mỗi video = 1 tệp trong `reels/queue/`; 7h Telegram xem trước, nhắn HUY để huỷ, 9h tự đăng.
4. Thêm kênh mới = nối kênh → chạy `kenhcheck` lấy mã → thêm 1 dòng vào khối `kenh_them`.
5. Khoá sắp hết hạn: bản tin 7h nhắc trước 7 ngày (ngày ghi trong `docs/HAN_KHOA.json`).

Roles: **ANH** = logins, passwords, SMS/email codes, identity checks, consent/terms screens, pasting keys. **ASSISTANT**
(browser assistant or Claude) = every other click. Keys never go in chat, repo, or logs.

## 1. Pick the route (zero cost first)
| Platform | Route that works without a developer app | Why |
|---|---|---|
| Instagram, Facebook Page, TikTok, Threads | Buffer Free (3 channels/account, API on Free) | Meta dev signup failed for anh; TikTok direct API posts private until audit |
| LinkedIn personal, FB Page | Zernio Free (first 2 accounts) | LinkedIn dev app needs a Company Page |
| YouTube | own code `yt_short.py` (PAUSED: see docs/HUONG_DAN_YOUTUBE.md) | |
Full slots? Options: 2nd Buffer Free account on another Google login (ToS: no general ban; Free = 1 API client per
account), or paid Zernio ~$6/account/month (money = anh decides).

Current map (18/12): Buffer #1 = IG @algsourcing, TikTok @algsourcing, Page Giường Sắt. Buffer #2 = Page ALG Sourcing
Vietnam, Threads @algsourcing, Page Ná In 3D. Zernio = Page Trợ lý AI, LinkedIn (anh). ALG EN videos go to IG, TikTok,
Threads, LinkedIn, Page ALG Sourcing Vietnam. Ids: run kenhcheck (never copied into docs).

## 2. Buffer (human side)
1. Sign up: login.buffer.com/signup → "Continue with Google" → pick account. Google identity check → ANH.
2. Switch account: open login.buffer.com/logout first (one Buffer session per browser profile).
3. FB Page: publish.buffer.com/settings/channels → Connect Channel → Facebook → "Page" → Continue → tick ONLY the target Page → Finish Connection.
4. TikTok: Connect TikTok → ANH logs in → **check the handle shown** before Finish (it showed the wrong brand once; use Switch Account).
5. Threads: Connect Threads → ANH logs in. If it lands on the Threads feed, click Connect Threads again → consent ("Edit access" can drop the optional delete-posts scope) → Finish.
6. Instagram: Connect Instagram (needs an IG Professional account).
7. Remove channel = IRREVERSIBLE (deletes its Buffer posts/analytics): ask ANH, empty the queue first. More options → Disconnect Channel → type `disconnect`.
8. API key: publish.buffer.com/settings/api → New Key → **Expiration = 1 year (default is 30 days)** → name → ANH copies (shown once).
9. Revoke old key only after the new one is saved in GitHub.

## 3. Zernio (human side)
1. Sign up: zernio.com/signup → Continue with Google. Sign out: bottom-left menu.
2. Connect: dashboard/connections → New connection. OAuth opens a popup the browser assistant cannot see; workaround used 18/12: override `window.open` in the page so OAuth loads in the same tab.
3. FB Page: Meta dialog → edit settings → only the current Page → Meta requires ≥1 Business ticked → **ask ANH before granting** → Zernio "Select Facebook page" → Connect page.
4. LinkedIn: LinkedIn row → Connect → ANH logs in + Allow (assistant cannot act on linkedin.com).
5. API key: API Keys → Create key → ANH copies (shown once; the auto "Default Key" cannot be copied later).

## 4. GitHub secret (human side)
New: repo Settings → Secrets → Actions → New → ASSISTANT types the Name → ANH pastes the value → Add secret.
Update: open the secret → ANH pastes → Update. Verify: list shows name + "Last updated".
Names in use: `BUFFER_API_KEY`, `BUFFER_API_KEY_2` (2nd Buffer account), `ZERNIO_API_KEY` (`ZERNIO_API_KEY_2` reserved),
`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. A new name must also be added to `.github/workflows/ig-reel.yml` env.

## 5. Machine side (Claude, all reversible, PR + self-merge after checks)
1. `ig-reel` workflow, mode **kenhcheck** (dispatch, dry_run true): lists every channel/account id for every Buffer/Zernio key. No post, no upload.
2. Add the target to queue items (one JSON per video in `reels/queue/`):
   ```json
   "kenh_them": [{"via": "buffer", "channel_id": "<id>", "platform": "tiktok"},
                 {"via": "buffer", "channel_id": "<id>", "platform": "threads", "key": "BUFFER_API_KEY_2"},
                 {"via": "zernio", "account_id": "<id>", "platform": "linkedin"}]
   ```
   platform = tiktok | threads | linkedin | facebook. `key` = secret NAME only (default BUFFER_API_KEY / ZERNIO_API_KEY).
   The older single blocks `"buffer": {channel_id, service}` / `"zernio": {account_id, platform}` still work.
3. Recurring filler: add the same list to the channel in `tools/tu_lam.py` CHANNELS (Saturday job fills next week).
4. Flow per item: 7h VN Telegram preview → HUY cancels every target → 9h post. Each target is recorded in
   `kenh_them_sent`, so a rerun never re-posts it. ig_reel posts ONE due item per day: never two items on one date.
5. New key: put its expiry date in `docs/HAN_KHOA.json`; the 7h run warns from 7 days before.
6. Checks before merge: `python3 -m pytest -q tests`, `python3 tools/ig_reel.py preview --dry-run`, independent re-run
   with main's tests, secret scan of the diff, CI green.

7. **Niche look (anh 30/12: every channel we build).** Add the channel to `noi_dung/xu_huong/ngach.json` with 3–5 search phrases
   in its viewers' language. From then on the Friday run lists its most viewed new videos and proposes what to try
   (docs/XU_HUONG.md part B). Run it once before the first post: mode `hot` of `so-lieu`. A test refuses a channel without a niche.

## 6. Facebook Page create / Messenger auto-replies (human side)
- Create: facebook.com/pages/create → name → category (no "consulting services"; used "IT company") → ASK ANH → Create. FB may shorten the name.
- Auto-replies: business.facebook.com → Inbox → Automations (check the Page selector first). Instant reply: **no emoji** (save fails). Set text, save, then toggle on from the list. FAQ max 5. Keywords max 5, case-sensitive, fire only after ≥15 min idle. Instagram appears only if IG is linked to the Page.

## 7. Never automatable (ANH only)
Account creation (password + codes) on TikTok/IG/Threads; Google identity checks; YouTube new channel verification.
Rules on posts (prices, lead times, certificates, customer names, ALUGOS, Claude name/logo): see project card.
