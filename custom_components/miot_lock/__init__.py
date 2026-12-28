"""MIoT Lock: Xiaomi door locks as real lock entities.

The Xiaomi Miot integration owns the account, the connection to the cloud and the device.
This integration adds what is missing there: a lock entity that handles the one-time codes
and never turns the key twice.

config_flow.py   setup and options in the user interface
lock.py          the lock entity
coordinator.py   polls the lock and moves the bolt safely
bridge.py        reads values and runs commands through Xiaomi Miot
definitions.py   loads the YAML files in locks/, one per lock model
diagnostics.py   data for bug reports
"""

from __future__ import annotations

from homeassistant.const import CONF_MODEL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryError

from .bridge import MiotBridge
from .const import CONF_IDENTIFIER, DOMAIN
from .coordinator import MiotLockConfigEntry, MiotLockCoordinator
from .definitions import load_definitions

PLATFORMS = [Platform.LOCK]


async def async_setup_entry(hass: HomeAssistant, entry: MiotLockConfigEntry) -> bool:
    """Set up one lock."""
    # Reading the YAML files would block the event loop, so it happens in the executor.
    definitions = await hass.async_add_executor_job(load_definitions, hass.config.path(DOMAIN))
    model = entry.data[CONF_MODEL]
    if (definition := definitions.get(model)) is None:
        # The user has probably removed their own YAML file. Trying again wouldn't help.
        raise ConfigEntryError(
            translation_domain=DOMAIN,
            translation_key="model_missing",
            translation_placeholders={"model": model},
        )

    bridge = MiotBridge(hass, entry.data[CONF_IDENTIFIER])
    coordinator = MiotLockCoordinator(hass, entry, definition, bridge)
    # If Xiaomi Miot isn't ready yet, this makes Home Assistant repeat the setup later.
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MiotLockConfigEntry) -> bool:
    """Unload one lock."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
