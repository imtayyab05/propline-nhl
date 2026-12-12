// AI data feed (order 4, Nov 2026): GET /api/feed?date=YYYY-MM-DD[&format=md|json]
//
// OPEN since 12 Dec 2026 (Devin's decision: Gemini had trouble with the passphrase). Any
// ?key= or x-feed-key still sent, right or wrong, is ignored, so his old links work.
// To gate it again (planned for when subscriptions launch): set FEED_LOCKED = true and
// put a NEW FEED_SECRET in the Netlify env - the old one has been pasted into chats - and
// give the dashboard's Copy for AI its prompt back (web/index.html, commit 34958a6).
//
// Read-only: ai_feed is read here with the service key, and the table stays closed to the
// anon key (db/feed_lock.sql), so this function is the only way to the feed.
//
// Game status is overlaid live from the official NHL score feed at request time, so a
// model reading this never has to guess whether a game is scheduled, LIVE or final.
// Final scores are only ever the league's own; a game in progress is just "LIVE".
//
// format=md (default for the dashboard's "Copy for AI" button) is a compact Markdown
// rendering of the same JSON, sized for a chat model (target < ~4,000 tokens).

import { timingSafeEqual } from 'node:crypto';
import { toMarkdown } from '../lib/feedmd.mjs';

const FEED_LOCKED = false;     // the one switch: true = FEED_SECRET required again

const NHL = 'https://api-web.nhle.com/v1';

function easternDate(d = new Date()) {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/New_York' }).format(d);
}

async function liveStatus(day) {
  try {
    const r = await fetch(`${NHL}/score/${day}`);
    if (!r.ok) return null;
    const j = await r.json();
    const out = {};
    for (const g of j.games || []) {
      const s = g.gameState;
      const status = ['LIVE', 'CRIT'].includes(s) ? 'LIVE'
                   : ['OFF', 'FINAL'].includes(s) ? 'final' : 'scheduled';
      out[g.id] = { status,
        ...(status === 'final' ? { final: `${g.awayTeam.abbrev} ${g.awayTeam.score}-${g.homeTeam.score} ${g.homeTeam.abbrev}`
                                          + (['OT', 'SO'].includes(g.gameOutcome?.lastPeriodType) ? ` (${g.gameOutcome.lastPeriodType})` : '') } : {}) };
    }
    return out;
  } catch { return null; }
}

function keyOk(given) {
  const want = process.env.FEED_SECRET;
  if (!want || typeof given !== 'string' || !given) return false;
  const a = Buffer.from(given), b = Buffer.from(want);
  return a.length === b.length && timingSafeEqual(a, b);
}

const CORS = { 'Access-Control-Allow-Origin': '*' };
const NO_STORE = { ...CORS, 'Cache-Control': 'private, no-store' };
// Public feed: the CDN answers repeats for 60 s without running the function. Only date and
// format make a different copy, so a leftover ?key= shares the same one. Browsers always
// ask again.
const CACHED = { ...CORS, 'Cache-Control': 'public, max-age=0, must-revalidate',
                 'Netlify-CDN-Cache-Control': 'public, s-maxage=60',
                 'Netlify-Vary': 'query=date|format' };
const fail = (error, status) => Response.json({ error }, { status, headers: NO_STORE });

export default async (req) => {
  const u = new URL(req.url);
  if (FEED_LOCKED && !keyOk(u.searchParams.get('key') || req.headers.get('x-feed-key'))) {
    await new Promise(r => setTimeout(r, 600));            // slow down guessing
    return fail('feed passphrase required (?key=...)', 401);
  }
  const day = u.searchParams.get('date') || easternDate();
  if (!/^\d{4}-\d{2}-\d{2}$/.test(day)) return fail('date=YYYY-MM-DD', 400);
  const fmt = u.searchParams.get('format') === 'md' ? 'md' : 'json';

  const url = process.env.SUPABASE_URL?.replace(/\/$/, '');
  const svc = process.env.SUPABASE_SERVICE_KEY;          // ai_feed is closed to anon
  if (!url || !svc) return fail('feed not configured', 500);
  const r = await fetch(`${url}/rest/v1/ai_feed?slate_date=eq.${day}&select=feed`, {
    headers: { apikey: svc, Authorization: `Bearer ${svc}` } });
  if (!r.ok) return fail(`feed unavailable (${r.status})`, 502);
  const rows = await r.json();
  if (!rows.length) return fail(`no feed for ${day}`, 404);

  const feed = rows[0].feed;
  const live = await liveStatus(day);
  for (const g of feed.games || []) Object.assign(g, live?.[g.id] || {});

  // Not cached when locked (a shared copy would skip the key check), nor when the live
  // status could not be read (the next request should try again).
  const headers = FEED_LOCKED || !live ? NO_STORE : CACHED;
  return fmt === 'md'
    ? new Response(toMarkdown(feed), { headers: { ...headers, 'Content-Type': 'text/markdown; charset=utf-8' } })
    : Response.json(feed, { headers });
};

export const config = { path: '/api/feed' };
