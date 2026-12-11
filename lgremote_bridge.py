
#!/usr/bin/env python3

import asyncio
import logging
import struct

import websockets
from websockets.legacy.server import serve

# --------------------------------------------------
# Configuration
# --------------------------------------------------

HOST = "0.0.0.0"
PORT = 41230

KEYBOARD_DEVICE = "/dev/hidg0"
MOUSE_DEVICE = "/dev/hidg1"

WHEEL_CLICK_CODE = 1

# --------------------------------------------------
# Logging
# --------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s"
)

log = logging.getLogger("lgremote")

# --------------------------------------------------
# USB HID devices
# --------------------------------------------------

kbd = open(KEYBOARD_DEVICE, "wb", buffering=0)
mouse = open(MOUSE_DEVICE, "wb", buffering=0)

held_keys = set()
left_button_pressed = False

# --------------------------------------------------
# LG key codes -> USB HID keyboard usages
# --------------------------------------------------

KEY_MAP = {
    461: 0x29,     # Back -> Escape

    37: 0x50,      # Left
    38: 0x52,      # Up
    39: 0x4F,      # Right
    40: 0x51,      # Down
}

# Home codes 1536 and 1013 intentionally ignored.

# --------------------------------------------------
# Keyboard reports
# --------------------------------------------------

def keyboard_report():
    keys = sorted(held_keys)[:6]

    report = bytearray(8)

    for i, key in enumerate(keys):
        report[2 + i] = key

    kbd.write(report)


def key_down(hid_code):
    held_keys.add(hid_code)
    keyboard_report()


def key_up(hid_code):
    held_keys.discard(hid_code)
    keyboard_report()


def release_all_keys():
    held_keys.clear()
    keyboard_report()


# --------------------------------------------------
# Mouse reports
# --------------------------------------------------

def mouse_report(buttons=0, dx=0, dy=0, wheel=0):

    dx = max(-127, min(127, dx))
    dy = max(-127, min(127, dy))
    wheel = max(-127, min(127, wheel))

    report = struct.pack(
        "Bbbb",
        buttons & 0x07,
        dx,
        dy,
        wheel
    )

    mouse.write(report)


def send_mouse_movement(dx, dy):

    while dx != 0 or dy != 0:

        step_x = max(-127, min(127, dx))
        step_y = max(-127, min(127, dy))

        mouse_report(
            buttons=1 if left_button_pressed else 0,
            dx=step_x,
            dy=step_y
        )

        dx -= step_x
        dy -= step_y


def send_scroll(amount):

    while amount != 0:

        step = max(-127, min(127, amount))

        mouse_report(
            buttons=1 if left_button_pressed else 0,
            wheel=step
        )

        amount -= step


def wheel_click(pressed):
    global left_button_pressed

    left_button_pressed = bool(pressed)

    mouse_report(
        buttons=0x01 if left_button_pressed else 0
    )

    log.info(
        "Wheel click -> Mouse LEFT %s",
        "down" if pressed else "up"
    )


# --------------------------------------------------
# LG binary protocol
# --------------------------------------------------

async def handle_message(message):

    if not isinstance(message, bytes):
        return

    if len(message) < 1:
        return

    event_type = message[0]

    # ----------------------------------------------
    # 0x00: Relative pointer movement
    # ----------------------------------------------

    if event_type == 0x00:

        if len(message) < 5:
            return

        dx, dy = struct.unpack_from("<hh", message, 1)

        send_mouse_movement(dx, dy)

    # ----------------------------------------------
    # 0x01: Absolute pointer position (ignored)
    # ----------------------------------------------

    elif event_type == 0x01:

        pass

    # ----------------------------------------------
    # 0x02: Scroll
    # ----------------------------------------------

    elif event_type == 0x02:

        if len(message) < 3:
            return

        dy = struct.unpack_from("<h", message, 1)[0]

        send_scroll(dy)

    # ----------------------------------------------
    # 0x03: Cursor visibility
    # ----------------------------------------------

    elif event_type == 0x03:

        pass

    # ----------------------------------------------
    # 0x04: Key event
    # ----------------------------------------------

    elif event_type == 0x04:

        if len(message) < 4:
            return

        keycode, pressed = struct.unpack_from("<HB", message, 1)

        # Wheel click -> mouse left button
        if keycode == WHEEL_CLICK_CODE:

            wheel_click(pressed)
            return

        # D-pad and Back -> keyboard HID
        hid_code = KEY_MAP.get(keycode)

        if hid_code is None:
            log.debug(
                "Ignoring key code %d (0x%04x)",
                keycode,
                keycode
            )
            return

        if pressed:

            key_down(hid_code)

            log.info(
                "Key %d -> HID 0x%02x down",
                keycode,
                hid_code
            )

        else:

            key_up(hid_code)

            log.info(
                "Key %d -> HID 0x%02x up",
                keycode,
                hid_code
            )

    # ----------------------------------------------
    # 0x05: Unicode (ignored)
    # ----------------------------------------------

    elif event_type == 0x05:

        pass

    else:

        log.debug(
            "Ignoring event type 0x%02x",
            event_type
        )


# --------------------------------------------------
# WebSocket handler
# --------------------------------------------------

async def websocket_handler(websocket):

    log.info(
        "LG app connected from %s",
        websocket.remote_address
    )

    try:

        async for message in websocket:

            await handle_message(message)

    except websockets.exceptions.ConnectionClosed:
        pass

    except Exception:

        log.exception("WebSocket handler error")

    finally:

        release_all_keys()

        wheel_click(False)

        log.info("Connection closed")


# --------------------------------------------------
# HTTP health endpoint
# --------------------------------------------------

async def process_request(path, request_headers):

    if path == "/health":

        return (
            200,
            [("Content-Type", "text/plain")],
            b"LG Remote Bridge OK\n"
        )

    return None


# --------------------------------------------------
# Main
# --------------------------------------------------

async def main():

    log.info(
        "Starting LG Remote Bridge on %s:%d",
        HOST,
        PORT
    )

    async with serve(
        websocket_handler,
        HOST,
        PORT,
        process_request=process_request,
        max_size=1024
    ):

        log.info("WebSocket server ready")

        await asyncio.Future()


if __name__ == "__main__":

    try:
        asyncio.run(main())

    except KeyboardInterrupt:
        log.info("Bridge stopped")

    finally:
        try:
            release_all_keys()
            wheel_click(False)
            kbd.close()
            mouse.close()
        except Exception:
            pass

