"""The YAML files. A new model is covered without writing a test."""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from custom_components.miot_lock.definitions import (
    BUNDLED_DIR,
    InvalidDefinition,
    LockDefinition,
    load_definitions,
)

FILES = sorted(BUNDLED_DIR.iterdir())

MINIMAL = {
    "model": "acme.lock.one",
    "name": "Acme One",
    "state": {"siid": 2, "piid": 1, "locked": [1], "unlocked": [2]},
    "lock": {"siid": 2, "aiid": 1},
}


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_bundled_file(path: Path) -> None:
    """Every file is valid and named after its model."""
    definition = LockDefinition.from_config(yaml.safe_load(path.read_text(encoding="utf-8")))
    assert path.name == f"{definition.model}.yaml"


def test_minimal() -> None:
    """A lock without codes, door sensor and remote unlocking is fine."""
    definition = LockDefinition.from_config(MINIMAL)
    assert definition.unlock is None
    assert list(definition.properties) == ["state"]
    assert definition.parse({"state": 1}).locked is True
    assert definition.parse({"state": 9}).locked is None


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"model": "Acme Lock"}, "model"),
        ({"lock": {"siid": 2}}, "aiid"),
        ({"lock": {"siid": 2, "aiid": 1, "params": ["$secret"]}}, "no 'secret' section"),
        ({"state": {"siid": 2, "piid": 1, "locked": [1], "unlocked": [1, 2]}}, "as locked and"),
        ({"unlok": {}}, "unlok"),
    ],
)
def test_mistakes_are_explained(change: dict, message: str) -> None:
    """A typo leads to a message that names it."""
    with pytest.raises(InvalidDefinition, match=message):
        LockDefinition.from_config(MINIMAL | change)


def test_own_files(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    """Own files are added, replace bundled ones, and a broken one is skipped."""
    (tmp_path / "good.yaml").write_text(yaml.safe_dump(MINIMAL), encoding="utf-8")
    (tmp_path / "mine.yaml").write_text(
        yaml.safe_dump(MINIMAL | {"model": "xiaomi.lock.d100e", "name": "Mine"}), encoding="utf-8"
    )
    (tmp_path / "broken.yaml").write_text("model: [", encoding="utf-8")
    definitions = load_definitions(tmp_path)
    assert definitions["acme.lock.one"].name == "Acme One"
    assert definitions["xiaomi.lock.d100e"].name == "Mine"
    assert "broken.yaml" in caplog.text
