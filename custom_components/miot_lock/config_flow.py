"""Setup and options in the user interface."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_MODEL, CONF_SCAN_INTERVAL, UnitOfTime
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .bridge import async_miot_devices
from .const import (
    CONF_ALLOW_UNLOCK,
    CONF_IDENTIFIER,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    URL_ADD_MODEL,
)
from .definitions import load_definitions


class MiotLockConfigFlow(ConfigFlow, domain=DOMAIN):
    """Pick one of the locks that Xiaomi Miot already knows."""

    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> MiotLockOptionsFlow:
        """Return the options flow."""
        return MiotLockOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """List the locks and add the chosen one."""
        # A device counts as a supported lock if there is a definition for its model.
        definitions = await self.hass.async_add_executor_job(
            load_definitions, self.hass.config.path(DOMAIN)
        )
        devices = async_miot_devices(self.hass)
        locks = {
            identifier: device
            for identifier, device in devices.items()
            if device.model in definitions
        }

        if user_input is not None and (device := locks.get(user_input[CONF_IDENTIFIER])):
            await self.async_set_unique_id(user_input[CONF_IDENTIFIER])
            self._abort_if_unique_id_configured()
            return self.async_create_entry(
                title=device.name_by_user or device.name or definitions[device.model].name,
                data={
                    CONF_IDENTIFIER: user_input[CONF_IDENTIFIER],
                    CONF_MODEL: device.model,
                },
                options={CONF_ALLOW_UNLOCK: user_input[CONF_ALLOW_UNLOCK]},
            )

        # If there is nothing to choose from, tell the user what is missing.
        if not devices:
            return self.async_abort(reason="xiaomi_miot_missing")
        if not locks:
            # Name the model, so that the owner of an unsupported lock can add it.
            unknown = sorted({d.model for d in devices.values() if d.model and ".lock." in d.model})
            return self.async_abort(
                reason="model_unsupported" if unknown else "no_lock",
                description_placeholders={"models": ", ".join(unknown), "url": URL_ADD_MODEL},
            )
        configured = self._async_current_ids()
        choices = [
            SelectOptionDict(value=key, label=f"{d.name_by_user or d.name} ({d.model})")
            for key, d in locks.items()
            if key not in configured
        ]
        if not choices:
            return self.async_abort(reason="already_configured")

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_IDENTIFIER, default=choices[0]["value"]): SelectSelector(
                        SelectSelectorConfig(options=choices)
                    ),
                    # Off by default: opening the front door has to be a conscious decision.
                    vol.Required(CONF_ALLOW_UNLOCK, default=False): BooleanSelector(),
                }
            ),
        )


class MiotLockOptionsFlow(OptionsFlowWithReload):
    """Change what the lock may do and how often it is read."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show and save the options."""
        if user_input is not None:
            # The number selector returns a float.
            user_input[CONF_SCAN_INTERVAL] = int(user_input[CONF_SCAN_INTERVAL])
            return self.async_create_entry(data=user_input)

        options = self.config_entry.options
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_ALLOW_UNLOCK, default=options.get(CONF_ALLOW_UNLOCK, False)
                    ): BooleanSelector(),
                    vol.Required(
                        CONF_SCAN_INTERVAL,
                        default=options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
                    ): NumberSelector(
                        NumberSelectorConfig(
                            min=MIN_SCAN_INTERVAL,
                            max=MAX_SCAN_INTERVAL,
                            step=1,
                            mode=NumberSelectorMode.BOX,
                            unit_of_measurement=UnitOfTime.SECONDS,
                        )
                    ),
                }
            ),
        )
