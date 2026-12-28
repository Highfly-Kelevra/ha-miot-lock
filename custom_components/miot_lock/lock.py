"""The lock entity."""

from __future__ import annotations

from typing import Any

from homeassistant.components.lock import LockEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_ALLOW_UNLOCK, DOMAIN
from .coordinator import MiotLockConfigEntry, MiotLockCoordinator

# The coordinator makes sure that a lock gets one command at a time.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: MiotLockConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the lock."""
    async_add_entities([MiotLock(entry)])


class MiotLock(CoordinatorEntity[MiotLockCoordinator], LockEntity):
    """A Xiaomi lock, shown on the device that Xiaomi Miot already created."""

    # Without a name of its own, the entity is called like the device.
    _attr_has_entity_name = True
    _attr_name = None

    def __init__(self, entry: MiotLockConfigEntry) -> None:
        """Attach the entity to the device."""
        super().__init__(entry.runtime_data)
        self._attr_unique_id = entry.unique_id
        self._allow_unlock = entry.options.get(CONF_ALLOW_UNLOCK, False)
        # Joins the existing device instead of creating a second one for the same lock.
        self.device_entry = self.coordinator.bridge.device

    @property
    def is_locked(self) -> bool | None:
        """Whether the bolt is out."""
        return self.coordinator.data.locked

    @property
    def is_locking(self) -> bool:
        """Whether the bolt is on its way out."""
        return self.coordinator.moving_to is True

    @property
    def is_unlocking(self) -> bool:
        """Whether the bolt is on its way in."""
        return self.coordinator.moving_to is False

    async def async_lock(self, **kwargs: Any) -> None:
        """Lock the door."""
        await self.coordinator.async_move(locked=True)

    async def async_unlock(self, **kwargs: Any) -> None:
        """Unlock the door, if that is allowed."""
        if self.coordinator.definition.unlock is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unlock_unsupported"
            )
        if not self._allow_unlock:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unlock_not_allowed"
            )
        await self.coordinator.async_move(locked=False)
