---
name: lam-reel
description: Build a voiced vertical Reel from one clip + a JSON script in one command (crop 1080x1920, scene text, end card, AI-voice label, Piper voice, -16 LUFS, machine checks). Use for any "lồng giọng"/"dựng Reel từ clip" request.
---
# lam-reel
1. Write `reel.json` (contract: docs/LAM_REEL.md; example tests/vi_du_reel.json). Old `0–5s: line` VO file:
   `python3 tools/lam_reel.py --from-vo VO.txt clip.mp4 out.mp4 > reel.json`.
2. `pip install piper-tts` once (free). Voices auto-download to `$PIPER_VOICE_DIR` (default ~/.cache/piper-voices).
3. `python3 tools/lam_reel.py reel.json` → prints `DAT` or `KHONG DAT`, writes `<out>.report.json`.
4. Before calling it done: open 2 stills (`ffmpeg -ss 6 -i out.mp4 -frames:v 1 s.png`) and read the report yourself.
Rules kept by the tool: no time-stretch (a line that runs past the last scene fails); AI label on every frame;
Vietnamese `say` uses phonetic spelling ("ba đê", "Sô lít uốc", "ren đơ"), `text` keeps the real spelling.
Never put prices, lead times, ALG certificates, customer or workshop names (except KATO) on screen.
