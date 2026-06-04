#!/usr/bin/env python3
"""
Focus-independent Galaxy Tab keyboard/mouse daemon.

This daemon reads Linux input devices directly, so it does not depend on the
scrcpy window focus. In laptop mode it only watches the toggle key. In tablet
mode it EVIOCGRABs the configured devices, so GNOME/fcitx do not receive those
events, and forwards keyboard/mouse HID reports to the selected backend.

Backends:
  log  - print HID reports for dry-run testing.
  aoa  - send HID reports with Android Open Accessory 2.0 HID control requests.

The AOA backend is intentionally isolated so it can be replaced later by an
ADB/UHID backend without changing input capture/state management.
"""

from __future__ import annotations

import argparse
import ctypes
import fcntl
import os
import selectors
import signal
import struct
import sys
import time
from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence, Tuple


EVENT = struct.Struct("llHHi")
EVIOCGRAB = 0x40044590

EV_SYN = 0
EV_KEY = 1
EV_REL = 2
EV_ABS = 3

SYN_REPORT = 0

REL_X = 0
REL_Y = 1
REL_HWHEEL = 6
REL_WHEEL = 8

ABS_X = 0
ABS_Y = 1
ABS_MT_SLOT = 47
ABS_MT_POSITION_X = 53
ABS_MT_POSITION_Y = 54
ABS_MT_TRACKING_ID = 57

BTN_LEFT = 272
BTN_RIGHT = 273
BTN_MIDDLE = 274
BTN_TOUCH = 330

KEY_RIGHTCTRL = 97
KEY_RIGHTSHIFT = 54

ANDROID_VIDS = {0x04E8, 0x18D1}


MODIFIER_BITS = {
    29: 0x01,   # KEY_LEFTCTRL
    42: 0x02,   # KEY_LEFTSHIFT
    56: 0x04,   # KEY_LEFTALT
    125: 0x08,  # KEY_LEFTMETA
    97: 0x10,   # KEY_RIGHTCTRL
    54: 0x20,   # KEY_RIGHTSHIFT
    100: 0x40,  # KEY_RIGHTALT
    126: 0x80,  # KEY_RIGHTMETA
}

KEY_TO_HID = {
    # Letters
    30: 0x04, 48: 0x05, 46: 0x06, 32: 0x07, 18: 0x08, 33: 0x09,
    34: 0x0A, 35: 0x0B, 23: 0x0C, 36: 0x0D, 37: 0x0E, 38: 0x0F,
    50: 0x10, 49: 0x11, 24: 0x12, 25: 0x13, 16: 0x14, 19: 0x15,
    31: 0x16, 20: 0x17, 22: 0x18, 47: 0x19, 17: 0x1A, 45: 0x1B,
    21: 0x1C, 44: 0x1D,
    # Number row
    2: 0x1E, 3: 0x1F, 4: 0x20, 5: 0x21, 6: 0x22,
    7: 0x23, 8: 0x24, 9: 0x25, 10: 0x26, 11: 0x27,
    # Common controls
    28: 0x28,   # ENTER
    1: 0x29,    # ESC
    14: 0x2A,   # BACKSPACE
    15: 0x2B,   # TAB
    57: 0x2C,   # SPACE
    12: 0x2D, 13: 0x2E, 26: 0x2F, 27: 0x30, 43: 0x31,
    39: 0x33, 40: 0x34, 41: 0x35, 51: 0x36, 52: 0x37, 53: 0x38,
    58: 0x39,   # CAPSLOCK
    # Function keys
    59: 0x3A, 60: 0x3B, 61: 0x3C, 62: 0x3D, 63: 0x3E, 64: 0x3F,
    65: 0x40, 66: 0x41, 67: 0x42, 68: 0x43, 87: 0x44, 88: 0x45,
    # Navigation/editing
    99: 0x46, 70: 0x47, 110: 0x49, 102: 0x4A, 104: 0x4B,
    111: 0x4C, 107: 0x4D, 109: 0x4E, 106: 0x4F, 105: 0x50,
    108: 0x51, 103: 0x52,
    # Keypad
    69: 0x53, 98: 0x54, 55: 0x55, 74: 0x56, 78: 0x57,
    79: 0x59, 80: 0x5A, 81: 0x5B, 75: 0x5C, 76: 0x5D,
    77: 0x5E, 71: 0x5F, 72: 0x60, 73: 0x61, 82: 0x62,
    83: 0x63, 86: 0x64,
    # Korean/Japanese language keys where available.
    122: 0x90,  # KEY_HANGUEL/HANGEUL -> Keyboard LANG1
    123: 0x91,  # KEY_HANJA -> Keyboard LANG2
}


KEYBOARD_DESCRIPTOR = bytes([
    0x05, 0x01,        # Usage Page (Generic Desktop)
    0x09, 0x06,        # Usage (Keyboard)
    0xA1, 0x01,        # Collection (Application)
    0x05, 0x07,        #   Usage Page (Keyboard)
    0x19, 0xE0,        #   Usage Minimum (LeftControl)
    0x29, 0xE7,        #   Usage Maximum (Right GUI)
    0x15, 0x00,        #   Logical Minimum (0)
    0x25, 0x01,        #   Logical Maximum (1)
    0x75, 0x01,        #   Report Size (1)
    0x95, 0x08,        #   Report Count (8)
    0x81, 0x02,        #   Input (Data,Var,Abs)
    0x95, 0x01,        #   Report Count (1)
    0x75, 0x08,        #   Report Size (8)
    0x81, 0x01,        #   Input (Const,Array,Abs)
    0x95, 0x05,        #   Report Count (5)
    0x75, 0x01,        #   Report Size (1)
    0x05, 0x08,        #   Usage Page (LEDs)
    0x19, 0x01,        #   Usage Minimum (Num Lock)
    0x29, 0x05,        #   Usage Maximum (Kana)
    0x91, 0x02,        #   Output (Data,Var,Abs)
    0x95, 0x01,        #   Report Count (1)
    0x75, 0x03,        #   Report Size (3)
    0x91, 0x01,        #   Output (Const,Array,Abs)
    0x95, 0x06,        #   Report Count (6)
    0x75, 0x08,        #   Report Size (8)
    0x15, 0x00,        #   Logical Minimum (0)
    0x26, 0xFF, 0x00,  #   Logical Maximum (255)
    0x05, 0x07,        #   Usage Page (Keyboard)
    0x19, 0x00,        #   Usage Minimum (Reserved)
    0x2A, 0xFF, 0x00,  #   Usage Maximum (255)
    0x81, 0x00,        #   Input (Data,Array,Abs)
    0xC0,              # End Collection
])

MOUSE_DESCRIPTOR = bytes([
    0x05, 0x01,        # Usage Page (Generic Desktop)
    0x09, 0x02,        # Usage (Mouse)
    0xA1, 0x01,        # Collection (Application)
    0x09, 0x01,        #   Usage (Pointer)
    0xA1, 0x00,        #   Collection (Physical)
    0x05, 0x09,        #     Usage Page (Button)
    0x19, 0x01,        #     Usage Minimum (1)
    0x29, 0x05,        #     Usage Maximum (5)
    0x15, 0x00,        #     Logical Minimum (0)
    0x25, 0x01,        #     Logical Maximum (1)
    0x95, 0x05,        #     Report Count (5)
    0x75, 0x01,        #     Report Size (1)
    0x81, 0x02,        #     Input (Data,Var,Abs)
    0x95, 0x01,        #     Report Count (1)
    0x75, 0x03,        #     Report Size (3)
    0x81, 0x01,        #     Input (Const,Array,Abs)
    0x05, 0x01,        #     Usage Page (Generic Desktop)
    0x09, 0x30,        #     Usage (X)
    0x09, 0x31,        #     Usage (Y)
    0x09, 0x38,        #     Usage (Wheel)
    0x15, 0x81,        #     Logical Minimum (-127)
    0x25, 0x7F,        #     Logical Maximum (127)
    0x75, 0x08,        #     Report Size (8)
    0x95, 0x03,        #     Report Count (3)
    0x81, 0x06,        #     Input (Data,Var,Rel)
    0xC0,              #   End Collection
    0xC0,              # End Collection
])


def clamp_i8(value: int) -> int:
    return max(-127, min(127, value))


def signed_byte(value: int) -> int:
    return value & 0xFF


class HidBackend:
    def start(self) -> None:
        pass

    def stop(self) -> None:
        pass

    def keyboard(self, report: bytes) -> None:
        raise NotImplementedError

    def mouse(self, buttons: int, dx: int, dy: int, wheel: int) -> None:
        raise NotImplementedError


class LogBackend(HidBackend):
    def keyboard(self, report: bytes) -> None:
        print(f"keyboard {report.hex()}", flush=True)

    def mouse(self, buttons: int, dx: int, dy: int, wheel: int) -> None:
        print(f"mouse buttons={buttons:#04x} dx={dx} dy={dy} wheel={wheel}", flush=True)


class LibusbDeviceDescriptor(ctypes.Structure):
    _fields_ = [
        ("bLength", ctypes.c_uint8),
        ("bDescriptorType", ctypes.c_uint8),
        ("bcdUSB", ctypes.c_uint16),
        ("bDeviceClass", ctypes.c_uint8),
        ("bDeviceSubClass", ctypes.c_uint8),
        ("bDeviceProtocol", ctypes.c_uint8),
        ("bMaxPacketSize0", ctypes.c_uint8),
        ("idVendor", ctypes.c_uint16),
        ("idProduct", ctypes.c_uint16),
        ("bcdDevice", ctypes.c_uint16),
        ("iManufacturer", ctypes.c_uint8),
        ("iProduct", ctypes.c_uint8),
        ("iSerialNumber", ctypes.c_uint8),
        ("bNumConfigurations", ctypes.c_uint8),
    ]


class AoaBackend(HidBackend):
    ACCESSORY_REGISTER_HID = 54
    ACCESSORY_UNREGISTER_HID = 55
    ACCESSORY_SET_HID_REPORT_DESC = 56
    ACCESSORY_SEND_HID_EVENT = 57

    KEYBOARD_ID = 1
    MOUSE_ID = 2

    def __init__(self, vid: Optional[int] = None, pid: Optional[int] = None) -> None:
        self.vid = vid
        self.pid = pid
        self.lib = ctypes.CDLL("libusb-1.0.so.0")
        self.ctx = ctypes.c_void_p()
        self.handle = ctypes.c_void_p()
        self._setup_libusb()

    def _setup_libusb(self) -> None:
        self.lib.libusb_init.argtypes = [ctypes.POINTER(ctypes.c_void_p)]
        self.lib.libusb_init.restype = ctypes.c_int
        self.lib.libusb_exit.argtypes = [ctypes.c_void_p]
        self.lib.libusb_get_device_list.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))]
        self.lib.libusb_get_device_list.restype = ctypes.c_ssize_t
        self.lib.libusb_free_device_list.argtypes = [ctypes.POINTER(ctypes.c_void_p), ctypes.c_int]
        self.lib.libusb_get_device_descriptor.argtypes = [ctypes.c_void_p, ctypes.POINTER(LibusbDeviceDescriptor)]
        self.lib.libusb_get_device_descriptor.restype = ctypes.c_int
        self.lib.libusb_open.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
        self.lib.libusb_open.restype = ctypes.c_int
        self.lib.libusb_close.argtypes = [ctypes.c_void_p]
        self.lib.libusb_control_transfer.argtypes = [
            ctypes.c_void_p,
            ctypes.c_uint8,
            ctypes.c_uint8,
            ctypes.c_uint16,
            ctypes.c_uint16,
            ctypes.POINTER(ctypes.c_ubyte),
            ctypes.c_uint16,
            ctypes.c_uint,
        ]
        self.lib.libusb_control_transfer.restype = ctypes.c_int

    def start(self) -> None:
        rc = self.lib.libusb_init(ctypes.byref(self.ctx))
        if rc != 0:
            raise RuntimeError(f"libusb_init failed: {rc}")
        self.handle = self._open_android_device()
        self._register_hid(self.KEYBOARD_ID, KEYBOARD_DESCRIPTOR)
        self._register_hid(self.MOUSE_ID, MOUSE_DESCRIPTOR)

    def stop(self) -> None:
        if self.handle:
            try:
                self._control(self.ACCESSORY_UNREGISTER_HID, self.KEYBOARD_ID, 0, b"")
                self._control(self.ACCESSORY_UNREGISTER_HID, self.MOUSE_ID, 0, b"")
            except Exception:
                pass
            self.lib.libusb_close(self.handle)
            self.handle = ctypes.c_void_p()
        if self.ctx:
            self.lib.libusb_exit(self.ctx)
            self.ctx = ctypes.c_void_p()

    def keyboard(self, report: bytes) -> None:
        self._control(self.ACCESSORY_SEND_HID_EVENT, self.KEYBOARD_ID, 0, report)

    def mouse(self, buttons: int, dx: int, dy: int, wheel: int) -> None:
        report = bytes([
            buttons & 0x1F,
            signed_byte(clamp_i8(dx)),
            signed_byte(clamp_i8(dy)),
            signed_byte(clamp_i8(wheel)),
        ])
        self._control(self.ACCESSORY_SEND_HID_EVENT, self.MOUSE_ID, 0, report)

    def _open_android_device(self) -> ctypes.c_void_p:
        devices = ctypes.POINTER(ctypes.c_void_p)()
        count = self.lib.libusb_get_device_list(self.ctx, ctypes.byref(devices))
        if count < 0:
            raise RuntimeError(f"libusb_get_device_list failed: {count}")
        try:
            for index in range(count):
                dev = devices[index]
                desc = LibusbDeviceDescriptor()
                if self.lib.libusb_get_device_descriptor(dev, ctypes.byref(desc)) != 0:
                    continue
                if self.vid is not None and desc.idVendor != self.vid:
                    continue
                if self.pid is not None and desc.idProduct != self.pid:
                    continue
                if self.vid is None and desc.idVendor not in ANDROID_VIDS:
                    continue
                handle = ctypes.c_void_p()
                rc = self.lib.libusb_open(dev, ctypes.byref(handle))
                if rc != 0:
                    continue
                print(f"AOA USB device opened: {desc.idVendor:04x}:{desc.idProduct:04x}", file=sys.stderr)
                return handle
        finally:
            self.lib.libusb_free_device_list(devices, 1)
        raise RuntimeError("no openable Android USB device found for AOA HID")

    def _register_hid(self, hid_id: int, descriptor: bytes) -> None:
        self._control(self.ACCESSORY_REGISTER_HID, hid_id, len(descriptor), b"")
        self._control(self.ACCESSORY_SET_HID_REPORT_DESC, hid_id, 0, descriptor)

    def _control(self, request: int, value: int, index: int, data: bytes) -> None:
        buf = None
        if data:
            buf = (ctypes.c_ubyte * len(data)).from_buffer_copy(data)
        rc = self.lib.libusb_control_transfer(
            self.handle,
            0x40,  # USB_DIR_OUT | USB_TYPE_VENDOR
            request,
            value,
            index,
            buf,
            len(data),
            1000,
        )
        if rc < 0:
            raise RuntimeError(f"AOA control transfer failed request={request} rc={rc}")


@dataclass
class InputEvent:
    event_type: int
    code: int
    value: int


class InputDevice:
    def __init__(self, path: str, role: str) -> None:
        self.path = path
        self.role = role
        self.fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
        self.grabbed = False

    def close(self) -> None:
        self.grab(False)
        os.close(self.fd)

    def grab(self, enabled: bool) -> None:
        if self.grabbed == enabled:
            return
        fcntl.ioctl(self.fd, EVIOCGRAB, 1 if enabled else 0)
        self.grabbed = enabled

    def read_events(self) -> Iterable[InputEvent]:
        try:
            data = os.read(self.fd, EVENT.size * 64)
        except BlockingIOError:
            return []
        events: List[InputEvent] = []
        for offset in range(0, len(data) - EVENT.size + 1, EVENT.size):
            _, _, event_type, code, value = EVENT.unpack_from(data, offset)
            events.append(InputEvent(event_type, code, value))
        return events


class KeyboardHidState:
    def __init__(self, backend: HidBackend) -> None:
        self.backend = backend
        self.modifiers = 0
        self.keys: List[int] = []

    def handle(self, code: int, pressed: bool) -> None:
        if code in MODIFIER_BITS:
            if pressed:
                self.modifiers |= MODIFIER_BITS[code]
            else:
                self.modifiers &= ~MODIFIER_BITS[code]
            self.flush()
            return
        hid = KEY_TO_HID.get(code)
        if hid is None:
            return
        if pressed and hid not in self.keys:
            self.keys.append(hid)
        elif not pressed and hid in self.keys:
            self.keys.remove(hid)
        if len(self.keys) > 6:
            self.keys = self.keys[-6:]
        self.flush()

    def release_all(self) -> None:
        had_state = self.modifiers != 0 or bool(self.keys)
        self.modifiers = 0
        self.keys.clear()
        if had_state:
            self.flush()

    def flush(self) -> None:
        report = bytes([self.modifiers, 0, *self.keys[:6], *([0] * (6 - len(self.keys[:6])))])
        self.backend.keyboard(report)


class PointerState:
    def __init__(self, backend: HidBackend, touchpad_scale: float, scroll_scale: float) -> None:
        self.backend = backend
        self.touchpad_scale = touchpad_scale
        self.scroll_scale = scroll_scale
        self.buttons = 0
        self.rel_dx = 0
        self.rel_dy = 0
        self.rel_wheel = 0
        self.scroll_acc_y = 0.0
        self.touching = False
        self.mt_seen = False
        self.current_slot = 0
        self.slots: Dict[int, Dict[str, Optional[int]]] = {}
        self.prev_centroid: Optional[Tuple[float, float]] = None
        self.prev_contact_count = 0

    def release_all(self) -> None:
        had_buttons = self.buttons != 0
        self.buttons = 0
        self.rel_dx = 0
        self.rel_dy = 0
        self.rel_wheel = 0
        self.scroll_acc_y = 0.0
        self.touching = False
        self.prev_centroid = None
        self.prev_contact_count = 0
        self.slots.clear()
        if had_buttons:
            self.backend.mouse(0, 0, 0, 0)

    def handle(self, event: InputEvent) -> None:
        if event.event_type == EV_KEY:
            bit = {BTN_LEFT: 0x01, BTN_RIGHT: 0x02, BTN_MIDDLE: 0x04}.get(event.code)
            if bit is not None:
                if event.value:
                    self.buttons |= bit
                else:
                    self.buttons &= ~bit
                self.backend.mouse(self.buttons, 0, 0, 0)
            elif event.code == BTN_TOUCH:
                self.touching = bool(event.value)
                if not self.touching:
                    self.prev_centroid = None
                    self.prev_contact_count = 0
                    self.slots.clear()
        elif event.event_type == EV_REL:
            if event.code == REL_X:
                self.rel_dx += event.value
            elif event.code == REL_Y:
                self.rel_dy += event.value
            elif event.code in (REL_WHEEL, REL_HWHEEL):
                self.rel_wheel += event.value
        elif event.event_type == EV_ABS:
            self._handle_abs(event.code, event.value)
        elif event.event_type == EV_SYN and event.code == SYN_REPORT:
            self.flush()

    def _slot(self) -> Dict[str, Optional[int]]:
        return self.slots.setdefault(self.current_slot, {"tracking_id": None, "x": None, "y": None})

    def _handle_abs(self, code: int, value: int) -> None:
        if code == ABS_MT_SLOT:
            self.mt_seen = True
            self.current_slot = value
            self._slot()
            return
        if code == ABS_MT_TRACKING_ID:
            self.mt_seen = True
            slot = self._slot()
            slot["tracking_id"] = value if value >= 0 else None
            if value < 0:
                slot["x"] = None
                slot["y"] = None
            return
        if code == ABS_MT_POSITION_X:
            self.mt_seen = True
            self._slot()["x"] = value
            return
        if code == ABS_MT_POSITION_Y:
            self.mt_seen = True
            self._slot()["y"] = value
            return
        # Non-MT ABS_X/Y are intentionally ignored once MT events are present.
        # libinput-style touchpads expose both; using ABS_X/Y during multi-touch
        # leaks two/three-finger gestures as bogus cursor movement.

    def flush(self) -> None:
        dx = self.rel_dx
        dy = self.rel_dy
        wheel = self.rel_wheel
        self.rel_dx = self.rel_dy = self.rel_wheel = 0

        if self.mt_seen:
            mt_dx, mt_dy, mt_wheel = self._flush_multitouch()
            dx += mt_dx
            dy += mt_dy
            wheel += mt_wheel

        while dx or dy or wheel:
            step_dx = clamp_i8(dx)
            step_dy = clamp_i8(dy)
            step_wheel = clamp_i8(wheel)
            self.backend.mouse(self.buttons, step_dx, step_dy, step_wheel)
            dx -= step_dx
            dy -= step_dy
            wheel -= step_wheel

    def _flush_multitouch(self) -> Tuple[int, int, int]:
        contacts = [
            (slot["x"], slot["y"])
            for slot in self.slots.values()
            if slot.get("tracking_id") is not None and slot.get("x") is not None and slot.get("y") is not None
        ]
        count = len(contacts)
        if count == 0:
            self.prev_centroid = None
            self.prev_contact_count = 0
            return 0, 0, 0

        cx = sum(x for x, _ in contacts if x is not None) / count
        cy = sum(y for _, y in contacts if y is not None) / count
        centroid = (cx, cy)

        if self.prev_contact_count != count or self.prev_centroid is None:
            self.prev_contact_count = count
            self.prev_centroid = centroid
            return 0, 0, 0

        raw_dx = centroid[0] - self.prev_centroid[0]
        raw_dy = centroid[1] - self.prev_centroid[1]
        self.prev_centroid = centroid

        if count == 1:
            return int(raw_dx * self.touchpad_scale), int(raw_dy * self.touchpad_scale), 0
        if count == 2:
            self.scroll_acc_y += raw_dy * self.scroll_scale
            wheel = int(self.scroll_acc_y)
            self.scroll_acc_y -= wheel
            return 0, 0, -wheel

        # HID mouse cannot represent 3+ finger touchpad gestures. Suppress them
        # instead of leaking the centroid as accidental pointer movement.
        self.scroll_acc_y = 0.0
        return 0, 0, 0


class TabletKvmDaemon:
    def __init__(self, args: argparse.Namespace, backend: HidBackend) -> None:
        self.args = args
        self.backend = backend
        self.devices: List[InputDevice] = []
        self.selector = selectors.DefaultSelector()
        self.tablet_mode = False
        self.backend_connected = False
        self.next_connect_attempt = 0.0
        self.running = True
        self.keyboard_state = KeyboardHidState(backend)
        self.pointer_state = PointerState(backend, args.touchpad_scale, args.scroll_scale)

    def start(self) -> None:
        self._open_devices()
        signal.signal(signal.SIGINT, self._stop_signal)
        signal.signal(signal.SIGTERM, self._stop_signal)
        self.try_connect_backend(force=True)
        if self.args.start_tablet:
            self.enter_tablet_mode()
        print("tablet-kvmd ready. Right Ctrl toggles laptop/tablet mode.", file=sys.stderr)
        deadline = time.monotonic() + self.args.duration if self.args.duration else None
        while self.running:
            if deadline and time.monotonic() >= deadline:
                break
            if not self.backend_connected:
                self.try_connect_backend()
            for key, _ in self.selector.select(timeout=0.25):
                device = key.data
                for event in device.read_events():
                    self._handle_event(device, event)

    def stop(self) -> None:
        self.set_tablet_mode(False)
        for device in self.devices:
            self.selector.unregister(device.fd)
            device.close()
        self.devices.clear()
        self.disconnect_backend()

    def _stop_signal(self, _signum: int, _frame: object) -> None:
        self.running = False

    def _open_devices(self) -> None:
        paths = [(self.args.keyboard, "keyboard")]
        for path in self.args.pointer:
            paths.append((path, "pointer"))
        for path, role in paths:
            if not os.path.exists(path):
                print(f"warning: input device missing: {path}", file=sys.stderr)
                continue
            device = InputDevice(path, role)
            self.devices.append(device)
            self.selector.register(device.fd, selectors.EVENT_READ, device)
            print(f"input {role}: {path}", file=sys.stderr)
        if not self.devices:
            raise RuntimeError("no input devices opened")

    def try_connect_backend(self, force: bool = False) -> bool:
        if self.backend_connected:
            return True
        now = time.monotonic()
        if not force and now < self.next_connect_attempt:
            return False
        self.next_connect_attempt = now + self.args.reconnect_interval
        try:
            self.backend.start()
        except Exception as exc:
            print(f"backend unavailable: {exc}", file=sys.stderr)
            self.disconnect_backend()
            return False
        self.backend_connected = True
        print("backend=connected", file=sys.stderr)
        return True

    def disconnect_backend(self) -> None:
        if self.backend_connected:
            print("backend=disconnected", file=sys.stderr)
        try:
            self.backend.stop()
        except Exception:
            pass
        self.backend_connected = False

    def enter_tablet_mode(self) -> None:
        if self.tablet_mode:
            return
        if not self.try_connect_backend(force=True):
            print("staying in laptop mode because backend is unavailable", file=sys.stderr)
            return
        try:
            self.set_tablet_mode(True)
        except Exception as exc:
            print(f"staying in laptop mode because input grab failed: {exc}", file=sys.stderr)
            self.set_tablet_mode(False, release_keyboard=False)

    def set_tablet_mode(self, enabled: bool, release_keyboard: bool = True) -> None:
        if self.tablet_mode == enabled:
            return
        if not enabled:
            self.tablet_mode = False
            for device in self.devices:
                device.grab(False)
            if release_keyboard and self.backend_connected:
                try:
                    self.keyboard_state.release_all()
                    self.pointer_state.release_all()
                except Exception as exc:
                    print(f"keyboard release failed while leaving tablet mode: {exc}", file=sys.stderr)
                    self.disconnect_backend()
            mode = "laptop"
            print(f"mode={mode}", file=sys.stderr)
            return

        if not self.backend_connected:
            print("cannot enter tablet mode: backend is not connected", file=sys.stderr)
            return
        try:
            for device in self.devices:
                device.grab(True)
        except Exception:
            for device in self.devices:
                device.grab(False)
            raise
        self.tablet_mode = True
        mode = "tablet" if enabled else "laptop"
        print(f"mode={mode}", file=sys.stderr)

    def emergency_laptop_mode(self, reason: str) -> None:
        print(f"emergency laptop mode: {reason}", file=sys.stderr)
        self.set_tablet_mode(False, release_keyboard=False)
        self.disconnect_backend()

    def _handle_event(self, device: InputDevice, event: InputEvent) -> None:
        if device.role == "keyboard" and event.event_type == EV_KEY and event.value == 1:
            if event.code == KEY_RIGHTCTRL:
                if self.tablet_mode:
                    self.set_tablet_mode(False)
                else:
                    self.enter_tablet_mode()
                return
            if event.code == KEY_RIGHTSHIFT:
                print("Right Shift reserved for future system-shortcut policy.", file=sys.stderr)
                return
        if not self.tablet_mode:
            return
        if device.role == "keyboard" and event.event_type == EV_KEY and event.value in (0, 1):
            if event.code in (KEY_RIGHTCTRL, KEY_RIGHTSHIFT):
                return
            try:
                self.keyboard_state.handle(event.code, event.value == 1)
            except Exception as exc:
                self.emergency_laptop_mode(str(exc))
        elif device.role == "pointer":
            try:
                self.pointer_state.handle(event)
            except Exception as exc:
                self.emergency_laptop_mode(str(exc))

def build_backend(args: argparse.Namespace) -> HidBackend:
    if args.backend == "log":
        return LogBackend()
    if args.backend == "aoa":
        return AoaBackend(args.usb_vid, args.usb_pid)
    raise ValueError(args.backend)


def parse_int_auto(value: str) -> int:
    return int(value, 0)


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Focus-independent Galaxy Tab KVM daemon")
    parser.add_argument("--backend", choices=["log", "aoa"], default="aoa")
    parser.add_argument("--keyboard", default="/dev/input/by-path/platform-i8042-serio-0-event-kbd")
    parser.add_argument(
        "--pointer",
        action="append",
        default=[
            "/dev/input/by-path/platform-i8042-serio-1-event-mouse",
            "/dev/input/by-path/pci-0000:00:15.0-platform-i2c_designware.0-event-mouse",
        ],
        help="Pointer event device. May be passed multiple times.",
    )
    parser.add_argument("--touchpad-scale", type=float, default=0.25)
    parser.add_argument("--scroll-scale", type=float, default=0.03)
    parser.add_argument("--start-tablet", action="store_true")
    parser.add_argument("--duration", type=float, default=0.0, help="Exit after N seconds; useful for smoke tests.")
    parser.add_argument("--reconnect-interval", type=float, default=2.0)
    parser.add_argument("--usb-vid", type=parse_int_auto)
    parser.add_argument("--usb-pid", type=parse_int_auto)
    return parser.parse_args(argv)


def main(argv: Sequence[str]) -> int:
    args = parse_args(argv)
    daemon = TabletKvmDaemon(args, build_backend(args))
    try:
        daemon.start()
    except Exception as exc:
        print(f"tablet-kvmd: {exc}", file=sys.stderr)
        return 1
    finally:
        daemon.stop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
