"""Legacy startup adapts the preview without replacing strategic gameplay contracts."""

from types import SimpleNamespace

import polars as pl

from src.client.services.legacy_session_setup import LegacySessionSetup


def test_preview_uses_only_playable_countries_even_with_scenarios():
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


def test_empty_preview_has_no_playable_countries():
    preview = SimpleNamespace(tables={})
    if LegacySessionSetup.choices(preview):
        raise AssertionError("Absent data cannot advertise playable countries")
