"""Upgrade catalogue integrity and the per-player random draft."""

from __future__ import annotations

from pathlib import Path

from massacre_rush.constants import GameSettings, PlayerStats
from massacre_rush.upgrades import (
    BY_ID,
    CATEGORIES,
    RARITIES,
    UPGRADES,
    apply_upgrade,
    build_offers,
    catalog_summary,
    picks_for_round,
)

ASSET_ROOT = Path(__file__).resolve().parents[1] / "assets" / "ui" / "icons"
KNOWN_FLAGS = {
    "executioner", "echo", "split", "berserk", "glass_cannon", "last_stand",
    "overheal", "dash_blast", "mines", "phase_dash", "ghost_dash",
    "adrenaline", "aura", "vampiric_aura", "heal_on_kill", "team_heal",
    "orbital", "chain", "homing", "boomerang", "explosive", "static",
    "revenge", "second_wind", "ricochet",
}


def test_catalog_is_large_and_clean() -> None:
    assert len(UPGRADES) >= 80
    assert len(BY_ID) == len(UPGRADES), "duplicate upgrade ids"
    summary = catalog_summary()
    assert summary["total"] == len(UPGRADES)
    for upgrade in UPGRADES:
        assert upgrade.category in CATEGORIES
        assert upgrade.rarity in RARITIES
        assert 1 <= upgrade.max_stack <= 6
        assert upgrade.icon
        assert (ASSET_ROOT / f"{upgrade.icon}.png").is_file(), \
            f"{upgrade.id}: missing icon {upgrade.icon}"
        assert set(upgrade.flags) <= KNOWN_FLAGS, f"{upgrade.id}: unknown flag"
        stats = PlayerStats()
        for key in list(upgrade.stats) + list(upgrade.mult):
            assert hasattr(stats, key), f"{upgrade.id}: unknown stat {key}"


def test_apply_upgrade_respects_stack_limit() -> None:
    build: dict[str, int] = {}
    stats, flags = PlayerStats(), set()
    original = stats.damage
    assert apply_upgrade(build, stats, flags, "sharp_rounds") is True
    assert stats.damage > original
    assert build["sharp_rounds"] == 1
    for _ in range(10):
        apply_upgrade(build, stats, flags, "sharp_rounds")
    assert build["sharp_rounds"] == BY_ID["sharp_rounds"].max_stack
    assert apply_upgrade(build, stats, flags, "not-a-real-upgrade") is False


def test_flag_upgrade_adds_flag_once() -> None:
    build, stats, flags = {}, PlayerStats(), set()
    apply_upgrade(build, stats, flags, "orbital_drone")
    assert "orbital" in flags
    assert stats.damage > 0


def test_solo_bonus_pattern() -> None:
    settings = GameSettings(solo_bonus=True)
    assert [picks_for_round(settings, r, 1) for r in range(1, 7)] == [1, 2, 1, 2, 1, 2]
    assert [picks_for_round(settings, r, 2) for r in range(1, 7)] == [1, 1, 1, 1, 1, 1]
    assert [picks_for_round(GameSettings(solo_bonus=False), r, 1)
            for r in range(1, 5)] == [1, 1, 1, 1]
    boosted = PlayerStats(extra_picks=1)
    assert picks_for_round(settings, 2, 1, boosted) == 3


def test_offers_are_unique_per_player_and_deterministic() -> None:
    players = ["alice", "bob", "carol", "dave"]
    kwargs = dict(round_no=2, pick_index=0, match_seed=98765, choices=3)
    first = build_offers(players, **kwargs)
    second = build_offers(players, **kwargs)
    assert first == second, "offers must be deterministic for a given seed"
    seen: set[str] = set()
    for pid in players:
        cards = first[pid]
        assert len(cards) == 3
        ids = [card["id"] for card in cards]
        assert len(set(ids)) == 3, "duplicate card in one hand"
        assert not (set(ids) & seen), "two players share a card in the same pick"
        seen.update(ids)
    different_round = build_offers(players, **{**kwargs, "round_no": 3})
    assert different_round != first


def test_offers_never_show_maxed_upgrades() -> None:
    builds = {"p1": {u.id: u.max_stack for u in UPGRADES[:20]}}
    offers = build_offers(["p1", "p2"], 1, 0, 42, 3, builds=builds)
    for card in offers["p1"]:
        assert card["id"] not in builds["p1"]


def test_luck_changes_the_offer() -> None:
    plain = build_offers(["p"], 4, 0, 555, 3)
    lucky = build_offers(["p"], 4, 0, 555, 3, luck={"p": 5.0})
    assert plain != lucky
    assert len(lucky["p"]) == 3
