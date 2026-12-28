"""Diagnostics for bug reports. Contains no codes and nothing that identifies the lock."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.core import HomeAssistant

from .coordinator import MiotLockConfigEntry


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: MiotLockConfigEntry
) -> dict[str, Any]:
    """Return what helps to find a problem."""
    coordinator = entry.runtime_data
    definition = asdict(coordinator.definition)
    return {
        "definition": {
            # JSON has no sets.
            key: sorted(value) if isinstance(value, frozenset) else value
            for key, value in definition.items()
        },
        "options": dict(entry.options),
        "state": asdict(coordinator.data),
        "last_update_success": coordinator.last_update_success,
    }
