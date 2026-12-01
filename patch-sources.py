#!/usr/bin/env python3
"""Insert the Rane SL2 and SL3 quirks into a copy of the kernel's sound/usb sources.

Uses anchored insertion instead of a context diff so the same patch keeps
working across kernel versions, where line numbers and neighbouring entries
move around. Both edits are pure insertions: nothing existing is modified.
"""
import sys
import pathlib

SL2_ID = "0x1cc5, 0x0013"

SL2_QUIRK = '''/*
 * Rane SL2 (Serato DVS interface).
 *
 * The class-specific descriptors are valid UAC2 and bInterfaceProtocol is
 * UAC_VERSION_2, but the interface class is reported as vendor specific and
 * the interface association descriptor is missing, so the standard probe path
 * bails out with "Audio class v2/v3 interfaces need an interface association".
 *
 * The device answers neither UAC2_CS_RANGE nor UAC2_CS_CUR for the sample
 * frequency control (it stalls both), so the rate can neither be discovered
 * nor set. The hardware runs at a fixed 44.1 kHz, measured two ways: the
 * 1 kHz Serato timecode reference reads back at 1087 Hz when the stream is
 * declared as 48 kHz (ratio 1.087), and a timed 10 s capture takes 10.9 s of
 * wall clock (44038 Hz). It is declared here as a single fixed rate and
 * paired with QUIRK_FLAG_FIXED_RATE so that the endpoint setup skips the
 * clock request that would otherwise fail and abort hw_params.
 *
 * Format is 4 channels of 24 bits carried in 4 byte subslots.
 *
 * Interface 3 is HID and is left to usbhid by matching only the vendor
 * specific interfaces.
 */
{
\tUSB_DEVICE_VENDOR_SPEC(0x1cc5, 0x0013),
\tQUIRK_DRIVER_INFO {
\t\tQUIRK_DATA_COMPOSITE {
\t\t\t{ QUIRK_DATA_STANDARD_MIXER(0) },
\t\t\t{
\t\t\t\tQUIRK_DATA_AUDIOFORMAT(1) {
\t\t\t\t\t.formats = SNDRV_PCM_FMTBIT_S32_LE,
\t\t\t\t\t.channels = 4,
\t\t\t\t\t.fmt_bits = 24,
\t\t\t\t\t.iface = 1,
\t\t\t\t\t.altsetting = 1,
\t\t\t\t\t.altset_idx = 1,
\t\t\t\t\t.endpoint = 0x06,
\t\t\t\t\t.ep_attr = USB_ENDPOINT_XFER_ISOC |
\t\t\t\t\t\t   USB_ENDPOINT_SYNC_ASYNC,
\t\t\t\t\t.clock = 5,
\t\t\t\t\t.rates = SNDRV_PCM_RATE_44100,
\t\t\t\t\t.rate_min = 44100,
\t\t\t\t\t.rate_max = 44100,
\t\t\t\t\t.nr_rates = 1,
\t\t\t\t\t.rate_table = (unsigned int[]) { 44100 },
\t\t\t\t},
\t\t\t},
\t\t\t{
\t\t\t\tQUIRK_DATA_AUDIOFORMAT(2) {
\t\t\t\t\t.formats = SNDRV_PCM_FMTBIT_S32_LE,
\t\t\t\t\t.channels = 4,
\t\t\t\t\t.fmt_bits = 24,
\t\t\t\t\t.iface = 2,
\t\t\t\t\t.altsetting = 1,
\t\t\t\t\t.altset_idx = 1,
\t\t\t\t\t.endpoint = 0x82,
\t\t\t\t\t.ep_attr = USB_ENDPOINT_XFER_ISOC |
\t\t\t\t\t\t   USB_ENDPOINT_SYNC_ASYNC |
\t\t\t\t\t\t   USB_ENDPOINT_USAGE_IMPLICIT_FB,
\t\t\t\t\t.clock = 5,
\t\t\t\t\t.rates = SNDRV_PCM_RATE_44100,
\t\t\t\t\t.rate_min = 44100,
\t\t\t\t\t.rate_max = 44100,
\t\t\t\t\t.nr_rates = 1,
\t\t\t\t\t.rate_table = (unsigned int[]) { 44100 },
\t\t\t\t},
\t\t\t},
\t\t\tQUIRK_COMPOSITE_END
\t\t}
\t}
},
'''.replace('\\t', '\t')

SL2_FLAG = (
    "\tDEVICE_FLG(0x1cc5, 0x0013, /* Rane SL2 */\n"
    "\t\t   QUIRK_FLAG_FIXED_RATE),\n"
)

SL3_ID = "0x1cc5, 0x0001"

# Same UAC2-behind-vendor-class layout as the SL2, read from the SL3's own
# descriptors (doc/lsusb-sl3.txt). Differences: 6 channels (3 stereo decks),
# 24 bits packed in 3 byte subslots (S24_3LE), and interface 3 is vendor
# class rather than HID, so only interface 0 is matched and 3 stays free.
# Fixed 48 kHz, measured from the timecode tone (see the comment below).
SL3_QUIRK = '''/*
 * Rane SL3 (Serato DVS interface).
 *
 * Same structure as the SL2: valid UAC2 class descriptors behind vendor
 * specific interface classes and no interface association descriptor.
 * Six channels each way (three stereo decks), 24 bits in 3 byte subslots.
 *
 * Like the SL2 it stalls the UAC2 clock requests, but its firmware takes the
 * UAC1 endpoint sampling-frequency control (SET_CUR/GET_CUR on EP 0x06 or
 * 0x82, 44100 or 48000), so snd_usb_init_sample_rate() is pointed at the v1
 * path for this device and both rates are offered. It powers up at 48 kHz
 * (firmware 2.50): the 1 kHz Serato timecode reference read 919 Hz with the
 * stream declared as 44.1 kHz and no rate request sent.
 *
 * Only interface 0 is matched; the composite claims 1 and 2 from it.
 * Interface 3 (a vendor-class HID pipe that selects USB audio or analogue
 * thru per output) is left unbound for user space: if snd-usb-audio owned
 * it, detaching it would disconnect the whole card.
 *
 * Capture (EP 0x82) is the implicit feedback source for playback, as in
 * Rane's own driver, which sizes each OUT packet from the last IN packet.
 */
{
\t.match_flags = USB_DEVICE_ID_MATCH_VENDOR |
\t\t       USB_DEVICE_ID_MATCH_PRODUCT |
\t\t       USB_DEVICE_ID_MATCH_INT_CLASS |
\t\t       USB_DEVICE_ID_MATCH_INT_NUMBER,
\t.idVendor = 0x1cc5,
\t.idProduct = 0x0001,
\t.bInterfaceClass = USB_CLASS_VENDOR_SPEC,
\t.bInterfaceNumber = 0,
\tQUIRK_DRIVER_INFO {
\t\tQUIRK_DATA_COMPOSITE {
\t\t\t{ QUIRK_DATA_STANDARD_MIXER(0) },
\t\t\t{
\t\t\t\tQUIRK_DATA_AUDIOFORMAT(1) {
\t\t\t\t\t.formats = SNDRV_PCM_FMTBIT_S24_3LE,
\t\t\t\t\t.channels = 6,
\t\t\t\t\t.fmt_bits = 24,
\t\t\t\t\t.iface = 1,
\t\t\t\t\t.altsetting = 1,
\t\t\t\t\t.altset_idx = 1,
\t\t\t\t\t.endpoint = 0x06,
\t\t\t\t\t.ep_attr = USB_ENDPOINT_XFER_ISOC |
\t\t\t\t\t\t   USB_ENDPOINT_SYNC_ASYNC,
\t\t\t\t\t.clock = 5,
\t\t\t\t\t.attributes = UAC_EP_CS_ATTR_SAMPLE_RATE,
\t\t\t\t\t.rates = SNDRV_PCM_RATE_44100 |
\t\t\t\t\t\t SNDRV_PCM_RATE_48000,
\t\t\t\t\t.rate_min = 44100,
\t\t\t\t\t.rate_max = 48000,
\t\t\t\t\t.nr_rates = 2,
\t\t\t\t\t.rate_table = (unsigned int[]) { 44100, 48000 },
\t\t\t\t},
\t\t\t},
\t\t\t{
\t\t\t\tQUIRK_DATA_AUDIOFORMAT(2) {
\t\t\t\t\t.formats = SNDRV_PCM_FMTBIT_S24_3LE,
\t\t\t\t\t.channels = 6,
\t\t\t\t\t.fmt_bits = 24,
\t\t\t\t\t.iface = 2,
\t\t\t\t\t.altsetting = 1,
\t\t\t\t\t.altset_idx = 1,
\t\t\t\t\t.endpoint = 0x82,
\t\t\t\t\t.ep_attr = USB_ENDPOINT_XFER_ISOC |
\t\t\t\t\t\t   USB_ENDPOINT_SYNC_ASYNC |
\t\t\t\t\t\t   USB_ENDPOINT_USAGE_IMPLICIT_FB,
\t\t\t\t\t.clock = 5,
\t\t\t\t\t.attributes = UAC_EP_CS_ATTR_SAMPLE_RATE,
\t\t\t\t\t.rates = SNDRV_PCM_RATE_44100 |
\t\t\t\t\t\t SNDRV_PCM_RATE_48000,
\t\t\t\t\t.rate_min = 44100,
\t\t\t\t\t.rate_max = 48000,
\t\t\t\t\t.nr_rates = 2,
\t\t\t\t\t.rate_table = (unsigned int[]) { 44100, 48000 },
\t\t\t\t},
\t\t\t},
\t\t\tQUIRK_COMPOSITE_END
\t\t}
\t}
},
'''.replace('\\t', '\t')

SL3_FLAG = (
    "\tDEVICE_FLG(0x1cc5, 0x0001, /* Rane SL3 */\n"
    "\t\t   QUIRK_FLAG_GENERIC_IMPLICIT_FB | QUIRK_FLAG_DISABLE_AUTOSUSPEND),\n"
)

# clock.c: the SL3 takes the rate through the UAC1 endpoint control
CLOCK_ANCHOR = "\t\t      fmt->iface, fmt->altsetting, rate, fmt->clock);"
CLOCK_ENTRY = (
    "\n"
    "\t/* Rane SL3: UAC2-shaped descriptors, but the clock requests stall and\n"
    "\t * the rate is set with the UAC1 endpoint control.\n"
    "\t */\n"
    "\tif (chip->usb_id == USB_ID(0x1cc5, 0x0001))\n"
    "\t\treturn set_sample_rate_v1(chip, fmt, rate);\n"
)

DEVICES = [
    ("SL2", SL2_ID, SL2_QUIRK, SL2_FLAG),
    ("SL3", SL3_ID, SL3_QUIRK, SL3_FLAG),
]


def fail(msg):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(1)


def insert_before(path, anchor, block, what, vid_pid):
    text = path.read_text(encoding="utf-8")
    if vid_pid in text:
        print(f"  {path.name}: already contains the entry, unchanged")
        return
    lines = text.split("\n")
    hits = [i for i, l in enumerate(lines) if l.startswith(anchor)]
    if not hits:
        fail(f"anchor {anchor!r} not found in {path}. "
             "The kernel's structure may have changed.")
    # The block already ends in a newline; adding another would leave two
    # consecutive blank lines, which checkpatch flags.
    lines[hits[0]:hits[0]] = block.split("\n")
    path.write_text("\n".join(lines), encoding="utf-8")
    print(f"  {path.name}: {what} inserted")


def insert_after(path, anchor, block, what, vid_pid):
    text = path.read_text(encoding="utf-8")
    if vid_pid in text:
        print(f"  {path.name}: already contains the entry, unchanged")
        return
    idx = text.find(anchor)
    if idx < 0:
        fail(f"anchor {anchor!r} not found in {path}. "
             "The kernel's structure may have changed.")
    cut = idx + len(anchor)
    path.write_text(text[:cut] + "\n" + block.rstrip("\n") + text[cut:],
                    encoding="utf-8")
    print(f"  {path.name}: {what} inserted")


def main():
    if len(sys.argv) != 2:
        print(f"usage: {sys.argv[0]} <sound-usb-directory>", file=sys.stderr)
        sys.exit(2)
    d = pathlib.Path(sys.argv[1])
    qt, qc, ck = d / "quirks-table.h", d / "quirks.c", d / "clock.c"
    for f in (qt, qc, ck):
        if not f.is_file():
            fail(f"missing {f}")

    for name, vid_pid, quirk, flag in DEVICES:
        # The #undef closes the table; it has been there for many versions.
        # the table entry is found by its comment: the SL3 entry has no
        # "0x1cc5, 0x0001" literal (it matches on fields)
        insert_before(qt, "#undef USB_DEVICE_VENDOR_SPEC", quirk,
                      f"{name} quirk entry", f" * Rane {name} (Serato DVS interface)")
        # The flags table is walked linearly and returns on the first match,
        # so inserting at the top is safe and doesn't depend on vendor ordering.
        insert_after(qc, "static const struct usb_audio_quirk_flags_table quirk_flags_table[] = {",
                     flag, f"{name} quirk flags", vid_pid)
    insert_after(ck, CLOCK_ANCHOR, CLOCK_ENTRY, "SL3 sample-rate hook", "Rane SL3")

if __name__ == "__main__":
    main()
