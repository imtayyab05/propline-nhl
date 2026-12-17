# PropLine NHL

Automated daily NHL prop rankings for Fiverr client **devinmajor** (Bahamas). Sister
project to PropLine MLB, built on the same pattern but on **completely separate
platforms**: its own GitHub repo, its own Supabase project (on a DIFFERENT Supabase
account from MLB), its own Netlify site. Never merge the two or share code through a
common library unless the client explicitly asks — a change made for one sport must
never be able to break the other mid-season.

Reference implementation: `D:\Programming\Work\PropLine MLB` — read it for patterns
(`scripts/collect.py`, `scripts/process.py`, `propline/scoring.py`,
`propline/matchup.py`) rather than copying sport logic blindly.

## Order

Ordered and paid 30 Sep 2026, 21-day delivery, so **due ~21 Oct 2026**.
The NHL regular season began **29 Sep 2026** (the client was earlier told 12 Oct in
error), so "ready for opening week" has already passed — get Phase 1 in front of him
as early as possible. He said "we can tweak as we go".

## Agreed scope (as quoted to the client)

**Phase 1** — all five player props, total goals, and the team stats + power rankings
tab, on the same dashboard + Excel setup as MLB, automatic runs through the day.

**Phase 2** — team and game SOG props, team and game power-play-goal props, moneyline
and puck line ratings, and market lines alongside if he wants them (NHL lines need
their own odds budget — likely a paid plan, cost to him).

What his book (Bahamas) actually offers:
- Player: shots on goal (SOG), points, goals, assists, power-play points (PPP)
- Game: total SOG for the game and each team, total power-play goals (PPG) for the
  game and each team, moneyline, puck line, total goals
- Saves, blocks and hits historically NOT offered. Data covers them; keep optional.

How each is scored (what we told him):
- Player props: his own recent + season form (shot rate, ice time, PP time and role,
  line) against what the opponent gives up (shots allowed, goals allowed, penalty kill,
  how often they take penalties — the last drives PPP).
- Game/team props: both teams' for-and-against numbers, recent form, likely goalies.
- **Moneyline / puck line: a matchup-strength RATING shown beside the market line —
  never a win %.** We explicitly told him we would not show a probability we have not
  tested. Same principle as MLB totals: a ranking dressed up as a probability looks
  precise and means nothing.
- Team stats tab replaces what he used MoneyPuck for: goals, SOG, PPG, PP%, points —
  for and against, season and recent side by side — plus a power ranking.

**Delivery plan (Tayyab, 5 Oct) - DONE:** Phase 1 + 2 were delivered together on 7 Oct.
The site is now the client's; messages may link to it.

**Client decisions and wishes (4 Oct, before seeing anything):**
- Market lines: GAME LINES ONLY (ML, puck line, total, team totals) on the free Odds
  tier "until I / we move to a subscription selling service". No player prop lines.
- His book is Island Luck (islandluck.com). Player props there are MILESTONE yes/no
  markets: anytime goal (and first goal), 2+/3+ goals, 1+/2+ points, 1+ assists; puck
  line offered at +-1.5 and +-2.5; totals include OT. Speak in those terms.
- Ideas he floated, explicitly "not necessarily on this initial make" (NOT in the
  quoted scope — Tayyab decides whether they are tweaks or a paid add-on):
  safe vs aggressive SOG threshold per player (usage, PP unit, TOI); 2+ points
  candidates; hot/cold streaks, head-to-head, DvP, a "pro player"/star-power factor.
  Shared Titan/Magnus "10,000 simulation" boards (ML/PL/OU) as inspiration. Checked
  5 Oct against official results for 1-3 Oct: Titan PRIME totals 9/15 while printing
  88-99.7% win probabilities; Magnus PRIME moneylines 7/14 while printing 53-96%.
  Their stated probabilities are not calibrated — supports our "rating, never win %".

**Delivered 7 Oct 2026** (Phase 1 + 2 together); Devin accepted it on 7 Oct. The
maintenance retainer moves to $75/month for MLB + NHL.

**Order 2: trend features — $200, 7-day delivery, paid ~8 Oct 2026, due ~15 Oct.**
Built only from the game logs already collected (no new paid data, no odds credits):
safe and aggressive SOG line (1+/2+/3+/4+ cleared in last 10 / last 20 / season;
safe = cleared in 8+ of 10, aggressive = about half), 2+ point spots, multi-goal (2+
goals, info only), hot/cold streaks (points, shots, goals; last 5 vs season),
head-to-head vs tonight's opponent (2-3 past seasons pulled once and cached; info
only), DvP (shots, points, goals allowed to C / W / D, season and last 10). Every one
shown as a plain track record ("2+ shots in 8 of last 10"), never a percentage, in his
book's terms (1+/2+ points, anytime/2+ goals, 1+ assists). Promised free alongside it
(Tayyab's 8 Oct reply): back-to-back penalty measured from last season, home and road
separately; a warning on picks that depend on a "lean" goalie.

Order 2 DELIVERED 8 Oct 2026 (guide v2 PDF attached; first CI runs with the trend code
passed 7-8 Oct, goalies confirmed live). Order 2 status (8 Oct): BUILT and live (propline/trends.py; tabs SOG Lines, 2+ Points,
Multi-Goal, Streaks, Head-to-Head, DvP). Backtest on 14,508 player-games since 1 Mar
2026: safe line cleared next game 77%, aggressive 47%; 3+ two-point games in last 10
-> 2+ points next game 24% (vs 5% with none). Those figures are a check of the METHOD
for the guide; the site itself shows only "x of y" track records. Head-to-head history
(2023-24, 2024-25) is cached in data/cache/{season}/skater_history.csv and in Actions.
Free fixes live: measured back-to-back (road -0.23, home -0.20 units on 8 Oct) and the
Goalie Check column. Client guide (delivery/, git-ignored) updated to v2.

**Client add-on (30 Sep):** when a starter who plays significant ice time is OUT, bump
the remaining players who absorb his minutes — especially if he was offensive; it has
implications at both ends of the ice. Needs injury/scratch data — see open problems.

## Data sources

- **Official NHL feed, no key:**
  - `https://api-web.nhle.com/v1/schedule/{date}` — weekly schedule, `gameType` 1 =
    preseason, 2 = regular, 3 = playoffs
  - `.../gamecenter/{id}/boxscore` — per player: goals, assists, points, `sog`, hits,
    `blockedShots`, `toi`, `powerPlayGoals`, shifts; goalies: `saves`, `shotsAgainst`,
    `starter` (post-game only), PP/SH/EV splits
  - `.../gamecenter/{id}/play-by-play` — every shot with x/y, shot type, zone and
    `situationCode` (strength state) → build shot quality and PP role ourselves
  - `https://api.nhle.com/stats/rest/en/skater/summary` — `ppPoints`, `ppGoals`,
    `shots`, `timeOnIcePerGame`; `.../team/summary` — goals/shots for & against per
    game, `powerPlayPct`, `penaltyKillPct`
- **MoneyPuck is BLOCKED.** Every URL including the CSVs returns 403 with
  `Cf-Mitigated: challenge` (Cloudflare bot challenge). Do not scrape it and do not try
  to get around the challenge. We told the client we build from the official feed —
  the same raw data MoneyPuck builds from — and that our shot-quality measure is our
  own, not a copy of theirs.
- Odds: The Odds API, sport key `icehockey_nhl`. NHL has its OWN key on a separate
  Odds account from MLB, so its 500-credit monthly budget is NOT shared.
  Measured 4 Oct 2026 (docs + 1-credit `/events/{id}/markets` probe, 11 US books):
  - Free: `/sports`, `/events`. `/odds` (whole slate) = markets x regions per call, so
    h2h+spreads+totals = 3 per call. `/events/{id}/odds` = markets RETURNED x regions,
    per game. Empty responses cost 0.
  - On offer for NHL: h2h, spreads (puck line), totals (11 books), team_totals (5),
    player_shots_on_goal (3), player_points (2), player_goals (2), player_assists (1),
    PPP only as an alternate market (1 book). NOT offered at all: game/team SOG totals
    and game/team PP-goal totals — those Phase 2 props get ratings with no market line.
  - Budget at ~30 slates / ~220 games a month: game lines 1x/day = 90, 2x/day = 180;
    team totals 1x/day ~220; each player-prop market 1x/day ~220; all five ~1,000+.
    Paid plans: 20K credits $30/mo, 100K $59/mo.

## Data decisions (settled 2 Oct 2026) and what is still open

1. **Starting goalies — official feed only** (`propline/goalies.py`). Projected from
   usage: current-roster goalies, starts in the team's last 10, last season's workload
   as a prior while the season is young, back-to-back -> backup. Labelled PROJECTED with
   confidence high/lean. If tonight's game roster is posted and omits him, switch.
   CONFIRMED only from the boxscore `starter` flag (i.e. once the game is on).
   Rejected: DailyFaceoff (robots allows the page, but no published terms granting
   automated use; it is a commercial site), ESPN (terms forbid automated access; its
   API host 403s robots.txt), Rotowire (commercial). Revisit only if Tayyab decides.
2. **Injuries / scratches — official feed only** (`propline/availability.py`). A
   current-roster skater who did not dress for his team's latest game(s) is OUT until
   he plays again. Tonight's game-day list (play-by-play `rosterSpots`) then refines it.
   **Measured 3 Oct 2026** (13 games, `scripts/watch_rosters.py`): the list posts
   96-156 min before puck drop (~2h) as an EXTENDED list of 43-46 names (~23 per team,
   extras and 3rd goalies included), and is trimmed to the 40 who dress only later
   (post-game it matched the boxscore exactly). So: NOT on the list = OUT (certain);
   on an extended list = still projected; on a list of <=20 per team = confirmed.
   Known blind spot: a same-day injury is unknown until the list posts.
3. **Run schedule (set 4 Oct 2026, changed 31 Oct 2026)** — Netlify, UTC. Fixed: 12:07
   morning (Groq + odds) and 22:37 pregame (Groq + full odds). The 17:37 midday and 01:37
   late slots are REPLACED by schedule-driven waves (`netlify/functions/scheduled-waves.mjs`,
   rule in `netlify/lib/waves.mjs`, Python twin `propline/waves.py`): every 15 min it reads
   the day's NHL schedule and dispatches `scheduled_wave` (no Groq, no odds) 75-90 min
   before each group of starts (starts within 30 min share a wave); a wave is skipped when
   a fixed run already lands 30-90 min before it. Stateless: each wave has exactly one
   15-min dispatch tick. Workflow concurrency now QUEUES (cancel-in-progress: false) so a
   wave never kills the Groq pregame run. Health check expects waves from 1 Nov
   (`WAVES_FROM`); 31 Oct shows the removed 01:37 late slot as never run (changeover).
   Why: 17:37 was 37 min after a 1pm ET start in EDT and missed 12:30pm starts; Devin had
   to press Update Now on weekends. Cost: <= ~2,900 ticks/month at < 1 s = < 1 GB-h =
   under ~10 credits/month at 10 credits/GB-h (one deploy = 15).

Stats API trap: every response is capped at 10,000 rows and `total` then reads 10,000,
so a capped pull looks complete. `nhl._stats` raises at the cap; skater logs are pulled
in 14-day chunks. Last season's logs are cached in `data/cache/{season}/`.

## Status (4 Oct 2026) — LIVE

Site: https://propline-nhl.netlify.app (Netlify, same team as MLB). Repo is public.
First CI run via Update Now succeeded 4 Oct (run 37196350513, ~1 min, 0 billable
minutes). Scheduled slots go live from the next slot after deploy.

Fixed on the way: GitHub secrets with a trailing newline broke the auth header —
`db.env()` now strips all secrets. GitHub token must be fine-grained, only
propline-nhl, Repository permission "Actions: Read and write" (repo access and the
permission must be saved in the same edit or GitHub drops the repo selection).

Still open:
- Watch the first scheduled runs (midday 17:37, pregame 22:37 with Groq, late 01:37,
  morning 12:07 with Groq) in pipeline_runs.
- Client guide + message to Devin when Tayyab is ready.
- Phase 2 BUILT 6 Oct (`propline/games.py`, `propline/odds.py`): Moneyline, Puck Line,
  Team Goals, Game/Team SOG, Game/Team PPG boards + game lines (ML, PL, total, team
  totals) in table `market_lines` (upserted, never cleared; in-play lines skipped).
  Odds pulled on morning (`--odds game`, 3 credits) and pregame (`--odds full`, +~1 per
  game); other runs reuse stored lines. Home ice is MEASURED from last season each run
  (0.127 strength units on 6 Oct), not guessed. Needs: market_lines SQL run in Supabase
  and ODDS_API_KEY added as a GitHub secret.

## Principles carried over from MLB

- Rankings are percentiles within the day's slate, not predictions. The AI writes the
  one-line "Why" text only; it never ranks anything.
- Silent failure is the enemy. Every upstream source has changed or broken without
  warning at least once. Flag coverage gaps visibly (like MLB's `park_matched`,
  `starters_resolved`) instead of quietly scoring missing data as average.
- Off-days and TBD starters are normal, not errors — exit cleanly and log why.
- Publish deletes a slate before inserting it, so `db.check_json()` must run first.
- Measure coverage against what the system attempts, not against everything stored.

## Environment and conventions

- Python is NOT on PATH: use `D:/Programming/Anaconda/python.exe`. Bare `python` opens
  the Windows Store stub and hangs.
- No `gh` CLI and no GitHub token locally — read run logs from `pipeline_runs`.
- The NHL repo is PUBLIC by Tayyab's decision (4 Oct 2026). Do not re-raise it. It
  means nothing secret may ever be committed: keys stay in `.env` / GitHub secrets /
  Netlify env, and generated data stays git-ignored. Scan staged diffs for keys
  before every commit. The client will not add payment methods for any service.
- One scheduler only (Netlify). Never add GitHub's `schedule:` back alongside it.
- Batch pushes: Netlify deploys cost credits, and the `ignore` rule in `netlify.toml`
  skips deploys when `web/`, `netlify/` and `netlify.toml` are unchanged.
- Account-level quotas are SHARED with MLB even though the projects are separate:
  GitHub Actions minutes (2,000/month across private repos — NHL is public, so its
  runs do not draw on that pool), Netlify credits
  (300/month across all sites on the team), and Groq (same key as MLB, confirmed 2 Oct 2026).
  Odds is NOT shared: separate accounts, like Supabase.

**Free tweak (16 Oct 2026): L5 / L3 columns** beside every L10 column (player boards,
trend tabs, game/team boards beside the season numbers, Team Stats) on the site and in
Excel. DISPLAY ONLY - no weight reads them. Blank until the window is full. One rule in
`propline/recent.py`, mirrored as `withRecent` in web/index.html. Team Stats L5/L3 ride
in `details` (team_stats table has only l10 columns). Streaks' goals-per-game keys were
renamed `gls_l5` / `gls_season` because `goals_l5` is now the L5 goal total.

**Free tweak (19 Oct 2026): projected goals + model lean** (`propline/projection.py`).
Readability only - no score reads it. Team goals = K x (half GF + half xGF on the goals
scale) x (half opp GA + half opp xGA x goalie factor) / league GF, +/- half the measured
home edge; K calibrated each run so the league-average projection = this season's actual
goals per team-game. Total Goals: "MODEL LEAN: OVER/UNDER" when |proj - market| >= 0.4.
Team Goals: "Team Total Over 2.5 / 3.5" when proj >= line + 0.75. Both blank when any
goalie involved is a "lean" (or missing) or there is no market total. Backtest 8-19 Oct,
85 games: mean proj 6.16 vs market 6.12, above 45 / below 38. Direction only, never a %.
Note: scripts/collect.py logs a pipeline_runs row even without --publish (the 19 Oct
backtest left 13 such rows; deleted the same day).

**Order 3: Results / Track Record page — paid, due 1 Nov 2026** (`propline/results.py`,
`scripts/grade.py`, `web/results.html`, tables in `db/results.sql`). Every publish
freezes the picks of games NOT yet started into `pick_snapshots` (a DB trigger refuses
writes once a game's start time passes); the morning slot runs grade.py on finished
slates -> `pick_results`. Found 22 Oct: nothing in the pipeline skips started games, so
the late run (01:37 UTC) re-ranks them with post-start info -> stored past boards are
NOT fairly gradable; the record starts from go-live. Grading rules in results.py
docstring. Hit rates only, never ROI. `grade.py --test-from-boards` = test, never writes.
Status 23 Oct: db/results.sql run by Tayyab 23 Oct; first freeze verified (local run, 2/2
games, trigger refuses writes to started games). Record starts with the 23 Oct slate;
first grading on the 24 Oct morning slot. 29 Oct: 23-28 Oct all graded on schedule
(6 slates, 1,343 picks, 21 voids = did not play), 6,720 frozen rows all before puck drop
(min 21 min, median 43). Page DEPLOYED 29 Oct and checked live. Order 3 delivered pending
Tayyab's message to Devin.

**Early-exit flag (29 Oct 2026, after Devin's Marchenko report)** (`propline/availability.py`).
A regular whose LAST game's TOI < 50% of his prior-10 average (5+ games) is flagged
`check` with "Left last game early (m:ss of his usual m:ss): check status": shown on every
player board and trend tab (Status Check), Out Tonight (status "check"), and named in
Regulars Out / Opp Missing (not counted, no minutes redistributed). Boards keep him out of
the Top 25 (`scoring.EARLY_EXIT_TOP`; score unchanged) until tonight's FINAL roster has him;
the Results grader re-ranks the same way. 10+ PIM (ejection) is not flagged; skater logs
now carry `pim`. Measured on this season: 22 flags at <50%, 19 (86%) missed the next game
vs 10% base; <60% = 42 flags, 25 missed. Last 2 weeks: 11 flagged, 9 missed next game;
catches Marchenko (7:05 of 18:10) on 28 Oct. Injury feeds: NHL API has none; ESPN terms
forbid automated use (rejected 2 Oct); Apify wrappers resell ESPN and charge; Sportradar /
SportsData.io are paid keys -> no feed. Guide build script now lives in delivery/md2docx.py.

**Order 4: Manual overrides + AI data feed — paid, accepted 1 Nov 2026, due 8 Nov.**
Overrides: `web/admin.html` (unlinked, noindex) -> `netlify/functions/override.mjs`
(POST /api/override; passphrase env **ADMIN_SECRET**, NOT UPDATE_SECRET; writes with
**SUPABASE_SERVICE_KEY** in Netlify env; validates team/player against the official
schedule + roster; today's ET slate only; refused once the game starts) -> table
`manual_overrides` (db/overrides.sql: anon read-only, trigger refuses writes after
game_start, rows never deleted, "remove" sets removed_at) -> dispatches run_kind
`manual_override` (no Groq, no odds). Pipeline: `propline/overrides.py` loaded in
collect; goalie confirm -> status confirmed + `manual` (goalies.py), skater OUT/IN ->
status_source "manual" (availability.py; OUT redistributes minutes like a roster OUT;
IN clears early-exit). Priority: official game roster > manual > projection. Labels:
`override_note` -> "Manual" column on every board/Excel/CSV, "(marked out manually)" in
Regulars Out / Opp Missing, Out Tonight; snapshots carry it and pick_results.override
marks graded picks ("manual" badge on Results). Health check has a MANUAL OVERRIDES
section. AI feed: `propline/feed.py` builds it each run (data/picks/feed_{day}.json;
table `ai_feed` on publish) from the board frames; `netlify/functions/feed.mjs`
serves GET /api/feed?date=&format=md|json with the anon key + live status overlay;
Markdown renderer in `netlify/lib/feedmd.mjs`; dashboard "Copy for AI" button. Shaped
for Devin's Gemini prompt (client file, never copied here): today's teams list, L3/L5/
L10/season rates, his low-TOI gate (TOI L10 12.0-16.9, Pts/60>3 or Ast/60>2), SV<=.888.
Size: 17 Oct (14 games) ~10.9k chars = ~2.7-3.6k tokens; 13 Oct (16 games) ~2.9-3.9k.
Live test 1 Nov 2026 (panel, OTT @ ANA): Dostal confirm + Amadio OUT -> labels on every
board, minutes redistributed, feed showed both; removed -> ranks exactly restored, rows
kept with removed_at. GOTCHA found: GitHub keeps ONE waiting run per concurrency group
and a new dispatch CANCELS it (only in-progress runs are safe) - the 16:30 wave was
displaced by an override saved at 16:30. Fix a9edaf6: override.mjs skips its dispatch
while a run is waiting (`waitingRun()` in netlify/lib/github.mjs); the waiting run reads
the overrides when it starts. Update Now (trigger.mjs) can still displace a waiting run.

**Fixes 4 Nov 2026 (maintenance):** (1) Panel goalie list = union of /roster/{team}/current
+ tonight's game roster (play-by-play rosterSpots, G) + goalies who played for the team in
the last 30 days (stats API goalie/summary, one call); "set" accepts any of them. The roster
feed lagged Brossoit's ANA call-up on 1-2 Nov. The goalie's name travels with the override
(goalie_overrides -> (id, name)) so a call-up missing from the roster feed is not blank.
Tested: Cooper Black (FLA, 0 NHL games last season, not on the roster feed) confirmed ->
SV .894 (shrunk to league), no NaN on any board. (2) [GATE OFF since 12 Dec, see the end]
AI feed gated: env **FEED_SECRET**
(Netlify), ?key= or x-feed-key header; read with the service key; ai_feed closed to anon
(db/feed_lock.sql - run AFTER the deploy). Copy for AI asks once (localStorage
propline_feed_key) via the Update Now dialog.

**Manual game total (8 Nov 2026, maintenance).** Admin panel "Game totals" -> /api/override
`set_total` / `remove_total` -> table `manual_totals` (db/manual_totals.sql; 4.5-9.5 in
halves, optional prices, no anon access, trigger refuses changes after game_start, removal
sets removed_at). `projection.leans_with_manual_totals`: leans are computed on consensus
FIRST and kept in `market_total_consensus` / `model_lean_consensus` / `override_note_goalie`;
then manual > consensus for `market_total`, prices, `model_lean`, `proj_vs_market`,
`market_total_label` ("6.5 manual (consensus 6)"). No score reads market_total (verified: not
in any weight, nor in the Groq TOTALS_FIELDS). results.py freezes the *_consensus columns, so a
manual line can never change the graded line, side, or which games count; a manual total
does not put the "manual" badge on a graded pick. Goalie lean suppression still applies.

**Stats API 100-row cap (found 23 Nov 2026).** Since 19 Nov (first bad run: 19 Nov 21:26 UTC,
manual_override) api.nhle.com/stats/rest returns at most 100 rows per call whatever `limit`
says; `total` still gives the real count. nhl._stats returned 100 rows and looked complete:
the whole season's skater logs came back as 400 rows (4 chunks x 100) and ~291 regulars were
marked "has not played this season"; all _stats pulls (skater logs, H2H history, goalie and
team logs) were affected. Fix: _stats pages with `start` (PAGE = 100) and a FIXED sort
(playerId/teamId + gameId) until it has `total` rows; raises FeedError on a short or
duplicated result (unsorted paging measured 3,420 rows / 2,734 unique). collect.py now FAILS
the run (no publish) when more than 2 completed games are missing or have < 30 skater rows.
Cached last-season files (data/cache/2025*) predate the change and are complete.

**24 Nov 2026 (Devin-approved).** (1) Track Record excludes 19, 21, 22 Nov (scored on the
truncated stats data, ~735 picks): `results.EXCLUDED_SLATES` (Python: summarise, feed
track record) and `EXCLUDED` in web/results.html (page, every rate and list) - keep the two
lists in sync. Rows are KEPT in pick_snapshots / pick_results. Note line under the page
header. (2) availability.py: missed games now count only the current club's games AFTER the
player's last game on ANY team; never played for the current club but played elsewhere
within TRADE_GRACE_DAYS (7) or with no club game since -> IN "traded, no game for X yet".
Tested on all 12 multi-team players of 2026-27 (Larkin, Reilly, Crotty, Raty stay OUT
with honest counts for real absences; Struble, Hunt, Mercer, Wright, Wood, Sasson IN).

**28 Nov 2026: grading failed on 27 Nov** ("ON CONFLICT DO UPDATE cannot affect row a second
time"). grade.py read pick_snapshots (2,745 rows) in 1,000-row pages with NO order; the CI
read saw 13 of 15 games and a duplicated row (offset paging is not stable without ORDER BY,
esp. right after the morning run rewrote the table). Fix: ordered read (board, game_id,
subject) + duplicate guards on snapshots and graded rows. 27 Nov re-graded by hand (243
picks). RULE: every paged PostgREST read must have an explicit `order` on a unique key.

**12 Dec 2026 (maintenance): goalies OUT in the panel** (COL: Wedgewood + Blackwood hurt,
Nabokov up). Stored as manual_overrides kind "status", value "out" (no SQL). Confirmed and
OUT exclude each other per goalie (override.mjs clears the other; `overrides.goalie_outs`
lets a confirmation win if both exist). `project_starters(manual_out=)` drops them BEFORE
starter / backup / back-to-back; reason "X, Y marked out manually; ...". "high" is capped at
"lean" ONLY when the goalie who would have been picked without the marks (incl. the
back-to-back switch) is marked out; a backup / third-stringer marked out leaves a firm No. 1
"high" and his Model Lean visible (corrected 12 Dec, same day). Priority unchanged: boxscore > posted roster > manual >
projection (a posted roster with only OUT goalies is followed, and the reason says so).
All out -> goalie None, confidence "none", "no available goalie, confirm one", league SV%;
"none" counts as a lean for badge suppression. No quality row (no NHL games) -> league SV%
on the Goalies tab and in the feed too. Call-ups not on the roster feed: panel "Find" ->
`find_goalie` -> search.d3.nhle.com/api/v1/search/player (NHL.com's own search, same robots
terms as api-web; lists off-roster goalies with their club); "set" accepts one only if
/player/{id}/landing says active G of that club. Testing note: api-web returns 429 to
rapid-fire calls - cache responses in test loops.

**12 Dec 2026: AI feed passphrase REMOVED (Devin's decision; Gemini had trouble with it).**
One switch in netlify/functions/feed.mjs: `FEED_LOCKED = false`. Any ?key= / x-feed-key is
ignored, so old links work. Copy for AI copies at once and clears `propline_feed_key`.
Public, so the CDN caches good answers 60 s per date + format (`Netlify-Vary`); errors, and
answers without the live NHL status, are never cached. ai_feed stays closed to anon
(db/feed_lock.sql). WHEN SUBSCRIPTIONS LAUNCH: set FEED_LOCKED = true, set a NEW FEED_SECRET
(the old one has been pasted into chats - never reuse it), and restore the Copy for AI prompt
from commit 34958a6.

**17 Dec 2026: stats API now only accepts NHL.com-shaped requests.** From the 12:07 UTC
morning slot every run failed at "[2/6] Team and goalie game logs" with `400 Unsupported
request (SEASON)`; all stats/rest reports refused every filter we sent. The API now matches
the exact shape NHL.com's own stats pages send: season `gameTypeId=2 and seasonId<=S and
seasonId>=S` (in that order); dates `gameDate<="B 23:59:59" and gameDate>="A" and gameTypeId=2`
(no season alongside, time on the upper bound required); ONE game type per call; sort as
compact JSON (spaces -> "SORT" error); limit <= 100. Error names the rejected part (SEASON,
GAME_DATE, GAME_TYPE, SORT, CANONICAL_ORDER, SEASON_AND_DATE, PAGINATION, PARAM). Fix in
nhl.py (`_season_filter`, `_date_filter`, `_stats_types`); fresh pulls of 2025-26 match the
cached files row for row. If it breaks again: open nhl.com/stats in the browser pane and read
the stats/rest URL it requests (performance entries), then copy its shape.
