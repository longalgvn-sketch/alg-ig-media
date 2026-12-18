# Studio inbox (QS_PHIM → QS_KENH)
One PR per video: `reels/<id>.mp4` + `reels/inbox/<id>.md` (`<id>` = `yyyymmdd-<slug>`). Never `reels/queue/` (QS_KENH only).
`tools/tu_lam.py lap` (Saturdays) uses inbox videos BEFORE its diagram fillers, after machine checks.

`<id>.md` format:
```
kenh: ig            # ig (@algsourcing, EN) | giuong_sat (Page Giường Sắt, VI) | tro_ly_ai (Page Trợ lý AI, VI)
ai: true            # AI voice or AI visuals in the video
Topic / viewer / full voiceover / source of every clip / music licence: free text

## Caption
<final caption: ≤5 hashtags, share line, AI line if ai: true, contact (EN: alg-sourcing.com; VI: «Nhắn tin cho Page»)>
```
Checks: 1080×1920, 3–60 s, audio; no prices, lead times, ALG certificates, customer names, ALUGOS; no Claude name/logo.
A failed item is reported in the weekly Telegram summary and stays in the inbox.
