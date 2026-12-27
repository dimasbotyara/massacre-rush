"""Two-language localisation (English / Russian).

All UI text lives here as ``{"en": ..., "ru": ...}`` pairs; upgrade names and
descriptions carry their own pairs in :mod:`massacre_rush.upgrades`.  Every
placeholder used in an English string must also be present in the Russian one
— this is enforced by ``tests/test_i18n.py``.
"""

from __future__ import annotations

import string
from typing import Any

LANGS = ("en", "ru")
LANG_NAMES = {"en": "English", "ru": "Русский"}


def S(en: str, ru: str) -> dict[str, str]:
    return {"en": en, "ru": ru}


# Extra content labels are kept as explicit bilingual pairs (rather than
# dynamic t() keys) so the static localisation test can reason about them.
DIFFICULTY_LABELS = {
    "easy": S("Easy", "Легко"),
    "normal": S("Normal", "Нормально"),
    "hard": S("Hard", "Сложно"),
}


STRINGS: dict[str, dict[str, str]] = {
    # -- common ------------------------------------------------------------
    "app.title": S("MASSACRE RUSH", "МАССАКР РАШ"),
    "app.subtitle": S("round-based roguelite arena", "раундовый рогалик-арена"),
    "common.back": S("Back", "Назад"),
    "common.next": S("Next", "Далее"),
    "common.cancel": S("Cancel", "Отмена"),
    "common.confirm": S("Confirm", "Подтвердить"),
    "common.apply": S("Apply", "Применить"),
    "common.save": S("Save", "Сохранить"),
    "common.yes": S("Yes", "Да"),
    "common.no": S("No", "Нет"),
    "common.on": S("ON", "ВКЛ"),
    "common.off": S("OFF", "ВЫКЛ"),
    "common.copy": S("Copy", "Копировать"),
    "common.copied": S("Copied!", "Скопировано!"),
    "common.close": S("Close", "Закрыть"),
    "common.players": S("Players", "Игроки"),
    "common.team": S("Team", "Команда"),
    "common.round": S("Round", "Раунд"),
    "common.score": S("Score", "Счёт"),
    "common.you": S("YOU", "ВЫ"),
    "common.host": S("HOST", "ХОСТ"),
    "common.ready": S("READY", "ГОТОВ"),
    "common.not_ready": S("not ready", "не готов"),
    "common.waiting": S("Waiting...", "Ожидание..."),
    "common.loading": S("Loading...", "Загрузка..."),
    "common.connecting": S("Connecting...", "Подключение..."),
    "common.disconnected": S("Disconnected", "Отключён"),
    "common.reconnecting": S("Reconnecting...", "Переподключение..."),
    "common.error": S("Error", "Ошибка"),
    "common.wins": S("WINS", "ПОБЕДА"),
    "common.draw": S("DRAW", "НИЧЬЯ"),
    "common.health": S("Health", "Здоровье"),
    "common.time": S("Time", "Время"),
    "common.ping": S("Ping", "Пинг"),
    "common.seconds": S("sec", "сек"),
    "common.language": S("Language", "Язык"),
    "common.searching": S("Searching for games...", "Поиск игр..."),
    "common.empty": S("—", "—"),
    "common.solo": S("SOLO", "СОЛО"),
    "common.bonus": S("BONUS", "БОНУС"),
    "common.pick": S("PICK", "ВЫБОР"),
    "common.press_esc": S("Esc — back", "Esc — назад"),
    "common.of": S("{a} / {b}", "{a} / {b}"),
    "rarity.common": S("COMMON", "ОБЫЧНОЕ"),
    "rarity.rare": S("RARE", "РЕДКОЕ"),
    "rarity.epic": S("EPIC", "ЭПИЧЕСКОЕ"),
    "rarity.legendary": S("LEGENDARY", "ЛЕГЕНДАРНОЕ"),
    "category.offense": S("Offense", "Атака"),
    "category.defense": S("Defense", "Защита"),
    "category.mobility": S("Mobility", "Мобильность"),
    "category.utility": S("Utility", "Утилиты"),
    "category.elemental": S("Elements", "Стихии"),
    "category.exotic": S("Exotic", "Экзотика"),

    # -- main menu ---------------------------------------------------------
    "menu.quick": S("HOST A GAME", "СОЗДАТЬ ИГРУ"),
    "menu.quick_hint": S("start a local server and open a lobby", "запустить сервер и открыть лобби"),
    "menu.join": S("JOIN BY ADDRESS", "ПОДКЛЮЧИТЬСЯ"),
    "menu.join_hint": S("connect to an IP / room code", "подключиться по IP / коду комнаты"),
    "menu.lan": S("LAN GAMES", "ИГРЫ В СЕТИ"),
    "menu.lan_hint": S("auto-discover servers nearby", "автопоиск серверов рядом"),
    "menu.training": S("TRAINING", "ТРЕНИРОВКА"),
    "menu.training_hint": S("warm up against server-side bots", "размяться против ботов"),
    "menu.settings": S("SETTINGS", "НАСТРОЙКИ"),
    "menu.howto": S("HOW TO PLAY", "КАК ИГРАТЬ"),
    "menu.editor": S("MAP EDITOR", "РЕДАКТОР КАРТ"),
    "menu.editor_hint": S("paint your own maps and play them in a lobby",
                          "нарисуй свою карту и играй на ней в лобби"),
    "menu.quit": S("QUIT", "ВЫХОД"),
    "menu.tagline": S("pick upgrades. survive the zone. win the round.",
                      "выбирай улучшения. переживи зону. выиграй раунд."),
    "menu.footer": S("pygame + socketio  •  1v1 / 1v2 / 2v2  •  LAN",
                     "pygame + socketio  •  1v1 / 1v2 / 2v2  •  LAN"),
    "menu.built_with": S("Built with Kenney art, Lucide icons & pixel fonts",
                         "Ассеты Kenney, иконки Lucide, пиксельные шрифты"),

    # -- join / LAN --------------------------------------------------------
    "join.title": S("JOIN A GAME", "ПОДКЛЮЧЕНИЕ К ИГРЕ"),
    "join.address": S("Server address or invite link", "Адрес сервера или ссылка"),
    "join.connect": S("CONNECT", "ПОДКЛЮЧИТЬСЯ"),
    "join.recent": S("Recent servers", "Недавние серверы"),
    "join.lan": S("Games on your local network", "Игры в локальной сети"),
    "join.refresh": S("REFRESH", "ОБНОВИТЬ"),
    "join.no_lan": S("No games found yet. Ask the host to start a server.",
                     "Игры не найдены. Попросите хоста запустить сервер."),
    "join.hint": S("Tip: 192.168.1.10:8765 or http://host:8765/ROOMCODE",
                   "Совет: 192.168.1.10:8765 или http://host:8765/ROOMCODE"),
    "join.room_code": S("Room code", "Код комнаты"),
    "join.searching": S("Scanning LAN...", "Сканируем сеть..."),
    "join.spectate": S("WATCH", "СМОТРЕТЬ"),

    # -- lobby -------------------------------------------------------------
    "lobby.title": S("LOBBY", "ЛОББИ"),
    "lobby.create_room": S("CREATE ROOM", "СОЗДАТЬ КОМНАТУ"),
    "lobby.code": S("CODE", "КОД"),
    "lobby.room_name": S("Room name", "Название комнаты"),
    "lobby.settings": S("MATCH SETTINGS", "НАСТРОЙКИ МАТЧА"),
    "lobby.start": S("START MATCH", "НАЧАТЬ МАТЧ"),
    "lobby.leave": S("LEAVE", "ВЫЙТИ"),
    "lobby.ready": S("READY", "ГОТОВ"),
    "lobby.unready": S("NOT READY", "НЕ ГОТОВ"),
    "lobby.waiting_host": S("Waiting for the host to start...", "Ждём запуск от хоста..."),
    "lobby.slots": S("{used} / {total} players", "{used} / {total} игроков"),
    "lobby.team_a": S("TEAM ALPHA", "КОМАНДА АЛЬФА"),
    "lobby.team_b": S("TEAM BRAVO", "КОМАНДА БРАВО"),
    "lobby.empty_slot": S("empty slot", "свободный слот"),
    "lobby.copy_code": S("COPY CODE", "КОД"),
    "lobby.copy_invite": S("COPY INVITE", "ССЫЛКА"),
    "lobby.need_players": S("Need {n} more player(s)", "Нужно ещё {n} игрок(ов)"),
    "lobby.all_ready": S("Everyone is ready!", "Все готовы!"),
    "lobby.settings_hint": S("Only the host can change these", "Их может менять только хост"),
    "lobby.reconnected": S("Reconnected to the room", "Переподключение к комнате"),
    "lobby.switch_team": S("switch team", "сменить команду"),
    "lobby.slot_disconnected": S("reconnecting...", "переподключается..."),
    "lobby.bot": S("BOT", "БОТ"),
    "lobby.spectators": S("{n} watching", "{n} смотрят"),
    "lobby.mode_desc": S("{a} vs {b}", "{a} против {b}"),
    "setting.mode": S("Mode", "Режим"),
    "setting.rounds": S("Rounds", "Раунды"),
    "setting.round_time": S("Round limit", "Лимит раунда"),
    "setting.upgrade_choices": S("Cards per pick", "Карт на выбор"),
    "setting.zone_enabled": S("Safe zone", "Безопасная зона"),
    "setting.zone_start": S("Zone starts at", "Зона начинается"),
    "setting.zone_speed": S("Zone speed", "Скорость зоны"),
    "setting.friendly_fire": S("Friendly fire", "Огонь по своим"),
    "setting.solo_bonus": S("Solo bonus", "Бонус соло"),
    "setting.draft_time": S("Draft timer", "Таймер выбора"),
    "setting.map": S("Map", "Карта"),
    "setting.map_fixed": S("Hand-built", "Ручная"),
    "setting.map_random": S("Random", "Случайная"),
    "setting.map_custom": S("Custom seed", "Свой сид"),
    "setting.map_file": S("My map", "Моя карта"),
    "setting.map_name_hint": S("map name from the editor",
                               "название карты из редактора"),
    "setting.map_warn": S("MAPS ARE VERY RANDOM!",
                          "КАРТЫ ОЧЕНЬ СЛУЧАЙНЫЕ!"),
    "setting.map_seed_hint": S("empty = random or any text",
                               "пусто = случайно"),
    "setting.map_seed": S("Seed", "Сид"),
    "setting.private": S("Private room", "Приватная комната"),
    "setting.random": S("random", "случайно"),

    # -- training / spectating ---------------------------------------------
    "training.title": S("TRAINING", "ТРЕНИРОВКА"),
    "training.subtitle": S("Practice against server-side bots",
                           "Практика против серверных ботов"),
    "training.short": S("BOTS", "БОТЫ"),
    "training.mode": S("Mode", "Режим"),
    "training.team": S("Your team", "Твоя команда"),
    "training.rounds": S("Rounds", "Раунды"),
    "training.difficulty": S("Bot difficulty", "Сложность ботов"),
    "training.zone": S("Safe zone", "Безопасная зона"),
    "training.start": S("START TRAINING", "НАЧАТЬ ТРЕНИРОВКУ"),
    "training.hint": S("Bots are simulated by the server and use the same rules as players.",
                       "Боты просчитываются сервером и играют по тем же правилам, что и игроки."),

    # -- draft -------------------------------------------------------------
    "draft.title": S("CHOOSE AN UPGRADE", "ВЫБЕРИ УЛУЧШЕНИЕ"),
    "draft.round": S("Round {round}", "Раунд {round}"),
    "draft.pick_of": S("Pick {a} of {b}", "Выбор {a} из {b}"),
    "draft.instruction": S("Click a card or press 1 / 2 / 3", "Кликни по карте или нажми 1 / 2 / 3"),
    "draft.waiting": S("Waiting for other players...", "Ждём остальных игроков..."),
    "draft.time_left": S("{n}s to decide", "{n}с на решение"),
    "draft.solo_bonus": S("SOLO BONUS: +1 extra pick this round!",
                          "БОНУС СОЛО: +1 дополнительный выбор в этом раунде!"),
    "draft.owned": S("Your build", "Твоя сборка"),
    "draft.selected": S("Selected!", "Выбрано!"),
    "draft.auto_picked": S("Auto-picked (afk)", "Автовыбор (AFK)"),
    "draft.stack": S("lvl {n}", "ур. {n}"),
    "draft.maxed": S("MAX", "МАКС"),

    # -- in-game HUD -------------------------------------------------------
    "game.round": S("ROUND {round}/{total}", "РАУНД {round}/{total}"),
    "game.time_left": S("{time}", "{time}"),
    "game.zone_in": S("ZONE IN {time}", "ЗОНА ЧЕРЕЗ {time}"),
    "game.zone_active": S("SAFE ZONE ACTIVE", "БЕЗОПАСНАЯ ЗОНА АКТИВНА"),
    "game.zone_damage": S("{dps} HP/s", "{dps} HP/с"),
    "game.zone_outside": S("outside: {dps} HP/s", "вне зоны: {dps} HP/с"),
    "game.zone_shrinking": S("ZONE SHRINKING \u2014 GET INSIDE!", "ЗОНА СУЖАЕТСЯ \u2014 БЕГИ ВНУТРЬ!"),
    "game.zone_next": S("Zone shrinks in {time}", "Зона сузится через {time}"),
    "game.zone_final": S("FINAL ZONE", "ФИНАЛЬНАЯ ЗОНА"),
    "game.zone_escalates": S("DANGER: damage escalating!", "ОПАСНО: урон растёт!"),
    "game.zone_full": S("THE WHOLE ARENA IS DEADLY", "ВСЯ АРЕНА СМЕРТЕЛЬНА"),
    "game.you_died": S("YOU ARE DEAD", "ВЫ МЕРТВЫ"),
    "game.spectating": S("spectating...", "наблюдение..."),
    "game.dash": S("DASH", "РЫВОК"),
    "game.dash_ready": S("READY", "ГОТОВ"),
    "game.hp": S("HP", "ХП"),
    "game.shield": S("SH", "ЩИТ"),
    "game.score_a": S("ALPHA", "АЛЬФА"),
    "game.score_b": S("BRAVO", "БРАВО"),
    "game.fps": S("{n} FPS", "{n} FPS"),
    "game.paused": S("PAUSED", "ПАУЗА"),
    "game.resume": S("RESUME", "ПРОДОЛЖИТЬ"),
    "game.quit_to_menu": S("LEAVE MATCH", "ПОКИНУТЬ МАТЧ"),
    "game.waiting_picks": S("Waiting for upgrades...", "Ждём выбор улучшений..."),
    "game.controls_hint": S("WASD move  •  MOUSE aim  •  LMB shoot  •  SPACE dash",
                            "WASD движение  •  МЫШЬ прицел  •  ЛКМ стрельба  •  ПРОБЕЛ рывок"),
    "game.health_decider": S("Time! Comparing team health...", "Время! Сравниваем здоровье команд..."),
    "game.team_health": S("avg HP", "ср. ХП"),
    "game.scoreboard": S("SCOREBOARD", "ТАБЛИЦА"),
    "game.player": S("PLAYER", "ИГРОК"),
    "game.kills": S("K", "У"),
    "game.deaths": S("D", "С"),
    "game.assists": S("A", "П"),
    "game.damage": S("DMG", "УРОН"),
    "game.bot": S("BOT", "БОТ"),
    "game.tab_hint": S("hold TAB", "удерживай TAB"),
    "game.feed_zone": S("ZONE", "ЗОНА"),
    "game.training": S("TRAINING", "ТРЕНИРОВКА"),
    "game.spectators": S("{n} watching", "{n} смотрят"),
    "game.spectating_target": S("Watching {name}", "Наблюдаем за {name}"),
    "game.spectator_hint": S("Q / E — switch player", "Q / E — сменить игрока"),

    # -- results -----------------------------------------------------------
    "result.round_winner": S("{team} WINS THE ROUND", "{team} ВЫИГРЫВАЕТ РАУНД"),
    "result.round_draw": S("ROUND DRAW", "НИЧЬЯ В РАУНДЕ"),
    "result.match_winner": S("{team} WINS THE MATCH!", "{team} ПОБЕЖДАЕТ В МАТЧЕ!"),
    "result.match_draw": S("MATCH DRAW", "НИЧЬЯ В МАТЧЕ"),
    "result.next_round": S("Next round in {n}s", "Следующий раунд через {n}с"),
    "result.final_in": S("Final results in {n}s", "Итоги матча через {n}с"),
    "result.rematch": S("REMATCH", "РЕВАНШ"),
    "result.back_to_lobby": S("BACK TO LOBBY", "В ЛОББИ"),
    "result.reason_elimination": S("Enemy team eliminated", "Команда противника уничтожена"),
    "result.reason_eliminated_us": S("Your team was eliminated",
                                     "Ваша команда уничтожена"),
    "result.reason_team_wiped": S("Team {team} eliminated",
                                  "Команда {team} уничтожена"),
    "result.reason_both_wiped": S("Both teams eliminated",
                                  "Обе команды уничтожены"),
    "result.reason_timeout": S("Round time limit — decided by health",
                               "Лимит раунда — решило здоровье"),
    "result.reason_health": S("Team average HP: {a} vs {b}", "Среднее ХП команд: {a} vs {b}"),
    "result.score": S("SCORE  {a} : {b}", "СЧЁТ  {a} : {b}"),
    "result.rounds_left": S("{n} round(s) played", "Сыграно раундов: {n}"),

    # -- settings ----------------------------------------------------------
    "settings.title": S("SETTINGS", "НАСТРОЙКИ"),
    "settings.player_name": S("Player name", "Имя игрока"),
    "settings.resolution": S("Resolution", "Разрешение"),
    "settings.fullscreen": S("Fullscreen", "Полный экран"),
    "settings.ui_scale": S("UI scale", "Масштаб UI"),
    "settings.sfx": S("SFX volume", "Громкость эффектов"),
    "settings.music": S("Music volume", "Громкость музыки"),
    "settings.fps": S("Show FPS", "Показывать FPS"),
    "settings.damage_numbers": S("Damage numbers", "Цифры урона"),
    "settings.shake": S("Screen shake", "Тряска экрана"),
    "settings.crosshair": S("Crosshair", "Прицел"),
    "settings.config_path": S("Config: {path}", "Конфиг: {path}"),
    "settings.reset": S("RESET DEFAULTS", "СБРОСИТЬ"),
    "settings.hint": S("Changes are saved automatically", "Изменения сохраняются автоматически"),
    "settings.saved": S("Saved to your config folder", "Сохранено в папке конфига"),

    # -- how to play -------------------------------------------------------
    "howto.title": S("HOW TO PLAY", "КАК ИГРАТЬ"),
    "howto.rounds": S("A match is played over several rounds. Win a round by eliminating the other team.",
                      "Матч состоит из раундов. Победи в раунде, уничтожив команду противника."),
    "howto.upgrades": S("Before every round you draft an upgrade from three random cards. Builds persist between rounds.",
                        "Перед каждым раундом выбирай улучшение из трёх случайных карт. Сборка сохраняется между раундами."),
    "howto.solo": S("Playing solo against a duo? On every second round you get an extra draft pick.",
                    "Играешь соло против двоих? Каждый второй раунд ты получаешь дополнительный выбор."),
    "howto.zone": S("If a round drags on, a safe zone appears at 1:45. It waits, then shrinks toward a new smaller circle, again and again, until a tiny final circle remains.",
                    "Если раунд затянется, в 1:45 появится безопасная зона. Она подождёт, сожмётся к новому меньшему кругу, и так несколько раз, пока не останется крошечная финальная зона."),
    "howto.zone_damage": S("Outside the circle you take 2 \u2192 5 \u2192 10 \u2192 16 \u2192 25 \u2192 40 HP/s. The dashed white circle shows where the zone is heading \u2014 rotate early!",
                    "Вне круга получаешь 2 \u2192 5 \u2192 10 \u2192 16 \u2192 25 \u2192 40 HP/с. Пунктирный белый круг показывает, куда зона сдвинется, \u2014 поворачивайся заранее!"),
    "howto.controls": S("CONTROLS", "УПРАВЛЕНИЕ"),
    "howto.move": S("Move", "Движение"),
    "howto.aim": S("Aim", "Прицел"),
    "howto.shoot": S("Shoot (hold)", "Стрельба (удерживать)"),
    "howto.dash": S("Dash", "Рывок"),
    "howto.net": S("NETWORK", "СЕТЬ"),
    "howto.net_text": S("Host a game on your LAN, share the room code, or find servers automatically. Disconnect? Just reconnect — your slot and build are kept for 3 minutes.",
                        "Создай игру в локальной сети, поделись кодом комнаты или найди серверы автоматически. Отключился? Просто переподключись — слот и сборка сохранятся 3 минуты."),
    "howto.wasd": S("W A S D", "W A S D"),
    "howto.mouse": S("MOUSE", "МЫШЬ"),
    "howto.lmb": S("LEFT MOUSE", "ЛЕВАЯ КНОПКА"),
    "howto.space": S("SPACE", "ПРОБЕЛ"),
    "howto.scoreboard": S("Scoreboard", "Таблица"),
    "howto.tab": S("TAB", "TAB"),
    "howto.spectate": S("Switch spectator camera", "Сменить камеру"),
    "howto.qe": S("Q / E", "Q / E"),

    # -- errors / notifications --------------------------------------------
    "error.room_full": S("That room is full", "Комната заполнена"),
    "error.room_not_found": S("Room not found", "Комната не найдена"),
    "error.not_host": S("Only the host can do that", "Это может только хост"),
    "error.invalid_settings": S("Invalid game settings", "Некорректные настройки игры"),
    "error.bad_code": S("Invalid room code", "Неверный код комнаты"),
    "error.game_started": S("The match has already started", "Матч уже начался"),
    "error.name_taken": S("That name is already taken", "Это имя уже занято"),
    "error.server_unreachable": S("Cannot reach the server", "Сервер недоступен"),
    "error.connection_lost": S("Connection lost — trying to reconnect", "Соединение потеряно — переподключаемся"),
    "error.generic": S("Something went wrong", "Что-то пошло не так"),
    "error.need_players": S("Fill both teams before starting", "Заполните обе команды"),
    "error.not_ready": S("Not everyone is ready", "Не все игроки готовы"),
    "error.map_not_found": S("Map not found on the host computer",
                             "Карта не найдена на компьютере хоста"),
    "error.invalid_pick": S("That upgrade was not offered", "Это улучшение не предлагалось"),
    "error.spectators_full": S("Spectator seats are full", "Места зрителей заняты"),
    "notify.connected": S("Connected to server", "Подключено к серверу"),
    "notify.reconnected": S("Welcome back — slot restored", "С возвращением — слот восстановлен"),
    "notify.player_joined": S("{name} joined", "{name} присоединился"),
    "notify.player_left": S("{name} left", "{name} вышел"),
    "notify.settings_updated": S("Match settings updated", "Настройки матча обновлены"),
    "notify.game_starting": S("Match starting!", "Матч начинается!"),
    "notify.room_created": S("Room {code} created", "Комната {code} создана"),
    "notify.round_started": S("Round {n} — fight!", "Раунд {n} — погнали!"),
    "notify.spectating": S("{name} is watching", "{name} наблюдает"),
    "notify.language": S("Language: {name}", "Язык: {name}"),

    # -- map editor ----------------------------------------------------------
    "editor.title": S("MAP EDITOR", "РЕДАКТОР КАРТ"),
    "editor.name_hint": S("map name", "название карты"),
    "editor.new": S("New", "Новая"),
    "editor.save": S("Save", "Сохранить"),
    "editor.load": S("Load", "Загрузить"),
    "editor.new_map": S("New blank map", "Новая пустая карта"),
    "editor.saved": S("Map saved!", "Карта сохранена!"),
    "editor.saved_to": S("Saved to {path}", "Сохранено: {path}"),
    "editor.maps_folder": S("Your maps: {path}", "Твои карты: {path}"),
    "editor.loaded": S("Map loaded", "Карта загружена"),
    "editor.deleted": S("Map deleted", "Карта удалена"),
    "editor.layer_floor": S("Floor", "Пол"),
    "editor.layer_object": S("Objects", "Объекты"),
    "editor.layer_spawn": S("Spawns", "Спавны"),
    "editor.spawn_a": S("Team A spawn", "Спавн Альфа"),
    "editor.spawn_b": S("Team B spawn", "Спавн Браво"),
    "editor.rotate": S("Turn {deg}", "Поворот {deg}"),
    "editor.solid": S("Solid", "Твёрдый"),
    "editor.size": S("Size", "Размер"),
    "editor.erase_hint": S("right click erases", "ПКМ стирает"),
    "editor.tool_pencil": S("Pencil", "Карандаш"),
    "editor.tool_eraser": S("Eraser", "Ластик"),
    "editor.tool_fill": S("Fill", "Заливка"),
    "editor.tool_rect": S("Rectangle", "Прямоугольник"),
    "editor.tool_picker": S("Eyedropper", "Пипетка"),
    "editor.scope_all": S("All layers", "Все слои"),
    "editor.scope_floor": S("Floor only", "Только пол"),
    "editor.scope_object": S("Objects only", "Только объекты"),
    "editor.scope_spawn": S("Spawns only", "Только спавны"),
    "editor.rect_filled": S("Filled", "С заливкой"),
    "editor.hint_pencil": S("left paints · right erases", "ЛКМ рисует · ПКМ стирает"),
    "editor.hint_eraser": S("left erases per the setting", "ЛКМ стирает по настройке"),
    "editor.hint_fill": S("left fills an area", "ЛКМ заливает область"),
    "editor.hint_rect": S("drag out a rectangle", "потяни — прямоугольник"),
    "editor.hint_picker": S("left takes the tile", "ЛКМ берёт тайл"),
    "editor.warn_connected": S("paths are not connected", "пути не соединены"),
    "editor.warn_spawns": S("spawn areas blocked", "зоны спавна перекрыты"),
    "editor.warn_spawns_missing": S("a team has no spawns",
                                    "нет спавнов у команды"),
    "editor.official": S("OFFICIAL MAPS", "ОФИЦИАЛЬНЫЕ КАРТЫ"),
    "editor.mine": S("MY MAPS", "МОИ КАРТЫ"),
    "editor.no_maps": S("No saved maps yet", "Сохранённых карт пока нет"),

    # -- credits -------------------------------------------------------------
    "menu.credits": S("CREDITS", "ТИТРЫ"),
    "credits.title": S("CREDITS", "ТИТРЫ"),
    "credits.subtitle": S("Made with free fonts, open art and open source",
                          "Сделано со свободными шрифтами, открытым артом и открытым кодом"),
    "credits.fonts": S("FONTS", "ШРИФТЫ"),
    "credits.assets": S("GAME ART", "АРТ ИГРЫ"),
    "credits.icons": S("ICONS", "ИКОНКИ"),
    "credits.tech": S("TECHNOLOGIES", "ТЕХНОЛОГИИ"),
    "credits.open": S("click a line to open the link", "нажмите на строку, чтобы открыть ссылку"),
    "credits.press2p": S("Press Start 2P — title & Cyrillic UI (OFL)", "Press Start 2P — заголовки и кириллица (OFL)"),
    "credits.dotgothic": S("Dot Gothic 16 — legacy UI font (OFL)", "Dot Gothic 16 — старый UI-шрифт (OFL)"),
    "credits.pixelify": S("Pixelify Sans — Latin UI font (OFL)", "Pixelify Sans — латинский UI-шрифт (OFL)"),
    "credits.rubik": S("Rubik Pixels — decorative font (OFL)", "Rubik Pixels — декоративный шрифт (OFL)"),
    "credits.silkscreen": S("Silkscreen — numbers (OFL)", "Silkscreen — цифры (OFL)"),
    "credits.kenney": S("Kenney — Scribble Dungeons (CC0)", "Kenney — Scribble Dungeons (CC0)"),
    "credits.lucide": S("Lucide — UI icons (ISC)", "Lucide — иконки интерфейса (ISC)"),
    "credits.python": S("Python — the language", "Python — язык"),
    "credits.pygame": S("pygame — rendering & input", "pygame — графика и ввод"),
    "credits.socketio": S("Socket.IO — realtime networking", "Socket.IO — сеть в реальном времени"),
    "credits.aiohttp": S("aiohttp — game server", "aiohttp — игровой сервер"),
}

_current_language = "en"


def set_language(lang: str) -> None:
    global _current_language
    _current_language = lang if lang in LANGS else "en"


def get_language() -> str:
    return _current_language


def t(key: str, lang: str | None = None, **kwargs: Any) -> str:
    """Translate *key* for *lang* (defaults to the global language)."""
    language = lang or _current_language
    entry = STRINGS.get(key)
    if entry is None:
        return key
    value = entry.get(language, entry.get("en", key))
    if kwargs:
        try:
            return value.format(**kwargs)
        except (KeyError, IndexError, ValueError):
            return value
    return value


def localised(entry: dict[str, str] | str, lang: str | None = None) -> str:
    """Return a ``{"en": ..., "ru": ...}`` mapping in the wanted language."""
    if isinstance(entry, str):
        return entry
    language = lang or _current_language
    return entry.get(language, entry.get("en", ""))


def placeholders(value: str) -> set[str]:
    """Names of all ``{name}`` fields in a format string."""
    return {field for _, field, _, _ in string.Formatter().parse(value) if field}


def format_time(seconds: float) -> str:
    """``105`` -> ``1:45``.  Never negative."""
    seconds = max(0, int(seconds + 0.999))
    return f"{seconds // 60}:{seconds % 60:02d}"
