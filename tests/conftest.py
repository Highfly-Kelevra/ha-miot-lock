"""A stand-in for Xiaomi Miot with one lock behind it."""

from __future__ import annotations

import asyncio
from collections.abc import Generator
from itertools import count
from unittest.mock import patch

import pytest
from homeassistant.const import CONF_MODEL
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.helpers import device_registry as dr, entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.miot_lock.const import (
    CONF_ALLOW_UNLOCK,
    CONF_IDENTIFIER,
    DOMAIN,
    MIOT_DOMAIN,
)

MODEL = "xiaomi.lock.d100e"
IDENTIFIER = "aa:bb:cc:dd:ee:ff-0123"
SENSOR = "sensor.front_door_state"
LOCK = "lock.front_door"

LOCKED, UNLOCKED, LATCH_ONLY = 0, 1, 2
OPEN, CLOSED = 0, 1


class FakeXiaomi:
    """Behaves like Xiaomi Miot and the lock: each code works once, the key really turns."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Offer the two actions that Xiaomi Miot has."""
        # What the lock would report
        self.state: int | None = LOCKED
        self.door: int | None = CLOSED
        # What a test can check afterwards
        self.commands: list[str] = []
        self.codes_given: list[str] = []
        self.turned_twice = False
        # What a test can break
        self.refuse = 0  # how many of the next commands are refused
        self.refuse_but_move = False
        self.motor_delay = 0.0  # how long the motor needs after that, in seconds
        self.no_codes = False
        self.motor_stuck = False
        self.reads_fail_after_command = False

        self._valid_codes: set[str] = set()
        self._numbers = count(1)

        for name, handler in (
            ("get_properties", self._get_properties),
            ("call_action", self._call_action),
        ):
            hass.services.async_register(
                MIOT_DOMAIN, name, handler, supports_response=SupportsResponse.OPTIONAL
            )

    async def _get_properties(self, call: ServiceCall) -> ServiceResponse:
        await asyncio.sleep(0.001)  # The way to the cloud takes time, so calls can overlap.
        if SENSOR not in call.data["entity_id"]:
            return {"result": None}
        if self.reads_fail_after_command and self.commands:
            return {"error": "timeout"}
        values = {(19, 12): self.state, (20, 1): self.door}
        result: ServiceResponse = {}
        for name, prop in call.data["mapping"].items():
            value = values[prop["siid"], prop["piid"]]
            if value is None:
                result[f"{name}.error"] = "-704042011 Device offline"
            else:
                result[name] = value
        return result

    async def _call_action(self, call: ServiceCall) -> ServiceResponse:
        await asyncio.sleep(0.001)
        if SENSOR not in call.data["entity_id"]:
            return {"result": None}
        assert call.data["siid"] == 18
        aiid, params = call.data["aiid"], call.data["params"]
        if aiid == 10:
            if self.no_codes:
                return {"code": 0, "out": []}
            code = f"one-time-code-{next(self._numbers)}"
            self.codes_given.append(code)
            self._valid_codes.add(code)
            return {"code": 0, "out": [code, 1, ""]}

        command = {1: "unlock", 3: "lock"}[aiid]
        self.commands.append(command)
        if params[0] not in self._valid_codes:
            return {"code": -704040005, "out": []}
        self._valid_codes.remove(params[0])
        if self.refuse:
            self.refuse -= 1
            if self.refuse_but_move:
                asyncio.get_running_loop().call_later(self.motor_delay, self._turn, command)
            return {"code": -704220043}
        self._turn(command)
        return {"code": 0, "out": [1, ""]}

    def _turn(self, command: str) -> None:
        if self.motor_stuck:
            return
        self.turned_twice |= (command == "lock") is (self.state == LOCKED)
        self.state = LOCKED if command == "lock" else UNLOCKED


@pytest.fixture(autouse=True)
def _custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from this repository."""


@pytest.fixture(autouse=True)
def _no_waiting() -> Generator[None]:
    """Don't wait for a motor that isn't there."""
    path = "custom_components.miot_lock.coordinator"
    with patch(f"{path}.CHECK_INTERVAL", 0), patch(f"{path}.CONFIRM_TIMEOUT", 0.05):
        yield


@pytest.fixture
def xiaomi(hass: HomeAssistant) -> Generator[FakeXiaomi]:
    """Xiaomi Miot is running. Whatever a test does, the key must never turn twice."""
    fake = FakeXiaomi(hass)
    yield fake
    assert not fake.turned_twice


@pytest.fixture
def device(hass: HomeAssistant) -> dr.DeviceEntry:
    """The lock as Xiaomi Miot registers it, with a button and a sensor."""
    entry = MockConfigEntry(domain=MIOT_DOMAIN)
    entry.add_to_hass(hass)
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(MIOT_DOMAIN, IDENTIFIER)},
        manufacturer="xiaomi",
        model=MODEL,
        name="Front door",
    )
    for domain, object_id, state in (
        ("button", "front_door_info", "unknown"),
        ("sensor", "front_door_state", "close"),
    ):
        entity = er.async_get(hass).async_get_or_create(
            domain,
            MIOT_DOMAIN,
            object_id,
            suggested_object_id=object_id,
            config_entry=entry,
            device_id=device.id,
        )
        hass.states.async_set(entity.entity_id, state)
    return device


@pytest.fixture
def entry(hass: HomeAssistant, device: dr.DeviceEntry) -> MockConfigEntry:
    """A lock that may be unlocked, not set up yet."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Front door",
        unique_id=IDENTIFIER,
        data={CONF_IDENTIFIER: IDENTIFIER, CONF_MODEL: MODEL},
        options={CONF_ALLOW_UNLOCK: True},
    )
    entry.add_to_hass(hass)
    return entry
