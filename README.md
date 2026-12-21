# BBQube Bluetooth for Home Assistant

A read-only Home Assistant integration for the **BBQube TempMaster Pro** Bluetooth (BLE) charcoal-grill fan controller.
It reads the grill and meat probe temperatures, the set point, the fan speed, the cook time and the mode, using Home Assistant's own Bluetooth
(a local adapter or an ESPHome Bluetooth proxy). No cloud, no phone app.

> **Bluetooth version only.** This is for the Bluetooth (BLE) BBQube controller. It does not support Wi-Fi models.

> **Unofficial.** This project is not affiliated with or endorsed by BBQube. "BBQube" and "TempMaster" are used only to describe which device it works with.
>
> **Tested on one device only.** It was developed and tested against a single TempMaster Pro (BLE radio: Adafruit BLEFriend32, firmware 0.8.0).
> Other units, hardware revisions or firmware versions may behave differently. If yours does, please [open an issue](https://github.com/breighard/ha-bbqube-ble/issues).

## Features
- Found automatically by Home Assistant's Bluetooth discovery.
- Push updates (the controller sends new values about every 2 seconds).
- Works through ESPHome Bluetooth proxies, so Home Assistant doesn't need to be near the grill.
- Read-only: the controller takes no commands over Bluetooth, so the integration can't change the set point or fan.

## Installation

### Home Assistant Marketplace (custom repository)
1. In Home Assistant go to **Settings → Marketplace**, open the menu (⋮) and choose **Custom repositories**.
2. Add `https://github.com/breighard/ha-bbqube-ble` with type **Integration**.
3. Find **BBQube Bluetooth** in the Marketplace, download it, and restart Home Assistant.

Once the integration is in the Marketplace's default catalog you can skip steps 1 and 2 and search for **BBQube Bluetooth** directly.

### Manual
Copy `custom_components/bbqube/` from the [latest release](https://github.com/breighard/ha-bbqube-ble/releases/latest)
into your Home Assistant `config/custom_components/` folder and restart Home Assistant.

## Setup
1. Turn the BBQube on and **close the BBQube phone app**. The controller accepts only one Bluetooth connection at a time.
2. Home Assistant should show **Discovered: BBQube** under **Settings → Devices & services**. Click **Add**.
   If it doesn't, use **Add integration → BBQube**.

Home Assistant's Bluetooth adapter (or a Bluetooth proxy) must be in range of the grill. If it isn't,
put an [ESPHome Bluetooth proxy](https://esphome.io/projects/?type=bluetooth) near the grill; the integration uses it with no other changes.

## Entities
| Entity | Unit | Notes |
|---|---|---|
| Grill | °F | Probe P1 |
| Meat 1 | °F | Probe P2 |
| Meat 2 | °F | Probe P3 |
| Set point | °F | Target pit temperature |
| Fan | % | Fan output |
| Cook time | min | Minutes since the cook started (hours × 60 + minutes) |
| Mode | | `idle`, `manual` (manual fan) or `auto` (holding the set point) |
| Probe 4, Mode code, Cook time hours, Raw channel 10 / 11 | | Diagnostic, disabled by default |

Temperatures are reported in °F by the controller; Home Assistant converts them to your unit system.
An empty probe jack shows as *unknown*. If no data arrives for 30 seconds, all entities become *unavailable* until the grill is back in range.

## Limitations
- **One BBQube per Home Assistant.** The config entry uses a fixed unique id because the controller's BLE address could change.
- **Read-only.** No control over Bluetooth was found.
- Only one Bluetooth client at a time: while the phone app is connected, Home Assistant can't connect, and vice versa.

## Troubleshooting
Turn on debug logging to see connection attempts:
```yaml
logger:
  logs:
    custom_components.bbqube: debug
```
- *No BBQube found*: check that it's on, in range of an adapter or proxy that supports active connections, and that the phone app is closed.
- Entities *unavailable*: the connection dropped. The integration retries every 15 seconds.

## Protocol
For anyone working with this device:
- It advertises the Nordic UART service UUID `6e400001-b5a3-f393-e0a9-e50e24dcca9e`. The name `BBQube…` is only in the scan response,
  so the integration matches either the name or that UUID on an otherwise unnamed device.
- A custom service `0x2A1C` has 11 notify characteristics, `0000000N-0000-1000-8000-00805f9b34fb`. Each sends a little-endian int32 about every 2 seconds:

| Characteristic | Meaning |
|---|---|
| `0x01` | Probe 1 (grill), °F |
| `0x02` | Probe 2 (meat 1), °F |
| `0x03` | Probe 3 (meat 2), °F |
| `0x04` | Probe 4, °F |
| `0x05` | Fan, % |
| `0x06` | Mode: 0 idle, 1 manual fan, 3 auto |
| `0x07` | Set point, °F |
| `0x08` | Whole hours since cook start |
| `0x09` | Minutes within the hour since cook start (0–59) |
| `0x10`, `0x11` | Unknown (0 so far) |

  `666` means no probe is plugged in.
- Writes to the Nordic UART service produced no response or change. The device also exposes a firmware-update (DFU) service; don't write to it.

## Development
```bash
python3.14 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

## License
[MIT](LICENSE)
