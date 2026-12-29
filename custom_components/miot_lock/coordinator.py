"""Polling and the safe way to move the bolt."""

from __future__ import annotations

import asyncio
from contextlib import suppress
from datetime import timedelta
from time import monotonic

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .bridge import MiotBridge, MiotError
from .const import DEFAULT_SCAN_INTERVAL, DOMAIN, LOGGER
from .definitions import Action, LockDefinition, LockState

type MiotLockConfigEntry = ConfigEntry[MiotLockCoordinator]

ATTEMPTS = 3
# Seconds between two looks at the lock while it moves, and before a new attempt.
CHECK_INTERVAL = 2.0
# Seconds. The motor needs a few of them, then the lock has to report to the cloud.
CONFIRM_TIMEOUT = 30.0


class MiotLockCoordinator(DataUpdateCoordinator[LockState]):
    """Knows the state of one lock and moves its bolt."""

    config_entry: MiotLockConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: MiotLockConfigEntry,
        definition: LockDefinition,
        bridge: MiotBridge,
    ) -> None:
        """Set up polling."""
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=entry.title,
            update_interval=timedelta(
                seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
            ),
            always_update=False,
        )
        self.definition = definition
        self.bridge = bridge
        # True while locking, False while unlocking, None while nothing moves.
        self.moving_to: bool | None = None
        # A second command waits here until the first one is done.
        self._one_at_a_time = asyncio.Lock()

    async def _async_update_data(self) -> LockState:
        """Ask the cloud what the lock last reported."""
        try:
            raw = await self.bridge.async_read(self.definition.properties)
        except HomeAssistantError as err:
            raise UpdateFailed(str(err)) from err
        return self.definition.parse(raw)

    async def async_move(self, *, locked: bool) -> None:
        """Lock or unlock, and return once the lock confirms it.

        These locks turn the key. Unlocking twice pulls the latch and the door springs
        open; locking twice turns the key a second time. So no command goes out unless
        the lock has just reported that it is in the other position.
        """
        async with self._one_at_a_time:
            # Somebody may have used the key or the app since the last poll.
            state = await self._async_look()
            if state.locked is None:
                raise self._error("state_unknown")
            if state.locked is locked:
                LOGGER.debug("%s is already in the requested position", self.name)
                return
            if locked and state.door_open:
                # The bolt would hit the frame.
                raise self._error("door_open")

            action = self.definition.lock if locked else self.definition.unlock
            # The entity never asks a lock to unlock that can't do it remotely.
            assert action is not None
            self._show_moving(locked)
            try:
                await self._async_move_and_confirm(action, locked)
            finally:
                self._show_moving(None)

    async def _async_move_and_confirm(self, action: Action, locked: bool) -> None:
        """Send the command. Repeat it only if it failed and nothing moved."""
        for attempt in range(1, ATTEMPTS + 1):
            sent = False
            try:
                code = await self._async_get_code()
                sent = True
                await self.bridge.async_run(action, code)
            except MiotError as err:
                # An error doesn't prove that nothing happens: the answer can get lost on the
                # way back. So the motor gets as much time as after an accepted command.
                moved = await self._async_wait_for(locked, CONFIRM_TIMEOUT if sent else 0)
                if moved:
                    return
                if moved is None or attempt == ATTEMPTS:
                    # Without knowing the position, another attempt could turn the key twice.
                    raise
                LOGGER.debug("%s: attempt %s failed: %s", self.name, attempt, err)
                continue
            if await self._async_wait_for(locked, timeout=CONFIRM_TIMEOUT):
                return
            # Accepted but not confirmed: the command may still be on its way, so the user
            # has to look at the door. Sending it again could turn the key twice.
            raise self._error("not_confirmed")

    async def _async_get_code(self) -> str | None:
        """Get a fresh one-time code if the lock wants one with each command."""
        if (source := self.definition.secret) is None:
            return None
        output = await self.bridge.async_run(source)
        if len(output) <= self.definition.secret_index or not (
            code := output[self.definition.secret_index]
        ):
            raise MiotError("The lock didn't hand out a one-time code")
        return code

    async def _async_wait_for(self, locked: bool, timeout: float) -> bool | None:
        """Watch the lock until it reports the position or the time is up.

        True means that it got there, False that it still reports the old position, and
        None that it doesn't answer.
        """
        deadline = monotonic() + timeout
        while True:
            await asyncio.sleep(CHECK_INTERVAL)
            position: bool | None = None
            # One failed read isn't the end, the next one may work.
            with suppress(HomeAssistantError):
                position = (await self._async_look()).locked
            if position is locked:
                return True
            if monotonic() >= deadline:
                return None if position is None else False

    async def _async_look(self) -> LockState:
        """Read the lock now instead of waiting for the next poll."""
        await self.async_refresh()
        if not self.last_update_success:
            raise self._error("unreachable")
        return self.data

    def _show_moving(self, locked: bool | None) -> None:
        """Let the entity show that the bolt is moving, or that it has stopped."""
        self.moving_to = locked
        self.async_update_listeners()

    def _error(self, key: str) -> HomeAssistantError:
        """Build an error with a translated message that names the lock."""
        return HomeAssistantError(
            translation_domain=DOMAIN,
            translation_key=key,
            translation_placeholders={"name": self.name},
        )
