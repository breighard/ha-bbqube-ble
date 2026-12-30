"""Keeps a BLE connection to the BBQube and collects its notifications."""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Callable

from bleak import BleakClient
from bleak.backends.device import BLEDevice
from bleak_retry_connector import BleakClientWithServiceCache, establish_connection

from homeassistant.components import bluetooth
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback

from .const import (
    CH_GRILL, CHANNELS, NAME_PREFIX, RECONNECT_DELAY, REJECT_FOR, STALE_AFTER,
    char_uuid, has_bbqube_name, looks_like_bbqube,
)

_LOGGER = logging.getLogger(__name__)


class BBQubeConnection:
    """Owns the connection loop and the latest value of every channel."""

    def __init__(self, hass: HomeAssistant, address: str) -> None:
        self.hass = hass
        self.address = address          # last address seen; the BBQube may change it
        self.values: dict[int, int] = {}
        self.last_seen: float = 0.0
        self._listeners: list[Callable[[], None]] = []
        self._task: asyncio.Task | None = None
        self._pending: asyncio.TimerHandle | None = None
        self._stale_unsub: CALLBACK_TYPE | None = None
        self._rejected: dict[str, float] = {}   # address -> when it may be tried again

    # ---- listeners -------------------------------------------------------
    @callback
    def add_listener(self, cb: Callable[[], None]) -> CALLBACK_TYPE:
        self._listeners.append(cb)
        return lambda: self._listeners.remove(cb)

    @callback
    def _notify_listeners(self) -> None:
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None
        for cb in list(self._listeners):
            cb()

    @callback
    def _schedule_notify(self) -> None:
        # The 11 channels arrive in a burst; push one state update per burst.
        if self._pending is None:
            self._pending = self.hass.loop.call_later(0.5, self._notify_listeners)

    @property
    def available(self) -> bool:
        return bool(self.values) and time.monotonic() - self.last_seen < STALE_AFTER

    # ---- lifecycle -------------------------------------------------------
    def start(self) -> None:
        self._task = self.hass.async_create_background_task(self._run(), "bbqube_connection")
        # Periodic refresh so entities flip to unavailable when data stops.
        from homeassistant.helpers.event import async_track_time_interval
        from datetime import timedelta

        @callback  # must run in the event loop; a plain lambda is sent to a worker thread
        def _tick(_now) -> None:
            self._notify_listeners()

        self._stale_unsub = async_track_time_interval(self.hass, _tick, timedelta(seconds=10))

    async def stop(self) -> None:
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None
        if self._stale_unsub:
            self._stale_unsub()
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    # ---- connection ------------------------------------------------------
    def _reject(self, address: str) -> None:
        """Skip an address for a while. Not forever: one bad service discovery could hit the BBQube."""
        self._rejected[address] = time.monotonic() + REJECT_FOR

    def _is_rejected(self, address: str) -> bool:
        return time.monotonic() < self._rejected.get(address, 0.0)

    def _find_device(self) -> BLEDevice | None:
        """Prefer the known address, else a connectable advertiser that looks like a BBQube.

        Other devices also advertise the Nordic UART UUID, so a new address is only kept once
        a connection shows it has the BBQube's channels (see _run). Devices that turned out not
        to be a BBQube, the known address included, are skipped for a while, and ones named
        "BBQube..." are tried first.
        """
        if not self._is_rejected(self.address):
            dev = bluetooth.async_ble_device_from_address(self.hass, self.address, connectable=True)
            if dev:
                return dev
        candidates = [
            info
            for info in bluetooth.async_discovered_service_info(self.hass, connectable=True)
            if not self._is_rejected(info.address) and looks_like_bbqube(info)
        ]
        candidates.sort(key=lambda i: not has_bbqube_name(i))
        return candidates[0].device if candidates else None

    async def _run(self) -> None:
        while True:
            device = self._find_device()
            if device is None:
                _LOGGER.debug("BBQube not in range")
                await asyncio.sleep(RECONNECT_DELAY)
                continue
            disconnected = asyncio.Event()
            client: BleakClient | None = None
            try:
                client = await establish_connection(
                    BleakClientWithServiceCache,
                    device,
                    device.name or NAME_PREFIX,
                    disconnected_callback=lambda _c: disconnected.set(),
                    max_attempts=3,
                )
                if client.services.get_characteristic(char_uuid(CH_GRILL)) is None:
                    # Not a BBQube (only matched on the Nordic UART UUID), or a stale service cache.
                    _LOGGER.debug("%s has no BBQube channels, skipping it", device.address)
                    self._reject(device.address)
                    await client.clear_cache()
                    await client.disconnect()
                    await asyncio.sleep(RECONNECT_DELAY)
                    continue
                if device.address != self.address:
                    _LOGGER.info("BBQube now at %s (was %s)", device.address, self.address)
                    self.address = device.address
                _LOGGER.info("Connected to BBQube at %s", device.address)
                for ch in CHANNELS:
                    await client.start_notify(char_uuid(ch), self._make_handler(ch))
                await disconnected.wait()
                _LOGGER.info("BBQube disconnected")
            except asyncio.CancelledError:
                if client and client.is_connected:
                    await client.disconnect()
                raise
            except Exception as err:  # noqa: BLE001 - keep the loop alive on any BLE error
                _LOGGER.debug("BBQube connection failed: %s", err)
                if client and client.is_connected:
                    await client.disconnect()
            self._schedule_notify()
            await asyncio.sleep(RECONNECT_DELAY)

    def _make_handler(self, ch: int):
        def handler(_char, data: bytearray) -> None:
            if len(data) < 4:
                return
            self.values[ch] = int.from_bytes(data[:4], "little", signed=True)
            self.last_seen = time.monotonic()
            self._schedule_notify()
        return handler
