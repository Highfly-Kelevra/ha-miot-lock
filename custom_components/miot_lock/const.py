"""Constants for MIoT Lock."""

from __future__ import annotations

import logging
from typing import Final

DOMAIN: Final = "miot_lock"
LOGGER = logging.getLogger(__package__)

# The integration that owns the Xiaomi account and talks to the cloud.
MIOT_DOMAIN: Final = "xiaomi_miot"
SERVICE_CALL_ACTION: Final = "call_action"
SERVICE_GET_PROPERTIES: Final = "get_properties"

CONF_ALLOW_UNLOCK: Final = "allow_unlock"
CONF_IDENTIFIER: Final = "identifier"

# Seconds between two polls. Every poll is a request to the Xiaomi cloud.
DEFAULT_SCAN_INTERVAL: Final = 60
MIN_SCAN_INTERVAL: Final = 15
MAX_SCAN_INTERVAL: Final = 900

URL_ADD_MODEL: Final = "https://github.com/Highfly-Kelevra/ha-miot-lock/blob/main/CONTRIBUTING.md"
