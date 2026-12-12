"""Localisation completeness (including all 90+ upgrade cards)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from massacre_rush import i18n
from massacre_rush.i18n import (
    DIFFICULTY_LABELS,
    LANGS,
    STRINGS,
    format_time,
    localised,
    placeholders,
    set_language,
    t,
)
from massacre_rush.upgrades import CATEGORIES, RARITIES, UPGRADES


def test_every_ui_string_has_both_languages_and_matching_placeholders() -> None:
    assert len(STRINGS) > 140
    for key, entry in STRINGS.items():
        assert set(entry) == set(LANGS), f"{key} missing a language"
        for lang in LANGS:
            assert entry[lang].strip(), f"{key}.{lang} is empty"
        assert placeholders(entry["en"]) == placeholders(entry["ru"]), \
            f"{key}: placeholders differ"


def test_every_upgrade_is_bilingual() -> None:
    for upgrade in UPGRADES:
        for field_name in ("name", "desc"):
            entry = getattr(upgrade, field_name)
            assert set(entry) == set(LANGS), f"{upgrade.id}.{field_name}"
            assert all(entry[lang].strip() for lang in LANGS)
            assert placeholders(entry["en"]) == placeholders(entry["ru"])


def test_translation_and_formatting() -> None:
    set_language("en")
    assert t("menu.quick") == "HOST A GAME"
    assert t("lobby.slots", used=1, total=4) == "1 / 4 players"
    set_language("ru")
    assert t("menu.quick") == "СОЗДАТЬ ИГРУ"
    assert t("draft.round", round=3) == "Раунд 3"
    assert t("unknown.key") == "unknown.key"
    assert t("menu.quick", lang="en") == "HOST A GAME"
    set_language("en")


def test_language_notification_formats_the_language_name() -> None:
    """Regression: ``lang`` is reserved for the t() language selector, so the
    substituted name must travel under a different placeholder."""
    set_language("en")
    message = t("notify.language", name="Русский")
    assert "{" not in message and "}" not in message
    assert message == "Language: Русский"
    set_language("ru")
    assert t("notify.language", name="English") == "Язык: English"
    set_language("en")


def test_bad_language_falls_back() -> None:
    set_language("xx")
    assert i18n.get_language() == "en"
    assert t("common.back") == "Back"


def test_every_referenced_key_exists() -> None:
    """Static references plus the dynamic families used by screens/server."""
    root = Path(__file__).resolve().parents[1] / "massacre_rush"
    referenced: set[str] = set()
    for path in root.rglob("*.py"):
        source = path.read_text(encoding="utf-8")
        referenced |= set(re.findall(r'(?<![\w.])t\(\s*["\']([a-zA-Z0-9_.]+)["\']', source))
        referenced |= set(re.findall(r'_label\(\s*["\']([a-zA-Z0-9_.]+)["\']', source))
        referenced |= set(re.findall(r'["\']((?:notify|error)\.[a-z_]+)["\']', source))
    referenced |= {f"category.{name}" for name in CATEGORIES}
    referenced |= {f"rarity.{name}" for name in RARITIES}
    referenced |= {"menu.quick_hint", "menu.join_hint", "menu.lan_hint",
                   "menu.training_hint", "game.score_a", "game.score_b",
                   "result.reason_elimination", "result.reason_timeout",
                   "result.reason_health"}
    missing = sorted(key for key in referenced if key not in STRINGS)
    assert not missing, f"missing localisation keys: {missing}"


def test_extra_content_labels_are_bilingual() -> None:
    for table in (DIFFICULTY_LABELS,):
        for name, entry in table.items():
            assert name
            assert set(entry) == set(LANGS)
            assert all(entry[lang].strip() for lang in LANGS)


def test_localised_and_time() -> None:
    assert localised({"en": "Hi", "ru": "Привет"}, "ru") == "Привет"
    assert localised("plain") == "plain"
    assert format_time(0) == "0:00"
    assert format_time(105) == "1:45"
    assert format_time(230) == "3:50"
    assert format_time(-12) == "0:00"


@pytest.mark.parametrize("lang", LANGS)
def test_language_switch_is_global(lang: str) -> None:
    set_language(lang)
    assert t("common.back") == STRINGS["common.back"][lang]
    set_language("en")
