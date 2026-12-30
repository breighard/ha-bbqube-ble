"""Config flow: found automatically by Bluetooth, or added by hand."""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.bluetooth import (
    BluetoothServiceInfoBleak,
    async_discovered_service_info,
)
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_ADDRESS

from .const import DOMAIN, has_bbqube_name, looks_like_bbqube

# The BBQube uses a random BLE address that can change, so one fixed unique id
# (one BBQube per Home Assistant) instead of the MAC.
UNIQUE_ID = "bbqube"


class BBQubeConfigFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    def __init__(self) -> None:
        self._discovery: BluetoothServiceInfoBleak | None = None

    async def async_step_bluetooth(
        self, discovery_info: BluetoothServiceInfoBleak
    ) -> ConfigFlowResult:
        if not looks_like_bbqube(discovery_info):
            return self.async_abort(reason="not_supported")
        await self.async_set_unique_id(UNIQUE_ID)
        # An unnamed device only matched on the Nordic UART UUID, which others use too, so it
        # must not replace the stored address. The connection loop checks those itself.
        updates = (
            {CONF_ADDRESS: discovery_info.address} if has_bbqube_name(discovery_info) else None
        )
        self._abort_if_unique_id_configured(updates=updates)
        self._discovery = discovery_info
        self.context["title_placeholders"] = {"name": f"BBQube ({discovery_info.address})"}
        return await self.async_step_confirm()

    async def async_step_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        assert self._discovery
        if user_input is not None:
            return self.async_create_entry(
                title="BBQube", data={CONF_ADDRESS: self._discovery.address}
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="confirm",
            description_placeholders={"name": f"BBQube ({self._discovery.address})"},
        )

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        await self.async_set_unique_id(UNIQUE_ID)
        self._abort_if_unique_id_configured()
        found = {
            i.address: f"BBQube ({i.address})"
            for i in async_discovered_service_info(self.hass, connectable=True)
            if looks_like_bbqube(i)
        }
        if not found:
            return self.async_abort(reason="no_devices_found")
        if user_input is not None:
            return self.async_create_entry(title="BBQube", data={CONF_ADDRESS: user_input[CONF_ADDRESS]})
        return self.async_show_form(
            step_id="user", data_schema=vol.Schema({vol.Required(CONF_ADDRESS): vol.In(found)})
        )
