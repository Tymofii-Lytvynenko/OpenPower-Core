"""Adapter for the explicitly supported strategic pregame compatibility path.

The legacy marker retains its existing data contract; independent modules keep
their own SessionSetup and profile checkpoints.
"""

from src.client.services.campaign_selection import filter_playable_countries
from src.client.ui.panels.shared.panel_data import resolve_country_name
from src.shared.ui_sdk import Snapshot


class LegacySessionSetup:
    """Present legacy countries and existing saves through the common setup UI."""

    start_label = "Start Freeplay"
    new_game_toggle = None

    @staticmethod
    def choices(preview: Snapshot) -> tuple[tuple[str, str], ...]:
        countries = preview.tables.get("countries")
        if countries is None or "id" not in countries.columns:
            return ()
        tags = filter_playable_countries(countries).sort("id")["id"]
        return tuple(
            (tag, f"{tag} - {resolve_country_name(preview, tag)}")
            for raw_tag in tags
            if (tag := str(raw_tag or "").strip().upper())
        )

    @staticmethod
    def has_scenarios(preview: Snapshot | None) -> bool:
        scenarios = (
            preview.tables.get("campaign_scenarios") if preview is not None else None
        )
        return bool(
            scenarios is not None
            and "id" in scenarios.columns
            and any(
                row.get("id") and bool(row.get("enabled", True))
                for row in scenarios.to_dicts()
            )
        )
