"""Schedule REFERENCE-style real-time autosaves through the authoritative command path."""

from __future__ import annotations

import time
from collections.abc import Callable

from src.shared.actions import ActionSaveGame, GameAction


class AutosaveScheduler:
    def __init__(
        self,
        settings_service,
        client,
        *,
        clock=time.monotonic,
        pending_timeout_seconds: float | None = None,
        make_action: Callable[[str, str], GameAction] = ActionSaveGame,
        report_error: Callable[[str], None] | None = None,
    ):
        self._make_action = make_action
        self._report_error = report_error
        self._settings_service = settings_service
        self._client = client
        self._clock = clock
        self._pending_timeout_seconds = (
            max(1.0, float(pending_timeout_seconds))
            if pending_timeout_seconds is not None
            else None
        )
        self._last_completed = clock()
        self._last_attempt: float | None = None
        self._pending_id: str | None = None
        self._pending_started_at: float | None = None

    def update(self, records, *, game_over: bool = False) -> set[str]:
        now = self._clock()
        quiet_save_results: set[str] = set()
        if self._pending_id:
            quiet_save_results.add(self._pending_id)
            self._poll_receipt(records, now)
            return quiet_save_results

        settings = getattr(self._settings_service, "settings", None)
        if settings is None:
            # Mirrors the previous disabled path: no settings means no autosave.
            return quiet_save_results
        enabled = bool(settings.autosave_enabled and not game_over)
        if (
            not enabled
            or now - self._last_completed < settings.autosave_interval_minutes * 60
        ):
            return quiet_save_results

        self._queue(settings, now)
        if self._pending_id:
            quiet_save_results.add(self._pending_id)
        return quiet_save_results

    def _poll_receipt(self, records, now: float) -> None:
        matching = next(
            (
                record
                for record in records
                if str(record.get("command_id") or "") == self._pending_id
            ),
            None,
        )
        if matching is not None:
            if self._report_error and matching.get("status") != "executed":
                self._report_error(str(matching.get("message") or "Autosave failed"))
        elif (
            self._pending_timeout_seconds is not None
            and self._pending_started_at is not None
            and now - self._pending_started_at >= self._pending_timeout_seconds
        ):
            # Recover from a lost autosave result instead of stalling forever (issue #14).
            if self._report_error:
                self._report_error("Autosave was not confirmed in time.")
        else:
            return
        self._pending_id = None
        self._pending_started_at = None
        self._last_completed = now

    def _queue(self, settings, now: float) -> None:
        name = settings.autosave_name
        if settings.autosave_incremental:
            name += f"{settings.autosave_counter:04d}"
        self._last_attempt = now
        try:
            action = self._make_action(self._client.player_id, name)
        except ValueError as error:
            self._last_completed = now
            if self._report_error:
                self._report_error(str(error))
            return
        command_id = self._client.send_action(action)
        if command_id:
            self._pending_id = str(command_id)
            self._pending_started_at = now
            if settings.autosave_incremental:
                try:
                    self._settings_service.set_autosave_counter(
                        settings.autosave_counter + 1
                    )
                except OSError as error:
                    # The server already owns this request. Keep waiting for its receipt.
                    if self._report_error is None:
                        raise
                    self._report_error(f"Could not save the autosave counter. {error}")
        else:
            # Avoid issuing a save every frame if a client cannot provide a
            # command identity for tracking the asynchronous completion.
            self._last_completed = now
            if self._report_error:
                self._report_error("Autosave request was not queued.")
