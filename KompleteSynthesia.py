
import argparse
import hid
import rtmidi
import sys
import time

VID = 0x17CC

# Komplete Kontrol S-Series MK3 USB PIDs. LED buffer length follows the same HID
# report layout as S88 MK3 (249 payload bytes after 0x82); unmapped trailing bytes
# stay off. MIDI key range: S88 from A0 (21); S49/S61 from C2 (36), matching MK2/KK convention.
KONTROL_MK3_PROFILES = {
    0x2100: {"name": "S49 MK3", "num_keys": 49, "num_leds": 249, "midi_offset": 36},
    0x2110: {"name": "S61 MK3", "num_keys": 61, "num_leds": 249, "midi_offset": 36},
    0x2120: {"name": "S88 MK3", "num_keys": 88, "num_leds": 249, "midi_offset": 21},
}

OFF    = 0x00
RED    = 0x06
ORANGE = 0x0C
YELLOW = 0x12
GREEN  = 0x1E
BLUE   = 0x2C
WHITE  = 0x7F

NOTE_COLORS = {
    0: WHITE, 1: RED, 2: ORANGE, 3: YELLOW, 4: GREEN, 5: BLUE,
    6: WHITE, 7: RED, 8: ORANGE, 9: YELLOW, 10: GREEN, 11: BLUE,
}

NOTE_TIMEOUT = 10.0 # safety net only -- expire notes not seen for 10s (lost note-off)
ENTER_DELAY = 0.00  # zero delay works!
COALESCE_MS = 0.010 # collect MIDI for 10ms before pushing (catches chord notes)
CHANNEL_COLORS = [
    BLUE, GREEN, YELLOW, ORANGE, RED, WHITE, BLUE, GREEN,
    YELLOW, ORANGE, RED, WHITE, BLUE, GREEN, YELLOW, ORANGE,
]

def print_help_ui(script_name):
    print("=" * 76)
    print(" NATIVE INSTRUMENTS KOMPLETE KONTROL S-SERIES MK3 + SYNTHESIA INTEGRATION")
    print("=" * 76)
    print()
    print("USAGE")
    print(f"  python3 {script_name} [OPTIONS]")
    print(f"  python3 {script_name} help")
    print()
    print("MODES")
    print("  --mode learn")
    print("      Learning modes (LEDs follow Synthesia Key Lights MIDI output).")
    print("  --mode live")
    print("      Live/Free Play mode (LEDs follow what you play on the keyboard).")
    print()
    print("OPTIONS")
    print("  --mode {learn,live}        Select operating mode (default: learn)")
    print("  --lights-port PORT_NAME    Key Lights MIDI output port being used in Synthesia")
    print("                             (default: IAC Driver LoopBe)")
    print("  --keyboard PORT_NAME       NI Komplete Kontrol S49/S61/S88 MK3 MIDI input port")
    print("                             (default: KONTROL)")
    print("  --list-ports               Print detected MIDI input ports and exit")
    print("  -h, --help                 Standard argparse help output")
    print()
    print("EXAMPLES")
    print(f"  python3 {script_name}")
    print(f"  python3 {script_name} --list-ports")
    print(f"  python3 {script_name} --mode learn --lights-port \"IAC Driver LoopBe\"")
    print(f"  python3 {script_name} --mode live --keyboard \"KONTROL S88 MK3 Main\"")
    print()
    print("SYNTHESIA SETUP (macOS)")
    print("  1) Open Audio MIDI Setup > Window > Show MIDI Studio.")
    print("  2) Verify your KONTROL S49/S61/S88 MK3 Main and IAC Driver LoopBe are visible and online.")
    print("  3) In Synthesia > Settings > Music Devices:")
    print("     - Music Input: enable your keyboard (e.g. KONTROL S88 MK3 Main)")
    print("     - Music Output: set IAC Driver LoopBe to 'Key Lights'")
    print()
    print("TIP")
    print("  Run --list-ports and verify exact names, then use these for --lights-port and --keyboard options.")
    print("=" * 76)

def find_port(ports, include_terms, prefer_terms=None):
    include_terms = [t.upper() for t in include_terms]
    prefer_terms = [t.upper() for t in (prefer_terms or [])]

    best_idx = None
    best_score = -1
    for i, name in enumerate(ports):
        up = name.upper()
        if not all(term in up for term in include_terms):
            continue
        score = sum(1 for term in prefer_terms if term in up)
        if score > best_score:
            best_score = score
            best_idx = i
    return best_idx

def detect_kontrol_mk3():
    """
    Find a connected Kontrol S-Series MK3 keyboard via HID and return
    (device, profile_dict). Uses USB PID to pick num_keys / MIDI range / LED count.
    """
    for devinfo in hid.enumerate():
        if devinfo.get("vendor_id") != VID:
            continue
        pid = devinfo.get("product_id")
        if pid not in KONTROL_MK3_PROFILES:
            continue
        path = devinfo.get("path")
        if not path:
            continue
        profile = KONTROL_MK3_PROFILES[pid]
        try:
            device = hid.device()
            device.open_path(path)
            return device, profile
        except OSError:
            continue
    return None, None

def find_synthesia_lights_port(ports, requested):
    # First try explicit user-provided fragment.
    idx = find_port(ports, [requested])
    if idx is not None:
        return idx

    # Then prefer typical virtual loopback ports used by Synthesia key lights.
    for terms in (["LOOPBE"], ["IAC", "DRIVER"], ["SYNTHESIA"]):
        idx = find_port(ports, terms)
        if idx is not None:
            return idx
    return None

def open_hid_and_warmup():
    device, prof = detect_kontrol_mk3()
    if device is None:
        print("[-] No Komplete Kontrol S49/S61/S88 MK3 HID device found (VID 0x17CC).")
        print("    Expected PIDs: " + ", ".join(f"0x{p:04X}" for p in sorted(KONTROL_MK3_PROFILES)))
        sys.exit(1)

    print(f"[+] HID: {device.get_product_string()} ({prof['name']}, {prof['num_keys']} keys)")

    nled = prof["num_leds"]

    # One-time warmup (same sequence as the original S88 MK3 script)
    device.write([0xA0, 0x00, 0x00])
    time.sleep(0.5)
    for cmd in [0x80, 0x81, 0x82, 0x83]:
        device.write([cmd] + [0x00] * nled)
    time.sleep(0.3)
    device.write([0x82] + [OFF] * nled)
    device.write([0xA0, 0x01, 0x00])
    time.sleep(0.3)
    return device, prof

def push_leds(device, led_buf):
    device.write([0xA0, 0x00, 0x00])
    time.sleep(ENTER_DELAY)
    device.write([0x82] + led_buf)
    device.write([0xA0, 0x01, 0x00])

def run_live_mode(midi_in, device, profile):
    num_keys = profile["num_keys"]
    num_leds = profile["num_leds"]
    midi_offset = profile["midi_offset"]

    # note_times[note] = last time this note was refreshed
    note_times = {}
    led_buf = [OFF] * num_leds
    frame = 0
    t_start = time.time()

    print(f"\n[+] Live mode started!")
    print("    Open Synthesia and enter Free Play mode to start playing.")
    print(f"    Enter delay: {ENTER_DELAY}s, Timeout: {NOTE_TIMEOUT}s")
    print("    Ctrl+C to stop.\n")

    try:
        while True:
            now = time.time()

            # Read MIDI for a short coalesce window (catches chord notes arriving
            # within ~10ms of each other -- otherwise second note lost in LED pulse)
            got_midi = False
            coalesce_end = now + COALESCE_MS
            while True:
                msg = midi_in.get_message()
                if msg is None:
                    if time.time() < coalesce_end:
                        time.sleep(0.001)
                        continue
                    break
                data, _ = msg
                if len(data) < 3:
                    continue
                status = data[0] & 0xF0
                note = data[1]
                vel = data[2]
                idx = note - midi_offset

                if 0 <= idx < num_keys:
                    if status == 0x90 and vel > 0:
                        note_times[note] = time.time()
                        got_midi = True
                    elif status == 0x80 or (status == 0x90 and vel == 0):
                        note_times.pop(note, None)
                        got_midi = True
                    # Ignore aftertouch for timing -- held notes stay lit forever

            # Expire old notes
            expired = [n for n, t in note_times.items() if now - t > NOTE_TIMEOUT]
            for n in expired:
                del note_times[n]

            # Rebuild LED buffer from active notes
            new_buf = [OFF] * num_leds
            for note in note_times:
                idx = note - midi_offset
                if 0 <= idx < num_keys:
                    new_buf[idx] = NOTE_COLORS[note % 12]

            # Push if changed
            if new_buf != led_buf or got_midi:
                led_buf = new_buf
                push_leds(device, led_buf)
                frame += 1

    except KeyboardInterrupt:
        elapsed = time.time() - t_start
        if elapsed > 0:
            print(f"\n\n[*] {frame} updates in {elapsed:.1f}s = {frame/elapsed:.1f} Hz")

def run_synthesia_mode(song_in, key_in, device, profile):
    """
    Synthesia integration mode:
    - song_in receives notes from Synthesia output (Watch/Practice/Recital)
    LEDs mirror Synthesia: note-on lights, note-off clears.
    """
    # note_state[note] = color
    # For Synthesia mode, LEDs should follow Synthesia note durations exactly:
    # note-on lights, note-off clears. No practice gating and no timeouts.
    num_keys = profile["num_keys"]
    num_leds = profile["num_leds"]
    midi_offset = profile["midi_offset"]

    note_state = {}
    led_buf = [OFF] * num_leds

    print("\n[+] Learn mode started!")
    print("    Open Synthesia and start practicing your favorite song.")
    print("    Ctrl+C to stop.\n")

    try:
        while True:
            changed = False

            while True:
                msg = song_in.get_message()
                if msg is None:
                    break
                data, _ = msg
                if len(data) < 3:
                    continue
                status = data[0] & 0xF0
                chan = data[0] & 0x0F
                note = data[1]
                vel = data[2]
                idx = note - midi_offset
                if not (0 <= idx < num_keys):
                    continue

                if status == 0x90 and vel > 0:
                    color = CHANNEL_COLORS[chan % len(CHANNEL_COLORS)]
                    note_state[note] = color
                    changed = True
                elif status == 0x80 or (status == 0x90 and vel == 0):
                    if note in note_state:
                        del note_state[note]
                        changed = True
                elif status == 0xB0 and vel in (120, 123):
                    # All Sound Off / All Notes Off safety handling.
                    if note_state:
                        note_state.clear()
                        changed = True

            # Drain optional keyboard input to avoid OS-side queue growth.
            if key_in is not None:
                while key_in.get_message() is not None:
                    pass

            if changed:
                new_buf = [OFF] * num_leds
                for note, color in note_state.items():
                    idx = note - midi_offset
                    if 0 <= idx < num_keys:
                        new_buf[idx] = color
                if new_buf != led_buf:
                    led_buf = new_buf
                    push_leds(device, led_buf)

            time.sleep(0.001)

    except KeyboardInterrupt:
        return

def main():
    if len(sys.argv) > 1 and sys.argv[1].lower() in ("help", "ui-help"):
        print_help_ui(sys.argv[0])
        return

    parser = argparse.ArgumentParser(
        description="Native Instruments Komplete Kontrol S49/S61/S88 MK3 with Synthesia integration."
    )
    parser.add_argument(
        "--mode",
        choices=["live", "learn"],
        default="learn",
        help="Use 'live' for Free Play mode and 'learn' for any of the other modes",
    )
    parser.add_argument(
        "--lights-port",
        default="IAC Driver LoopBe",
        help="Lights output port being used in Synthesia",
    )
    parser.add_argument(
        "--keyboard",
        default="KONTROL",
        help="Specify the keyboard input",
    )
    parser.add_argument(
        "--list-ports",
        action="store_true",
        help="Print MIDI input ports and exit",
    )
    args = parser.parse_args()

    print("=" * 60)
    print("NI Komplete Kontrol S-Series MK3 + Synthesia Integration")
    print("=" * 60)

    probe = rtmidi.MidiIn()
    ports = probe.get_ports()
    if not ports:
        print("[-] No MIDI input ports found")
        sys.exit(1)
    if args.list_ports:
        print("[*] MIDI input ports:")
        for i, name in enumerate(ports):
            print(f"    {i}: {name}")
        sys.exit(0)

    if args.mode == "learn":
        song_idx = find_synthesia_lights_port(ports, args.lights_port)
        keys_idx = find_port(ports, [args.keyboard], prefer_terms=["MAIN", "KONTROL"])

        if song_idx is None:
            print("[-] Could not resolve Key Lights MIDI Port for learn mode.")
            print(f"    lights-port match: {args.lights_port!r}")
            print("[*] Available MIDI ports:")
            for p in ports:
                print(f"    - {p}")
            sys.exit(1)

        song_in = rtmidi.MidiIn()
        key_in = None
        song_in.open_port(song_idx)
        print(f"[+] Key Lights MIDI Port: {ports[song_idx]}")
        if keys_idx is not None:
            key_in = rtmidi.MidiIn()
            key_in.open_port(keys_idx)
            print(f"[+] Keyboard MIDI Port: {ports[keys_idx]}")
        else:
            print(f"[*] Keyboard MIDI Port not found for {args.keyboard!r}; continuing without it.")

        device, profile = open_hid_and_warmup()
        try:
            run_synthesia_mode(song_in, key_in, device, profile)
        finally:
            push_leds(device, [OFF] * profile["num_leds"])
            device.close()
            song_in.close_port()
            if key_in is not None:
                key_in.close_port()
    else:
        s88_port = find_port(ports, [args.keyboard], prefer_terms=["MAIN", "KONTROL"])
        if s88_port is None:
            print(f"[-] No Kontrol MK3 MIDI port matching {args.keyboard!r}")
            print("[*] Available MIDI ports:")
            for p in ports:
                print(f"    - {p}")
            sys.exit(1)

        midi_in = rtmidi.MidiIn()
        midi_in.open_port(s88_port)
        print(f"[+] MIDI: {ports[s88_port]}")

        device, profile = open_hid_and_warmup()
        try:
            run_live_mode(midi_in, device, profile)
        finally:
            push_leds(device, [OFF] * profile["num_leds"])
            device.close()
            midi_in.close_port()
    
    print(" ")
    print("[*] Komplete Synthesia integration shutdown complete.")
    print("[*] Please disconnect and reconnect the MIDI keyboard to restore normal functionality of the keyboard.")

if __name__ == '__main__':
    main()