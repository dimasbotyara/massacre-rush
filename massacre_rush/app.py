"""Pygame front-end and application state machine.

Run the client with ``python -m massacre_rush`` (or the ``massacre-rush``
console script), and a dedicated server with ``python -m massacre_rush server``.
"""

from __future__ import annotations

import argparse
import math
import os
import socket
import time
from typing import Any

import pygame

from .config import AppConfig
from .constants import (
    DEFAULT_PORT,
    INPUT_SEND_RATE,
    SNAPSHOT_RATE,
    TEAM_A,
    VERSION,
    GameSettings,
    InputState,
)
from .i18n import LANG_NAMES, LANGS, set_language, t
from .network import Ev, NetClient, build_url, parse_address
from .network.discovery import LanListener
from .network.protocol import decode_snapshot, invite_url, local_ip
from .network.server import start_server_thread
from .render import HUD, AssetStore, Renderer
from .ui import UIContext, screens


def _num(value: Any, default: float = 0.0) -> float:
    """float() that survives junk snapshot values (NaN/inf/None/str)."""
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return number if number == number and abs(number) != float("inf") else default


class App:
    def __init__(self) -> None:
        os.environ.setdefault("SDL_VIDEO_CENTERED", "1")
        pygame.init()
        self.config = AppConfig.load()
        set_language(self.config.language)
        self.version = VERSION
        pygame.display.set_caption(f"💥 MASSACRE RUSH  v{VERSION}")
        self.screen = self._make_display()
        # Screens draw into an offscreen frame that is copied into the
        # window once per frame — see _begin_frame().
        self._frame: pygame.Surface | None = None
        self._window: pygame.Surface | None = None
        try:
            pygame.scrap.init()
        except Exception:
            pass

        self.assets = AssetStore()
        self.ui = UIContext(self.assets, self.config)
        self.renderer = Renderer(self.assets)
        self.hud = HUD(self.assets)
        self.net = NetClient(self.config)
        self.lan = LanListener()
        self.lan_active = self.lan.start()

        self.running = True
        self.paused = False
        self.scoreboard_open = False
        self.spectating = False
        self.spectate_index = 0
        self.training_settings: dict[str, Any] = {
            "mode": "1v1", "rounds": 3,
            "bot_difficulty": "normal", "zone_enabled": True,
            "training": True, "player_team": TEAM_A,
        }
        self.clock = pygame.time.Clock()
        self.fps = 0
        self.screen_name = "menu"
        self.message = ""
        self.notifications: list[tuple[str, float]] = []
        self.room: dict[str, Any] | None = None
        self.room_list: list[dict[str, Any]] = []
        self.local_id = ""
        self.snapshot: dict[str, Any] = {}
        # One snapshot of latency buys smooth 60 FPS motion from 15 Hz updates.
        self._prev_snapshot: dict[str, Any] = {}
        self._snapshot_at = 0.0
        self._snapshot_interval = 1.0 / SNAPSHOT_RATE
        self.render_snapshot: dict[str, Any] = {}
        self.draft: dict[str, Any] = {}
        self.build: dict[str, int] = {}
        self.world_data: dict[str, Any] | None = None
        self.lan_servers: list[Any] = []
        self.pending_action: tuple[str, Any] | None = None
        self.pending_settings: dict[str, Any] | None = None
        self.host_handle: Any | None = None
        self.draft_time = 30.0
        self.input_seq = 0
        self._last_input = 0.0
        self._last_ping = 0.0
        self._last_lan = 0.0
        self._last_rooms = 0.0

    # -- setup -------------------------------------------------------------
    def _make_display(self) -> pygame.Surface:
        flags = pygame.DOUBLEBUF
        flags |= pygame.FULLSCREEN if self.config.fullscreen else pygame.RESIZABLE
        return pygame.display.set_mode(tuple(self.config.resolution), flags)

    def apply_video_settings(self) -> None:
        self.screen = self._make_display()
        self.assets.clear_caches()
        self.renderer.static = None
        self.renderer.static_key = None
        if self.world_data:
            self.renderer.set_map(self.world_data)

    def reset_config(self) -> None:
        language = self.config.language
        self.config = AppConfig()
        self.config.language = language
        self.config.save()
        self.ui.config = self.config
        self.ui.scale = self.config.ui_scale
        self.net.config = self.config
        self.apply_video_settings()
        self.notification(t("settings.saved"))

    # -- navigation --------------------------------------------------------
    def set_screen(self, name: str) -> None:
        self.screen_name = name
        if name != "game":
            self.paused = False

    def quit(self) -> None:
        self.running = False

    def notification(self, text: str, life: float = 3.2) -> None:
        self.notifications.append((text, life))
        self.notifications = self.notifications[-5:]

    def toggle_language(self) -> None:
        self.config.language = "ru" if self.config.language == "en" else "en"
        set_language(self.config.language)
        self.config.save()
        # NB: t() reserves ``lang`` for the language selector, so the value is
        # passed as ``name`` — that is what fills the {name} placeholder.
        self.notification(t("notify.language",
                            name=LANG_NAMES[self.config.language]))

    def copy_to_clipboard(self, text: str) -> None:
        try:
            pygame.scrap.put(pygame.SCRAP_TEXT, text.encode("utf-8"))
        except Exception:
            pass
        self.notification(t("common.copied"))

    def copy_invite(self) -> None:
        room = self.room or {}
        code = str(room.get("code", ""))
        port = int(room.get("port", self.host_handle.port if self.host_handle
                            else DEFAULT_PORT))
        host = local_ip() if self.host_handle else self.net.url.split("//")[-1].split(":")[0]
        self.copy_to_clipboard(invite_url(host, port, code))

    # -- connections -------------------------------------------------------
    def _start_embedded_server(self, name: str) -> bool:
        """Start a local server; returns False if the port could not be bound."""
        port = self._free_port()
        # Both the LAN listener and the server beacon want UDP 45454.  While
        # hosting, the beacon owns the port; the listener is restarted when
        # the hosted room closes (see leave_room).
        if self.lan_active:
            self.lan.stop()
            self.lan_active = False
            self.lan_servers = []
        try:
            if self.host_handle:
                self.host_handle.stop()
            self.host_handle = start_server_thread(port=port, name=name)
        except Exception as exc:
            self.lan_active = self.lan.start()
            self.notification(f"{t('error.generic')}: {exc}")
            return False
        return True

    def quick_host(self) -> None:
        if not self._start_embedded_server(f"{self.config.player_name}'s arena"):
            return
        self.pending_action = ("create", None)
        self.connect_to(f"http://127.0.0.1:{self.host_handle.port}",
                        keep_action=True)

    def start_training(self, settings: dict[str, Any] | None = None) -> None:
        """One-click offline-ish match: local server + server-side bots."""
        payload = GameSettings.from_dict(settings or self.training_settings).to_dict()
        payload["training"] = True
        self.training_settings = dict(payload)
        if not self._start_embedded_server("Training arena"):
            return
        self.pending_action = ("training", payload)
        self.connect_to(f"http://127.0.0.1:{self.host_handle.port}",
                        keep_action=True)

    def spectate_room(self, code: str) -> None:
        code = str(code or "").strip().upper()
        if not code:
            return
        self.pending_action = ("spectate", code)
        self.message = t("common.connecting")
        self.net.spectate_room(code, self.config.player_name)

    @staticmethod
    def _free_port(start: int = DEFAULT_PORT) -> int:
        for port in range(start, start + 20):
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                sock.bind(("0.0.0.0", port))
                return port
            except OSError:
                continue
            finally:
                sock.close()
        return start

    def connect_to(self, text: str, keep_action: bool = False) -> None:
        try:
            host, port, code = parse_address(text)
        except ValueError:
            self.notification(t("error.generic"))
            return
        url = build_url(host, port)
        if not keep_action:
            self.pending_action = ("join", code) if code else ("list", None)
        self.message = t("common.connecting")
        self.set_screen("connecting")
        self.config.remember_server(text)
        self.config.save()
        self.net.connect(url, name=self.config.player_name, room=code)

    def cancel_connect(self) -> None:
        self.net.disconnect()
        self.pending_action = None
        self.message = ""
        self.set_screen("menu")

    def refresh_lan(self) -> None:
        if not self.lan_active:
            self.lan_active = self.lan.start()
        self.lan.refresh()
        self.lan_servers = self.lan.servers()

    def leave_room(self) -> None:
        self.net.leave_room()
        self.room = None
        self.snapshot = {}
        self._prev_snapshot = {}
        self.render_snapshot = {}
        self._snapshot_at = 0.0
        self.draft = {}
        self.build = {}
        self.world_data = None
        self.renderer.static = None
        self.renderer.static_key = None
        self.renderer.follow_id = None
        self.spectating = False
        self.spectate_index = 0
        self.scoreboard_open = False
        self.pending_settings = None
        if self.host_handle:
            # Disconnect *before* stopping the embedded server: aiohttp's
            # graceful shutdown otherwise waits for the still-open Socket.IO
            # connection (up to ~30 s).
            self.net.disconnect()
            self.host_handle.stop()
            self.host_handle = None
            self.lan_active = self.lan.start()
            self.set_screen("menu")
        else:
            self.net.list_rooms()
            self.set_screen("rooms")

    def update_settings(self, payload: dict[str, Any]) -> None:
        self.pending_settings = payload
        if self.room:
            self.room = dict(self.room)
            self.room["settings"] = dict(payload)
        self.net.update_settings(payload)

    def pick(self, card_id: str) -> None:
        if not card_id or not self.draft.get("cards"):
            return
        self.net.pick_upgrade(card_id)
        self.draft = dict(self.draft)
        self.draft["cards"] = []

    # -- network events ----------------------------------------------------
    def _poll_network(self) -> None:
        for event, data in self.net.poll():
            if event == "connected":
                self.message = ""
                action = self.pending_action
                if action and action[0] == "create":
                    self.net.create_room(self.config.settings().to_dict(),
                                         f"{self.config.player_name}'s room")
                elif action and action[0] == "join" and action[1]:
                    self.net.join_room(str(action[1]), self.config.player_name)
                elif action and action[0] == "list":
                    self.net.list_rooms()
                    self.set_screen("rooms")
                elif action and action[0] == "training":
                    self.net.create_room(action[1], "Training")
                elif action and action[0] == "spectate":
                    self.net.spectate_room(str(action[1]), self.config.player_name)
                elif self.net.room_code:
                    self.net.list_rooms()
            elif event == "connect_error":
                # exactly one notice: the message line OR a toast, never both
                if self.screen_name == "connecting":
                    self.message = t("error.server_unreachable")
                    self.set_screen("menu")
                else:
                    self.notification(t("error.server_unreachable"))
            elif event == "disconnected":
                # the persistent message and the toast used to say
                # "reconnecting" at the same time — keep the toast only
                self.notification(t("error.connection_lost"))
            elif event == Ev.WELCOME:
                if data.get("resumed"):
                    self.pending_action = None
                    self.message = ""
                    self.notification(t("notify.reconnected"))
            elif event == Ev.ROOM_STATE:
                self._on_room_state(data)
            elif event == Ev.ROOM_LIST:
                self.room_list = list((data or {}).get("rooms") or [])
            elif event == Ev.ROOM_ERROR:
                key = str((data or {}).get("key") or "error.generic")
                self.notification(t(key))
                if self.screen_name == "connecting":
                    self.set_screen("menu")
            elif event == Ev.NOTIFY:
                self._on_notify(data)
            elif event == Ev.GAME_MAP:
                if isinstance(data, dict) and data:
                    self.world_data = data
                    self.renderer.set_map(data)
            elif event == Ev.GAME_FULL_STATE:
                self._on_full_state(data)
            elif event == Ev.GAME_DRAFT:
                self.draft = data or {}
                self.build = dict(self.draft.get("build") or {})
                if self.snapshot.get("p") == "draft" or self.screen_name == "draft":
                    self.set_screen("draft")
            elif event == Ev.GAME_SNAPSHOT:
                self._on_snapshot(data)
            elif event == Ev.GAME_EVENT:
                events = (data or {}).get("e") or []
                self.renderer.spawn_events(events, self.local_id)
                for item in events:
                    if item.get("t") == "zone_stage":
                        self.notification(t("game.zone_escalates"))
                    elif item.get("t") == "round_start":
                        self.notification(t("notify.round_started", n=item.get("n", 1)))
            elif event == Ev.GAME_PHASE:
                self.message = ""
            elif event == "send_error":
                pass

    def _on_room_state(self, data: dict[str, Any]) -> None:
        if not isinstance(data, dict) or not data.get("code"):
            return
        self.room = data
        self.local_id = str(data.get("you") or self.local_id)
        self.pending_settings = None
        settings = data.get("settings") or {}
        self.draft_time = float(settings.get("draft_time", 30.0))
        phase = str(data.get("phase", "lobby"))
        self.message = ""
        spectator_ids = {str(s.get("id")) for s in data.get("spectators", [])}
        self.spectating = bool(data.get("spectating")) or self.local_id in spectator_ids
        action = self.pending_action
        if action and action[0] == "training" and phase == "lobby" \
                and data.get("host") == self.local_id:
            self.pending_action = None
            self.net.start_match()
        elif action and action[0] == "spectate" and self.spectating:
            self.pending_action = None
        if phase == "lobby":
            self.set_screen("lobby")
        elif phase in ("draft", "fighting", "round_end", "game_over"):
            if self.screen_name in ("connecting", "menu", "rooms", "join", "lan"):
                self.set_screen({
                    "draft": "draft", "fighting": "game",
                    "round_end": "results", "game_over": "results",
                }[phase])
        if self.spectating and phase in ("fighting", "round_end", "game_over"):
            self.set_screen("game" if phase == "fighting" else "results")

    def _on_full_state(self, data: dict[str, Any]) -> None:
        if not isinstance(data, dict):
            return
        snapshot = data.get("snapshot") or {}
        if snapshot:
            self._on_snapshot(snapshot)
        world = data.get("map")
        if isinstance(world, dict) and world:
            self.world_data = world
            self.renderer.set_map(world)
        draft = data.get("draft")
        if isinstance(draft, dict):
            self.draft = draft
            self.build = dict(draft.get("build") or {})
        self.spectating = bool(data.get("spectating", self.spectating))
        self.message = ""
        self.notification(t("notify.reconnected"))

    def _on_snapshot(self, data: dict[str, Any]) -> None:
        snapshot = decode_snapshot(data)
        if not snapshot:
            return
        previous = self.snapshot.get("p")
        # Keep the previous frame for interpolation; phase/round changes and
        # teleports are detected by the interpolator and skipped.
        self._prev_snapshot = self.snapshot
        self._snapshot_at = time.monotonic()
        self.snapshot = snapshot
        phase = snapshot["p"]
        if phase == "draft":
            if previous != "draft":
                self.set_screen("draft")
        elif phase == "fighting":
            if self.screen_name in ("connecting", "menu", "draft", "results", "lobby", "rooms"):
                self.set_screen("game")
            self.message = ""
        elif phase in ("round_end", "game_over"):
            if self.screen_name not in ("results",):
                self.set_screen("results")

    def _interpolated_snapshot(self, now: float) -> dict[str, Any]:
        """Blend the last two snapshots so 15 Hz state looks smooth at 60 FPS.

        Only dynamic positions/angles/radius are interpolated; scores, health,
        timers and all static data come from the newest authoritative state.
        Big jumps (respawns, dashes, new bullets, round changes) snap instead
        of sliding across the map.
        """
        current, previous = self.snapshot, self._prev_snapshot
        if (not current or not previous
                or current.get("p") != "fighting"
                or previous.get("p") != current.get("p")
                or previous.get("r") != current.get("r")):
            return current
        alpha = max(0.0, min(1.0, (now - self._snapshot_at)
                             / max(0.001, self._snapshot_interval)))
        result = dict(current)

        prev_players = previous.get("pl")
        if not isinstance(prev_players, list):
            prev_players = []
        old_players = {str(p.get("i")): p for p in prev_players
                       if isinstance(p, dict)}
        cur_players = current.get("pl")
        if not isinstance(cur_players, list):
            cur_players = []
        players = []
        for player in cur_players:
            if not isinstance(player, dict):
                continue
            old = old_players.get(str(player.get("i")))
            if old is None:
                players.append(player)
                continue
            x0, y0 = _num(old.get("x", 0)), _num(old.get("y", 0))
            x1, y1 = _num(player.get("x", 0)), _num(player.get("y", 0))
            if math.hypot(x1 - x0, y1 - y0) > 320:
                players.append(player)
                continue
            blended = dict(player)
            blended["x"] = round(x0 + (x1 - x0) * alpha, 1)
            blended["y"] = round(y0 + (y1 - y0) * alpha, 1)
            a0, a1 = _num(old.get("a", 0)), _num(player.get("a", 0))
            delta = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
            blended["a"] = round(a0 + delta * alpha, 2)
            players.append(blended)
        result["pl"] = players

        prev_bullets = previous.get("b")
        if not isinstance(prev_bullets, list):
            prev_bullets = []
        old_bullets = {b[0]: b for b in prev_bullets
                       if isinstance(b, list) and len(b) >= 3
                       and isinstance(b[0], (str, int, float))}
        cur_bullets = current.get("b")
        if not isinstance(cur_bullets, list):
            cur_bullets = []
        bullets = []
        for bullet in cur_bullets:
            if not isinstance(bullet, list) or len(bullet) < 3:
                bullets.append(bullet)
                continue
            old = old_bullets.get(bullet[0]) \
                if isinstance(bullet[0], (str, int, float)) else None
            if old is None:
                bullets.append(bullet)
                continue
            x0, y0 = _num(old[1]), _num(old[2])
            x1, y1 = _num(bullet[1]), _num(bullet[2])
            if math.hypot(x1 - x0, y1 - y0) > 500:
                bullets.append(bullet)
                continue
            blended = list(bullet)
            blended[1] = round(x0 + (x1 - x0) * alpha, 1)
            blended[2] = round(y0 + (y1 - y0) * alpha, 1)
            bullets.append(blended)
        result["b"] = bullets

        old_zone = previous.get("z") if isinstance(previous.get("z"), dict) else {}
        zone = current.get("z") if isinstance(current.get("z"), dict) else {}
        if old_zone.get("a") and zone.get("a"):
            smooth = dict(zone)
            r0, r1 = _num(old_zone.get("r", 0)), _num(zone.get("r", 0))
            cx0, cy0 = _num(old_zone.get("x", 0)), _num(old_zone.get("y", 0))
            cx1, cy1 = _num(zone.get("x", 0)), _num(zone.get("y", 0))
            if abs(r1 - r0) < 300:
                smooth["r"] = round(r0 + (r1 - r0) * alpha, 1)
            if math.hypot(cx1 - cx0, cy1 - cy0) < 300:
                smooth["x"] = round(cx0 + (cx1 - cx0) * alpha, 1)
                smooth["y"] = round(cy0 + (cy1 - cy0) * alpha, 1)
            result["z"] = smooth
        return result

    def _on_notify(self, data: dict[str, Any]) -> None:
        key = str((data or {}).get("key") or "")
        if not key:
            return
        kwargs = {k: v for k, v in data.items() if k not in ("key",)}
        self.notification(t(key, **kwargs))

    # -- input -------------------------------------------------------------
    def _send_player_input(self, now: float) -> None:
        if (self.screen_name != "game" or self.paused or self.spectating
                or not self.net.connected):
            return
        if self.snapshot.get("p") != "fighting":
            return
        if now - self._last_input < 1.0 / INPUT_SEND_RATE:
            return
        self._last_input = now
        keys = pygame.key.get_pressed()
        mx = int(bool(keys[pygame.K_d] or keys[pygame.K_RIGHT])) - \
            int(bool(keys[pygame.K_a] or keys[pygame.K_LEFT]))
        my = int(bool(keys[pygame.K_s] or keys[pygame.K_DOWN])) - \
            int(bool(keys[pygame.K_w] or keys[pygame.K_UP]))
        mouse = pygame.mouse.get_pos()
        wx, wy = self.renderer.screen_to_world(mouse)
        local = next((p for p in self.snapshot.get("pl", [])
                      if p.get("i") == self.local_id), None)
        px = float(local.get("x", wx)) if local else wx
        py = float(local.get("y", wy)) if local else wy
        ax, ay = wx - px, wy - py
        length = max(1e-6, math.hypot(ax, ay))
        ax, ay = ax / length, ay / length
        shoot = bool(pygame.mouse.get_pressed()[0])
        dash = bool(keys[pygame.K_SPACE])
        self.input_seq += 1
        self.net.send_input(InputState(mx=mx, my=my, ax=ax, ay=ay,
                                       shoot=shoot, dash=dash,
                                       seq=self.input_seq))

    # -- main loop ---------------------------------------------------------
    def run(self) -> None:
        try:
            while self.running:
                dt = min(0.1, self.clock.tick(60) / 1000.0)
                events = list(pygame.event.get())
                for event in events:
                    if event.type == pygame.QUIT:
                        self.running = False
                    elif event.type == pygame.VIDEORESIZE:
                        self.config.resolution = [max(960, event.w), max(540, event.h)]
                        self.apply_video_settings()
                    elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                        if self.screen_name == "game":
                            self.paused = not self.paused
                        elif self.screen_name in ("settings", "howto", "join", "lan",
                                                  "rooms", "connecting", "training"):
                            self.set_screen("menu")
                    elif (event.type == pygame.KEYDOWN and self.spectating
                          and self.screen_name == "game"
                          and event.key in (pygame.K_q, pygame.K_e)):
                        self.spectate_index += 1 if event.key == pygame.K_e else -1
                # Hold TAB for the scoreboard; get_pressed() is more reliable
                # than KEYUP when the window loses focus mid-hold.
                self.scoreboard_open = bool(
                    pygame.key.get_pressed()[pygame.K_TAB]
                    and self.screen_name in ("game", "results"))
                self.ui.begin(events, dt)
                now = time.monotonic()
                self._poll_network()
                self._send_player_input(now)
                self.notifications = [(text, life - dt)
                                      for text, life in self.notifications
                                      if life - dt > 0]
                if now - self._last_lan > 1.5:
                    self._last_lan = now
                    self.lan_servers = self.lan.servers()
                if now - self._last_ping > 3.0 and self.net.connected:
                    self._last_ping = now
                    self.net.request_ping()
                if self.screen_name == "rooms" and now - self._last_rooms > 4.0:
                    self._last_rooms = now
                    self.net.list_rooms()
                self.fps = int(self.clock.get_fps())
                self._draw(dt)
                pygame.display.flip()
        finally:
            self.shutdown()

    def _begin_frame(self) -> None:
        """Redirect all drawing into an offscreen frame.

        Some Windows setups blend per-pixel alpha correctly only into
        regular surfaces: alpha sprites blitted straight into the window
        surface come out as opaque black boxes (the classic black
        rectangles behind the crosshair, players and name labels).
        Compositing the whole frame on a plain surface — the exact
        path the static map bake already uses, which renders correctly
        everywhere — and copying it over in one opaque blit needs no
        blending at all, so it sidesteps the broken path.
        """
        size = self.screen.get_size()
        if self._frame is None or self._frame.get_size() != size:
            self._frame = pygame.Surface(size)
        self._window = self.screen
        self.screen = self._frame
        self.ui.set_target(self._frame)

    def _present_frame(self) -> None:
        """Copy the offscreen frame into the window in one opaque blit."""
        window = self._window
        frame = self._frame
        self.screen = window
        if window is not None and frame is not None:
            window.blit(frame, (0, 0))

    def _draw(self, dt: float) -> None:
        ui, app = self.ui, self
        name = self.screen_name
        self.render_snapshot = self._interpolated_snapshot(time.monotonic())
        if self.spectating:
            alive = [p for p in self.render_snapshot.get("pl", [])
                     if isinstance(p, dict) and p.get("al", 1)]
            if alive:
                self.spectate_index %= len(alive)
                self.renderer.follow_id = str(alive[self.spectate_index].get("i", ""))
            else:
                self.renderer.follow_id = None
        else:
            self.renderer.follow_id = None
        self._begin_frame()
        try:
            self._draw_screen(ui, app, name, dt)
        finally:
            self._present_frame()

    def _draw_screen(self, ui: Any, app: Any, name: str, dt: float) -> None:
        if name == "menu":
            screens.draw_menu(ui, app)
        elif name == "join":
            screens.draw_join(ui, app, lan_mode=False)
        elif name == "lan":
            screens.draw_join(ui, app, lan_mode=True)
        elif name == "rooms":
            screens.draw_room_browser(ui, app)
        elif name == "settings":
            screens.draw_settings(ui, app)
        elif name == "training":
            screens.draw_training(ui, app)
        elif name == "howto":
            screens.draw_howto(ui, app)
        elif name == "editor":
            from .ui.editor import draw_editor
            draw_editor(ui, app)
        elif name == "credits":
            screens.draw_credits(ui, app)
        elif name == "lobby":
            screens.draw_lobby(ui, app)
        elif name == "draft":
            screens.draw_draft(ui, app)
        elif name == "game":
            screens.draw_game(ui, app, dt)
        elif name == "results":
            screens.draw_results(ui, app, dt)
        elif name == "connecting":
            screens.draw_connecting(ui, app)
        else:
            screens.draw_menu(ui, app)

    def smoke_test(self) -> None:
        """Headless render smoke test used by CI (SDL_VIDEODRIVER=dummy)."""
        from .world import World

        self.renderer.set_map(World(seed=1234).to_dict())
        self.snapshot = decode_snapshot({
            "p": "fighting", "r": 1, "t": 110.0, "rt": 300.0, "sc": [1, 0],
            "pl": [{"i": "local", "n": "Test", "tm": 0, "x": 400, "y": 400,
                    "a": 0.0, "h": 80, "mh": 100, "s": 0, "al": 1, "k": 2,
                    "d": 1, "as": 3, "dd": 245.5, "bt": 0,
                    "dc": 0, "dm": 0, "f": [], "cn": 1}],
            "b": [[1, 420, 400, 300, 0, 0, 6, "normal", 0]],
            "m": [], "o": [],
            "kf": [
                {"id": 1, "k": "Test", "v": "BOT 1", "i": "crosshair", "w": "bullet",
                 "kt": 0, "vt": 1, "t": 108.4, "r": 1},
                {"id": 2, "k": "", "v": "BOT 2", "i": "skull", "w": "zone",
                 "kt": -1, "vt": 1, "t": 109.1, "r": 1},
            ],
            "z": {"x": 960, "y": 640, "r": 300, "a": 1,
                  "s": 0, "d": 2, "t0": 105, "next": 150},
        })
        self.local_id = "local"
        self.render_snapshot = self.snapshot
        self._begin_frame()
        self.renderer.spawn_events([{"t": "hit", "x": 420, "y": 400, "d": 12}])
        self.renderer.update(0.016)
        self.renderer.draw(self.screen, self.snapshot, self.local_id, (640, 360))
        self.hud.draw(self.screen, self.snapshot, self.local_id,
                      {"ping": 12, "fps": 60, "show_fps": True,
                       "rounds": 5, "build": {"sharp_rounds": 1},
                       "scoreboard": True, "spectating": False,
                       "spectators": 2, "training": True}, 0.016)
        from .constants import GameSettings
        from .upgrades import BY_ID

        self.room = {
            "code": "SMOKE", "name": "Smoke room",
            "settings": GameSettings(mode="2v2").to_dict(),
            "phase": "lobby", "host": "local", "round": 1, "scores": [0, 0],
            "you": "local", "token": "token", "port": DEFAULT_PORT,
            "players": [
                {"id": "local", "name": "Test", "team": 0, "slot": 0,
                 "ready": True, "connected": True, "host": True},
                {"id": "p2", "name": "Bot", "team": 1, "slot": 0,
                 "ready": False, "connected": True, "host": False, "bot": True},
            ],
            "spectators": [{"id": "s1", "name": "Viewer"}],
        }
        self.draft = {"round": 2, "total": 2, "done": 0, "remaining": 24.0,
                      "cards": [u.card() for u in list(BY_ID.values())[:3]],
                      "build": {"sharp_rounds": 1}, "solo": True}
        self.room_list = [{"code": "SMOKE", "name": "Smoke room", "mode": "2v2",
                           "players": 1, "max": 4, "phase": "lobby",
                           "training": True, "spectators": 1}]
        self.scoreboard_open = True
        self.spectating = False
        for draw in (lambda: screens.draw_menu(self.ui, self),
                     lambda: screens.draw_settings(self.ui, self),
                     lambda: screens.draw_training(self.ui, self),
                     lambda: screens.draw_howto(self.ui, self),
                     lambda: screens.draw_credits(self.ui, self),
                     lambda: screens.draw_join(self.ui, self),
                     lambda: screens.draw_join(self.ui, self, lan_mode=True),
                     lambda: screens.draw_room_browser(self.ui, self),
                     lambda: screens.draw_lobby(self.ui, self),
                     lambda: screens.draw_draft(self.ui, self),
                     lambda: screens.draw_game(self.ui, self, 0.016),
                     lambda: screens.draw_results(self.ui, self, 0.016),
                     lambda: screens.draw_connecting(self.ui, self)):
            self.ui.begin([], 0.016)
            draw()
        self._present_frame()
        pygame.display.flip()

    def shutdown(self) -> None:
        try:
            self.net.disconnect()
            self.lan.stop()
            if self.host_handle:
                self.host_handle.stop()
                self.host_handle = None
        finally:
            pygame.quit()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Massacre Rush")
    parser.add_argument("--connect", default="", help="server address / invite URL")
    parser.add_argument("--lang", choices=LANGS, help="interface language")
    parser.add_argument("--smoke", action="store_true",
                        help="headless render smoke test (CI)")
    args = parser.parse_args(argv)
    if args.smoke:
        os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
        os.environ.setdefault("SDL_AUDIODRIVER", "dummy")
    app = App()
    if args.lang:
        app.config.language = args.lang
        set_language(args.lang)
        app.config.save()
    if args.smoke:
        app.smoke_test()
        app.running = False
        app.shutdown()
        print("smoke test OK")
        return
    if args.connect:
        app.connect_to(args.connect)
    app.run()


if __name__ == "__main__":
    main()
