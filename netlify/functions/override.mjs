// Manual overrides (order 4, Nov 2026): the admin panel's only way to write.
//
// POST /api/override  {secret, action, ...}
//   action "games"   today's games (ET slate) and the active overrides
//   action "roster"  {team}  that club's current goalies and skaters (official NHL feed)
//   action "set"     {team, player_id, kind: "goalie"|"status", value: "confirmed"|"out"|"in"}
//                    "out" also takes a goalie. A goalie is never both confirmed and out:
//                    setting one removes the other. Several can be out at once.
//   action "find_goalie"  {team, q}  a call-up the roster feed does not list yet, by name
//   action "remove"  {id}
//   action "set_total"     {game_id, total, over_price?, under_price?}  his book's game total
//   action "remove_total"  {id}
// "set" and "remove" then dispatch a re-score run (run_kind manual_override: no Groq,
// no odds) so the boards pick the change up within a few minutes.
//
// Security:
//   - ADMIN_SECRET (Netlify env) is the passphrase. It is deliberately NOT the Update Now
//     secret: this one changes what subscribers see. Compared in constant time.
//   - Writes use SUPABASE_SERVICE_KEY (Netlify env), server side only. The anon key can
//     read manual_overrides but has no write grant or policy (db/overrides.sql).
//   - Today's slate only, and never once the game has started (the database trigger
//     refuses it too), so the Results freeze only ever sees pre-puck-drop overrides.
//   - Every value that reaches the database is validated here against the official
//     schedule and roster; nothing free-form is stored.

import { timingSafeEqual } from 'node:crypto';
import { dispatchWorkflow, waitingRun } from '../lib/github.mjs';

const NHL = 'https://api-web.nhle.com/v1';
const json = (body, status = 200) => Response.json(body, { status,
  headers: { 'Cache-Control': 'no-store' } });

function secretOk(given) {
  const want = process.env.ADMIN_SECRET;
  if (!want || typeof given !== 'string') return false;
  const a = Buffer.from(given), b = Buffer.from(want);
  return a.length === b.length && timingSafeEqual(a, b);
}

function easternDate(d = new Date()) {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(d);
}

async function sb(path, { method = 'GET', body, prefer } = {}) {
  const url = process.env.SUPABASE_URL?.replace(/\/$/, '');
  const key = process.env.SUPABASE_SERVICE_KEY;
  if (!url || !key) throw new Error('SUPABASE_URL / SUPABASE_SERVICE_KEY not set');
  const r = await fetch(`${url}/rest/v1/${path}`, {
    method,
    headers: { apikey: key, Authorization: `Bearer ${key}`, 'Content-Type': 'application/json',
               ...(prefer ? { Prefer: prefer } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  const text = await r.text();
  if (!r.ok) throw new Error(`database ${r.status}: ${text.slice(0, 200)}`);
  return text ? JSON.parse(text) : null;
}

async function todaysGames(day) {
  const r = await fetch(`${NHL}/schedule/${day}`);
  if (!r.ok) throw new Error(`schedule ${r.status}`);
  const j = await r.json();
  const out = [];
  for (const d of j.gameWeek || []) {
    if (d.date !== day) continue;
    for (const g of d.games || []) {
      if (![2, 3].includes(g.gameType)) continue;
      if (![undefined, null, 'OK'].includes(g.gameScheduleState)) continue;
      out.push({ game_id: g.id, away: g.awayTeam.abbrev, home: g.homeTeam.abbrev,
                 start: g.startTimeUTC,
                 started: Date.parse(g.startTimeUTC) <= Date.now() });
    }
  }
  return out;
}

const STATS = 'https://api.nhle.com/stats/rest/en';
const RECENT_DAYS = 30;          // ~10-14 games: covers a goalie who has been playing

// Goalies who appeared for the club recently (official stats API, one call). The
// current-roster endpoint lagged Laurent Brossoit's call-up to ANA on 1-2 Nov 2026, so
// the panel could not offer him; anyone actually playing for the club counts too.
async function recentGoalies(team) {
  const since = new Date(Date.now() - RECENT_DAYS * 864e5).toISOString().slice(0, 10);
  const exp = `teamAbbrev="${team}" and gameDate>="${since}"`;
  try {
    const r = await fetch(`${STATS}/goalie/summary?isAggregate=false&isGame=true&limit=200` +
                          `&cayenneExp=${encodeURIComponent(exp)}`);
    if (!r.ok) return [];
    const j = await r.json();
    const seen = new Map();
    for (const x of j.data || []) if (!seen.has(x.playerId)) seen.set(x.playerId, x.goalieFullName);
    return [...seen].map(([id, name]) => ({ player_id: id, pos: 'G', name, number: null,
                                            source: 'played recently' }));
  } catch { return []; }
}

// Goalies on tonight's posted game roster, once the league has published it.
async function gameRosterGoalies(game, team) {
  if (!game) return [];
  try {
    const r = await fetch(`${NHL}/gamecenter/${game.game_id}/play-by-play`);
    if (!r.ok) return [];
    const j = await r.json();
    const tid = game.away === team ? j.awayTeam?.id : j.homeTeam?.id;
    return (j.rosterSpots || []).filter(s => s.teamId === tid && s.positionCode === 'G')
      .map(s => ({ player_id: s.playerId, pos: 'G', number: s.sweaterNumber ?? null,
                   name: `${s.firstName?.default ?? ''} ${s.lastName?.default ?? ''}`.trim(),
                   source: "tonight's game roster" }));
  } catch { return []; }
}

// A call-up the roster feed has not added yet (12 Dec 2026). The NHL site's own player
// search finds goalies who are on no roster, each tied to his club; it was the only NHL
// source that did (/prospects/COL lists one goalie). Used for the name lookup only: what
// may be saved is decided by clubGoalie below, from the player's own official page.
const SEARCH = 'https://search.d3.nhle.com/api/v1/search/player';

async function findGoalies(team, q) {
  const r = await fetch(`${SEARCH}?culture=en-us&limit=25&active=true&q=${encodeURIComponent(q)}`);
  if (!r.ok) throw new Error(`player search ${r.status}`);
  const all = (await r.json() || []).filter(x => x.positionCode === 'G');
  return {
    found: all.filter(x => x.teamAbbrev === team)
      .map(x => ({ player_id: Number(x.playerId), pos: 'G', name: x.name, source: 'found by name' })),
    elsewhere: all.filter(x => x.teamAbbrev !== team).slice(0, 3)
      .map(x => `${x.name} (${x.teamAbbrev ?? 'no club'})`),
  };
}

async function clubGoalie(team, pid) {
  const r = await fetch(`${NHL}/player/${pid}/landing`);
  if (!r.ok) return undefined;
  const j = await r.json();
  if (j.position !== 'G' || !j.isActive || j.currentTeamAbbrev !== team) return undefined;
  return { player_id: pid, pos: 'G',
           name: `${j.firstName?.default ?? ''} ${j.lastName?.default ?? ''}`.trim() };
}

async function roster(team, game) {
  const r = await fetch(`${NHL}/roster/${encodeURIComponent(team)}/current`);
  if (!r.ok) throw new Error(`roster ${team}: ${r.status}`);
  const j = await r.json();
  const p = (x, pos) => ({ player_id: x.id, pos,
    name: `${x.firstName?.default ?? ''} ${x.lastName?.default ?? ''}`.trim(),
    number: x.sweaterNumber ?? null });
  // goalies: union of current roster, tonight's game roster and recent appearances
  const goalies = new Map();
  const extra = await Promise.all([gameRosterGoalies(game, team), recentGoalies(team)]);
  for (const g of [...(j.goalies || []).map(x => ({ ...p(x, 'G'), source: 'current roster' })),
                   ...extra.flat()]) {
    if (!goalies.has(g.player_id)) goalies.set(g.player_id, g);
  }
  return {
    goalies: [...goalies.values()],
    skaters: [...(j.forwards || []).map(x => p(x, x.positionCode || 'F')),
              ...(j.defensemen || []).map(x => p(x, 'D'))],
  };
}

const active = day => sb(`manual_overrides?slate_date=eq.${day}&removed_at=is.null` +
                         '&select=id,kind,team,player_id,player_name,value,game_start,set_at' +
                         '&order=set_at.asc');

const activeTotals = day => sb(`manual_totals?slate_date=eq.${day}&removed_at=is.null` +
  '&select=id,game_id,matchup,total,over_price,under_price,game_start,set_at&order=set_at.asc');

// The US consensus total per game, so the panel can show what a manual line replaces.
async function consensusTotals(day) {
  const rows = await sb(`market_lines?slate_date=eq.${day}&market=eq.total&side=eq.over&select=game_id,point`);
  return Object.fromEntries((rows || []).map(r => [r.game_id, r.point]));
}

// American odds, or blank. Returns undefined when the value is not valid.
function price(v) {
  if (v === null || v === undefined || v === '') return null;
  const n = Number(v);
  return Number.isInteger(n) && Math.abs(n) >= 100 && Math.abs(n) <= 2000 ? n : undefined;
}

async function rescore() {
  // Never displace a waiting run (it could be the Groq pre-game run): it reads the
  // overrides when it starts, so it already covers this change.
  if (await waitingRun()) return 'covered by the run already waiting to start';
  const res = await dispatchWorkflow({ run_kind: 'manual_override' });
  return res.ok ? 'dispatched' : `not dispatched (${res.status})`;
}

export default async (req) => {
  if (req.method !== 'POST') return json({ error: 'POST only' }, 405);
  let body;
  try { body = await req.json(); } catch { return json({ error: 'bad JSON' }, 400); }
  if (!secretOk(body.secret)) {
    await new Promise(r => setTimeout(r, 800));           // slow down guessing
    return json({ error: 'wrong passphrase' }, 401);
  }

  const day = easternDate();
  try {
    const games = await todaysGames(day);
    const gameOf = team => games.find(g => g.away === team || g.home === team);

    if (body.action === 'games') {
      return json({ slate_date: day, games, overrides: await active(day),
                    totals: await activeTotals(day), consensus: await consensusTotals(day) });
    }

    if (body.action === 'roster') {
      const g = gameOf(body.team);
      if (!g) return json({ error: `${body.team} does not play today` }, 400);
      return json({ team: body.team, game: g, ...(await roster(body.team, g)) });
    }

    if (body.action === 'find_goalie') {
      const q = String(body.q ?? '').trim();
      if (!gameOf(body.team)) return json({ error: `${body.team} does not play today` }, 400);
      if (q.length < 3 || q.length > 40) return json({ error: 'type at least 3 letters of his name' }, 400);
      return json(await findGoalies(body.team, q));
    }

    if (body.action === 'set') {
      const { team, kind, value } = body;
      const pid = Number(body.player_id);
      const ok = (kind === 'goalie' && value === 'confirmed') ||
                 (kind === 'status' && (value === 'out' || value === 'in'));
      if (!ok || !Number.isInteger(pid)) return json({ error: 'bad override' }, 400);
      const g = gameOf(team);
      if (!g) return json({ error: `${team} does not play today` }, 400);
      if (g.started) return json({ error: 'that game has started; overrides are closed' }, 409);
      const ro = await roster(team, g);
      // "out" may name a goalie too (12 Dec 2026); "in" stays skaters only, since the
      // way to say a goalie is in is to confirm him
      let player = kind === 'goalie' ? ro.goalies.find(x => x.player_id === pid)
        : ro.skaters.find(x => x.player_id === pid) ||
          (value === 'out' ? ro.goalies.find(x => x.player_id === pid) : undefined);
      // a call-up found by name in the panel, on no roster yet
      if (!player && kind === 'goalie') player = await clubGoalie(team, pid);
      if (!player) return json({ error: `not a ${kind === 'goalie' ? 'goalie' : 'player'} on ${team}'s roster` }, 400);

      // replace the active override for the same team (goalie) or player (status)
      const now = new Date().toISOString();
      const clear = which => sb(`manual_overrides?slate_date=eq.${day}&${which}&removed_at=is.null`,
                                { method: 'PATCH', body: { removed_at: now }, prefer: 'return=minimal' });
      if (kind === 'goalie') {
        await clear(`kind=eq.goalie&team=eq.${team}`);
        await clear(`kind=eq.status&player_id=eq.${pid}`);     // confirming him undoes his OUT
      } else {
        await clear(`kind=eq.status&player_id=eq.${pid}`);
        await clear(`kind=eq.goalie&player_id=eq.${pid}`);     // OUT undoes his confirmation
      }
      await sb('manual_overrides', { method: 'POST', prefer: 'return=minimal', body: {
        slate_date: day, kind, team, player_id: pid, player_name: player.name, value,
        game_id: g.game_id, game_start: g.start } });
      return json({ ok: true, run: await rescore(), overrides: await active(day) });
    }

    if (body.action === 'remove') {
      const id = Number(body.id);
      if (!Number.isInteger(id)) return json({ error: 'bad id' }, 400);
      const rows = await sb(`manual_overrides?id=eq.${id}&slate_date=eq.${day}&removed_at=is.null` +
                            '&select=game_start');
      if (!rows?.length) return json({ error: 'no such active override today' }, 404);
      if (Date.parse(rows[0].game_start) <= Date.now())
        return json({ error: 'that game has started; overrides are closed' }, 409);
      await sb(`manual_overrides?id=eq.${id}`, { method: 'PATCH', prefer: 'return=minimal',
                                                body: { removed_at: new Date().toISOString() } });
      return json({ ok: true, run: await rescore(), overrides: await active(day) });
    }

    if (body.action === 'set_total') {
      const gid = Number(body.game_id), total = Number(body.total);
      const over = price(body.over_price), under = price(body.under_price);
      if (!Number.isInteger(gid) || !Number.isFinite(total) || total < 4.5 || total > 9.5 ||
          total * 2 !== Math.floor(total * 2)) {
        return json({ error: 'total must be a half or whole number from 4.5 to 9.5' }, 400);
      }
      if (over === undefined || under === undefined) {
        return json({ error: 'prices must be American odds like -110 or +105, or left blank' }, 400);
      }
      const g = games.find(x => x.game_id === gid);
      if (!g) return json({ error: 'that game is not on today\'s slate' }, 400);
      if (g.started) return json({ error: 'that game has started; overrides are closed' }, 409);
      await sb(`manual_totals?slate_date=eq.${day}&game_id=eq.${gid}&removed_at=is.null`,
               { method: 'PATCH', body: { removed_at: new Date().toISOString() }, prefer: 'return=minimal' });
      await sb('manual_totals', { method: 'POST', prefer: 'return=minimal', body: {
        slate_date: day, game_id: gid, matchup: `${g.away} @ ${g.home}`, total,
        over_price: over, under_price: under, game_start: g.start } });
      return json({ ok: true, run: await rescore(), totals: await activeTotals(day) });
    }

    if (body.action === 'remove_total') {
      const id = Number(body.id);
      if (!Number.isInteger(id)) return json({ error: 'bad id' }, 400);
      const rows = await sb(`manual_totals?id=eq.${id}&slate_date=eq.${day}&removed_at=is.null&select=game_start`);
      if (!rows?.length) return json({ error: 'no such active total today' }, 404);
      if (Date.parse(rows[0].game_start) <= Date.now())
        return json({ error: 'that game has started; overrides are closed' }, 409);
      await sb(`manual_totals?id=eq.${id}`, { method: 'PATCH', prefer: 'return=minimal',
                                             body: { removed_at: new Date().toISOString() } });
      return json({ ok: true, run: await rescore(), totals: await activeTotals(day) });
    }

    return json({ error: 'unknown action' }, 400);
  } catch (e) {
    console.error(`override: ${e.message}`);
    return json({ error: e.message }, 500);
  }
};

export const config = { path: '/api/override' };
