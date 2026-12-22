"""Diagnostics for the Liebherr LocalAPI integration."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from .coordinator import LiebherrConfigEntry

TO_REDACT = {"serialNo", "serviceNo", "ident"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LiebherrConfigEntry
) -> dict[str, Any]:
    """Raw LocalAPI documents plus the routes this firmware serves.

    When setup failed, whatever was read before the error; when the entry is not
    loaded at all, only its state.
    """
    diagnostics: dict[str, Any] = {"entry_state": entry.state.value}
    coordinator = getattr(entry, "runtime_data", None)
    if coordinator is None:
        return diagnostics
    error = coordinator.last_exception
    return diagnostics | {
        # Connection errors name the host
        "last_error": str(error).replace(entry.data[CONF_HOST], REDACTED)
        if error
        else None,
        "info": async_redact_data(coordinator.info, TO_REDACT),
        "zone_info": coordinator.zone_info,
        "routes": sorted(f"{method} /{path}" for method, path in coordinator.routes),
        "state": asdict(coordinator.data) if coordinator.data else None,
    }
