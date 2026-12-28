"""Lock definitions: one YAML file per lock model.

MIoT devices number their services (siid), and within a service the properties (piid) and
actions (aiid). A definition says which numbers a lock model uses. CONTRIBUTING.md explains
the format of the files.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import voluptuous as vol
import yaml

from .const import LOGGER

BUNDLED_DIR = Path(__file__).parent / "locks"

# Stands for the one-time code in the "params" of an action.
SECRET = "$secret"

# Building blocks of the schema below.
_ID = vol.All(int, vol.Range(min=1))
_VALUES = vol.All([int], vol.Length(min=1))
_ACTION = {
    vol.Required("siid"): _ID,
    vol.Required("aiid"): _ID,
    vol.Optional("params", default=list): [vol.Any(int, str)],
}


class InvalidDefinition(ValueError):
    """A lock definition can't be used."""


def _codes_have_a_source(config: dict[str, Any]) -> dict[str, Any]:
    """Reject a command that needs a one-time code if nothing hands one out."""
    for command in ("lock", "unlock"):
        if SECRET in config.get(command, {}).get("params", []) and "secret" not in config:
            raise vol.Invalid(f"'{command}' uses {SECRET}, but there is no 'secret' section")
    return config


def _values_are_distinct(config: dict[str, Any]) -> dict[str, Any]:
    """Reject a value that would mean locked and unlocked at the same time."""
    if both := set(config["state"]["locked"]) & set(config["state"]["unlocked"]):
        raise vol.Invalid(f"state {sorted(both)} is listed as locked and as unlocked")
    return config


SCHEMA = vol.All(
    vol.Schema(
        {
            vol.Required("model"): vol.Match(r"^[a-z0-9_]+\.[a-z0-9_]+\.[a-z0-9_]+$"),
            vol.Required("name"): vol.All(str, vol.Length(min=1)),
            vol.Optional("tested", default=False): bool,
            vol.Required("state"): {
                vol.Required("siid"): _ID,
                vol.Required("piid"): _ID,
                vol.Required("locked"): _VALUES,
                vol.Required("unlocked"): _VALUES,
            },
            vol.Optional("door"): {
                vol.Required("siid"): _ID,
                vol.Required("piid"): _ID,
                vol.Required("open"): _VALUES,
            },
            vol.Optional("secret"): {
                vol.Required("siid"): _ID,
                vol.Required("aiid"): _ID,
                vol.Optional("index", default=0): vol.All(int, vol.Range(min=0)),
            },
            vol.Required("lock"): _ACTION,
            vol.Optional("unlock"): _ACTION,
        }
    ),
    _codes_have_a_source,
    _values_are_distinct,
)


@dataclass(frozen=True, slots=True)
class Property:
    """A readable value of the device."""

    siid: int
    piid: int


@dataclass(frozen=True, slots=True)
class Action:
    """A command of the device."""

    siid: int
    aiid: int
    params: tuple[int | str, ...] = ()


@dataclass(frozen=True, slots=True)
class LockState:
    """What the lock last reported. None means that it didn't say."""

    locked: bool | None
    door_open: bool | None


@dataclass(frozen=True, slots=True)
class LockDefinition:
    """Everything the integration has to know about one lock model."""

    model: str
    name: str
    tested: bool
    # The property with the position of the bolt, and what its values mean.
    state: Property
    locked: frozenset[int]
    unlocked: frozenset[int]
    lock: Action
    # The rest is optional, because not every lock has it.
    unlock: Action | None = None
    secret: Action | None = None
    secret_index: int = 0
    door: Property | None = None
    door_open: frozenset[int] = frozenset()

    @classmethod
    def from_config(cls, config: Any) -> LockDefinition:
        """Check the content of a YAML file and turn it into a definition."""
        try:
            data = SCHEMA(config)
        except vol.Invalid as err:
            raise InvalidDefinition(str(err)) from err

        def action(key: str) -> Action | None:
            if (part := data.get(key)) is None:
                return None
            return Action(part["siid"], part["aiid"], tuple(part.get("params", ())))

        state, door = data["state"], data.get("door")
        lock = action("lock")
        assert lock is not None  # The schema requires it.
        return cls(
            model=data["model"],
            name=data["name"],
            tested=data["tested"],
            state=Property(state["siid"], state["piid"]),
            locked=frozenset(state["locked"]),
            unlocked=frozenset(state["unlocked"]),
            lock=lock,
            unlock=action("unlock"),
            secret=action("secret"),
            secret_index=data.get("secret", {}).get("index", 0),
            door=Property(door["siid"], door["piid"]) if door else None,
            door_open=frozenset(door["open"]) if door else frozenset(),
        )

    @property
    def properties(self) -> dict[str, Property]:
        """The values to read, by the name that parse() expects."""
        wanted = {"state": self.state}
        if self.door:
            wanted["door"] = self.door
        return wanted

    def parse(self, raw: Mapping[str, Any]) -> LockState:
        """Translate the raw values of the device."""
        value, door = raw.get("state"), raw.get("door")
        # A value that the definition doesn't list stays unknown. Guessing isn't safe here.
        locked = None
        if value in self.locked:
            locked = True
        elif value in self.unlocked:
            locked = False
        return LockState(
            locked=locked,
            door_open=None if door is None else door in self.door_open,
        )


def load_definitions(custom_dir: str | Path | None = None) -> dict[str, LockDefinition]:
    """Load the bundled definitions, then those of the user, which win.

    Reads files, so call it in the executor.
    """
    definitions: dict[str, LockDefinition] = {}
    for folder in (BUNDLED_DIR, Path(custom_dir) if custom_dir else None):
        if folder is None or not folder.is_dir():
            continue
        for path in sorted(folder.glob("*.yaml")):
            try:
                definition = LockDefinition.from_config(
                    yaml.safe_load(path.read_text(encoding="utf-8"))
                )
            except (InvalidDefinition, OSError, UnicodeDecodeError, yaml.YAMLError) as err:
                # A mistake in one file must not take the other locks down.
                LOGGER.error("Ignoring lock definition %s: %s", path, err)
                continue
            definitions[definition.model] = definition
    return definitions
