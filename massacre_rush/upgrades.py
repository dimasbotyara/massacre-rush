"""The roguelite upgrade catalogue and the per-player draft generator.

Design goals
------------
* **A lot of upgrades** (~90), six categories, four rarities, bilingual names
  and descriptions, Lucide icon names, stack limits.
* **A unique random choice for every player**: each draft pick is generated
  from a deterministic seed derived from ``match_seed / round / pick`` plus the
  player id, so players never share the same RNG stream.  Cards already shown
  to another player in the same pick are excluded when the pool allows it,
  recently offered cards are avoided, and maxed-out upgrades are never shown.
* **Solo bonus**: a team of one gets an extra pick on every second round
  (round 1 -> 1 pick, round 2 -> 2 picks, round 3 -> 1, ...).

Effects are declarative: ``stats`` holds additive deltas, ``mult`` holds
multipliers applied to the player's current build, and ``flags`` switches on
special behaviour in :mod:`massacre_rush.simulation`.
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from .constants import SOLO_BONUS_EVERY, GameSettings, PlayerStats

RARITIES = ("common", "rare", "epic", "legendary")
RARITY_WEIGHT = {"common": 1.0, "rare": 0.55, "epic": 0.28, "legendary": 0.11}
CATEGORIES = ("offense", "defense", "mobility", "utility", "elemental", "exotic")


def S(en: str, ru: str) -> dict[str, str]:
    return {"en": en, "ru": ru}


@dataclass(frozen=True)
class Upgrade:
    id: str
    category: str
    rarity: str
    icon: str
    name: dict[str, str]
    desc: dict[str, str]
    stats: Mapping[str, float] = field(default_factory=dict)
    mult: Mapping[str, float] = field(default_factory=dict)
    flags: tuple[str, ...] = ()
    max_stack: int = 3

    def card(self) -> dict[str, Any]:
        """JSON-ready representation sent to clients."""
        return {
            "id": self.id,
            "category": self.category,
            "rarity": self.rarity,
            "icon": self.icon,
            "name": dict(self.name),
            "desc": dict(self.desc),
            "max_stack": self.max_stack,
        }

    def apply(self, stats: PlayerStats, flags: set[str]) -> None:
        for key, delta in self.stats.items():
            if hasattr(stats, key):
                setattr(stats, key, getattr(stats, key) + delta)
        for key, factor in self.mult.items():
            if hasattr(stats, key):
                setattr(stats, key, getattr(stats, key) * factor)
        flags.update(self.flags)
        stats.clamp()


def U(
    uid: str,
    category: str,
    rarity: str,
    icon: str,
    en: str,
    ru: str,
    desc_en: str,
    desc_ru: str,
    *,
    stats: Mapping[str, float] | None = None,
    mult: Mapping[str, float] | None = None,
    flags: tuple[str, ...] = (),
    max_stack: int = 3,
) -> Upgrade:
    return Upgrade(
        id=uid, category=category, rarity=rarity, icon=icon,
        name=S(en, ru), desc=S(desc_en, desc_ru),
        stats=stats or {}, mult=mult or {}, flags=flags, max_stack=max_stack,
    )


# ---------------------------------------------------------------------------
# Offense
# ---------------------------------------------------------------------------
_OFFENSE = [
    U("sharp_rounds", "offense", "common", "crosshair", "Sharp Rounds", "Острые патроны",
      "+25% bullet damage.", "+25% урона пуль.", mult={"damage": 1.25}, max_stack=5),
    U("hollow_points", "offense", "common", "target", "Hollow Points", "Пули с полостью",
      "+5 damage, +15% bullet size.", "+5 урона, +15% размер пули.",
      stats={"damage": 5, "bullet_size": 0.15}, max_stack=4),
    U("rapid_fire", "offense", "common", "zap", "Rapid Fire", "Скорострельность",
      "+30% fire rate, -8% damage.", "+30% скорострельности, -8% урона.",
      mult={"fire_rate": 1.30, "damage": 0.92}, max_stack=4),
    U("long_barrel", "offense", "common", "arrow-right", "Long Barrel", "Длинный ствол",
      "+25% bullet speed and range.", "+25% скорости и дальности пуль.",
      mult={"bullet_speed": 1.25, "bullet_range": 1.25}, max_stack=3),
    U("twin_shot", "offense", "rare", "swords", "Twin Shot", "Двойной выстрел",
      "+1 projectile per shot.", "+1 снаряд за выстрел.",
      stats={"projectiles": 1, "spread": 0.015}, max_stack=3),
    U("deadeye", "offense", "rare", "target", "Deadeye", "Меткий глаз",
      "+12% crit chance, +0.25 crit damage.", "+12% шанса крита, +0.25 к урону крита.",
      stats={"crit_chance": 0.12, "crit_mult": 0.25}, max_stack=4),
    U("sniper", "offense", "rare", "crosshair", "Sniper Scope", "Снайперский прицел",
      "+35% damage, +45% bullet speed, -20% fire rate.",
      "+35% урона, +45% скорости пуль, -20% скорострельности.",
      mult={"damage": 1.35, "bullet_speed": 1.45, "fire_rate": 0.80}, max_stack=2),
    U("minigun", "offense", "rare", "activity", "Minigun", "Миниган",
      "+70% fire rate, -22% damage, wider spread.",
      "+70% скорострельности, -22% урона, больше разброс.",
      mult={"fire_rate": 1.70, "damage": 0.78}, stats={"spread": 0.04}, max_stack=2),
    U("big_iron", "offense", "rare", "package", "Big Iron", "Большой калибр",
      "+8 damage, +30% bullet size.", "+8 урона, +30% к размеру пули.",
      stats={"damage": 8, "bullet_size": 0.30}, max_stack=3),
    U("armor_piercer", "offense", "common", "swords", "Armor Piercer", "Бронебойные",
      "+1 pierce: bullets pass through one extra enemy.",
      "+1 пробитие: пуля проходит ещё через одного врага.",
      stats={"pierce": 1}, max_stack=3),
    U("combo_strikes", "offense", "rare", "activity", "Combo Strikes", "Комбо-удары",
      "Consecutive hits on the same target add +1.5 damage each (up to +15).",
      "Серия попаданий по одной цели даёт +1.5 урона за попадание (до +15).",
      stats={"combo": 1.5}, max_stack=3),
    U("overclocked_core", "offense", "rare", "gauge", "Overclocked Core", "Разогнанное ядро",
      "+18% fire rate, +8% damage.", "+18% скорострельности, +8% урона.",
      mult={"fire_rate": 1.18, "damage": 1.08}, max_stack=3),
    U("shotgun", "offense", "epic", "swords", "Scattergun", "Дробовик",
      "+3 projectiles, +35% spread, -30% damage per pellet.",
      "+3 снаряда, +35% разброса, -30% урона за дробину.",
      stats={"projectiles": 3, "spread": 0.055}, mult={"damage": 0.70}, max_stack=2),
    U("triple_shot", "offense", "epic", "swords", "Triple Volley", "Тройной залп",
      "+2 projectiles, -18% damage.", "+2 снаряда, -18% урона.",
      stats={"projectiles": 2}, mult={"damage": 0.82}, max_stack=2),
    U("executioner", "offense", "epic", "skull", "Executioner", "Палач",
      "+45% damage to enemies below 35% health.", "+45% урона по врагам ниже 35% здоровья.",
      flags=("executioner",), max_stack=1),
    U("echo_chamber", "offense", "epic", "radio", "Echo Chamber", "Камера эха",
      "30% chance to fire a second, delayed shot.", "30% шанс на второй выстрел с задержкой.",
      flags=("echo",), max_stack=1),
    U("headhunter", "offense", "rare", "target", "Headhunter", "Охотник за головами",
      "+0.6 crit damage multiplier.", "+0.6 к множителю критического урона.",
      stats={"crit_mult": 0.6}, max_stack=3),
    U("berserk", "offense", "epic", "flame", "Berserk", "Берсерк",
      "Up to +55% damage the lower your health.", "До +55% урона, чем меньше здоровья.",
      flags=("berserk",), max_stack=1),
    U("glass_cannon", "offense", "legendary", "skull", "Glass Cannon", "Стеклянная пушка",
      "+70% damage, but take 35% more damage.", "+70% урона, но получаете на 35% больше урона.",
      mult={"damage": 1.70, "damage_taken": 1.35}, max_stack=1),
    U("chaos_engine", "offense", "legendary", "sparkles", "Chaos Engine", "Двигатель хаоса",
      "Echo shots AND bullets split on walls.", "Эхо-выстрелы И пули делятся о стены.",
      flags=("echo", "split"), max_stack=1),
]

# ---------------------------------------------------------------------------
# Defense
# ---------------------------------------------------------------------------
_DEFENSE = [
    U("plate_armor", "defense", "common", "shield", "Plate Armor", "Латная броня",
      "-2.5 damage from every hit.", "-2.5 урона от каждого попадания.",
      stats={"armor": 2.5}, max_stack=4),
    U("vital_organs", "defense", "common", "heart", "Vital Organs", "Крепкие органы",
      "+30 max health (and heal 30).", "+30 макс. здоровья (и лечит на 30).",
      stats={"max_hp": 30}, max_stack=5),
    U("regeneration", "defense", "common", "heart-pulse", "Regeneration", "Регенерация",
      "+1.6 HP per second.", "+1.6 HP в секунду.", stats={"regen": 1.6}, max_stack=4),
    U("energy_shield", "defense", "rare", "shield-plus", "Energy Shield", "Энергощит",
      "+25 shield that regenerates at 4/s.", "+25 щита, восстанавливается 4/с.",
      stats={"shield": 25, "shield_regen": 4}, max_stack=3),
    U("thick_skin", "defense", "rare", "heart", "Thick Skin", "Толстая шкура",
      "+55 max health.", "+55 макс. здоровья.", stats={"max_hp": 55}, max_stack=3),
    U("thorns", "defense", "rare", "shield", "Thorns", "Шипы",
      "Attackers take 8 damage when they hit you.", "Атакующий получает 8 урона, попадая по вам.",
      stats={"thorns": 8}, max_stack=3),
    U("damage_control", "defense", "rare", "shield", "Damage Control", "Контроль урона",
      "Take 12% less damage.", "Получаете на 12% меньше урона.",
      mult={"damage_taken": 0.88}, max_stack=3),
    U("reinforced_plates", "defense", "rare", "shield", "Reinforced Plates", "Усиленные плиты",
      "+4 armor, -8% move speed.", "+4 брони, -8% скорости движения.",
      stats={"armor": 4}, mult={"speed": 0.92}, max_stack=2),
    U("field_medic", "defense", "common", "heart-pulse", "Field Medic", "Полевой медик",
      "+30% healing, +1 HP/s regen.", "+30% лечения, +1 HP/с регенерации.",
      stats={"healing": 0.30, "regen": 1.0}, max_stack=3),
    U("zone_walker", "defense", "rare", "wind", "Zone Walker", "Ходячий по зоне",
      "-25% dead zone damage.", "-25% урона от мёртвой зоны.",
      stats={"zone_resist": 0.25}, max_stack=3),
    U("last_stand", "defense", "epic", "shield", "Last Stand", "Последний рубеж",
      "Take 25% less damage below 30% health.", "На 25% меньше урона при здоровье ниже 30%.",
      flags=("last_stand",), max_stack=1),
    U("overheal", "defense", "epic", "heart-pulse", "Overheal", "Избыточное лечение",
      "Healing above max HP becomes shield.", "Лечение сверх макс. ХП превращается в щит.",
      flags=("overheal",), stats={"shield": 15}, max_stack=1),
    U("barrier_protocol", "defense", "epic", "shield-plus", "Barrier Protocol", "Протокол «Барьер»",
      "+45 shield, +3 shield regen.", "+45 щита, +3 к регенерации щита.",
      stats={"shield": 45, "shield_regen": 3}, max_stack=2),
    U("second_wind", "defense", "legendary", "sparkles", "Second Wind", "Второе дыхание",
      "Revive once per round with 40% health.", "Один раз за раунд возродитесь с 40% здоровья.",
      flags=("second_wind",), max_stack=1),
    U("bulwark_of_steel", "defense", "legendary", "shield", "Bulwark of Steel", "Стальной бастион",
      "+6 armor, +40 max HP, -15% speed.", "+6 брони, +40 макс. ХП, -15% скорости.",
      stats={"armor": 6, "max_hp": 40}, mult={"speed": 0.85}, max_stack=1),
]

# ---------------------------------------------------------------------------
# Mobility
# ---------------------------------------------------------------------------
_MOBILITY = [
    U("swift_boots", "mobility", "common", "footprints", "Swift Boots", "Быстрые сапоги",
      "+12% movement speed.", "+12% скорости движения.",
      mult={"speed": 1.12}, max_stack=4),
    U("wind_runner", "mobility", "common", "wind", "Wind Runner", "Бегущий с ветром",
      "+9% speed, -10% dash cooldown.", "+9% скорости, -10% перезарядки рывка.",
      mult={"speed": 1.09, "dash_cd": 0.90}, max_stack=4),
    U("quick_dash", "mobility", "common", "gauge", "Quick Dash", "Быстрый рывок",
      "-22% dash cooldown.", "-22% перезарядки рывка.",
      mult={"dash_cd": 0.78}, max_stack=3),
    U("long_dash", "mobility", "common", "arrow-right", "Long Dash", "Длинный рывок",
      "+30% dash distance.", "+30% дальности рывка.",
      mult={"dash_power": 1.30}, max_stack=3),
    U("sprinter", "mobility", "rare", "footprints", "Sprinter", "Спринтер",
      "+22% movement speed.", "+22% скорости движения.",
      mult={"speed": 1.22}, max_stack=2),
    U("featherfall", "mobility", "rare", "wind", "Featherfall", "Пёрышко",
      "+8% chance to dodge a bullet.", "+8% шанс увернуться от пули.",
      stats={"dodge": 0.08}, max_stack=3),
    U("dash_blast", "mobility", "rare", "bomb", "Dash Blast", "Ударный рывок",
      "Dashing damages nearby enemies for 14.", "Рывок наносит 14 урона врагам рядом.",
      flags=("dash_blast",), max_stack=2),
    U("mine_layer", "mobility", "rare", "bomb", "Mine Layer", "Минёр",
      "Drop an explosive mine whenever you dash.", "Рывок оставляет за собой мину.",
      flags=("mines",), max_stack=2),
    U("blink_step", "mobility", "epic", "sparkles", "Blink Step", "Шаг-блинк",
      "-0.8s dash cooldown, +18% dash distance.", "-0.8с перезарядки рывка, +18% дальности.",
      stats={"dash_cd": -0.8}, mult={"dash_power": 1.18}, max_stack=2),
    U("phase_dash", "mobility", "epic", "ghost", "Phase Dash", "Фазовый рывок",
      "Dash through walls and become invulnerable while dashing.",
      "Рывок сквозь стены и неуязвимость во время рывка.",
      flags=("ghost_dash",), max_stack=1),
    U("adrenaline", "mobility", "epic", "activity", "Adrenaline", "Адреналин",
      "+40% speed while below 40% health.", "+40% скорости при здоровье ниже 40%.",
      flags=("adrenaline",), max_stack=1),
    U("light_frame", "mobility", "rare", "wind", "Light Frame", "Лёгкий каркас",
      "+18% speed, -15 max health.", "+18% скорости, -15 макс. здоровья.",
      mult={"speed": 1.18}, stats={"max_hp": -15}, max_stack=2),
    U("momentum", "mobility", "common", "wind", "Momentum", "Инерция",
      "+45 knockback on your bullets.", "+45 отбрасывания от ваших пуль.",
      stats={"knockback": 45}, max_stack=3),
]

# ---------------------------------------------------------------------------
# Utility
# ---------------------------------------------------------------------------
_UTILITY = [
    U("lucky_clover", "utility", "common", "star", "Lucky Clover", "Клевер удачи",
      "Rare cards appear more often.", "Редкие карты выпадают чаще.",
      stats={"luck": 1}, max_stack=4),
    U("scavenger", "utility", "common", "package", "Scavenger", "Мусорщик",
      "+80 pickup radius for health orbs.", "+80 радиуса подбора орбов здоровья.",
      stats={"pickup_radius": 80}, max_stack=3),
    U("scope", "utility", "common", "eye", "Stabiliser", "Стабилизатор",
      "+25% range, -30% spread.", "+25% дальности, -30% разброса.",
      mult={"bullet_range": 1.25, "spread": 0.70}, max_stack=3),
    U("ricochet", "utility", "rare", "rotate-ccw", "Ricochet", "Рикошет",
      "Bullets bounce off 2 extra walls.", "Пули отскакивают от 2 дополнительных стен.",
      stats={"bounce": 2}, max_stack=2),
    U("field_repair", "utility", "rare", "wrench", "Field Repair", "Полевой ремонт",
      "+2 HP/s regen, +2 shield/s regen.", "+2 HP/с и +2 щита/с регенерации.",
      stats={"regen": 2, "shield_regen": 2}, max_stack=3),
    U("heal_on_kill", "utility", "rare", "heart", "Fresh Blood", "Свежая кровь",
      "Heal 18 HP for every kill.", "Восстанавливайте 18 ХП за каждое убийство.",
      flags=("heal_on_kill",), max_stack=2),
    U("magnet_hands", "utility", "rare", "package", "Magnet Hands", "Магнитные руки",
      "+60 pickup radius, +15% healing.", "+60 радиуса подбора, +15% лечения.",
      stats={"pickup_radius": 60, "healing": 0.15}, max_stack=2),
    U("splitter", "utility", "rare", "sparkles", "Splitter", "Расщепитель",
      "Bullets split in two when they hit a wall.", "Пули делятся надвое при попадании в стену.",
      flags=("split",), max_stack=1),
    U("boomerang", "utility", "epic", "rotate-ccw", "Boomerang", "Бумеранг",
      "Bullets turn around mid-flight and can hit twice.",
      "Пули разворачиваются на полпути и могут попасть дважды.",
      flags=("boomerang",), max_stack=1),
    U("homing_missiles", "utility", "epic", "target", "Homing Missiles", "Самонаводящиеся",
      "Your bullets gently steer towards enemies.", "Ваши пули слегка наводятся на врагов.",
      flags=("homing",), max_stack=1),
    U("chain_lightning", "utility", "epic", "zap", "Chain Lightning", "Цепная молния",
      "Hits arc to a second nearby enemy for 8.", "Попадание бьёт второго врага рядом на 8 урона.",
      flags=("chain",), max_stack=2),
    U("orbital_drone", "utility", "epic", "orbit", "Orbital Drone", "Орбитальный дрон",
      "A drone auto-fires at the nearest enemy.", "Дрон автоматически стреляет по ближайшему врагу.",
      flags=("orbital",), max_stack=2),
    U("sentry_aura", "utility", "epic", "radio", "Sentry Aura", "Аура часового",
      "Burn nearby enemies for 10 damage per second.",
      "Аура наносит 10 урона/с врагам рядом.",
      flags=("aura",), max_stack=2),
    U("team_medic", "utility", "epic", "heart-pulse", "Team Medic", "Командный медик",
      "Your kills heal teammates for 12 HP.", "Ваши убийства лечат союзников на 12 ХП.",
      flags=("team_heal",), max_stack=1),
    U("fortune_favors", "utility", "epic", "star", "Fortune Favors", "Фортуна благоволит",
      "+2 luck: much better upgrade cards.", "+2 удачи: заметно лучшие карты улучшений.",
      stats={"luck": 2}, max_stack=2),
    U("extra_draft", "utility", "legendary", "sparkles", "Extra Draft", "Дополнительный драфт",
      "+1 upgrade pick every round.", "+1 выбор улучшения каждый раунд.",
      stats={"extra_picks": 1}, max_stack=2),
    U("singularity", "utility", "legendary", "orbit", "Singularity", "Сингулярность",
      "Orbital drone AND a damaging aura.", "Орбитальный дрон И урон по ауре.",
      flags=("orbital", "aura"), max_stack=1),
]

# ---------------------------------------------------------------------------
# Elemental
# ---------------------------------------------------------------------------
_ELEMENTAL = [
    U("incendiary", "elemental", "common", "flame", "Incendiary Rounds", "Зажигательные",
      "Hits burn for 4 damage per second.", "Попадания поджигают на 4 урона/с.",
      stats={"burn": 4}, max_stack=3),
    U("cryo_rounds", "elemental", "common", "snowflake", "Cryo Rounds", "Крио-патроны",
      "Hits slow enemies by 20% for 1.5s.", "Попадания замедляют врагов на 20% на 1.5с.",
      stats={"slow": 0.20}, max_stack=3),
    U("toxic_tips", "elemental", "common", "skull", "Toxic Tips", "Ядовитые наконечники",
      "Hits poison for 5 damage per second.", "Попадания отравляют на 5 урона/с.",
      stats={"poison_dot": 5}, max_stack=3),
    U("napalm", "elemental", "rare", "flame", "Napalm", "Напалм",
      "Burn for +7/s and +20% blast radius.", "Горение +7/с и +20% радиуса взрыва.",
      stats={"burn": 7, "area": 0.20}, max_stack=2),
    U("deep_freeze", "elemental", "epic", "snowflake", "Deep Freeze", "Глубокая заморозка",
      "+35% slow and +5% dodge.", "+35% замедления и +5% уклонения.",
      stats={"slow": 0.35, "dodge": 0.05}, max_stack=1),
    U("plague", "elemental", "epic", "skull", "Plague", "Чума",
      "Poison for +8/s and +15% area.", "Яд +8/с и +15% к радиусу.",
      stats={"poison_dot": 8, "area": 0.15}, max_stack=1),
    U("explosive_rounds", "elemental", "epic", "bomb", "Explosive Rounds", "Разрывные патроны",
      "Bullets explode for area damage on impact.", "Пули взрываются, нанося урон по площади.",
      flags=("explosive",), stats={"area": 0.2}, max_stack=1),
    U("shockwave", "elemental", "rare", "activity", "Shockwave", "Ударная волна",
      "+90 knockback and small explosions.", "+90 к отбрасыванию и небольшие взрывы.",
      flags=("explosive",), stats={"knockback": 90}, max_stack=1),
    U("static_field", "elemental", "rare", "zap", "Static Field", "Статическое поле",
      "Deal 7 damage back when you are hit nearby.", "Наносите 7 урона в ответ при попадании рядом.",
      flags=("static",), max_stack=2),
    U("burning_aura", "elemental", "epic", "flame", "Burning Aura", "Огненная аура",
      "Aura damage plus +4 burn on your bullets.", "Аура урона и +4 к горению ваших пуль.",
      flags=("aura",), stats={"burn": 4}, max_stack=1),
    U("frost_nova", "elemental", "epic", "snowflake", "Frost Nova", "Морозная волна",
      "Dash blast plus +20% slow on hits.", "Ударный рывок и +20% замедления от попаданий.",
      flags=("dash_blast",), stats={"slow": 0.20}, max_stack=1),
    U("thunder_clap", "elemental", "epic", "zap", "Thunder Clap", "Громовой удар",
      "Chain lightning and +50 knockback.", "Цепная молния и +50 к отбрасыванию.",
      flags=("chain",), stats={"knockback": 50}, max_stack=1),
    U("lava_trail", "elemental", "rare", "flame", "Lava Trail", "Лавовый след",
      "Dashing drops mines; +3 burn.", "Рывок оставляет мины; +3 к горению.",
      flags=("mines",), stats={"burn": 3}, max_stack=1),
    U("elemental_overload", "elemental", "legendary", "sparkles", "Elemental Overload",
      "Стихийная перегрузка",
      "+4 burn, +20% slow, +5 poison, +20% area.",
      "+4 горения, +20% замедления, +5 яда, +20% радиуса.",
      stats={"burn": 4, "slow": 0.20, "poison_dot": 5, "area": 0.20}, max_stack=1),
]

# ---------------------------------------------------------------------------
# Exotic
# ---------------------------------------------------------------------------
_EXOTIC = [
    U("vampire_fangs", "exotic", "epic", "heart", "Vampire Fangs", "Клыки вампира",
      "Heal for 15% of the damage you deal.", "Лечитесь на 15% от нанесённого урона.",
      stats={"lifesteal": 0.15}, max_stack=2),
    U("blood_pact", "exotic", "legendary", "heart-pulse", "Blood Pact", "Кровавый договор",
      "+25% lifesteal, -20 max health.", "+25% вампиризма, -20 макс. здоровья.",
      stats={"lifesteal": 0.25, "max_hp": -20}, max_stack=1),
    U("revenge", "exotic", "epic", "skull", "Revenge", "Месть",
      "Explode for 35 damage when you die.", "Взрыв на 35 урона при вашей смерти.",
      flags=("revenge",), max_stack=1),
    U("ghost_protocol", "exotic", "legendary", "ghost", "Ghost Protocol", "Протокол «Призрак»",
      "Phase through walls on dash and +10% dodge.",
      "Фазовый рывок сквозь стены и +10% уклонения.",
      flags=("ghost_dash",), stats={"dodge": 0.10}, max_stack=1),
    U("glass_shard", "exotic", "rare", "sparkles", "Glass Shard", "Стеклянный осколок",
      "+15% crit chance, take 10% more damage.", "+15% шанса крита, +10% получаемого урона.",
      stats={"crit_chance": 0.15}, mult={"damage_taken": 1.10}, max_stack=2),
    U("vampiric_aura", "exotic", "epic", "heart-pulse", "Vampiric Aura", "Вампирическая аура",
      "Your aura heals you for 35% of its damage.", "Аура лечит вас на 35% от своего урона.",
      flags=("vampiric_aura", "aura"), max_stack=1),
    U("one_trick", "exotic", "rare", "star", "One Trick", "Один трюк",
      "+0.8 crit damage, -18% fire rate.", "+0.8 к крит-урону, -18% скорострельности.",
      stats={"crit_mult": 0.8}, mult={"fire_rate": 0.82}, max_stack=2),
    U("zone_surfer", "exotic", "epic", "wind", "Zone Surfer", "Сёрфер зоны",
      "-40% zone damage and +2 HP/s regen.", "-40% урона от зоны и +2 HP/с регенерации.",
      stats={"zone_resist": 0.40, "regen": 2}, max_stack=1),
    U("critical_overload", "exotic", "legendary", "zap", "Critical Overload", "Критическая перегрузка",
      "+20% crit chance and +0.7 crit damage.", "+20% шанса крита и +0.7 к урону крита.",
      stats={"crit_chance": 0.20, "crit_mult": 0.7}, max_stack=1),
    U("doom_clock", "exotic", "legendary", "timer", "Doom Clock", "Часы рока",
      "+35% damage, +25% max HP, but -12% speed.",
      "+35% урона, +25% макс. ХП, но -12% скорости.",
      mult={"damage": 1.35, "max_hp": 1.25, "speed": 0.88}, max_stack=1),
    U("phoenix_protocol", "exotic", "legendary", "flame", "Phoenix Protocol", "Протокол «Феникс»",
      "Second Wind plus a fiery explosion on death.",
      "Второе дыхание и огненный взрыв при смерти.",
      flags=("second_wind", "revenge"), max_stack=1),
    U("hoarder", "exotic", "epic", "package", "Hoarder", "Собиратель",
      "+1 luck, +40 max HP, +50 pickup radius.",
      "+1 удачи, +40 макс. ХП, +50 радиуса подбора.",
      stats={"luck": 1, "max_hp": 40, "pickup_radius": 50}, max_stack=2),
]

UPGRADES: tuple[Upgrade, ...] = tuple(
    _OFFENSE + _DEFENSE + _MOBILITY + _UTILITY + _ELEMENTAL + _EXOTIC
)
BY_ID: dict[str, Upgrade] = {u.id: u for u in UPGRADES}


def get_upgrade(upgrade_id: str) -> Upgrade | None:
    return BY_ID.get(upgrade_id)


def starting_build() -> tuple[PlayerStats, set[str]]:
    stats = PlayerStats()
    return stats, set()


def apply_upgrade(build: dict[str, int], stats: PlayerStats, flags: set[str], upgrade_id: str) -> bool:
    """Apply an upgrade to a player's build.  Returns False if invalid/maxed."""
    upgrade = BY_ID.get(upgrade_id)
    if upgrade is None:
        return False
    level = build.get(upgrade_id, 0)
    if level >= upgrade.max_stack:
        return False
    build[upgrade_id] = level + 1
    upgrade.apply(stats, flags)
    return True


def picks_for_round(settings: GameSettings, round_no: int, team_size: int,
                    stats: PlayerStats | None = None) -> int:
    """Number of sequential 3-card picks a player makes before *round_no*.

    Solo players (a team of one) get +1 on every second round: 1, 2, 1, 2...
    """
    picks = 1
    if settings.solo_bonus and team_size == 1 and round_no > 0 \
            and round_no % SOLO_BONUS_EVERY == 0:
        picks += 1
    if stats is not None:
        picks += stats.extra_picks
    return max(1, picks)


def _stable_hash(value: str) -> int:
    return int.from_bytes(hashlib.sha256(value.encode("utf-8")).digest()[:8], "big")


def _weighted_sample(rng: random.Random, pool: list[Upgrade], count: int,
                     luck: float) -> list[Upgrade]:
    chosen: list[Upgrade] = []
    available = list(pool)
    for _ in range(count):
        if not available:
            break
        weights = []
        for upgrade in available:
            weight = RARITY_WEIGHT[upgrade.rarity]
            if upgrade.rarity != "common":
                weight *= 1.0 + min(3.0, luck * 0.22)
            weights.append(weight)
        pick = rng.choices(available, weights=weights, k=1)[0]
        chosen.append(pick)
        available.remove(pick)
    return chosen


def build_offers(
    player_ids: Iterable[str],
    round_no: int,
    pick_index: int,
    match_seed: int,
    choices: int,
    builds: Mapping[str, Mapping[str, int]] | None = None,
    luck: Mapping[str, float] | None = None,
    history: Mapping[str, set[str]] | None = None,
    exclude: set[str] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Generate a *different* random set of cards for every player.

    ``builds`` maps player id -> ``{upgrade_id: level}`` (maxed cards removed),
    ``luck`` maps player id -> luck stat, ``history`` maps player id -> ids that
    were offered in recent picks.  The result is deterministic for identical
    inputs, which makes network replays and unit tests reliable.
    """
    builds = builds or {}
    luck = luck or {}
    history = history or {}
    count = max(2, min(6, int(choices)))
    players = sorted(str(pid) for pid in player_ids)
    seed = _stable_hash(f"{match_seed}:{round_no}:{pick_index}")
    offers: dict[str, list[dict[str, Any]]] = {}
    used_this_pick: set[str] = set() if exclude is None else exclude

    for pid in players:
        rng = random.Random(seed ^ _stable_hash(pid))
        build = builds.get(pid, {})
        recent = history.get(pid, set())
        eligible = [
            u for u in UPGRADES
            if build.get(u.id, 0) < u.max_stack and u.id not in recent
        ]
        unique = [u for u in eligible if u.id not in used_this_pick]
        # Relax constraints only if the pool is too small for a full hand.
        if len(unique) < count:
            unique = [u for u in UPGRADES
                      if build.get(u.id, 0) < u.max_stack and u.id not in used_this_pick]
        if len(unique) < count:
            unique = [u for u in UPGRADES if u.id not in used_this_pick]
        if len(unique) < count:
            unique = list(UPGRADES)
        cards = _weighted_sample(rng, unique, count, float(luck.get(pid, 0.0)))
        used_this_pick.update(card.id for card in cards)
        offers[pid] = [card.card() for card in cards]
    return offers


def catalog_summary() -> dict[str, int]:
    result = {"total": len(UPGRADES)}
    for category in CATEGORIES:
        result[category] = sum(1 for u in UPGRADES if u.category == category)
    for rarity in RARITIES:
        result[rarity] = sum(1 for u in UPGRADES if u.rarity == rarity)
    return result
