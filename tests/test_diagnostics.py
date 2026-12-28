"""Diagnostics."""

from __future__ import annotations

import json

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.miot_lock.diagnostics import async_get_config_entry_diagnostics

from .conftest import IDENTIFIER, MODEL, FakeXiaomi


async def test_diagnostics(hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry) -> None:
    """They can be shared: the model is in, the identifier isn't."""
    await hass.config_entries.async_setup(entry.entry_id)
    text = json.dumps(await async_get_config_entry_diagnostics(hass, entry))
    assert MODEL in text
    assert IDENTIFIER not in text
