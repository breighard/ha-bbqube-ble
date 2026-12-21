"""BBQube sensors."""

from __future__ import annotations

from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfTemperature, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import BBQubeConfigEntry
from .const import (
    CH_ELAPSED, CH_FAN, CH_GRILL, CH_MEAT1, CH_MEAT2, CH_PROBE4, CH_SETPOINT,
    CH_STATUS, CH_HOURS, CH_UNK10, CH_UNK11, DOMAIN, NO_PROBE,
)
from .coordinator import BBQubeConnection


MODES = {0: "idle", 1: "manual", 3: "auto"}


@dataclass(frozen=True, kw_only=True)
class BBQubeSensorDescription(SensorEntityDescription):
    channel: int
    is_probe: bool = False


def _temp(key: str, name: str, ch: int, probe: bool = True, **kw) -> BBQubeSensorDescription:
    return BBQubeSensorDescription(
        key=key, name=name, channel=ch, is_probe=probe,
        device_class=SensorDeviceClass.TEMPERATURE,
        native_unit_of_measurement=UnitOfTemperature.FAHRENHEIT,
        state_class=SensorStateClass.MEASUREMENT, suggested_display_precision=0, **kw,
    )


def _raw(key: str, name: str, ch: int) -> BBQubeSensorDescription:
    return BBQubeSensorDescription(
        key=key, name=name, channel=ch,
        entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False,
    )


SENSORS: tuple[BBQubeSensorDescription, ...] = (
    _temp("grill", "Grill", CH_GRILL, icon="mdi:grill"),
    _temp("meat1", "Meat 1", CH_MEAT1, icon="mdi:food-steak"),
    _temp("meat2", "Meat 2", CH_MEAT2, icon="mdi:food-drumstick"),
    _temp("probe4", "Probe 4", CH_PROBE4, entity_registry_enabled_default=False),
    _temp("setpoint", "Set point", CH_SETPOINT, probe=False, icon="mdi:thermostat"),
    BBQubeSensorDescription(
        key="fan", name="Fan", channel=CH_FAN, icon="mdi:fan",
        native_unit_of_measurement=PERCENTAGE, state_class=SensorStateClass.MEASUREMENT,
    ),
    BBQubeSensorDescription(
        key="elapsed", name="Cook time", channel=CH_ELAPSED, icon="mdi:timer-outline",
        device_class=SensorDeviceClass.DURATION, native_unit_of_measurement=UnitOfTime.MINUTES,
    ),
    BBQubeSensorDescription(
        key="mode", name="Mode", channel=CH_STATUS, icon="mdi:state-machine",
        device_class=SensorDeviceClass.ENUM, options=[*MODES.values(), "unknown_code"],
    ),
    BBQubeSensorDescription(
        key="status", name="Mode code", channel=CH_STATUS,
        entity_category=EntityCategory.DIAGNOSTIC, entity_registry_enabled_default=False,
    ),
    _raw("raw8", "Cook time hours", CH_HOURS),   # key kept so the unique id stays the same
    _raw("raw10", "Raw channel 10", CH_UNK10),
    _raw("raw11", "Raw channel 11", CH_UNK11),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: BBQubeConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    conn = entry.runtime_data
    async_add_entities(BBQubeSensor(conn, entry.entry_id, d) for d in SENSORS)


class BBQubeSensor(SensorEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, conn: BBQubeConnection, entry_id: str, desc: BBQubeSensorDescription) -> None:
        self._conn = conn
        self.entity_description = desc
        self._attr_unique_id = f"{entry_id}_{desc.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry_id)}, name="BBQube", manufacturer="BBQube",
            model="TempMaster Pro (Adafruit BLEFriend32 radio)",
        )

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(self._conn.add_listener(self.async_write_ha_state))

    @property
    def available(self) -> bool:
        return self._conn.available and self.entity_description.channel in self._conn.values

    @property
    def native_value(self) -> int | str | None:
        v = self._conn.values.get(self.entity_description.channel)
        if self.entity_description.key == "mode":
            return None if v is None else MODES.get(v, "unknown_code")
        if v is None or (self.entity_description.is_probe and v == NO_PROBE):
            return None
        if self.entity_description.key == "elapsed":
            # The device sends hours (0x08) and minutes within the hour (0x09) separately.
            return self._conn.values.get(CH_HOURS, 0) * 60 + v
        return v
