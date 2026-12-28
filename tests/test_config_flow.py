"""Setup and options."""

from __future__ import annotations

from pathlib import Path

import pytest
from homeassistant.config_entries import SOURCE_USER, ConfigEntryState
from homeassistant.const import CONF_MODEL, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.miot_lock.const import CONF_ALLOW_UNLOCK, CONF_IDENTIFIER, DOMAIN

from .conftest import IDENTIFIER, LOCK, MODEL, FakeXiaomi


async def start(hass: HomeAssistant):
    """Open the dialog."""
    return await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})


async def test_add_a_lock(hass: HomeAssistant, xiaomi: FakeXiaomi, device: dr.DeviceEntry) -> None:
    """The lock is found by itself, and unlocking is off unless chosen."""
    result = await start(hass)
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_IDENTIFIER: IDENTIFIER, CONF_ALLOW_UNLOCK: False}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Front door"
    assert result["data"] == {CONF_IDENTIFIER: IDENTIFIER, CONF_MODEL: MODEL}
    assert result["options"] == {CONF_ALLOW_UNLOCK: False}
    assert hass.states.get(LOCK)


async def test_xiaomi_miot_missing(hass: HomeAssistant) -> None:
    """Say what is needed first."""
    assert (await start(hass))["reason"] == "xiaomi_miot_missing"


async def test_already_configured(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Each lock can be added once."""
    assert (await start(hass))["reason"] == "already_configured"


@pytest.mark.parametrize(
    ("model", "reason"),
    [("loock.lock.unknown", "model_unsupported"), ("xiaomi.fan.p1", "no_lock")],
)
async def test_nothing_to_add(
    hass: HomeAssistant, device: dr.DeviceEntry, model: str, reason: str
) -> None:
    """An unsupported lock is named, so that its owner can add it."""
    dr.async_get(hass).async_update_device(device.id, model=model)
    result = await start(hass)
    assert result["reason"] == reason
    assert (model in result["description_placeholders"]["models"]) is (reason != "no_lock")


async def test_own_definition(
    hass: HomeAssistant, xiaomi: FakeXiaomi, device: dr.DeviceEntry, tmp_path: Path
) -> None:
    """A file in the miot_lock folder of the configuration is enough for a new model."""
    hass.config.config_dir = str(tmp_path)
    (tmp_path / DOMAIN).mkdir()
    (tmp_path / DOMAIN / "acme.lock.one.yaml").write_text(
        "model: acme.lock.one\n"
        "name: Acme One\n"
        "state: {siid: 19, piid: 12, locked: [0], unlocked: [1]}\n"
        "lock: {siid: 18, aiid: 3}\n",
        encoding="utf-8",
    )
    dr.async_get(hass).async_update_device(device.id, model="acme.lock.one")
    result = await start(hass)
    assert result["type"] is FlowResultType.FORM


async def test_options(hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry) -> None:
    """New options apply right away."""
    await hass.config_entries.async_setup(entry.entry_id)
    result = await hass.config_entries.options.async_init(entry.entry_id)
    result = await hass.config_entries.options.async_configure(
        result["flow_id"], {CONF_ALLOW_UNLOCK: False, CONF_SCAN_INTERVAL: 30}
    )
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.state is ConfigEntryState.LOADED
    assert entry.runtime_data.update_interval.total_seconds() == 30


async def test_definition_is_gone(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """A removed definition is an error with a name, not a crash."""
    hass.config_entries.async_update_entry(entry, data={**entry.data, CONF_MODEL: "acme.lock.gone"})
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_ERROR
