"""Load the bbqube integration in a real HA test instance and feed it captured BBQube values."""
from unittest.mock import patch

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.bbqube.const import DOMAIN


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


async def test_sensors(hass):
    from homeassistant.util.unit_system import US_CUSTOMARY_SYSTEM
    hass.config.units = US_CUSTOMARY_SYSTEM
    entry = MockConfigEntry(domain=DOMAIN, unique_id="bbqube", data={"address": "AA:BB:CC:DD:EE:FF"})
    entry.add_to_hass(hass)
    with patch("custom_components.bbqube.coordinator.BBQubeConnection.start"), \
         patch("homeassistant.loader.Integration.dependencies", new=[]):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    conn = entry.runtime_data
    # Everything unavailable before any data arrives
    assert hass.states.get("sensor.bbqube_grill").state == "unavailable"

    # Values captured from the real device: manual fan 50%
    frames = {1: 67, 2: 72, 3: 68, 4: 666, 5: 50, 6: 1, 7: 225, 8: 0, 9: 6, 0x10: 0, 0x11: 0}
    for ch, v in frames.items():
        conn._make_handler(ch)(None, bytearray(v.to_bytes(4, "little")))
    conn._notify_listeners()
    await hass.async_block_till_done()

    s = lambda e: hass.states.get(f"sensor.bbqube_{e}")
    assert s("grill").state == "67"
    assert s("grill").attributes["unit_of_measurement"] == "°F"
    assert s("meat_1").state == "72"
    assert s("meat_2").state == "68"
    assert s("fan").state == "50"
    assert s("set_point").state == "225"
    assert s("cook_time").state == "6"
    assert s("mode").state == "manual"

    # Past the first hour the minutes channel wraps to 0 and the hours channel counts up.
    for ch, v in {8: 2, 9: 5}.items():
        conn._make_handler(ch)(None, bytearray(v.to_bytes(4, "little")))
    conn._notify_listeners()
    await hass.async_block_till_done()
    assert s("cook_time").state == "125"
    print({st.entity_id: st.state for st in hass.states.async_all()})

    assert await hass.config_entries.async_unload(entry.entry_id)


# ---- address fallback --------------------------------------------------------
import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

from custom_components.bbqube import coordinator as coord
from custom_components.bbqube.const import NUS_UUID

SAVED = "AA:BB:CC:DD:EE:FF"


def _info(address, name=None, uuids=(NUS_UUID,)):
    return SimpleNamespace(
        address=address, name=name or address, service_uuids=list(uuids),
        device=SimpleNamespace(address=address, name=name),
    )


def _client(is_bbqube: bool):
    c = MagicMock()
    c.is_connected = True
    c.disconnect = AsyncMock()
    c.clear_cache = AsyncMock()
    c.start_notify = AsyncMock()
    c.services.get_characteristic.return_value = object() if is_bbqube else None
    return c


async def test_fallback_prefers_named_and_skips_rejected(hass):
    conn = coord.BBQubeConnection(hass, SAVED)
    seen = [
        _info("11:11:11:11:11:11"),                       # unnamed Nordic UART device
        _info("22:22:22:22:22:22", name="BBQube-1234"),   # named BBQube
        _info("33:33:33:33:33:33", name="Feather", uuids=(NUS_UUID,)),  # named, not a BBQube
    ]
    with patch.object(coord.bluetooth, "async_ble_device_from_address", return_value=None), \
         patch.object(coord.bluetooth, "async_discovered_service_info", return_value=seen):
        assert conn._find_device().address == "22:22:22:22:22:22"
        conn._reject("22:22:22:22:22:22")
        assert conn._find_device().address == "11:11:11:11:11:11"
        conn._reject("11:11:11:11:11:11")
        assert conn._find_device() is None
    assert conn.address == SAVED   # finding a candidate alone never changes the address


async def test_new_address_kept_only_after_channels_check(hass):
    conn = coord.BBQubeConnection(hass, SAVED)
    seen = [_info("11:11:11:11:11:11")]            # a foreign unnamed Nordic UART device
    clients = {"11:11:11:11:11:11": _client(False), "44:44:44:44:44:44": _client(True)}
    connected = asyncio.Event()

    async def fake_connect(_cls, device, _name, **_kw):
        if device.address == "44:44:44:44:44:44":
            connected.set()
        return clients[device.address]

    with patch.object(coord.bluetooth, "async_ble_device_from_address", return_value=None), \
         patch.object(coord.bluetooth, "async_discovered_service_info", side_effect=lambda *a, **k: seen), \
         patch.object(coord, "establish_connection", side_effect=fake_connect), \
         patch.object(coord, "RECONNECT_DELAY", 0.01):
        task = hass.async_create_background_task(conn._run(), "test")
        for _ in range(300):
            if "11:11:11:11:11:11" in conn._rejected:
                break
            await asyncio.sleep(0.01)
        assert "11:11:11:11:11:11" in conn._rejected
        assert conn.address == SAVED
        clients["11:11:11:11:11:11"].disconnect.assert_awaited()

        seen.append(_info("44:44:44:44:44:44"))     # the real BBQube shows up at a new address
        await asyncio.wait_for(connected.wait(), 5)
        for _ in range(100):
            if conn.address != SAVED:
                break
            await asyncio.sleep(0.01)
        assert conn.address == "44:44:44:44:44:44"
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task


# ---- a foreign Nordic UART device must not take over the entry ---------------
async def _discover(hass, info):
    from homeassistant.config_entries import SOURCE_BLUETOOTH
    with patch("homeassistant.loader.Integration.dependencies", new=[]):
        return await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": SOURCE_BLUETOOTH}, data=info
        )


@pytest.mark.parametrize(
    ("name", "expected"),
    [(None, SAVED), ("BBQube-1234", "11:11:11:11:11:11")],
)
async def test_discovery_updates_address_only_for_named_bbqube(hass, name, expected):
    entry = MockConfigEntry(domain=DOMAIN, unique_id="bbqube", data={"address": SAVED})
    entry.add_to_hass(hass)
    result = await _discover(hass, _info("11:11:11:11:11:11", name=name))
    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"
    assert entry.data["address"] == expected


async def test_stored_address_of_foreign_device_falls_back(hass):
    """An entry that already holds a foreign address recovers, and waits the normal delay."""
    foreign, real = _client(False), _client(True)
    infos = {SAVED: _info(SAVED), "44:44:44:44:44:44": _info("44:44:44:44:44:44")}
    conn = coord.BBQubeConnection(hass, SAVED)
    sleeps = []
    real_sleep = asyncio.sleep

    async def fake_sleep(secs):
        sleeps.append(secs)
        await real_sleep(0)

    async def fake_connect(_cls, device, _name, **_kw):
        return foreign if device.address == SAVED else real

    with patch.object(coord.bluetooth, "async_ble_device_from_address",
                      side_effect=lambda _h, a, **k: infos[a].device if a in infos else None), \
         patch.object(coord.bluetooth, "async_discovered_service_info",
                      side_effect=lambda *a, **k: list(infos.values())), \
         patch.object(coord, "establish_connection", side_effect=fake_connect), \
         patch.object(coord, "asyncio", MagicMock(wraps=asyncio, sleep=fake_sleep,
                                                  CancelledError=asyncio.CancelledError)):
        task = hass.async_create_background_task(conn._run(), "test")
        for _ in range(50):
            if real.start_notify.await_count:
                break
            await real_sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
    assert conn.address == "44:44:44:44:44:44"
    foreign.disconnect.assert_awaited_once()
    foreign.start_notify.assert_not_awaited()
    assert sleeps == [coord.RECONNECT_DELAY]


async def test_rejected_address_is_retried_later(hass):
    """One bad service discovery must not lock out the real BBQube until a restart."""
    conn = coord.BBQubeConnection(hass, SAVED)
    with patch.object(coord.bluetooth, "async_ble_device_from_address",
                      return_value=_info(SAVED).device), \
         patch.object(coord.bluetooth, "async_discovered_service_info", return_value=[_info(SAVED)]), \
         patch.object(coord.time, "monotonic", return_value=1000.0) as now:
        conn._reject(SAVED)
        assert conn._find_device() is None
        now.return_value += coord.REJECT_FOR + 1
        assert conn._find_device().address == SAVED
