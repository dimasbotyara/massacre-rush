# 📡 Network protocol (short reference)

Transport: **Socket.IO over HTTP/WebSocket** (`python-socketio` + `aiohttp`).
The server is authoritative: clients send input, the server sends state.
Everything is JSON. Times are seconds, positions are pixels.

## Events

| Direction | Event | Payload |
| --- | --- | --- |
| C→S | `auth` | `{name, token, room}` — sent on every (re)connect |
| S→C | `welcome` | `{id, token, room, version, server, time, resumed?, spectating?}` |
| C→S | `room:list` | `{}` |
| S→C | `room:list` | `{rooms: [{code, name, mode, players, max, private, phase, round, rounds, training, spectators}], server, version}` |
| C→S | `room:create` | `{settings: GameSettings, name}` |
| C→S | `room:join` | `{code, name, token?}` — a valid token **resumes** instead |
| C→S | `room:spectate` | `{code, name}` — camera-only, allowed even during `fighting`; `MAX_SPECTATORS = 8` |
| C→S | `room:leave` | `{}` |
| S→C | `room:state` | `{code, name, settings, phase, host, players[], spectators[], spectating, training, round, scores, you, token, port, version, max_players}` |
| C→S | `room:settings` | `{settings: {...}}` — host only, lobby only |
| C→S | `room:team` | `{team, slot}` |
| C→S | `room:ready` | `{ready: bool}` |
| C→S | `room:start` | `{}` — host only; in training the server fills empty slots with bots first |
| C→S | `room:lobby` | `{}` — any participant, after `game_over`; resets the room to the lobby (bots removed, ready flags cleared) |
| S→C | `room:error` | `{key: "i18n.key", detail?}` — includes `error.spectators_full` |
| C→S | `game:pick` | `{id: "upgrade_id"}` |
| S→C | `game:draft` | `{round, cards[], done, total, remaining, build, flags, solo}` — **private per player**; bots auto-pick server-side |
| C→S | `game:input` | `{m:[mx,my], a:[ax,ay], f:shoot, d:dash, s:seq}` — 30 Hz; spectators' input is ignored |
| S→C | `game:map` | `{seed, cols, rows, f[], o[], s[]}` — static map, **once per round** |
| S→C | `game:snapshot` | compact dynamic state, 15 Hz (see below) |
| S→C | `game:event` | `{e: [...], t}` — shots, hits, kills, explosions, zone stages. Kill events also carry `{by, w, i, k, v}` |
| S→C | `game:phase` | `{phase, round, scores}` |
| S→C | `game:full_state` | `{snapshot, map, draft, seed, settings, phase, spectating}` — reconnect / spectator join |
| C→S | `game:rematch` | `{}` — host only, after `game_over` |
| C↔S | `ping` / `pong` | RTT measurement; client displays the mean of the last 5 samples |
| S→C | `notify` | `{key: "i18n.key", ...}` — localised toast messages, e.g. `notify.spectating` |

`room:state.players[]` contains real participants only (humans + bots) and never
takes a team slot from spectators. Bot members have `bot: true`; spectators are
listed separately in `spectators[]`. `room:state.spectating` tells a client it
is camera-only. Training rooms have `settings.training = true` and
`settings.bot_difficulty ∈ {easy, normal, hard}`.

## GameSettings

In addition to the original fields (`mode`, `rounds`, `round_time`,
`upgrade_choices`, `zone_enabled`, `zone_start`, `zone_speed`,
`friendly_fire`, `solo_bonus`, `draft_time`, `map_mode`, `map_seed`, `map_name`, `private`,
`room_name`), the wire format now carries:

```jsonc
{
  "training": false,           // fill empty slots with server-side bots
  "bot_difficulty": "normal",  // easy | normal | hard
  "player_team": 0             // training only: the host's side (0 ALPHA · 1 BRAVO)
}
```

Unknown keys (for example the removed `biome`) are ignored.
`GameSettings.from_dict()` validates both and falls back to
`dungeon / false / normal`. Biome only changes art and tinting; collision,
spawns and rotational symmetry are identical.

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
           "d": 0, "as": 2, "dd": 640.5, "bt": 0,
           "dc": 0, "dm": 0, "f": ["aura"], "cn": 1 }],
  "b": [[id, x, y, vx, vy, team, radius, kind, crit]],
  "m": [[id, x, y, ttl]],    // mines
  "o": [[id, x, y, ttl]],    // health orbs
  "kf": [{ "id": 1, "k": "Nova", "v": "BOT Vex", "i": "crosshair",
           "w": "bullet", "kt": 0, "vt": 1, "t": 108.2, "r": 2 }],
  "z": {"x": 900, "y": 600, "r": 1038, "tx": 720, "ty": 400, "tr": 644,
        "a": 1, "ph": 1, "s": 0, "d": 2, "next": 147, "t0": 105},
  "res": null,               // round result during round_end
  "mw": null                 // match winner during game_over
}
```

New player fields: `d` deaths, `as` assists, `dd` damage dealt and `bt`
(1 = server-side bot). K/D/A and damage are **match totals**, not per-round
totals; `reset_for_round()` keeps them and `rematch()` clears them. `kf`
contains the last 6 kill-feed entries, filtered by the client to the current
round and a 7-second lifetime:

* `k` killer name (empty for a zone/environment kill),
* `v` victim name,
* `i` Lucide PNG icon name from `KILL_ICONS`,
* `w` weapon / damage source (`bullet`, `explosion`, `zone`, …),
* `kt` / `vt` killer and victim team (`-1` for environment),
* `t` round time, `r` round number, `id` monotonic entry id.

Assists are credited to unique enemy attackers who damaged the victim in the
last 6 seconds. The HUD uses `pl[] + kf[]` for the `Tab` scoreboard and the
top-right `*killer* *icon* *victim*` feed. `decode_snapshot()` defaults `kf`
to `[]` and drops non-dict entries from untrusted payloads.

## Static vs dynamic

The map is a grid of **static** cells (floor art index `f`, wall/prop art
index `o`, solid flag `s`). Each `f`/`o` value packs two bits of quarter-turn
rotation: `value = index * 4 + rot` (0–3 quarter turns counter-clockwise), so
path strips, walls and corners can be oriented per cell. The default map is a
**hand-built village** (street, paths, four houses with furniture, ponds) —
byte-identical every match, `seed` 0. Hosts may switch to generated maps in
the lobby: `map_mode` is `"fixed"` (default), `"random"` (a fresh seeded map
every round) or `"custom"` (one map per match from `map_seed` — arbitrary
text, letters included, hashed to a 31-bit seed). A fourth mode, `"file"`,
plays a map the host built in the in-game **map editor** (`map_name` selects
the saved file). The host's server loads the file and streams the same
`game:map` payload to everyone, so all players play the host's custom map
together; if the file is missing on the host, the match is refused with
`error.map_not_found`. Custom maps may also paint explicit spawn triggers
(map-file `spawn` cells, 1 = team A, 2 = team B); without them the fair
symmetric side spawns are used. Every generated map is
mirrored by 180° rotation for fairness. It is sent exactly once per round and
baked into one pygame surface on the client; identical maps reuse the baked
surface. Snapshots contain
**only dynamic** entities, so bandwidth stays tiny even with hundreds of
bullets. Clients blend the last two snapshots (one snapshot of latency) for
smooth 60 FPS motion from 15 Hz state; large jumps such as respawns, dashes,
new bullets or a new round snap instead of sliding across the arena.

## Spectators

1. A client sends `room:spectate` with a room code (the LAN browser exposes
   this as **WATCH**).
2. The server adds a `Member(is_spectator=True)`, enters the Socket.IO room,
   and replies with `welcome(spectating=true)` + `room:state`.
3. If a simulation exists, it also sends `game:full_state` with the current
   map, snapshot, settings and `spectating=true`.
4. Spectators receive normal `game:snapshot` / `game:event` broadcasts but
   cannot send input, pick upgrades or occupy team slots. `Q` / `E` only
   changes the local camera (`Renderer.follow_id`).
5. Disconnect or `room:leave` removes the spectator immediately; up to 8 can
   watch one room.

## Reconnect

1. Server gives each player a secret `token` (also stored in the user's config).
2. On disconnect the slot, team, build, score, K/D/A and kill feed are kept for
   `RECONNECT_GRACE` (180 s).
3. The client reconnects automatically with exponential backoff and re-sends
   `auth` with `{token, room}`.
4. The server replies with `welcome(resumed=true)`, `room:state` and
   `game:full_state`, which includes the current snapshot **and** the map.
   Mid-combat reconnects therefore restore dead players, active bullets, the
   zone and recent kill-feed rows.

## HTTP endpoints

`GET /` status page · `GET /health` → `ok` · `GET /api/info` → server info ·
`GET /api/rooms` → public rooms · `GET /{CODE}` → invite/room summary.

LAN discovery uses UDP port **45454**: clients broadcast a `probe`, the server
answers unicast and also emits a passive `beacon` every 2 seconds.
