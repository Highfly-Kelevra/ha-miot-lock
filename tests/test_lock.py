"""The lock entity against a lock that behaves like the real one."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from unittest.mock import patch

import pytest
from homeassistant.components.lock import DOMAIN as LOCK_DOMAIN, LockState
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from pytest_homeassistant_custom_component.common import MockConfigEntry

from .conftest import LATCH_ONLY, LOCK, LOCKED, OPEN, SENSOR, UNLOCKED, FakeXiaomi


async def setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Set up the integration."""
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def command(hass: HomeAssistant, name: str) -> None:
    """Lock or unlock and wait for it."""
    await hass.services.async_call(LOCK_DOMAIN, name, {"entity_id": LOCK}, blocking=True)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (LOCKED, LockState.LOCKED),
        (UNLOCKED, LockState.UNLOCKED),
        (LATCH_ONLY, LockState.UNLOCKED),
        (3, STATE_UNKNOWN),
        (None, STATE_UNKNOWN),
    ],
)
async def test_state(
    hass: HomeAssistant,
    xiaomi: FakeXiaomi,
    entry: MockConfigEntry,
    raw: int | None,
    expected: str,
) -> None:
    """The state comes from the lock, and an odd value is unknown rather than guessed."""
    xiaomi.state = raw
    await setup(hass, entry)
    assert hass.states.get(LOCK).state == expected


async def test_entity_joins_the_existing_device(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry, device: dr.DeviceEntry
) -> None:
    """The lock shows up next to the sensors that Xiaomi Miot created."""
    await setup(hass, entry)
    assert er.async_get(hass).async_get(LOCK).device_id == device.id
    assert len(dr.async_get(hass).devices) == 1


async def test_lock_and_unlock(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """Both commands work, each with its own code, and show their progress."""
    await setup(hass, entry)
    seen: list[str] = []

    @callback
    def remember(event: Event[EventStateChangedData]) -> None:
        seen.append(event.data["new_state"].state)

    async_track_state_change_event(hass, LOCK, remember)
    await command(hass, "unlock")
    await command(hass, "lock")
    await hass.async_block_till_done()

    assert xiaomi.commands == ["unlock", "lock"]
    assert len(set(xiaomi.codes_given)) == 2
    assert seen == [
        LockState.UNLOCKING,
        LockState.UNLOCKED,
        LockState.LOCKING,
        LockState.LOCKED,
    ]


@pytest.mark.parametrize(
    ("name", "raw"), [("unlock", UNLOCKED), ("unlock", LATCH_ONLY), ("lock", LOCKED)]
)
async def test_never_turns_the_key_twice(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry, name: str, raw: int
) -> None:
    """A second unlock would open the door, a second lock would turn the key again."""
    await setup(hass, entry)
    xiaomi.state = raw  # Changed at the door. Home Assistant doesn't know it yet.
    await command(hass, name)
    assert xiaomi.commands == []


async def test_two_unlocks_at_once(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """Two people coming home together don't open the door."""
    await setup(hass, entry)
    await asyncio.gather(command(hass, "unlock"), command(hass, "unlock"))
    assert xiaomi.commands == ["unlock"]


async def test_open_door_is_not_locked(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """The bolt would hit the frame."""
    xiaomi.state, xiaomi.door = UNLOCKED, OPEN
    await setup(hass, entry)
    with pytest.raises(HomeAssistantError, match="door is open"):
        await command(hass, "lock")
    assert xiaomi.commands == []


@pytest.mark.parametrize("door", [2, None])
async def test_lock_without_door_sensor(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry, door: int | None
) -> None:
    """A lock without a door sensor can still be locked."""
    xiaomi.state, xiaomi.door = UNLOCKED, door
    await setup(hass, entry)
    await command(hass, "lock")
    assert hass.states.get(LOCK).state == LockState.LOCKED


async def test_unknown_state_sends_nothing(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """Without knowing the position, no command is safe."""
    await setup(hass, entry)
    xiaomi.state = None
    with pytest.raises(HomeAssistantError, match="nothing was sent"):
        await command(hass, "unlock")
    assert xiaomi.commands == []


async def test_unlocking_has_to_be_allowed(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """Off means off, but locking still works."""
    xiaomi.state = LOCKED
    hass.config_entries.async_update_entry(entry, options={})
    await setup(hass, entry)
    with pytest.raises(ServiceValidationError, match="turned off"):
        await command(hass, "unlock")
    assert xiaomi.commands == []

    xiaomi.state = UNLOCKED
    await command(hass, "lock")
    assert xiaomi.commands == ["lock"]


async def test_lock_without_remote_unlocking(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """Some models can only be locked remotely, even if unlocking is allowed."""
    await setup(hass, entry)
    entry.runtime_data.definition = replace(entry.runtime_data.definition, unlock=None)
    with pytest.raises(ServiceValidationError, match="can't be unlocked remotely"):
        await command(hass, "unlock")
    assert xiaomi.commands == []


async def test_retry_with_a_new_code(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """The cloud refuses now and then. The next attempt needs a fresh code."""
    await setup(hass, entry)
    xiaomi.refuse = 2
    await command(hass, "unlock")
    assert xiaomi.commands == ["unlock"] * 3
    assert len(set(xiaomi.codes_given)) == 3
    assert hass.states.get(LOCK).state == LockState.UNLOCKED


async def test_no_command_without_a_code(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """If the lock hands out no code, the command isn't sent at all."""
    await setup(hass, entry)
    xiaomi.no_codes = True
    with pytest.raises(HomeAssistantError, match="one-time code"):
        await command(hass, "unlock")
    assert xiaomi.commands == []


async def test_gives_up_after_three_attempts(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """The caller learns about it, for example an automation."""
    await setup(hass, entry)
    xiaomi.refuse = 99
    with pytest.raises(HomeAssistantError, match="refused"):
        await command(hass, "unlock")
    assert len(xiaomi.commands) == 3
    assert hass.states.get(LOCK).state == LockState.LOCKED


@pytest.mark.parametrize("motor_delay", [0, 0.03])
async def test_no_retry_if_it_moved_after_all(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry, motor_delay: float
) -> None:
    """An error doesn't prove that nothing happens, and the motor takes its time."""
    await setup(hass, entry)
    xiaomi.refuse, xiaomi.refuse_but_move, xiaomi.motor_delay = 1, True, motor_delay
    await command(hass, "unlock")
    assert xiaomi.commands == ["unlock"]
    assert hass.states.get(LOCK).state == LockState.UNLOCKED


async def test_no_waiting_if_nothing_was_sent(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """Without a code there is no command, so nothing can move."""
    await setup(hass, entry)
    xiaomi.no_codes = True
    with (
        patch("custom_components.miot_lock.coordinator.CONFIRM_TIMEOUT", 60),
        pytest.raises(HomeAssistantError, match="one-time code"),
    ):
        async with asyncio.timeout(5):
            await command(hass, "unlock")


async def test_no_retry_if_the_position_is_unknown(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """An error and no answer afterwards: don't send it again."""
    await setup(hass, entry)
    xiaomi.refuse, xiaomi.reads_fail_after_command = 99, True
    with pytest.raises(HomeAssistantError, match="refused"):
        await command(hass, "unlock")
    assert xiaomi.commands == ["unlock"]


async def test_accepted_but_not_confirmed(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """A stuck motor is reported, and the command isn't repeated."""
    await setup(hass, entry)
    xiaomi.motor_stuck = True
    with pytest.raises(HomeAssistantError, match="hasn't confirmed"):
        await command(hass, "unlock")
    assert xiaomi.commands == ["unlock"]
    assert hass.states.get(LOCK).state == LockState.LOCKED


async def test_codes_stay_out_of_the_log(
    hass: HomeAssistant,
    xiaomi: FakeXiaomi,
    entry: MockConfigEntry,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Not even a failed attempt writes a code to the log of this integration."""
    await setup(hass, entry)
    xiaomi.refuse = 1
    await command(hass, "unlock")
    ours = [r.getMessage() for r in caplog.records if "miot_lock" in r.name]
    assert any("attempt 1 failed" in line for line in ours)
    assert not any("one-time-code" in line for line in ours)


async def test_waits_for_xiaomi_miot(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Without Xiaomi Miot the setup is repeated later."""
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unavailable_and_back(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry
) -> None:
    """A cloud outage makes the lock unavailable, not locked or unlocked."""
    await setup(hass, entry)
    hass.states.async_remove(SENSOR)
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(LOCK).state == STATE_UNAVAILABLE

    hass.states.async_set(SENSOR, "close")
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(LOCK).state == LockState.LOCKED


async def test_device_removed(
    hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry, device: dr.DeviceEntry
) -> None:
    """If Xiaomi Miot loses the lock, there is nobody left to talk to."""
    dr.async_get(hass).async_remove_device(device.id)
    await setup(hass, entry)
    assert entry.state is ConfigEntryState.SETUP_RETRY


async def test_unload(hass: HomeAssistant, xiaomi: FakeXiaomi, entry: MockConfigEntry) -> None:
    """The entry can be unloaded."""
    await setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
