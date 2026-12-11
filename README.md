# 💥 Massacre Rush

> 🎮 **A round-based, networked, top-down roguelite arena shooter** — 1v1, 1v2 and 2v2, with a huge upgrade draft, an escalating ☠️ dead zone, LAN auto-discovery, automatic reconnects, two languages and releases for Windows / Linux / macOS.

Built with **Python + pygame + Socket.IO**, using only the individual asset files that ship in this repository (no sliced previews! 🖼️).

[![CI 🧪](https://github.com/dimasbotyara/massacre-rush/actions/workflows/ci.yml/badge.svg)](https://github.com/dimasbotyara/massacre-rush/actions/workflows/ci.yml)
[![Release 🚀](https://github.com/dimasbotyara/massacre-rush/actions/workflows/release.yml/badge.svg)](https://github.com/dimasbotyara/massacre-rush/actions/workflows/release.yml)
![Python](https://img.shields.io/badge/python-3.10%2B-blue)
![License](https://img.shields.io/badge/license-Apache--2.0-green)

---

## ✨ Features

| | |
| --- | --- |
| ⚔️ **Modes** | 1v1, 1v2, 2v2 — rotationally symmetric arenas, fair spawns |
| 🃏 **91 upgrades** | 6 categories, 4 rarities, stack limits, special flags (homing, chain lightning, orbital drones, explosive rounds, vampirism, second wind, …) |
| 🎲 **Unique drafts** | Every player gets their own deterministic, non-overlapping random hand of 3 cards each round |
| 🌟 **Solo bonus** | A team of one gets **+1 extra pick on every second round**: round 1 → 1 pick, round 2 → 2 picks, round 3 → 1, round 4 → 2 … |
| ☠️ **Dead zone** | Appears at 1:45 at a random point and slowly drifts toward another random point; touches the walls at 2:00, floods the whole map by 3:50; damage ramps **2 → 5 → 10 → 25 HP/s** |
| ⏱️ **5:00 decider** | The team with the higher **average health** wins (in 1v2 the duo's HP is summed and divided by 2) |
| 🏆 **Matches** | Best-of-N rounds, majority clinch, persistent builds between rounds, rematch |
| 🌐 **Networking** | Authoritative 30 Hz server, compact 15 Hz snapshots, client-side interpolation, hit effects & particles |
| 🏠 **Lobby** | 5-letter room codes, teams, ready checks, host-only settings (rounds, timer, cards, zone, seed, friendly fire …), private rooms, invite links |
| 🔌 **Reconnects** | Secret resume token, 180 s reserved slot, full state restore, exponential backoff |
| 📡 **LAN discovery** | Zero-config UDP broadcast on port 45454 (beacon + probe/response) |
| 🌍 **Languages** | 🇬🇧 English & 🇷🇺 Russian — every UI string and every upgrade card |
| 🔤 **Pixel fonts** | Press Start 2P, DotGothic16, Rubik Pixels, Pixelify Sans, Silkscreen — all with Cyrillic support where needed |
| 🎨 **Icons** | Lucide SVG icons, fetched via npm and pre-rasterised to a tinted PNG cache |
| 💾 **Config** | OS-standard user config folder, atomic JSON writes |
| ⚡ **Performance** | Static map baked once into a single surface; dynamic entities drawn separately; LRU caches for images, icons and text |
| 🧪 **Quality** | Comprehensive pytest suite (unit + integration + render tests), `ruff` lint, headless render smoke test, CI on 3 OS × 3 Python versions |
| 📦 **Releases** | PyInstaller builds for Windows, Linux and macOS on every `v*` tag |

---

## 🚀 Quick start

```bash
git clone https://github.com/dimasbotyara/massacre-rush.git
cd massacre-rush
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m massacre_rush
```

Then click **🎮 HOST A GAME** — an embedded server starts, a lobby opens, and friends can join from the same LAN. Share the room code or click **🔗 COPY INVITE**.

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

## ☠️ Dead zone timeline

If a round drags on, a growing circle of death spawns at a **random point** on the map, slowly drifts toward a **second random point** and floods the arena:

| Round time | What happens |
| :--- | --- |
| `0:00 – 1:45` | 😌 No zone |
| `1:45` | 🔴 Circle appears and starts growing slowly |
| `2:00` | 🧱 First contact with the arena walls |
| `2:30` | 💀 Damage escalates **2 → 5 HP/s** |
| `3:15` | 💀💀 Damage escalates **5 → 10 HP/s** |
| `3:50` | 🌊 The circle covers the **entire map** |
| `4:00` | ☠️ Damage escalates **10 → 25 HP/s** |
| `5:00` | ⏱️ Round ends — highest **average team HP** wins |

All timings scale with the configured round length and zone speed. `zone_enabled`, `zone_start`, `zone_speed`, `friendly_fire`, `solo_bonus` and more are adjustable in the lobby. The damage values (`2 / 5 / 10 / 25`) live in `massacre_rush/constants.py` and are covered by tests.

**Health tiebreak:** `team_average = Σ(player.hp) / team_size`. In 1v2 the two players' health is added and divided by 2, then compared with the solo player. Equal averages = 🤝 draw, no score.

---

## 🏠 Lobby, networking & reconnects

* **Host a game** → embedded aiohttp/Socket.IO server in a background thread + UDP beacon.
* **Join by address** → `host`, `host:port`, `http://host:port/CODE` or `CODE@host:port`.
* **LAN games** → automatically lists servers discovered on UDP `45454`; the host also broadcasts a passive beacon every 2 s.
* **Settings** (host only): mode, rounds, round limit, cards per pick, dead zone on/off + start + speed, friendly fire, solo bonus, draft timer, map seed, private room.
* **Reconnect** 🔌: the resume token is saved in your config file. If the connection drops, the client retries with exponential backoff, re-authenticates with the token, and the server restores the same slot, team, score and upgrade build via `game:full_state`. A disconnected slot is reserved for 180 seconds.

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
│   ├── 2d/                    # curated SEPARATE PNG files (characters/tiles/…)
│   ├── ui/lucide/             # Lucide SVG sources (npm)
│   ├── ui/icons/              # pre-rasterised white PNG icon cache
│   ├── fonts/                 # 5 pixel TTF fonts
│   ├── licenses/              # CC0 / OFL / ISC license texts
│   └── kenney_*/              # original asset packs, untouched
├── tools/                     # asset sync, SVG rasteriser, PyInstaller builder
├── tests/                     # pytest suite
├── docs/PROTOCOL.md
└── .github/workflows/         # ci.yml + release.yml
```

### ⚡ Static vs dynamic rendering

`render/renderer.py` bakes floors, walls and props into **one** `pygame.Surface` when a map arrives (sent once per round). Only players, bullets, mines, orbs, particles, names and the dead zone are redrawn each frame. `render/assets.py` adds `functools.lru_cache` for images, scaled/tinted sprites, fonts and text surfaces — especially important for Cyrillic pixel fonts. The dead-zone overlay is a cached, scaled texture instead of a per-frame full-screen alpha blit. 🧠

---

## 🖼️ Assets & licenses

* 🧱 **Kenney packs** (`kenney_scribble-dungeons`, `kenney_crosshair-pack`, `kenney_cursor-pixel-pack`, `kenney_input-prompts-pixel`) — **CC0**. Only the *individual* PNG files are used; they are copied into `assets/2d/<category>/` by `tools/fetch_assets.py`. The `Preview.png` / tilesheet images are **never sliced** — that would look bad and miss most of the art. ✅
* 🎨 **Lucide icons** — **ISC**, installed with `npm` (`tools/package.json`), SVG sources committed to `assets/ui/lucide/`, rasterised to white PNGs by `tools/rasterize_icons.mjs` using `@resvg/resvg-js` and tinted at runtime.
* 🔤 **Google Fonts** — **SIL OFL 1.1**: Press Start 2P, DotGothic16, Rubik Pixels, Pixelify Sans, Silkscreen. The first three have full Cyrillic coverage. Pixelify Sans (used automatically for Latin-only text) lacks `О`/`П` upstream, and Silkscreen is Latin-only, so `AssetStore.text()` falls back to a Cyrillic-capable font for translated strings — no tofu squares. 🚫▯
* All license texts are in [`assets/licenses/`](assets/licenses/).

Regenerate assets:

```bash
python tools/fetch_assets.py            # copy individual Kenney PNGs
python tools/fetch_assets.py --fonts    # also download missing fonts (GitHub API)
cd tools && npm install && npm run icons   # sync + rasterise Lucide SVGs
```

---

## 🧪 Development & CI

```bash
pip install -r requirements-dev.txt
python -m pytest -q                   # full unit + integration + render suite
ruff check massacre_rush tests tools
python -m massacre_rush --smoke       # renders every screen headlessly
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
| 🔇 No sound / scrap error | The game is fully playable without audio; clipboard support is best-effort (`pygame.scrap`) |
| 🍎 macOS "unidentified developer" | `xattr -d com.apple.quarantine MassacreRush` after extracting |
| 🐢 Low FPS | Lower resolution / UI scale in ⚙️ Settings; the static layer is already cached |

---

## 📜 License

Code: **Apache-2.0** (see [`LICENSE`](LICENSE)). Third-party art, icons and fonts keep their own licenses in `assets/licenses/` (CC0 / ISC / OFL).

**Удачи, бро! 🤗** Have fun and may your builds be legendary. 🟡✨
