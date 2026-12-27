# Citizen's Watch server

The small service behind Smart Citizen's Citizen's Watch tab: it takes
anonymous hit and death reports from the app and serves each shard's attack
map. It lives on its own branch and is not part of any Smart Citizen release.

Nothing here is deployed. Deploying needs Osiris's go.

## Run it locally

```bash
pip install -r citizens_watch/requirements.txt
export CW_PUZZLE_KEY=... CW_TOKEN_KEY=... CW_INSTALL_KEY=... CW_BAN_KEY=...   # 32+ random characters each, all different
export DATABASE_URL=sqlite:///watch.db        # Postgres in production
uvicorn citizens_watch.app:app --port 8080
```

Point the app at it with `SMART_CITIZEN_WATCH_SERVER=http://localhost:8080`
(the app takes `https://` addresses, and `http://` only for localhost).

## Settings

| Variable | What it is |
|----------|------------|
| `CW_PUZZLE_KEY` | Signs the proof-of-work puzzles |
| `CW_TOKEN_KEY` | Signs the daily tokens |
| `CW_INSTALL_KEY` | Turns a token into the install id the rate limits count |
| `CW_BAN_KEY` | Fixed key for the hashes of banned addresses |
| `CW_ADMIN_KEY` | Admin endpoints (`/v1/admin/...`, `X-Admin-Key` header); unset or under 32 characters turns them off |
| `CW_ORIGIN_SECRET` | When set, every request but `/healthz` must carry it in `X-Origin-Secret` (Cloudflare adds it), so the host can't be reached around Cloudflare |
| `DATABASE_URL` | `postgres://...` or `sqlite://...` |

## What it keeps

- Reports for 24 hours: shard, place names, event, player or NPC, ship type,
  time rounded to 5 minutes, the install id and a daily-keyed network hash.
- No IP address. The daily key lives in memory only and changes every day.
- Bans: a fixed-key hash of a banned network (IPv4, or IPv6 /64), with its
  strikes. Bans are set by hand: 1 day, then 7 days, then until lifted.

## Endpoints

- `GET /healthz`
- `GET /v1/puzzle`, `POST /v1/token`: the scrypt puzzle (signed, 2-minute life,
  bound to the caller's network) and the 1-day token it buys.
- `POST /v1/report`: one report; 1 per shard, place and install per 10 minutes
  (the heaviest wins), 20 a day per token, 2 points per install per place per hour.
- `GET /v1/map/{shard}`: the shard's places and their recent reports, cached
  10 seconds (let Cloudflare cache it too, ignoring query strings).
- Admin: `POST /v1/admin/pause`, `severity`, `wipe`, `ban`, `lift`,
  `clear-strikes`; `GET /v1/admin/reports/{shard}`, `bans`.

## Before going live

1. Its own Railway project, with sealed variables and a private Postgres, and a spend limit.
2. Cloudflare (free plan) in front, on Osiris's domain, adding `X-Origin-Secret`.
3. Two-factor sign-in on Railway, GitHub and Cloudflare.
4. Check the 5.0 Game.log line formats against a real log (see `src/utils/game_log_events.py`).
5. Set the app's `DEFAULT_SERVER` in `src/utils/citizens_watch.py`.
