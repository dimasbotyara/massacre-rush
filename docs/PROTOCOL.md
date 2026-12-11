# 📡 Network protocol (short reference)

Transport: **Socket.IO over HTTP/WebSocket** (`python-socketio` + `aiohttp`).
The server is authoritative: clients send input, the server sends state.
Everything is JSON.  Times are seconds, positions are pixels.

| Direction | Event | Payload |
| --- | --- | --- |
| C→S | `auth` | `{name, token, room}` — sent on every (re)connect |
| S→C | `welcome` | `{id, token, room, version, resumed?}` |
| C→S | `room:list` | `{}` |
| S→C | `room:list` | `{rooms: [{code,name,mode,players,max,private,phase,round,rounds}], server, version}` |
| C→S | `room:create` | `{settings: GameSettings, name}` |
| C→S | `room:join` | `{code, name, token?}` — a valid token **resumes** instead |
| C→S | `room:leave` | `{}` |
| S→C | `room:state` | `{code, name, settings, phase, host, players[], round, scores, you, token, port, version, max_players}` |
| C→S | `room:settings` | `{settings: {...}}` — host only, lobby only |
| C→S | `room:team` | `{team, slot}` |
| C→S | `room:ready` | `{ready: bool}` |
| C→S | `room:start` | `{}` — host only |
| S→C | `room:error` | `{key: "i18n.key", detail?}` |
| C→S | `game:pick` | `{id: "upgrade_id"}` |
| S→C | `game:draft` | `{round, cards[], done, total, remaining, build, flags, solo}` — **private per player** |
| C→S | `game:input` | `{m:[mx,my], a:[ax,ay], f:shoot, d:dash, s:seq}` — 30 Hz |
| S→C | `game:map` | `{seed, cols, rows, f[], o[], s[]}` — static map, **once per round** |
| S→C | `game:snapshot` | compact dynamic state, 15 Hz (see below) |
| S→C | `game:event` | `{e: [...], t}` — shots, hits, kills, explosions, zone stages |
| S→C | `game:phase` | `{phase, round, scores}` |
| S→C | `game:full_state` | `{snapshot, map, draft, seed, settings, phase}` — reconnect |
| C→S | `game:rematch` | `{}` — host only, after `game_over` |
| C↔S | `ping` / `pong` | RTT measurement |
| S→C | `notify` | `{key: "i18n.key", ...}` — localised toast messages |

## Snapshot keys

```jsonc
{
  "p": "fighting",          // lobby | draft | fighting | round_end | game_over
  "pt": 3.2,                 // seconds in this phase
  "r": 2,                    // round number
  "t": 42.6,                 // round elapsed time
  "rt": 300,                 // round time limit
  "sc": [1, 1],              // score: team A, team B
  "pl": [{ "i": "...", "n": "...", "tm": 0, "x": 0, "y": 0, "a": 0,
           "h": 80, "mh": 100, "s": 0, "al": 1, "k": 1,
           "dc": 0, "dm": 0, "f": ["aura"], "cn": 1 }],
  "b": [[id, x, y, vx, vy, team, radius, kind, crit]],
  "m": [[id, x, y, ttl]],    // mines
  "o": [[id, x, y, ttl]],    // health orbs
  "z": {"x": 0, "y": 0, "r": 0, "rf": 1271, "a": 0, "s": 0,
        "d": 2, "next": 150, "t0": 105, "t1": 120, "t2": 230},
  "res": null,               // round result during round_end
  "mw": null                 // match winner during game_over
}
```

## Static vs dynamic

The map is a grid of **static** cells (floor art index `f`, wall/prop art index
`o`, solid flag `s`). It is sent exactly once per round and baked into one
pygame surface on the client. Snapshots contain **only dynamic** entities, so
bandwidth stays tiny even with hundreds of bullets.  Clients blend the last two
snapshots (one snapshot of latency) for smooth 60 FPS motion from 15 Hz state;
large jumps such as respawns, dashes, new bullets or a new round snap instead
of sliding across the arena.

## Reconnect

1. Server gives each player a secret `token` (also stored in the user's config).
2. On disconnect the slot, team, build and score are kept for
   `RECONNECT_GRACE` (180 s).
3. The client reconnects automatically with exponential backoff and re-sends
   `auth` with `{token, room}`.
4. The server replies with `welcome(resumed=true)`, `room:state` and
   `game:full_state`, which includes the current snapshot **and** the map.

## HTTP endpoints

`GET /` status page · `GET /health` → `ok` · `GET /api/info` → server info ·
`GET /api/rooms` → public rooms · `GET /{CODE}` → invite/room summary.

LAN discovery uses UDP port **45454**: clients broadcast a `probe`, the server
answers unicast and also emits a passive `beacon` every 2 seconds.
