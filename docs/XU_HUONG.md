# Friday trend research → topic banks (anh 18/12 «ok làm cả 2»)

Who runs it: a scheduled Claude Code cloud session every Friday 08:13 VN (01:13 UTC), one fresh session per run.
Why Friday: `so-lieu.yml` writes last week's numbers Thursday night; `tu-lam.yml` builds next week's Reels Saturday
08:00 VN from `noi_dung/`. Nothing here posts anything: every Reel still gets the 7h Telegram preview, HUY cancels.

## Budget (shared account: run lean)
- At most 10 WebSearch + 6 WebFetch calls in the whole run. No subagents. Stop at 30 minutes.
- At most 4 new topics per bank per week.

## Steps
1. `python3 tools/xu_huong.py con` → topics left per bank. Target after this run: ig ≥ 6, giuong_sat ≥ 6, tro_ly_ai ≥ 2.
   If every bank already meets its target, still write step 3's note, add nothing, and stop after step 5.
2. Read `reels/so_lieu.json` → `diem_loai` (average score per kind of topic, per channel). Prefer kinds that score
   higher; keep 1 in 4 new topics a different kind so new kinds get tried. No file yet = no preference.
3. Research this week's signals (what buyers are asking / searching, hashtags in use) for each brand:
   - ig = ALG Sourcing Vietnam, EN, foreign buyers of sheet metal / laser cutting / bending / welding / CNC parts.
   - giuong_sat = steel beds, VI, Vietnamese families and dorm/hostel buyers.
   - tro_ly_ai = AI setup for Vietnamese workshops/engineers, VI (never the Claude name or logo, no vendor names).
   Write `noi_dung/xu_huong/<YYYY-MM-DD>.md`: per brand 3–5 signals, each with its link, plus hashtags seen and
   which kinds scored best. Community pages (forums, Reddit, social) are hints only (source tier T3).
4. Add topics to `noi_dung/<bank>.json`, same shape as the existing ones, plus:
   - `"loai"`: kind of topic, a-z_ (reuse an existing kind when it fits: dfm_rule, rfq, cost, an_toan, bao_tri, chon_mua, loi_ich, ung_dung, cach_dung).
   - `"source"`: the https page every FACT in the slides comes from, opened in this run (standards body, government,
     vendor documentation, or the repo skill thiet-ke-kim-loai-tam for ALG shop rules). No fact you could not open.
   - `"xu_huong": {"ngay": "<run date>", "tin_hieu": "<the trend signal in ≤200 chars, with its link>"}`.
   - Slides: 3–6, `draw` only `big` or `list`; `text` ≤ 26 chars; `say` ≤ 22 words; list ≤ 4 items.
   - Never on a post: prices or costs in money, lead times, ALG certificates (technical standards like ISO 2768 are ok),
     customer names, workshop names except KATO, the word ALUGOS, the Claude name, people. The word "price" is
     refused by the EN gate: write "cost". ≤ 5 hashtags.
5. Checks (all must pass, paste outputs in the PR):
   `python3 tools/xu_huong.py kiem` · `python3 -m pytest -q tests` · `python3 tools/tu_lam.py lap --dry`
6. Branch `claude/xu-huong-<YYYYMMDD>`, commit, PR titled `xu-huong <date>: N new topics`. Data-only PR
   (noi_dung/ only). Merge it yourself once `check` is green, under anh's standing approval (16/12, AI merges its
   own checked PRs in alg-ig-media). If the merge is refused, leave the PR open: anh clicks Merge before Saturday 08:00 VN.

# Part B: videos on the rise, per channel niche (anh 30/12)
anh: «ok thêm bước tra video đang lên xu hướng cho kênh ALG», widened the same day: «bảo nó xây kênh nào cũng tra theo chủ đề
ngách đó để làm cho lên xu hướng». Every channel in `noi_dung/xu_huong/ngach.json`, every Friday, free sources only.
A test fails if a channel in `tu_lam.CHANNELS` has no niche there. Own budget: 20 minutes, no WebSearch needed.

1. List: the newest `so-lieu` run (Thursday night) prints `HOT {...}` lines, 40 per niche, most viewed first, published in the
   last 60 days, ≤180 s. No run in the last 24 h → `gh api -X POST .../actions/workflows/so-lieu.yml/dispatches -f ref=main
   -f 'inputs[mode]=hot'`, wait a minute. Save its log to a scratch file outside the repo.
2. `python3 tools/video_hot.py bia LOG DIR`, open each sheet, keep about 20 per channel that are really on topic. Fewer on topic
   → say why in `thieu`; if that happens twice, fix the search words in ngach.json.
3. Write `noi_dung/xu_huong/video/<YYYY-MM-DD>.json` (shape: the newest file there). Per video: link, what the opening/cover
   shows in your own words, length range, `xem`. `rut_ra` = what they share, with counts. **Say only what you saw:** a cover image does
   not show editing, so `xem: anh_bia` goes with `cach_dung: "CHƯA XEM"`. Use `xem: video` only after watching the video itself.
   Then `python3 tools/video_hot.py xem FILE`: Google's Gemini watches the links (anh 30/12: «Cho dùng, chỉ khi miễn phí») and fills
   opening, shots, words, speech, sound, ending, and `kieu` = how the picture was made (real camera, 3D, text graphics, screen recording...;
   Gemini's judgement, not proof). About 8 minutes for 80 videos (16 of the 20 free requests a day), run it in the background. Quota refused → it stops
   by itself, also after 2 failures in a row (Google busy; try once more an hour later): keep what it has, the rest stays «CHƯA XEM», never switch to a paid tier, another key or another model. If a refusal
   no longer says «Free Tier», stop using it and tell anh. Public YouTube links only, never our own files.
   Checked 30/12 on 6 videos measured by eye on 25/12: openings 6 of 6, shot counts 5 of 5; it counts a brand's logo as words.
4. `thu`: ALG = 1–2 trial ideas; other channels at most 1, or the reason for none. Prefer ideas from videos whose `kieu` we can make
   without new footage (`render_3d`, `text_graphics`); a `live_action` idea needs clips already in VIDEO_THO. An idea copies the way of telling, never footage,
   words, logos or faces. Keep each channel's own rules (`never` in tu_lam, no Claude name, Giường Sắt = one hotel bed only).
5. `python3 tools/video_hot.py kiem FILE` must pass. It goes in the same Friday PR.
6. The trial videos themselves are made in the weekly post plan, not in this run: tell QS TỔNG 2 before rendering starts, and
   anh approves each post before it goes out. The queue item gets `"thu_xu_huong": "<the one thing copied>"`.
7. Compare: `python3 tools/video_hot.py so_sanh` (our own posts, trial vs usual, after 3 days). It says «chưa đủ bài» until a channel has
   2 trial and 3 usual posts. Beside it put the number of drawings/requests per channel from #2105 (counted by QS_TONG_1; not
   given = «chưa đo»). Requests decide, views only help explain (anh 26/12: views do not count, jobs sent do).

Limits set by YouTube (read 30/12/2026): terms of service forbid automated access (no yt-dlp, no page scraping here); API policy
III.E.4 forbids keeping other channels' view numbers over 30 days and making new metrics from them. So the tool sorts by views but never
prints or saves them. Most views can be bought with ads: treat a brand's polished film with care.
https://www.youtube.com/t/terms · https://developers.google.com/youtube/terms/developer-policies
Other platforms: TikTok Creative Center is blocked in the cloud network, Instagram search needs a login. Not covered.
