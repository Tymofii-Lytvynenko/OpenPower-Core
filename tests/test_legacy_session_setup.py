"""Legacy startup adapts the preview without replacing strategic gameplay contracts."""

from types import SimpleNamespace

import polars as pl

from src.client.services.legacy_session_setup import LegacySessionSetup


def test_preview_uses_only_playable_countries_and_actual_scenarios():
    preview = SimpleNamespace(
        globals={},
        tables={
            "countries": pl.DataFrame(
                {
                    "id": ["USA", "ATA", "UKR"],
                    "is_playable": [True, False, True],
                }
            ),
            "campaign_scenarios": pl.DataFrame(
                {"id": ["disabled", "available"], "enabled": [False, True]}
            ),
        },
    )
    choices = LegacySessionSetup.choices(preview)
    if tuple(tag for tag, _ in choices) != ("UKR", "USA"):
        raise AssertionError("The legacy session screen must use playable preview data")
    if not LegacySessionSetup.has_scenarios(preview):
        raise AssertionError("The enabled scenario setup must remain available")


def test_empty_or_disabled_preview_has_no_scenarios():
    disabled = SimpleNamespace(
        tables={
            "campaign_scenarios": pl.DataFrame(
                {"id": ["disabled"], "enabled": [False]}
            ),
        }
    )
    if LegacySessionSetup.choices(disabled) or LegacySessionSetup.has_scenarios(
        disabled
    ):
        raise AssertionError("Absent data cannot advertise unavailable capabilities")
    if LegacySessionSetup.has_scenarios(None):
        raise AssertionError("No preview cannot advertise scenarios")
