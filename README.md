# alg-ig-media

Public repo for the ALG Sourcing Vietnam Instagram account (@algsourcing):
- `reels/<id>.mp4`, JPEG slides: approved public media, fetched by the Instagram API from raw URLs.
- `reels/queue/*.json`: approved Reels waiting to post; `tools/ig_reel.py` + `.github/workflows/ig-reel.yml`
  post them (07:00 VN Telegram preview, 09:00 VN publish, reply HUY to cancel); `ig-token-refresh.yml` renews the token weekly.
- YouTube Shorts: add `"youtube": {"title": "...", "privacy": "public"}` to a queue item; `tools/yt_short.py` uploads it
  after the same gate. `"channel": "ai_vi"` = 2nd (Vietnamese AI) channel; `"instagram": false` = YouTube only. One-time Google login: `docs/HUONG_DAN_YOUTUBE.md` (`tools/yt_login.py`).
- LinkedIn (anh's personal profile): add `"linkedin": {"visibility": "PUBLIC"}` to a queue item; `tools/li_post.py` posts it
  after the same gate. Token lasts 60 days (no self-serve refresh): `docs/HUONG_DAN_LINKEDIN.md`; anh is warned 7 days ahead.
No secrets here: tokens live only in this repo's GitHub Secrets. No customer or company data.
Moved here from private repo alg-ig on 16/12/2026 (anh's choice) because Actions there were blocked by billing.
