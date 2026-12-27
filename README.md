# 💥 Massacre Rush

> 🎮 **A round-based, networked, top-down roguelite arena shooter** — 1v1, 1v2 and 2v2, with a huge upgrade draft, an escalating 🟢 safe zone, a hand-drawn scribble-dungeon arena, bot training, live spectators, a `Tab` scoreboard, an icon kill feed, LAN auto-discovery, automatic reconnects, two languages and releases for Windows / Linux / macOS.

Built with **Python + pygame + Socket.IO**, using only the individual PNG files of Kenney's *Scribble Dungeons* (`PNG/Default (64px)`) — never tinted, never sliced from `Preview.png`! 🖼️

[![CI 🧪](https://github.com/dimasbotyara/massacre-rush/actions/workflows/ci.yml/badge.svg)](https://github.com/dimasbotyara/massacre-rush/actions/workflows/ci.yml)
[![Release 🚀](https://github.com/dimasbotyara/massacre-rush/actions/workflows/release.yml/badge.svg)](https://github.com/dimasbotyara/massacre-rush/actions/workflows/release.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-Apache--2.0-green)

---

## ✨ Features

| | |
| --- | --- |
| ⚔️ **Modes** | 1v1, 1v2, 2v2 — rotationally symmetric arenas, fair spawns |
| 🖍️ **Scribble-dungeon look** | White-paper arena straight out of `Sample.png` — hand-drawn Kenney tiles, walls and props, the 4 coloured character tokens, no tinting or recolouring |
| 🎯 **Honest hitboxes** | Collision follows the pixels: the open lower half of a wall is walkable and bullets thread through it, and the spike traps are solid blocks that bite for **12 HP** when you press against them |
| 🃏 **91 upgrades** | 6 categories, 4 rarities, stack limits, special flags (homing, chain lightning, orbital drones, explosive rounds, vampirism, second wind, …) |
| 🎲 **Unique drafts** | Every player gets their own deterministic, non-overlapping random hand of 3 cards each round |
| 🌟 **Solo bonus** | A team of one gets **+1 extra pick on every second round**: round 1 → 1 pick, round 2 → 2 picks, round 3 → 1, round 4 → 2 … |
| 🟢 **Safe zone** | Battle-royale style: a big safe circle appears at 1:45 (**outside** it hurts), then it repeatedly waits and shrinks toward a new smaller circle until a tiny **final zone** remains; damage outside ramps **2 → 5 → 10 → 16 → 25 → 40 HP/s**, bots rotate with it |
| ⏱️ **5:00 decider** | When the **round** hits 5:00 the team with the higher **average health** wins that round (in 1v2 the duo's HP is summed and divided by 2) — health never decides the whole match |
| 🏆 **Matches** | Best-of-N rounds, majority clinch, persistent builds between rounds, rematch |
| 🌐 **Networking** | Authoritative 30 Hz server, compact 15 Hz snapshots, client-side interpolation, hit effects & particles |
| 🏠 **Lobby** | 5-letter room codes, teams, ready checks, host-only settings (rounds, timer, cards, zone, seed, friendly fire …), private rooms, invite links |
| 🤖 **Training & bots** | Warm up against server-side bots in any mode; `easy`, `normal`, `hard` skill presets; bots draft, move, aim and fight by the same rules |
| 👁️ **Spectators** | Join a live match from the LAN browser, watch any player with `Q` / `E`, no team slot consumed (up to 8 viewers) |
| 📊 **Tab scoreboard** | Hold `Tab` for K / D / A, damage, ping, bot tags and spectator count — match totals, grouped by team |
| 💀 **Kill feed** | Top-right `*killer* *Lucide weapon icon* *victim*` rows, including assists and ☠️ zone eliminations |
| 📶 **Ping / FPS** | Smoothed RTT from `ping` / `pong`, colour-coded latency and optional FPS counter in the HUD |
| 🔌 **Reconnects** | Secret resume token, 180 s reserved slot, full state restore, exponential backoff |
| 📡 **LAN discovery** | Zero-config UDP broadcast on port 45454 (beacon + probe/response) |
| 🌍 **Languages** | 🇬🇧 English & 🇷🇺 Russian — every UI string and every upgrade card |
| 🔤 **Pixel fonts** | Press Start 2P (all Cyrillic UI), Pixelify Sans (Latin UI), Rubik Pixels, DotGothic16, Silkscreen — routed per script so Russian stays crisp |
| 🎨 **Icons** | Lucide SVG icons, fetched via npm and pre-rasterised to a tinted PNG cache |
| 💾 **Config** | OS-standard user config folder, atomic JSON writes |
| ⚡ **Performance** | Static map baked once into a single surface; dynamic entities drawn separately; LRU caches for images, icons and text |
| 🧪 **Quality** | Unit, render, screenshot and brutal E2E tests (4 live clients, packet loss, mid-combat reconnect, big-map FPS), `ruff` lint, headless smoke test, CI on 3 OS × 3 Python versions |
| 📦 **Releases** | PyInstaller builds for Windows, Linux and macOS on every `v*` tag |

---

## 📸 Screenshots

All of these are real, deterministic headless captures of the game — regenerate them with `python tools/capture_screenshots.py` 🖼️.

| | |
| --- | --- |
| **🎮 Main menu & language switch**<br><img src="docs/screenshots/01-menu.png" width="100%" alt="Main menu with host, training, join, LAN and credits buttons"> | **🤖 Training vs bots**<br><img src="docs/screenshots/02-training.png" width="100%" alt="Training setup with mode, rounds, difficulty and dead zone controls"> |
| **🏠 2v2 lobby**<br><img src="docs/screenshots/03-lobby.png" width="100%" alt="Lobby with teams, bots, spectators and match settings"> | **📡 LAN room browser**<br><img src="docs/screenshots/04-room-browser.png" width="100%" alt="LAN room list with training badges and watch buttons"> |
| **🃏 Upgrade draft**<br><img src="docs/screenshots/05-draft.png" width="100%" alt="Three unique upgrade cards with rarities and solo bonus"> | **💥 Combat & kill feed**<br><img src="docs/screenshots/06-combat-killfeed.png" width="100%" alt="Scribble dungeon combat with dead zone, team health, ping, FPS and icon kill feed"> |
| **📊 Tab scoreboard**<br><img src="docs/screenshots/07-tab-scoreboard.png" width="100%" alt="Scoreboard with kills, deaths, assists, damage and ping"> | **👁️ Spectator camera**<br><img src="docs/screenshots/08-spectator.png" width="100%" alt="Spectator view following a bot with Q and E camera hint"> |
| **🏆 Match results**<br><img src="docs/screenshots/09-results.png" width="100%" alt="Match winner podium with score and rounds played"> | **🎬 Credits**<br><img src="docs/screenshots/10-credits.png" width="100%" alt="Credits screen listing fonts, Kenney art, Lucide icons, Python, pygame and Socket.IO with links"> |
| **🇷🇺 Russian interface**<br><img src="docs/screenshots/11-russian-training.png" width="100%" alt="Russian training screen rendered with Cyrillic pixel fonts"> | **✨ Bonus**<br>Every new label, scoreboard column, kill-feed caption and difficulty name has an 🇬🇧 EN and 🇷🇺 RU string. Screenshots live in [`docs/screenshots/`](docs/screenshots/). |

---

## 🚀 Quick start

```bash
git clone https://github.com/dimasbotyara/massacre-rush.git
cd massacre-rush
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m massacre_rush
```

Then click **🎮 HOST A GAME** — an embedded server starts, a lobby opens, and friends can join from the same LAN. Share the room code or click **🔗 COPY INVITE**. Pick **🤖 TRAINING** instead for a solo warm-up against server-side bots, or use **👁️ WATCH** in the LAN browser to observe a live match.

**Other ways to run:**

```bash
python -m massacre_rush server --port 8765        # dedicated/headless server
python -m massacre_rush --connect 192.168.1.10:8765/ABCDE
python -m massacre_rush --lang ru                 # force Russian interface
python -m massacre_rush --smoke                   # headless render check (CI)
python run_game.py                                # same as `python -m massacre_rush`
```

Prebuilt binaries from the [Releases](https://github.com/dimasbotyara/massacre-rush/releases) page work the same way:

```bash
./MassacreRush                 # game client
./MassacreRush server          # dedicated server (same binary!)
```

> 💡 The server status page is available at `http://<host>:8765/`, plus `/health`, `/api/info`, `/api/rooms` and invite links `/ROOMCODE`.

---

## 🎮 Controls

| Action | Key |
| --- | --- |
| Move | `W A S D` / arrow keys |
| Aim | 🖱️ Mouse |
| Shoot (hold) | Left mouse button |
| Dash | `Space` |
| Pick an upgrade | Click a card or press `1` / `2` / `3` |
| Scoreboard (hold) | `Tab` — K / D / A, damage, ping |
| Switch spectator camera | `Q` / `E` |
| Pause / back | `Esc` |

---

## 🃏 Upgrades & the solo bonus

Before **every** round all players simultaneously draft an upgrade from a random hand. Builds persist for the whole match, so a 5-round match becomes a proper roguelite run. 💪

* Each hand is generated from `hash(match_seed : round : pick : player_id)` → **different random cards for every player**, with no shared cards in the same pick, no duplicates, no maxed-out upgrades and no repeats of recently offered cards.
* Card count, rarity weights (☘️ luck) and stacking are all configurable/derived from your build.
* A **solo player** (a team of one — always the case in 1v1, and the lone player in 1v2) receives **one extra pick on every second round**:

| Round | Solo player | Players in a duo |
| :---: | :---: | :---: |
| 1 | 1 pick | 1 pick |
| 2 | **2 picks** ✨ | 1 pick |
| 3 | 1 pick | 1 pick |
| 4 | **2 picks** ✨ | 1 pick |

Categories: ⚔️ Offense · 🛡️ Defense · 💨 Mobility · 🧰 Utility · 🔥 Elements · 🌀 Exotic.
Rarities: ⚪ Common · 🔵 Rare · 🟣 Epic · 🟡 Legendary.

---

## 🟢 Safe zone timeline (battle-royale style)

If a round drags on, a **safe zone** appears: inside the glowing circle you are fine, **outside** it you take escalating damage. The zone then repeatedly **waits** (the next, smaller circle is shown dashed white) and **shrinks** toward it:

| Round time | What happens |
| :--- | --- |
| `0:00 – 1:45` | 😌 No zone yet (the first circles are previewed dashed) |
| `1:45` | 🟢 The first big circle appears; outside now hurts **2 HP/s** |
| `~2:00` | 🔁 First **shrink** toward a new, smaller circle — outside **5 HP/s** |
| `~2:40` | 🔁 Shrink again — outside **10 HP/s** |
| `~3:10` | 🔁 Shrink again — outside **16 HP/s** |
| `~3:30` | 🔁 Shrink again — outside **25 HP/s** |
| `~3:50` | 🏁 **Final zone** (tiny circle) — outside **40 HP/s** |
| `5:00` | ⏱️ Round ends — highest **average team HP** wins |

All timings scale with the configured round length and zone speed. `zone_enabled`, `zone_start`, `zone_speed`, `friendly_fire`, `solo_bonus` and more are adjustable in the lobby. The damage values (`2 / 5 / 10 / 16 / 25 / 40`) live in `massacre_rush/constants.py` and are covered by tests. Training bots play around it too: zoners live on the edge and pre-rotate during waits, holders guard the zone heart, everyone else rotates in when caught outside.

**Health tiebreak:** `team_average = Σ(player.hp) / team_size`. In 1v2 the two players' health is added and divided by 2, then compared with the solo player. Equal averages = 🤝 draw, no score.

**Every round is played:** the match always runs its full number of rounds — losing 0:2 never forfeits the third round (it's a round-based shooter, like CS without the bomb). The winner is whoever takes more rounds; health and the safe zone only ever decide a single round.

---

## 🎁 Extra content

Beyond the original specification, the arena now has:

* 🖍️ **Scribble-dungeon arena** — the look of Kenney's `Sample.png`: white paper, hand-drawn black outlines, the four coloured character tokens (green / yellow / red / purple) with their hands and weapons, all straight from `PNG/Default (64px)` with **no tinting or recolouring**. The default map is a **hand-built village** shipped as a file (`assets/maps/village.json`) — grass yards and wooden halls linked by paths (тропинки), houses with furniture, crates, trees and **damaged walls that crumble when you shoot them** (`wall_damaged` is solid until a shot turns it into the walkable `wall_demolished`) — loaded with **zero randomness**, spawns painted for both teams and the whole layout verified by flood fill; swap that one file to swap the official map. Hosts can optionally switch to generated maps in the lobby (`Random` — a new map every round — or `Custom seed` — any text, letters included), with a warning that they are **very** random. The client bakes one cached static surface per map. The built-in **map editor** (`Map Editor` in the main menu) paints custom maps tile by tile — the full scribble tileset with rotation and solidity, pencil / eraser / fill / rectangle / eyedropper tools, four map sizes (20×12 up to 50×30) and **spawn triggers** for each team — and saves them locally (`My map` in the lobby). The host picks their own map, **every player in the room automatically receives it** and plays on it together.
* 🤖 **Bot training** — the main menu opens a local embedded server, fills empty slots with authoritative bots, auto-drafts their upgrades and lets you choose mode, rounds, `easy / normal / hard` skill and dead zone. Bots use the same movement, shooting, damage and upgrade rules as humans.
* 👁️ **Spectator mode** — the LAN browser has a **WATCH** button for live rooms. Spectators get a full state + 15 Hz snapshots, never occupy a team slot, and cycle cameras with `Q` / `E` (8 viewer cap).
* 📊 **Tab scoreboard** — hold `Tab` in a match for per-player kills, deaths, assists, damage and local ping, grouped by team, with bot tags and a spectator count. K / D / A are match totals.
* 💀 **Icon kill feed** — kills broadcast `*killer nick* *Lucide weapon icon* *victim nick*` in the top-right corner. Assists are credited from unique attackers in the last 6 seconds; environment kills use the ☠️ zone label.
* 📶 **Ping indicator** — smoothed 5-sample RTT from `ping` / `pong`, colour-coded in the HUD alongside an optional FPS counter.
* 🧪 **Brutal E2E** — four simultaneous live clients, 33% snapshot loss, reconnect during active combat, a mid-match spectator join, training bot creation, kill-feed restore and a 100-frame big-map FPS benchmark are all covered by `tests/test_brutal_e2e.py` and `tests/test_extras.py`.

> 🔇 Sound assets are intentionally not bundled yet. The existing volume sliders are silent placeholders for a future audio drop.

---

## 🏠 Lobby, networking & reconnects

* **Host a game** → embedded aiohttp/Socket.IO server in a background thread + UDP beacon.
* **Join by address** → `host`, `host:port`, `http://host:port/CODE` or `CODE@host:port`.
* **LAN games** → automatically lists servers discovered on UDP `45454`; the host also broadcasts a passive beacon every 2 s. Each room shows its training flag and spectator count, plus **👁️ WATCH** / **🔗 CONNECT** buttons.
* **Settings** (host only): mode, rounds, round limit, cards per pick, dead zone on/off + start + speed, friendly fire, solo bonus, draft timer, map seed, private room. Training additionally exposes bot difficulty.
* **Spectators** 👁️ → `room:spectate` joins even a fighting room, receives `game:full_state` + snapshots, and is excluded from team slots, drafts and input.
* **Reconnect** 🔌: the resume token is saved in your config file. If the connection drops, the client retries with exponential backoff, re-authenticates with the token, and the server restores the same slot, team, score, K/D/A, kill feed and upgrade build via `game:full_state`. A disconnected slot is reserved for 180 seconds.

See [`docs/PROTOCOL.md`](docs/PROTOCOL.md) for the complete event table.

---

## 💾 Configuration files

Config is a single, atomically written `config.json` in the platform-standard folder:

| OS | Path |
| --- | --- |
| 🐧 Linux | `$XDG_CONFIG_HOME/massacre-rush/config.json` (default `~/.config/massacre-rush/config.json`) |
| 🍎 macOS | `~/Library/Application Support/massacre-rush/config.json` |
| 🪟 Windows | `%APPDATA%\massacre-rush\config.json` |

`MASSACRE_RUSH_CONFIG_DIR` overrides the folder (handy for portable installs and tests). Stored values: language, player name, resolution/fullscreen, UI scale, volumes, FPS/damage-numbers/shake toggles, crosshair, recent servers and **resume tokens** per room. A corrupt file simply falls back to defaults. 🔒

---

## 🗂️ Project layout

```
massacre-rush/
├── massacre_rush/
│   ├── app.py                 # pygame app, state machine, input, notifications
│   ├── config.py              # cross-platform persistent settings
│   ├── constants.py           # tunables, GameSettings, PlayerStats, InputState
│   ├── i18n.py                # 🇬🇧/🇷🇺 strings
│   ├── upgrades.py            # 91 upgrades + unique per-player draft generator
│   ├── world.py               # symmetric map gen, collision, serialisation
│   ├── deadzone.py            # growing circle + damage stages
│   ├── simulation.py          # authoritative rounds/combat/scoring (headless!)
│   ├── network/               # protocol, aiohttp server, client, UDP discovery
│   ├── render/                # asset cache, static/dynamic renderer, HUD, theme
│   └── ui/                    # immediate-mode widgets + all screens
├── assets/
│   ├── kenney_scribble-dungeons/ # THE art source: PNG/Default (64px)
│   ├── ui/lucide/             # Lucide SVG sources (npm)
│   ├── ui/icons/              # pre-rasterised white PNG icon cache
│   ├── fonts/                 # 5 pixel TTF fonts
│   ├── licenses/              # CC0 / OFL / ISC license texts
│   └── kenney_*/              # other original packs, untouched
├── tools/                     # asset sync, SVG rasteriser, screenshots, PyInstaller builder
├── tests/                     # unit, render, brutal E2E and README checks
├── docs/
│   ├── PROTOCOL.md            # Socket.IO event / snapshot reference
│   └── screenshots/           # the README gallery (11 PNGs)
└── .github/workflows/         # ci.yml + release.yml
```

### ⚡ Static vs dynamic rendering

`render/renderer.py` bakes floors, walls and props into **one** `pygame.Surface` when a map arrives (sent once per round); identical maps reuse the baked surface. Only players, bullets, mines, orbs, particles, names and the dead zone are redrawn each frame. `render/assets.py` adds `functools.lru_cache` for images, scaled sprites, fonts and text surfaces — especially important for Cyrillic pixel fonts. The dead-zone overlay is a cached, scaled texture instead of a per-frame full-screen alpha blit. A 100-frame benchmark with 4 players, 90 bullets and the HUD/scoreboard asserts a median frame under 16.6 ms and p95 under 33 ms. 🧠

---

## 🖼️ Assets & licenses

* 🧱 **Kenney — Scribble Dungeons** — **CC0**. The game loads the *individual* PNG files of `assets/kenney_scribble-dungeons/PNG/Default (64px)` (tiles, walls, props, `Characters/`, `Items/`) directly and **never tints or recolours them**. The `Preview.png` / tilesheet images are **never sliced** — that would look bad and miss most of the art. ✅
* 🎨 **Lucide icons** — **ISC**, installed with `npm` (`tools/package.json`), SVG sources committed to `assets/ui/lucide/`, rasterised to white PNGs by `tools/rasterize_icons.mjs` using `@resvg/resvg-js` and tinted at runtime (UI icons only — never the Kenney art).
* 🔤 **Google Fonts** — **SIL OFL 1.1**: Press Start 2P, DotGothic16, Rubik Pixels, Pixelify Sans, Silkscreen. Press Start 2P has full Cyrillic coverage and draws every Russian string; Pixelify Sans keeps Latin UI text friendly, Silkscreen handles numbers. `AssetStore.text()` routes scripts automatically — no tofu squares. 🚫▯
* All license texts are in [`assets/licenses/`](assets/licenses/).

Regenerate assets:

```bash
python tools/fetch_assets.py --fonts       # download missing fonts (GitHub API)
cd tools && npm install && npm run icons   # sync + rasterise Lucide SVGs
```

---

## 🧪 Development & CI

```bash
pip install -r requirements-dev.txt
python -m pytest -q                   # unit + render + brutal E2E + README checks
ruff check massacre_rush tests tools
python -m massacre_rush --smoke       # renders every screen headlessly
python tools/capture_screenshots.py   # regenerate docs/screenshots/*.png
python -m massacre_rush server --port 8765
```

* `.github/workflows/ci.yml` 🧪 — ruff, compile, pytest (with coverage), headless renderer smoke test, live HTTP server check and a PyInstaller build check on **Ubuntu / Windows / macOS × Python 3.10/3.11/3.12**.
* `.github/workflows/release.yml` 🚀 — on every `v*` tag (or manual dispatch) builds one-file binaries for all three platforms, packages `.zip` / `.tar.gz`, and publishes a GitHub Release with generated notes.

Build locally:

```bash
python tools/build.py                 # → dist/MassacreRush[.exe] + archive
python tools/build.py --onedir        # folder build, faster startup
```

---

## 🛠️ Troubleshooting

| Problem | Fix |
| --- | --- |
| 🖥️ Black window / no display | CI and servers use `SDL_VIDEODRIVER=dummy`; on a desktop make sure SDL2 video drivers are installed |
| 📡 LAN games not found | Allow UDP **45454** and TCP **8765** in the firewall; routers often block broadcast between Wi-Fi and Ethernet — use **JOIN BY ADDRESS** with the host IP |
| 🔌 Can't reconnect | The room slot expires after 180 s; tokens are stored per room code in `config.json` |
| 🔇 No sound / scrap error | Sound assets are intentionally deferred — the volume sliders are silent placeholders until an audio pack is added. Clipboard support is best-effort (`pygame.scrap`) |
| 🍎 macOS "unidentified developer" | `xattr -d com.apple.quarantine MassacreRush` after extracting |
| 🐢 Low FPS | Lower resolution / UI scale in ⚙️ Settings; the static layer is already cached |

---

## 📜 License

Code: **Apache-2.0** (see [`LICENSE`](LICENSE)). Third-party art, icons and fonts keep their own licenses in `assets/licenses/` (CC0 / ISC / OFL).

Have fun and may your builds be legendary. 🟡✨
