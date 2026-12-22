# Reel 1 «Giường Sắt Tại Xưởng» v4. Draft for anh's aesthetic gate, NOT queued, NOT posted.
Change note (v4, anh 16/12 18:52 VN «video có vẻ nhanh quá»): calmer. It has 7 shots of 3.0 s plus a 3 s end card, 24.0 s in all (v3 had 10 shots averaging 2.1 s). The music is 80 BPM instead of 120, the voice is 8 % slower, and each subtitle is held for the whole shot. Otherwise the same as v3, which was full-screen 9:16 instead of blurred bands. The clips are sharpened with Real-ESRGAN x4, cut on a 120 BPM beat (1.5–2.5 s shots, first cut at 1.5 s), and have pop-in subtitles with yellow keywords inside Meta's text safe zone. It adds an original synthesized music bed with whooshes, a light colour grade and vignette, and an end card with the button «Nhắn tin cho Page để đặt». v2 was replaced at anh's request for «chuyên nghiệp hơn» (16/12, 18:27 VN).

- Source: anh's raw clips from Drive ALG_IG/VIDEO_THO (16/12), read-only. ClamAV scanned 17 files, 0 infected.
- Upscale: Real-ESRGAN realesr-general-x4v3 (BSD-3-Clause, official v0.2.5.0 weights, ClamAV OK), run locally on CPU through an ONNX export. 0 Comfy credits.
- Music: synthesized from scratch in numpy, no samples, so there are no third-party rights.
- Voice: VieNeu-TTS v3 Turbo, preset «Trúc Ly», run locally, labelled «Giọng đọc AI». Licence ĐÃ KIỂM 16/12: HF card pnnbao-ump/VieNeu-TTS-v3-Turbo FAQ says preset voices are Apache-2.0, speakers consented, and generated audio may be used commercially.
- No price, no lead time, no customer name, no ALUGOS/ALG. No window, street or school shot (2 frames/s sheet viewed).
- Machine check: ffprobe shows 1080x1920 h264 + aac 48 kHz, 24.0 s. Mean volume is -18.7 dB (loudnorm target -14 LUFS). Subtitles are burned in. Whisper-small read-back heard 7 of 7 lines.
- Research: studio-phim docs/nghien_cuu/NGHIEN_CUU_reel_san_pham_chuyen_nghiep_261216.md.
