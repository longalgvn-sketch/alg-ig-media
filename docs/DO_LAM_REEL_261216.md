# lam_reel.py — before/after on 3 cases (16/12/2026, cloud container, 4 CPU, no GPU)

| case | clip | voice | after: commands | after: wall time | checks |
|---|---|---|---|---|---|
| EN custom design (23 s) | ALG_custom_design_reel_EN.mp4 | en_US-ryan-high | 1 | 16.2 s | 5/5 DAT, −16.2 LUFS |
| VI AI-SolidWorks ad (23 s) | CLAUDE_SW_ad_v2_VI.mp4 | vi_VN-vais1000-medium | 1 | 15.5 s | 5/5 DAT, −16.4 LUFS |
| landscape test clip (14 s) | testsrc2 1920×1080 | en_US-ryan-high | 1 | 10.1 s | 5/5 DAT, −14.6 LUFS |

Before (manual, 4 times on 16/12): ~10 hand-typed commands per Reel (Piper ×3, ffprobe ×3, ffmpeg mix,
ffmpeg crop+text, ffmpeg end card, concat) plus hand timing. ĐOÁN — counted from the method, no timing log was kept.
Win: 10 → 1 command per Reel; timing and loudness now checked by machine every run.
Found on first EN run: line 2 (7.1 s) is longer than its 6 s scene; the tool places it after the previous line
instead of stretching it, same as the hand-made version (silencedetect on ALG_custom_design_reel_EN_voice_piper.mp4).
