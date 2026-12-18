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
