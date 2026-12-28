"""Access to one device through the actions of the Xiaomi Miot integration.

Xiaomi Miot has actions that read any property and run any command of a device. They are
addressed to one of its entities, so the bridge looks for an entity that answers.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant, callback, split_entity_id
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr, entity_registry as er

from .const import MIOT_DOMAIN, SERVICE_CALL_ACTION, SERVICE_GET_PROPERTIES
from .definitions import SECRET, Action, Property

# Result codes of a command. 0: done, 1: accepted and still running.
_ACCEPTED = (0, 1)
# What Xiaomi Miot answers when it doesn't know the entity. Nothing was sent then.
_NOT_HANDLED = {"result": None}
# Xiaomi Miot always creates sensors, so they are the safest way to reach a device.
_PREFERRED = ("sensor", "binary_sensor")


class MiotError(HomeAssistantError):
    """Xiaomi Miot or the Xiaomi cloud didn't do what was asked."""


@callback
def async_miot_devices(hass: HomeAssistant) -> dict[str, dr.DeviceEntry]:
    """Return all devices of Xiaomi Miot by the identifier it gave them."""
    registry = dr.async_get(hass)
    return {
        identifier[1]: device
        for entry in hass.config_entries.async_entries(MIOT_DOMAIN)
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id)
        for identifier in device.identifiers
        if identifier[0] == MIOT_DOMAIN
    }


class MiotBridge:
    """One device of the Xiaomi Miot integration."""

    def __init__(self, hass: HomeAssistant, identifier: str) -> None:
        """Remember which device to talk to."""
        self.hass = hass
        self.identifier = identifier
        # The entity that answered last time.
        self._entity_id: str | None = None

    @property
    def device(self) -> dr.DeviceEntry | None:
        """The device in the registry."""
        return async_miot_devices(self.hass).get(self.identifier)

    async def async_read(self, properties: Mapping[str, Property]) -> dict[str, Any]:
        """Read values. A value that the cloud doesn't return is None."""
        response = await self._async_call(
            SERVICE_GET_PROPERTIES,
            {
                # The answer uses the same names as this mapping.
                "mapping": {
                    name: {"siid": prop.siid, "piid": prop.piid}
                    for name, prop in properties.items()
                }
            },
        )
        if error := response.get("error"):
            raise MiotError(f"Reading the lock failed: {error}")
        return {name: response.get(name) for name in properties}

    async def async_run(self, action: Action, secret: str | None = None) -> list[Any]:
        """Run a command and return its output."""
        response = await self._async_call(
            SERVICE_CALL_ACTION,
            {
                "siid": action.siid,
                "aiid": action.aiid,
                "params": [secret if param == SECRET else param for param in action.params],
            },
        )
        code = response.get("code")
        if code not in _ACCEPTED:
            # Errors end up in the log, so the message must not contain the one-time code.
            raise MiotError(f"Xiaomi refused action {action.siid}.{action.aiid} (code {code})")
        return response.get("out") or []

    async def _async_call(self, service: str, data: dict[str, Any]) -> dict[str, Any]:
        """Call Xiaomi Miot through the first entity of the device that it knows."""
        if not self.hass.services.has_service(MIOT_DOMAIN, service):
            raise MiotError("The Xiaomi Miot integration isn't loaded")

        for entity_id in self._entity_ids():
            response = await self.hass.services.async_call(
                MIOT_DOMAIN,
                service,
                {ATTR_ENTITY_ID: entity_id, **data},
                blocking=True,
                return_response=True,
            )
            if response and response != _NOT_HANDLED:
                self._entity_id = entity_id
                return dict(response)
            # This entity isn't loaded. Nothing was sent, so it is safe to ask the next one.
        raise MiotError("Xiaomi Miot has no active entity for this lock")

    @callback
    def _entity_ids(self) -> list[str]:
        """Return the entities of the device, the most promising one first."""
        if (device := self.device) is None:
            return []

        def rank(entity_id: str) -> tuple[bool, bool, str]:
            # False sorts before True: first the one that worked last time, then sensors.
            return (
                entity_id != self._entity_id,
                split_entity_id(entity_id)[0] not in _PREFERRED,
                entity_id,
            )

        return sorted(
            (
                entry.entity_id
                for entry in er.async_entries_for_device(er.async_get(self.hass), device.id)
                if entry.platform == MIOT_DOMAIN and self.hass.states.get(entry.entity_id)
            ),
            key=rank,
        )
