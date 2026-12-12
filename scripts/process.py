"""Turn a collection run into ranked props, total goals and the team stats tab.

Reads data/intermediate/collection_{day}.xlsx and data/raw/{day}/logs/*.csv from
scripts/collect.py, scores everything, writes the client workbook, and (with --publish)
pushes the slate to Supabase.

  python scripts/process.py --date 2026-10-02 --no-rationale
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from datetime import date, datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from propline.availability import team_absences  # noqa: E402
from propline.db import load_env, log_run, read, upsert  # noqa: E402
from propline.games import score_game_boards  # noqa: E402
from propline.trends import (attach_dvp, build_trend_boards, dvp_table,  # noqa: E402
                             player_trends)
from propline.shots import (apply_xg, load_model, player_game_xg,  # noqa: E402
                            player_xg_rates, team_game_xg, team_xg_table)
from propline.goalies import goalie_quality  # noqa: E402
from propline import feed, odds, overrides, projection, results  # noqa: E402
from propline.output import build_picks_workbook  # noqa: E402
from propline.publish import (previous_rationales, publish_lines,  # noqa: E402
                              publish_slate, read_lines)
from propline.scoring import (player_rates, score_player_props,  # noqa: E402
                              score_total_goals)
from propline.storage import upload_workbook  # noqa: E402
from propline.teams import shots_allowed_by_position, team_table  # noqa: E402

ROUND = {"score": 1, "sog_pg_recent": 2, "shots60": 2, "goals60": 2, "assists60": 2,
         "points60": 2, "points_pg_recent": 2, "ppp_pg": 2, "sh_pct": 3,
         "toi_recent": 1, "pp_toi_recent": 1, "toi_bump": 1, "pp_toi_bump": 1,
         "opp_sa_pos": 1, "team_gf": 2, "opp_ga": 2, "opp_pen_taken": 2,
         "opp_pk_pct": 3, "opp_goalie_sv": 3, "home_goalie_sv": 3, "away_goalie_sv": 3,
         "home_gf_pg": 2, "away_gf_pg": 2, "home_ga_pg": 2, "away_ga_pg": 2,
         "combined_pp_threat": 2, "power_score": 1, "points_pct": 3, "pp_pct": 3,
         "pk_pct": 3, "l10_pp_pct": 3, "l10_pk_pct": 3, "sv_pct": 3, "base_toi": 1,
         "base_pp_toi": 1,
         # Phase 2 boards
         "gf": 2, "ga": 2, "opp_ga": 2, "opp_gf": 2, "l10_gf": 2, "sf": 1, "sa": 1,
         "opp_sa": 1, "opp_sf": 1, "l10_sf": 1, "opp_l10_sa": 1, "ppg": 2,
         "opp_ppga": 2, "pp_pct": 3, "pp_threat": 2, "goalie_sv": 3,
         "pace": 1, "l10_pace": 1, "pp_threat_sum": 2, "ppg_sum": 2, "ppga_sum": 2,
         "gap": 2, "margin_fuel": 2, "home_sf": 1, "away_sf": 1, "home_sa": 1,
         "away_sa": 1, "home_pp_pct": 3, "away_pp_pct": 3,
         "home_opp_pen_taken": 2, "away_opp_pen_taken": 2, "gd": 2, "pick_gd": 2,
         "dog_gd": 2, "pick_gf": 2, "dog_ga": 2, "pick_ga": 2, "dog_gf": 2,
         "pick_goalie_sv": 3, "dog_goalie_sv": 3,
         "ixg60": 2, "hd_pg": 2, "ixg_recent": 2, "xgf": 2, "opp_xga": 2, "combined_xg": 2, "home_xgf_pg": 2, "away_xgf_pg": 2,
         "xgf_pg": 2, "xga_pg": 2, "l10_xgf_pg": 2, "l10_xga_pg": 2}


def _round(df: pd.DataFrame) -> pd.DataFrame:
    """Round for display. Columns are coerced to numeric first: .round() is a silent
    no-op on object dtype (MLB lesson)."""
    if df is None or df.empty:
        return df
    df = df.copy()
    for c in df.columns:
        if c.endswith("_pg") or c.endswith("_pg_b"):
            df[c] = pd.to_numeric(df[c], errors="coerce").round(2)
        elif c in ROUND:
            df[c] = pd.to_numeric(df[c], errors="coerce").round(ROUND[c])
    return df


# What the model sees per board. Only facts that are shown on that board, so a
# sentence can always be checked against the row beside it.
RATIONALE_FIELDS = {
    "sog": ["sog_pg_recent", "shots60", "opp_sa_pos", "toi_recent", "hd_pg"],
    "goals": ["goals_recent", "ixg60", "hd_pg", "sog_pg_recent", "opp_goalie",
              "opp_goalie_sv", "opp_goalie_status"],
    "assists": ["assists_recent", "assists60", "pp_toi_recent", "team_gf", "opp_ga"],
    "points": ["points_pg_recent", "points60", "pp_toi_recent", "opp_ga", "opp_goalie",
               "opp_goalie_sv", "opp_goalie_status"],
    "ppp": ["ppp_recent", "ppp_pg", "pp_toi_recent", "opp_pen_taken", "opp_pk_pct"],
}
RATIONALE_COMMON = ["prop", "player_name", "team", "opponent", "recent_games",
                    "toi_bump", "pp_toi_bump", "bump_from"]
TOTALS_FIELDS = ["matchup", "home_gf_pg", "away_gf_pg", "home_ga_pg", "away_ga_pg",
                 "home_goalie", "away_goalie", "home_goalie_sv", "away_goalie_sv",
                 "goalies_status", "missing_names"]


BOARD_FIELDS = {
    "team_goals": ["team", "opponent", "gf", "opp_ga", "opp_goalie", "opp_goalie_sv",
                   "missing_names"],
    "team_sog": ["team", "opponent", "sf", "opp_sa", "l10_sf"],
    "team_ppg": ["team", "opponent", "pp_pct", "opp_pen_taken", "opp_pk_pct"],
    # home_team / away_team ride along so the model can name who each number belongs
    # to — without them it credited Montreal with Carolina's power play.
    "game_sog": ["matchup", "home_team", "away_team", "home_sf", "away_sf", "home_sa",
                 "away_sa"],
    # The times-shorthanded pair is left out on purpose: the model kept attaching each
    # number to the wrong team ("CAR's opponents allow 3.1 shorthanded chances").
    "game_ppg": ["matchup", "home_team", "away_team", "home_pp_pct", "away_pp_pct",
                 "home_ppg", "away_ppg"],
    "moneyline": ["matchup", "pick", "dog", "edge", "pick_gd", "dog_gd", "pick_goalie",
                  "pick_goalie_sv", "dog_goalie", "dog_goalie_sv", "pick_b2b", "dog_b2b",
                  "market_agrees"],
    "puck_line": ["matchup", "pick", "dog", "edge", "pick_gf", "dog_ga", "dog_goalie",
                  "dog_goalie_sv"],
}
BOARD_EXPLAIN_TOP = 5      # Phase 2 boards are short; five each keeps Groq use small


# What identifies a pick across runs, for reusing its Why text. Must match the keys
# publish.previous_rationales builds from the stored rows.
BOARD_KEYS = {"team_goals": ["game_id", "team"], "team_sog": ["game_id", "team"],
              "team_ppg": ["game_id", "team"]}


def explain_boards(boards: dict, previous: dict | None = None) -> dict:
    from propline.rationale import GAME_SYSTEM, add_rationales

    out = {}
    for prop, b in boards.items():
        send = b.copy()
        send["prop"] = prop
        # rates go out as percents: the model wrote "0.235 power-play percentage"
        for c in [c for c in send.columns if c.endswith(("pp_pct", "pk_pct"))]:
            send[c] = (100 * pd.to_numeric(send[c], errors="coerce")).round(1)
        done = add_rationales(send, ["prop"] + BOARD_FIELDS[prop], prop,
                              top_n=BOARD_EXPLAIN_TOP, system=GAME_SYSTEM,
                              key_cols=BOARD_KEYS.get(prop, ["game_id"]),
                              previous=previous)
        # Copy back ONLY the sentence and its fingerprint. Returning `send` itself
        # published its percent-scaled PP% (23.5 instead of 0.235) on every Groq run,
        # so the PPG boards read 2350% from the pre-game run until the next one.
        g = b.copy()
        g["rationale"], g["rationale_fp"] = done["rationale"], done["rationale_fp"]
        out[prop] = g
    return out


def explain(player_scores, total_goals, top_n, previous: dict | None = None):
    """Attach the one-line Why text. Fractions the model would misread (0.141 shooting)
    are sent as percents, and zero bumps are dropped so it does not mention them."""
    from propline.rationale import TOTALS_SYSTEM, add_rationales

    parts = []
    for prop, grp in player_scores.groupby("prop"):
        g = grp.copy()
        send = g.copy()
        for c in ("sh_pct", "opp_pk_pct"):
            send[c] = (100 * send[c]).round(1)
        for c in ("toi_bump", "pp_toi_bump"):
            send[c] = send[c].where(send[c] > 0)
        send["bump_from"] = send["bump_from"].where(
            send["toi_bump"].notna() | send["pp_toi_bump"].notna())
        done = add_rationales(send, RATIONALE_COMMON + RATIONALE_FIELDS[prop], prop,
                              top_n=top_n, key_cols=["player_id"], previous=previous)
        g["rationale"] = done["rationale"]
        g["rationale_fp"] = done["rationale_fp"]
        parts.append(g)
    player_scores = pd.concat(parts, ignore_index=True)
    if not total_goals.empty:
        total_goals = add_rationales(total_goals, TOTALS_FIELDS, "total_goals",
                                     top_n=top_n, system=TOTALS_SYSTEM,
                                     key_cols=["game_id"], previous=previous)
    return player_scores, total_goals


def main() -> int:
    ap = argparse.ArgumentParser(description="PropLine NHL — processing")
    ap.add_argument("--date", default=date.today().isoformat())
    ap.add_argument("--top", type=int, default=0,
                    help="rows per prop tab in Excel; 0 = every scored player. Was 40 "
                         "until the client noticed exports stopped there (MLB, 3 Oct 2026)")
    ap.add_argument("--publish-top", type=int, default=0,
                    help="rows per prop written to the database; 0 means all")
    ap.add_argument("--no-rationale", action="store_true", help="skip the Groq step")
    ap.add_argument("--explain-top", type=int, default=10,
                    help="picks per board that get a written reason. Kept small: the Groq "
                         "key and its daily token cap are SHARED with PropLine MLB")
    ap.add_argument("--publish", action="store_true", help="write results to Supabase")
    ap.add_argument("--odds", default="none", choices=["none", "game", "full"],
                    help="pull market lines: game = ML/puck line/total (3 credits), full "
                         "= + team totals (~1 credit a game). none reuses stored lines. "
                         "The scheduler pulls on the morning (game) and pre-game (full) "
                         "runs only - see the budget in propline/odds.py")
    ap.add_argument("--run-kind", default="manual")
    args = ap.parse_args()
    load_env()

    started = datetime.now()
    day = args.date
    logs_dir = Path("data/raw") / day / "logs"
    inter = Path("data/intermediate") / f"collection_{day}.xlsx"
    if not inter.exists():
        print(f"missing {inter} — run scripts/collect.py --date {day} first")
        return 1

    print(f"\n{'='*66}\nPropLine NHL processing — {day}\n{'='*66}")
    x = pd.ExcelFile(inter)
    meta = pd.read_excel(x, "meta").iloc[0]
    season, prev = int(meta["season"]), int(meta["prev_season"])
    schedule = pd.read_excel(x, "schedule")
    teams = pd.read_excel(x, "teams")
    starters = pd.read_excel(x, "goalie_starts")
    avail = pd.read_excel(x, "availability")
    avail["bump_from"] = avail["bump_from"].fillna("")
    team_logs = pd.read_csv(logs_dir / "team_logs.csv")
    goalie_logs = pd.read_csv(logs_dir / "goalie_logs.csv")
    skater_logs = pd.read_csv(logs_dir / "skater_logs.csv")

    # Shot quality (our expected-goals model). Built before the team table because the
    # power ranking uses xG difference. If the model or the shot data is missing the
    # run carries on without it and SAYS so — every xG weight then drops out.
    xg_players, xg_teams, xg_note = pd.DataFrame(), pd.DataFrame(), "unavailable"
    try:
        xg_tab, hd, prev_xg_players, prev_xg_teams = load_model()
        shots_path = logs_dir / "shots.csv"
        shots = pd.read_csv(shots_path) if shots_path.exists() else pd.DataFrame()
        if not shots.empty:
            shots["xg"] = apply_xg(shots, xg_tab)
            cur_pg, cur_tg = player_game_xg(shots, hd), team_game_xg(shots, hd)
        else:
            cur_pg = cur_tg = pd.DataFrame()
        xg_players = player_xg_rates(cur_pg, prev_xg_players, skater_logs, season, prev, day)
        xg_teams = team_xg_table(cur_tg, prev_xg_teams, team_logs, teams, season, day)
        xg_note = (f"shot data {int(meta.get('shot_games', 0))}/"
                   f"{int(meta.get('done_games', 0))} games")
    except Exception as exc:  # noqa: BLE001
        xg_note = f"unavailable ({exc})"

    # Team stats are league-wide, so the tab is useful even on an off-day.
    print("\n[1/5] Team stats and power rankings")
    print(f"  {'ok  ' if xg_note.startswith('shot data') else 'WARN'}  shot quality: {xg_note}")
    team_tbl = team_table(team_logs, teams, season, prev, day, xg=xg_teams)
    no_prior = team_tbl["current_weight"].eq(1.0) & team_tbl["gp"].fillna(0).lt(10)
    print(f"  ok    {len(team_tbl)} teams; top 5: "
          f"{', '.join(team_tbl.head(5)['team'])}")
    if no_prior.any():
        # Usually a renamed or relocated club whose abbreviation changed over the
        # summer, so last season's rows do not join. Visible, not silent.
        print(f"  WARN  no last-season prior for: {', '.join(team_tbl.loc[no_prior, 'team'])}")

    if schedule.empty:
        print("\n  ok    no games scheduled — team stats only")
        player_scores, total_goals = pd.DataFrame(), pd.DataFrame()
        game_boards, cov, odds_note = {}, {}, "no games"
    else:
        print("\n[2/5] Player rates and goalies")
        rates = player_rates(skater_logs, season, prev, day)
        if not xg_players.empty:
            rates = rates.merge(xg_players, on="player_id", how="left")
        quality = goalie_quality(goalie_logs, season, prev, day)
        sv = dict(zip(quality["goalie_id"], quality["sv_pct"]))
        # a call-up with no NHL games has no row: show the league average scoring uses
        starters["sv_pct"] = starters["goalie_id"].map(sv).fillna(
            quality.attrs["league_sv_pct"])
        sa_pos = shots_allowed_by_position(skater_logs, season, prev, day)
        absences = team_absences(avail)
        print(f"  ok    {len(rates)} skaters with history, {len(quality)} goalies, "
              f"league SV% {quality.attrs['league_sv_pct']:.3f}")

        print("\n[3/5] Scoring")
        player_scores, cov = score_player_props(schedule, avail, rates, team_tbl, sa_pos,
                                                starters, quality, absences)
        total_goals = score_total_goals(schedule, team_tbl, starters, quality, absences)
        print(f"  ok    skaters: {cov}")
        print(f"  ok    total goals: {len(total_goals)}/{len(schedule)} games")
        if len(total_goals) < len(schedule):
            print("  WARN  some games could not be scored — a team is missing from the "
                  "team table")
        game_boards = score_game_boards(schedule, team_tbl, starters, quality, absences,
                                        team_logs=team_logs, prev_season=prev)
        print(f"  ok    game/team boards: "
              f"{', '.join(f'{k} {len(v)}' for k, v in game_boards.items())}")

        # Market lines: pulled only when asked (credits), otherwise reused from the DB.
        fetched, odds_note = pd.DataFrame(), "reused stored lines"
        if args.odds != "none":
            try:
                fetched, odds_note = odds.fetch(args.odds, schedule, teams)
                if args.publish and not fetched.empty:
                    publish_lines(day, fetched)
            except Exception as exc:  # noqa: BLE001 — no key / quota: rate without lines
                odds_note = f"odds pull failed: {exc}"
        try:
            stored = read_lines(day)
        except Exception:  # noqa: BLE001 — no DB locally is fine
            stored = pd.DataFrame()
        lines = pd.concat([fetched, stored], ignore_index=True)
        if not lines.empty:
            lines = lines.drop_duplicates(["game_id", "market", "subject", "side"])
        game_boards, total_goals = odds.attach(game_boards, total_goals, lines)
        # projected goals + model lean: readability only, no score reads them
        total_goals, game_boards, calib = projection.project(
            total_goals, game_boards, team_tbl, team_logs, season, prev, day,
            quality.attrs.get("league_sv_pct", 0.900))
        # a manual total (admin panel) changes the display only; see the function
        manual_totals = overrides.load_totals(day)
        total_goals, game_boards = projection.leans_with_manual_totals(
            total_goals, game_boards, manual_totals)
        lean = total_goals.get("model_lean", pd.Series(dtype=object))
        tags = game_boards.get("team_goals", pd.DataFrame()).get("tt_tag", pd.Series(dtype=object))
        print(f"  ok    projections: league {calib['target']:.2f} goals/team-game "
              f"({calib['cur_games']} team-games), K {calib['k']:.3f}, home edge "
              f"{calib['home_edge']:+.2f}; leans {int((lean == 'MODEL LEAN: OVER').sum())} over / "
              f"{int((lean == 'MODEL LEAN: UNDER').sum())} under, {int(tags.notna().sum())} team tags")
        with_ml = int(game_boards.get("moneyline", pd.DataFrame()).get(
            "pick_ml", pd.Series(dtype=float)).notna().sum())
        print(f"  {'ok  ' if with_ml else 'WARN'}  market lines: {odds_note}; "
              f"moneyline on {with_ml}/{len(schedule)} games")

    player_scores, total_goals = _round(player_scores), _round(total_goals)
    game_boards = {k: _round(v) for k, v in game_boards.items()}
    if args.no_rationale:
        print("\n[4/5] Written reasons — SKIPPED (--no-rationale)")
    elif player_scores.empty and total_goals.empty:
        print("\n[4/5] Written reasons — nothing to explain")
    else:
        print(f"\n[4/5] Written reasons (Groq, top {args.explain_top} per board)")
        # What earlier runs today already explained. Unchanged picks reuse their text,
        # so a Groq run only pays for picks that are new or whose numbers moved.
        previous = previous_rationales(day)
        player_scores, total_goals = explain(player_scores, total_goals, args.explain_top,
                                             previous)
        if game_boards:
            game_boards = explain_boards(game_boards, previous)

    # Trend features (order 2): track records BESIDE the boards, never inside the
    # scores. DvP is league-wide, so it is built even on an off-day.
    trend_note = "none"
    try:
        dvp = dvp_table(skater_logs, season, prev, day)
        if not dvp.empty:
            team_tbl = team_tbl.merge(dvp, on="team", how="left")
        if not player_scores.empty:
            hist_path = logs_dir / "history.csv"
            history = pd.read_csv(hist_path) if hist_path.exists() else pd.DataFrame()
            players = player_scores.drop_duplicates("player_id")[
                ["player_id", "player_name", "team", "opponent", "position"]]
            tr = attach_dvp(player_trends(players, skater_logs, history, season, prev, day),
                            players, dvp)
            player_scores = player_scores.merge(tr, on="player_id", how="left")
            trends = build_trend_boards(player_scores)
            player_scores = pd.concat([player_scores, trends], ignore_index=True)
            trend_note = (f"{len(tr)} players; head-to-head for "
                          f"{int((tr['h2h_gp'] > 0).sum())}; history from "
                          f"{history['season'].nunique() if not history.empty else 0} older seasons")
        print(f"  ok    trends: {trend_note}; DvP for {len(dvp)} teams")
    except Exception as exc:  # noqa: BLE001 - the boards must publish even if this breaks
        trend_note = f"failed: {exc}"
        print(f"  WARN  trends {trend_note}")

    print("\n[5/5] Picks workbook")
    # Out Tonight also lists regulars flagged "left last game early" (status "check")
    if not avail.empty:
        chk = (avail["check"].fillna(False).astype(bool) if "check" in avail
               else pd.Series(False, index=avail.index))
        man = avail["status_source"].eq("manual") & avail["status"].eq("out")
        outs = avail[((avail["status"] == "out") & avail["regular"]) | chk | man].copy()
        outs.loc[chk.loc[outs.index], "status"] = "check"
    else:
        outs = avail
    team_tbl, starters, outs = _round(team_tbl), _round(starters), _round(outs)
    confirmed_g = int((starters.get("status") == "confirmed").sum()) if not starters.empty else 0
    run_meta = {
        "Slate date": day,
        "Generated": datetime.now().strftime("%Y-%m-%d %H:%M"),
        "Games": len(schedule),
        "Goalies confirmed": f"{confirmed_g}/{len(starters)} (rest are PROJECTED)",
        "Game rosters posted": f"{int(meta.get('games_with_roster', 0))}/{len(schedule)}",
        "Skaters scored": cov.get("scored", 0),
        "Skipped: out": cov.get("out", 0),
        "Skipped: under 3 games of history": cov.get("too_few_games", 0),
        "Market lines": odds_note,
        "Shot quality (xG)": xg_note,
        "Trends": trend_note,
        "Note": ("Scores rank tonight's slate 0-100; they are not probabilities. "
                 "Early season: rates lean on last season until this season has games."),
    }
    out = build_picks_workbook(player_scores, total_goals, team_tbl, starters, outs,
                               Path("data/picks") / f"props_{day}.xlsx", run_meta,
                               top_n=args.top, game_boards=game_boards)
    print(f"  ok    {out}")

    # AI data feed (order 4): saved beside the workbook every run, stored in ai_feed on
    # publish. Never allowed to cost the board.
    feed_doc = None
    if not schedule.empty:
        try:
            def _read_all(table, params):
                rows, off = [], 0
                while True:
                    page = read(table, {**params, "limit": "1000", "offset": str(off)})
                    rows += page
                    if len(page) < 1000:
                        return rows
                    off += 1000
            feed_doc = feed.build(day, schedule, starters, quality, avail, player_scores,
                                  total_goals, game_boards, feed.track_record(_read_all),
                                  args.run_kind)
            fp = Path("data/picks") / f"feed_{day}.json"
            fp.write_text(json.dumps(feed_doc, separators=(",", ":")), encoding="utf8")
            print(f"  ok    {fp} ({fp.stat().st_size:,} bytes)")
        except Exception as exc:  # noqa: BLE001
            print(f"  WARN  AI feed not built: {exc}")

    if args.publish:
        print("\n  Publishing to Supabase")
        try:
            written = publish_slate(day, schedule, starters, avail, player_scores,
                                    total_goals, team_tbl,
                                    top_n=args.publish_top or None,
                                    game_boards=game_boards)
            # Results page: freeze every game that has not started at its current
            # picks; started games keep the snapshot from their last pre-start run.
            # A failure here must not cost the board, so it is reported, not raised.
            try:
                snap, open_ids = results.snapshot_rows(
                    day, schedule, player_scores, total_goals, game_boards, args.run_kind)
                n = results.freeze(day, snap, open_ids)
                written["pick_snapshots"] = (f"{n} ({len(open_ids)}/{len(schedule)} games "
                                             "not started)")
            except Exception as exc:  # noqa: BLE001
                written["pick_snapshots"] = f"FAILED {str(exc)[:120]}"
                print(f"  WARN  pick snapshot failed: {exc}")
            if not schedule.empty and not manual_totals.empty:
                written["manual_totals"] = len(manual_totals)
            if feed_doc is not None:
                try:
                    written["ai_feed"] = upsert("ai_feed", pd.DataFrame([{
                        "slate_date": day, "feed": feed_doc, "run_type": args.run_kind,
                        "generated_at": datetime.now(timezone.utc).isoformat()}]),
                        on_conflict="slate_date")
                except Exception as exc:  # noqa: BLE001
                    written["ai_feed"] = f"FAILED {str(exc)[:100]}"
                    print(f"  WARN  AI feed not stored: {exc}")
            for table, n in written.items():
                print(f"  ok    {table:16} {n} rows")
            try:
                upload_workbook(out, day)
                print("  ok    workbook uploaded")
            except Exception as exc:  # noqa: BLE001
                print(f"  WARN  workbook upload failed: {exc}")
            log_run(day, args.run_kind, "processing", "ok",
                    detail=", ".join(f"{k}={v}" for k, v in written.items())
                    + f" | odds: {odds_note}",
                    started_at=started)
        except Exception as exc:
            log_run(day, args.run_kind, "processing", "failed", detail=str(exc)[:400],
                    started_at=started)
            raise
    else:
        print("\n  Publishing — SKIPPED (pass --publish)")

    print(f"\n{'='*66}\nprocessing OK")
    return 0


def _log_crash(stage: str) -> None:
    """A crash before the normal log_run never reached pipeline_runs, so GitHub went red
    while the dashboard still read "ok" (MLB lesson). Record it here instead."""
    try:
        args = sys.argv
        day = args[args.index("--date") + 1] if "--date" in args else date.today().isoformat()
        kind = args[args.index("--run-kind") + 1] if "--run-kind" in args else "manual"
        load_env()
        log_run(day, kind, stage, "failed",
                detail=traceback.format_exc().strip().splitlines()[-1][:400])
    except Exception:  # noqa: BLE001 — never mask the original error
        pass


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        raise SystemExit(130)
    except Exception:
        traceback.print_exc()
        if "--publish" in sys.argv:
            _log_crash("processing")
        raise SystemExit(1)
