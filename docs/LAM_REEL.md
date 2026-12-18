# lam_reel.py — script contract (JSON)

| key | required | meaning |
|---|---|---|
| clip | yes | source video (any aspect; centre-cropped to 1080×1920, 30 fps) |
| out | yes | output mp4 (paths relative to the JSON file) |
| voice | no | Piper voice name, default `en_US-ryan-high`; VI: `vi_VN-vais1000-medium` |
| ai_label | no | on-screen label, every frame, default `AI voiceover` |
| gap | no | seconds between voice lines when one runs long, default 0.4 |
| scenes[] | yes | `{start, end, text, say}`: `text` = on-screen caption for that time, `say` = voice line |
| end_card | no | `{seconds, lines[], color}`: plain card appended after the last scene |

Voice placement: each line starts at its scene start, or 0.4 s after the previous line if that one ran long.
Never sped up or stretched. Build fails if the last line ends after the last scene.
Audio: mixed without auto-gain, then `loudnorm I=-16 TP=-1.5 LRA=11`, AAC 48 kHz stereo.
Checks in the report: 1080×1920, duration = scenes + end card (±0.15 s), audio present,
integrated loudness −16 ±1.5 LUFS, 3–90 s (our own Reel length rule; CHƯA KIỂM against current Meta limits).

## video_moi.py (wraps lam_reel for new Drive clips)
`tools/video_moi.py moi|lam|bo-qua` - see the skill `.claude/skills/video-moi/SKILL.md`. Plan contract: the template it
writes (`scenes[{text,say}]`, `label_extra`, `clip_start`, `end_line`, `caption{hook,body,share_who,hashtags}`).
Scene times are split evenly over min(clip, 25 s); 16:9 clips are padded on a blurred copy (no product cut off).
Caption checks: 1-5 hashtags, share CTA, AI line, contact, NEVER-ON-A-POST regex (+ `BANNED_NAMES` env if set).
