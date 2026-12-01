"""Rane SL3 control interface (USB interface 3).

Protocol from pepeleedj/Rane-SL3-Macos-ARM-Driver, docs/SL3-COMMANDS.md
(firmware 2.31/2.50): 64-byte reports on EP 0x01 OUT / 0x81 IN,
[0] opcode, [1..4] tag, [5..] arguments; replies echo opcode and tag.

  0x01  firmware version        0x0a  USB state (2 = high speed)
  0x30  sample rate             0x32  the 22 control bytes in [5..26]
  0x33  [5] idx [6] 1 [7] v     set one control byte
  0x35  six overload flags

Control bytes 8 / 14 / 20 are the output source for Aux (CH1-2), Left deck
(CH3-4) and Right deck (CH5-6): 1 = USB audio, 0 = analogue thru. Bytes 0-2
are the LINE/PHONO switches.

Only the opcodes in SAFE are sent, and 0x33 only to bytes 8/14/20 with 0 or 1.
0x02/0x16/0x17 write the boot EEPROM and 0x1a/0x1b re-enumerate the box.
The sample rate is left to the kernel driver, which sets it per stream.
"""
import time

import usb.core
import usb.util

VID, PID, IFACE = 0x1cc5, 0x0001, 3
EP_OUT, EP_IN = 0x01, 0x81
SAFE = {0x00, 0x01, 0x0a, 0x30, 0x32, 0x33, 0x35}

OUTPUTS = ("aux", "left", "right")
ROUTE_BYTE = {"aux": 8, "left": 14, "right": 20}
LABEL = {"aux": "Aux (CH1-2)", "left": "Left deck (CH3-4)", "right": "Right deck (CH5-6)"}
USB, THRU = 1, 0


class SL3Error(Exception):
    pass


class SL3:
    """Claims interface 3 for the duration of a `with` block."""

    def __init__(self, wait=0.0):
        self.dev = None
        end = time.time() + wait
        while True:
            self.dev = usb.core.find(idVendor=VID, idProduct=PID)
            if self.dev is not None or time.time() >= end:
                break
            time.sleep(0.25)
        if self.dev is None:
            raise SL3Error("SL3 (1cc5:0001) not found")
        self.detached = False
        self.tag = int(time.time() * 1000) & 0xFFFFFFFF

    def __enter__(self):
        last = None
        for _ in range(12):
            try:
                if self.dev.is_kernel_driver_active(IFACE):
                    self.dev.detach_kernel_driver(IFACE)
                    self.detached = True
                usb.util.claim_interface(self.dev, IFACE)
                return self
            except usb.core.USBError as e:
                last = e
                time.sleep(0.25)
        raise SL3Error(f"could not claim the SL3 control interface: {last}")

    def __exit__(self, *exc):
        try:
            usb.util.release_interface(self.dev, IFACE)
            usb.util.dispose_resources(self.dev)
        except usb.core.USBError:
            pass
        if self.detached:
            try:
                self.dev.attach_kernel_driver(IFACE)
            except usb.core.USBError:
                pass
        return False

    def cmd(self, op, args=b""):
        """Send one command; return the reply with the same opcode and tag."""
        if op not in SAFE:
            raise SL3Error(f"refusing opcode 0x{op:02x}")
        if op == 0x33 and not (args[0] in ROUTE_BYTE.values() and args[1] == 1 and args[2] in (0, 1)):
            raise SL3Error("refusing 0x33 outside routing bytes 8/14/20")
        self.tag = (self.tag + 1) & 0xFFFFFFFF
        t = self.tag.to_bytes(4, "little")
        try:
            self.dev.write(EP_OUT, (bytes([op]) + t + bytes(args)).ljust(64, b"\0"), timeout=1000)
            end = time.time() + 2
            while time.time() < end:
                try:
                    r = bytes(self.dev.read(EP_IN, 64, timeout=200))
                except usb.core.USBTimeoutError:
                    continue
                if r[1:5] == t:
                    if r[0] == 0xFF:
                        raise SL3Error(f"SL3 rejected opcode 0x{op:02x}")
                    return r
        except usb.core.USBError as e:
            raise SL3Error(f"USB error on opcode 0x{op:02x}: {e}")
        raise SL3Error(f"no reply to opcode 0x{op:02x}")

    def state(self):
        v = self.cmd(0x01)
        c = self.cmd(0x32)[5:27]
        ov = self.cmd(0x35)[5:11]
        return {
            "firmware": f"{v[5]}.{v[6]:02d}",
            "high_speed": self.cmd(0x0a)[5] == 2,
            "rate": int.from_bytes(self.cmd(0x30)[5:7], "big"),
            "inputs": {o: ("PHONO" if c[i] else "LINE") for i, o in enumerate(OUTPUTS)},
            "routing": {o: ("usb" if c[ROUTE_BYTE[o]] else "thru") for o in OUTPUTS},
            "overload": [bool(x) for x in ov],
        }

    def set_route(self, output, value):
        self.cmd(0x33, [ROUTE_BYTE[output], 1, USB if value == "usb" else THRU])
