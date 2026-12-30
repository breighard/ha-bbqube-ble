"""Constants for the BBQube integration."""

DOMAIN = "bbqube"
NAME_PREFIX = "BBQube"
NUS_UUID = "6e400001-b5a3-f393-e0a9-e50e24dcca9e"   # in the main advertisement


def has_bbqube_name(info) -> bool:
    """True only for a device that calls itself BBQube; the UART UUID alone proves nothing."""
    return (info.name or "").startswith(NAME_PREFIX)


def looks_like_bbqube(info) -> bool:
    """Name if HA got the scan response, else the advertised Nordic UART UUID with no other name."""
    if has_bbqube_name(info):
        return True
    name = info.name or ""
    unnamed = name in ("", info.address) or name.replace("-", ":").upper() == info.address.upper()
    return unnamed and NUS_UUID in [u.lower() for u in info.service_uuids]

# Custom service 0x2A1C; characteristics 0x0001..0x0011 each notify a little-endian int32 every ~2 s.
def char_uuid(n: int) -> str:
    return f"{n:08x}-0000-1000-8000-00805f9b34fb"

CHANNELS = (0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08, 0x09, 0x10, 0x11)

CH_GRILL = 0x01      # P1, °F
CH_MEAT1 = 0x02      # P2, °F
CH_MEAT2 = 0x03      # P3, °F
CH_PROBE4 = 0x04     # 4th jack, °F
CH_FAN = 0x05        # fan %
CH_STATUS = 0x06     # 0 idle, 1 manual fan, 3 auto (holding set point)
CH_SETPOINT = 0x07   # °F
CH_HOURS = 0x08      # whole hours since cook start
CH_ELAPSED = 0x09    # minutes within the hour (0-59) since cook start
CH_UNK10 = 0x10
CH_UNK11 = 0x11

NO_PROBE = 666       # reported when a probe jack is empty

RECONNECT_DELAY = 15     # seconds between connection attempts
REJECT_FOR = 300         # seconds to skip a device that turned out not to have the BBQube channels
STALE_AFTER = 30         # seconds without data before entities go unavailable
