---
name: video-moi
description: One command for anh's new raw clips in Drive ALG_IG/VIDEO_THO -> draft EN @algsourcing Reel (AI voice labeled), caption, checks, ledger. Use for "video mới", "clip mới trong VIDEO_THO", "làm Reel từ clip anh gửi".
---
# video-moi
Needs: ffmpeg, `pip install piper-tts`. Ledger: /mnt/project-files/video_tho/da_dung.json (private, never this repo).
1. Drive `search_files` query `parentId = '<VIDEO_THO folder id, from project memory>'` (excludeContentSnippets) -> video ids.
2. `python3 tools/video_moi.py moi ID ID ...` -> `{"new": [...]}`. None -> stop, report "không có clip mới".
3. Per new id: Drive `download_file_content` -> it saves the mp4 under /tmp/claude-tool-results/...; use that path.
4. `python3 tools/video_moi.py lam <path> --id ID --slug <2-3 words>` -> exit 3 + stills.jpg + plan.json.
   Read stills.jpg (one image). Steel bed / not a sourcing product -> `bo-qua ID --kenh giuong_sat`, stop.
   Fill plan.json: 3-5 scenes {text <=5 words, say <=12 words}, label_extra ("3D render" if render), caption parts.
   Say only what the stills show (no invented process steps, no faces/people without consent).
5. Same command + `--plan <work>/plan.json` -> one JSON; exit 0 = 5 video checks + 5 caption checks pass, ledger updated.
   Exit 1/2: fix plan (shorter `say`, banned word) and rerun. Then read reel_stills.jpg once before reporting.
6. Report anh: mp4 + CAPTION_EN.txt in /mnt/project-files/video_tho/nhap_<date>_<slug>/; anh posts by hand, turns on IG "AI info".
Never commit raw clips or drafts to this public repo.
