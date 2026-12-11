# LG Magic Remote → NVIDIA Shield TV Pro Bridge

A project to use an **LG Magic Remote** with an **NVIDIA Shield TV Pro (2019)** by forwarding remote events from an LG webOS application to a Raspberry Pi, which presents itself to the Shield as a USB HID keyboard and mouse.

The Raspberry Pi receives events over WebSocket and converts them into USB HID reports.

## Project status

**Working prototype.** Basic keyboard input, pointer movement, scrolling, and mouse-button events have been tested successfully.

| Feature | Status |
|---|---|
| Raspberry Pi USB HID gadget | Working |
| USB keyboard enumeration on Shield | Working |
| USB mouse enumeration on Shield | Working |
| WebSocket connection from LG app | Working |
| Relative pointer movement | Working |
| Mouse-wheel scrolling | Working |
| D-pad navigation | Working in some Shield apps |
| Back button → Escape | Working |
| Wheel click → mouse left-click | Reaches Shield, but does not select Android TV keyboard letters |
| Absolute pointer positioning | Not implemented |
| Cursor visibility events | Not implemented |
| Full Android TV on-screen keyboard navigation | Still under investigation |

The current implementation is deliberately kept simple. The next investigation is how to make the LG remote navigate and select items in the Shield's Android TV on-screen keyboard in the same way as the original NVIDIA remote.

---

## 1. Hardware

- NVIDIA Shield TV Pro (2019)
- LG TV with Magic Remote
- Raspberry Pi 4 Model B Rev 1.5
- Official Raspberry Pi PoE+ HAT
- USB connection between the Raspberry Pi and NVIDIA Shield
- Ethernet connection to the local network

The Raspberry Pi is powered independently through its PoE+ HAT.

The Pi also runs Pi-hole. Its existing Ethernet and DNS configuration should be left intact.

## 2. Network configuration

Current Raspberry Pi address:

```text
192.168.10.10
```

The bridge listens on:

```text
TCP port 41230
```

The LG webOS application is configured to connect to:

```text
ws://192.168.10.10:41230
```

It also uses an HTTP health check:

```text
http://192.168.10.10:41230/health
```

The health endpoint is ordinary HTTP, not a WebSocket connection.

---

## 3. Raspberry Pi software

Current tested software environment:

| Component | Version |
|---|---|
| Board | Raspberry Pi 4 Model B Rev 1.5 |
| OS | Debian 13 (Trixie) |
| Python | 3.13.5 |
| Kernel | 6.18.65+rpt-rpi-v8 |
| Python WebSocket library | websockets 13.1 |

Create a Python virtual environment and install the WebSocket library:

```bash
python3 -m venv ~/lgremote-venv
~/lgremote-venv/bin/pip install websockets==13.1
```

The bridge runs as root because it needs access to the USB HID gadget devices.

---

## 4. Configure USB HID gadget mode

The Raspberry Pi 4 uses its USB-C connector in USB device/peripheral mode for this project.

Edit:

```bash
sudo nano /boot/firmware/config.txt
```

Ensure the following is present under the `[all]` section:

```ini
dtoverlay=dwc2,dr_mode=peripheral
```

Reboot:

```bash
sudo reboot
```

Check that the USB device controller is available:

```bash
ls /sys/class/udc/
```

The tested system reported:

```text
fe980000.usb
```

Load the required modules:

```bash
sudo modprobe libcomposite
sudo modprobe usb_f_hid
```

Mount ConfigFS if it is not already mounted:

```bash
sudo mount -t configfs none /sys/kernel/config
```

Check available HID support:

```bash
ls /sys/kernel/config/usb_gadget/
```

### Gadget configuration

The current gadget is named:

```text
lgremote
```

It contains two HID interfaces:

- `hid.usb0` — keyboard
- `hid.usb1` — mouse

Current gadget identifiers:

| Setting | Value |
|---|---|
| VID | `0x1d6b` |
| PID | `0x0104` |
| Manufacturer | DIY |
| Product | LG Magic Remote HID |
| Serial | LGRemoteBridge |

The keyboard interface uses:

- Report length: 8 bytes
- Subclass: 1
- Protocol: 1 (boot keyboard)

The mouse interface uses:

- Report length: 4 bytes
- Subclass: 1
- Protocol: 2 (boot mouse)

The HID report descriptors are part of the gadget configuration. **Save the actual descriptor bytes from the working Raspberry Pi alongside this README before attempting a clean rebuild.** The descriptor lengths alone are not sufficient to recreate the interfaces.

Useful inspection commands:

```bash
G=/sys/kernel/config/usb_gadget/lgremote

ls -l "$G/functions"

echo "Keyboard descriptor:"
cat "$G/functions/hid.usb0/subclass"
cat "$G/functions/hid.usb0/protocol"
cat "$G/functions/hid.usb0/report_length"
xxd "$G/functions/hid.usb0/report_desc"

echo "Mouse descriptor:"
cat "$G/functions/hid.usb1/subclass"
cat "$G/functions/hid.usb1/protocol"
cat "$G/functions/hid.usb1/report_length"
xxd "$G/functions/hid.usb1/report_desc"
```

After configuration, the gadget is bound to:

```text
fe980000.usb
```

The resulting device nodes are:

```text
/dev/hidg0  # Keyboard
/dev/hidg1  # Mouse
```

The gadget has previously been tested against a separate Linux host. Both interfaces enumerated successfully and accepted raw HID reports.

**Important:** Rebinding or changing the gadget disconnects the USB devices temporarily. Do not modify the existing configuration without recording it first.

---

## 5. LG webOS application

The LG webOS application sends remote events to the Raspberry Pi over WebSocket.

The connection is configured using:

```javascript
"ws://" + cfg.androidIp + ":" + cfg.androidPort
```

Current configuration:

```javascript
androidIp: "192.168.10.10",
androidPort: 41230
```

The WebSocket uses binary messages:

```javascript
socket.binaryType = "arraybuffer";
```

The application also checks the bridge health endpoint over HTTP.

An initial WebSocket log showing `connection rejected (200 OK)` can be caused by the HTTP health check reaching the server. This does not necessarily mean the WebSocket connection is broken. In testing, the actual WebSocket connection opened successfully afterwards.

---

## 6. WebSocket event protocol

The bridge receives binary messages using the following protocol.

Multi-byte values are little-endian.

| Event | Type | Payload |
|---|---|---|
| Relative pointer | `0x00` | `dx`, `dy` as signed 16-bit integers |
| Absolute pointer | `0x01` | `x`, `y` as unsigned 16-bit integers |
| Scroll | `0x02` | `dy` as signed 16-bit integer |
| Cursor visibility | `0x03` | Boolean byte |
| Key | `0x04` | Key code as uint16 + pressed byte |
| Unicode | `0x05` | Unicode value as uint16 |

Message layouts:

### Relative pointer

```text
Byte 0: 0x00
Bytes 1–2: dx (int16 LE)
Bytes 3–4: dy (int16 LE)
```

### Scroll

```text
Byte 0: 0x02
Bytes 1–2: dy (int16 LE)
```

### Key

```text
Byte 0: 0x04
Bytes 1–2: key code (uint16 LE)
Byte 3: pressed (0 or 1)
```

---

## 7. Current remote-to-HID mappings

The current bridge translates the following LG remote events:

| LG event | LG key code | HID output |
|---|---:|---|
| Back | 461 | Escape |
| D-pad Left | 37 | Left Arrow |
| D-pad Up | 38 | Up Arrow |
| D-pad Right | 39 | Right Arrow |
| D-pad Down | 40 | Down Arrow |
| Wheel click down | 1 | Mouse left button down |
| Wheel click up | 1 | Mouse left button up |
| Pointer movement | — | Relative mouse movement |
| Scroll | — | Mouse wheel |

The Home button generates additional events:

```text
1536 (0x0600)
1013 (0x03f5)
```

These are currently ignored.

Other unrecognised key codes are also ignored.

### Why wheel click is a mouse click

The wheel click was initially considered as an Enter-key event. It was changed to a mouse left-click because the pointer does not necessarily move focus to the item that should be activated.

Testing confirmed that the mouse click reaches the Shield, but the Android TV on-screen keyboard does not respond to it as a letter-selection action.

---

## 8. Bridge implementation

The Python bridge is stored at:

```text
~/lgremote_bridge.py
```

Start it with:

```bash
sudo ~/lgremote-venv/bin/python ~/lgremote_bridge.py
```

It listens on:

```text
0.0.0.0:41230
```

It opens:

```text
/dev/hidg0
/dev/hidg1
```

The bridge uses:

- `websockets.legacy.server.serve`
- An HTTP `/health` handler
- An 8-byte keyboard HID report
- A 4-byte mouse HID report

Mouse reports use:

```python
struct.pack("Bbbb", buttons, dx, dy, wheel)
```

The mouse movement and scrolling functions split large movements into smaller HID reports, keeping each relative movement value within the signed 8-bit range.

The bridge also releases held keyboard keys and the mouse button when a WebSocket connection closes.

### Start-up and testing

Start the bridge:

```bash
sudo ~/lgremote-venv/bin/python ~/lgremote_bridge.py
```

Test the health endpoint from another device:

```bash
curl http://192.168.10.10:41230/health
```

Expected response:

```text
LG Remote Bridge OK
```

---

## 9. Shield-side verification

The Shield's input devices were inspected using ADB.

List input devices:

```bash
adb shell getevent -lp
```

The USB gadget appeared as two separate input devices:

- `event8` — DIY LG Magic Remote HID keyboard
- `event9` — DIY LG Magic Remote HID mouse

The keyboard advertises conventional keys including:

- `KEY_UP`
- `KEY_DOWN`
- `KEY_LEFT`
- `KEY_RIGHT`
- `KEY_ENTER`
- `KEY_ESC`

The mouse advertises:

- `BTN_MOUSE`
- `BTN_RIGHT`
- `BTN_MIDDLE`
- `REL_X`
- `REL_Y`
- `REL_WHEEL`

To inspect incoming events:

```bash
adb shell getevent -l
```

Confirmed observations:

- D-pad presses produce keyboard events on `event8`.
- Back produces `KEY_ESC` events on `event8`.
- Wheel click produces `BTN_MOUSE` down/up events on `event9`.
- Relative pointer movement produces `REL_X` and `REL_Y` events.

This confirms that the Raspberry Pi is successfully sending the expected basic USB HID input to the Shield.

---

## 10. Outstanding issue: Android TV keyboard navigation

The main unresolved problem is the Shield's on-screen keyboard.

The LG remote's D-pad events are reaching the Shield as ordinary keyboard arrow events. They work in some applications, including YouTube browsing.

However, when the YouTube search field is active, the LG remote can move the text cursor within the search field but does not move focus into the on-screen keyboard.

The original NVIDIA Shield remote can navigate the on-screen keyboard normally.

The wheel click is also received by the Shield as a mouse left-click, but it does not select letters on the Android TV keyboard.

This suggests that the issue is not simply a failed USB connection or missing keyboard events. The Shield may treat the original NVIDIA remote differently from a generic USB keyboard and mouse.

### Next investigation

Before changing the working gadget configuration:

1. Inspect and save the existing keyboard and mouse HID report descriptors.
2. Compare the Shield's input-device classification for the original NVIDIA remote and the USB HID gadget.
3. Investigate whether an additional HID interface or a different HID report type could provide the required remote-control navigation behaviour.
4. Test any new interface separately and reversibly.

Possible directions include a Consumer Control HID interface or a gamepad-style interface, but neither has been verified to solve the keyboard-navigation problem.

Do not assume that adding a `KEY_SELECT`-like function automatically makes Android TV treat the device as an NVIDIA remote.

---

## 11. Important system constraints

- Keep the existing Pi-hole installation working.
- Do not change the Pi's Ethernet or DNS configuration.
- Do not install USB gadget Ethernet packages.
- Keep the PoE+ HAT as the Pi's independent power source.
- Record the working USB gadget configuration before experimenting.
- Avoid changing the existing keyboard and mouse descriptors until a new approach is understood.
- Test additional HID interfaces incrementally.

---

## 12. Current project files

Suggested repository structure:

```text
lg-magic-remote-shield-bridge/
├── README.md
├── lgremote_bridge.py
├── config/
│   ├── keyboard-report-descriptor.bin
│   ├── mouse-report-descriptor.bin
│   └── gadget-setup.sh
└── docs/
    ├── shield-input-devices.txt
    └── testing-notes.md
```

The descriptor files and setup script should be captured from the working Pi. They are not included here because the complete descriptor bytes and original gadget-creation commands have not yet been recorded in this documentation.

---

## 13. Current known-good baseline

At the point this documentation was written:

- The Pi USB HID gadget works.
- The Shield recognises the keyboard and mouse.
- The webOS app connects to the Pi.
- Relative pointer movement works.
- Scrolling works.
- Wheel click is received as a mouse left-click.
- D-pad and Back events reach the Shield.
- Full navigation of the Android TV on-screen keyboard remains unresolved.

**Recommendation:** Keep this version as the known-good baseline. Save a copy of the working bridge script and USB gadget descriptors before making further changes.
