"""BBQube BLE pit controller (read-only)."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_ADDRESS, Platform
from homeassistant.core import HomeAssistant

from .coordinator import BBQubeConnection

PLATFORMS = [Platform.SENSOR]

type BBQubeConfigEntry = ConfigEntry[BBQubeConnection]


async def async_setup_entry(hass: HomeAssistant, entry: BBQubeConfigEntry) -> bool:
    conn = BBQubeConnection(hass, entry.data[CONF_ADDRESS])
    entry.runtime_data = conn
    conn.start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BBQubeConfigEntry) -> bool:
    ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if ok:
        await entry.runtime_data.stop()
    return ok
