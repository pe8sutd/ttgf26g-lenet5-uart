#!/usr/bin/env python3
"""Send one digit to the chip from the command line (needs: pip install pyserial).

Through the demo board's USB port (the board runs pad/tt_bridge.py, pasted in here):
  python3 pad/send_digit.py board /dev/ttyACM0 7
Through a USB-UART adapter on the Pmod (uio[2] RXD, uio[1] TXD, ui[0] = 1), 9600 baud (ui[2] = 0):
  python3 pad/send_digit.py adapter /dev/ttyUSB0 7
A drawing instead of a stored digit: a text file of 14 lines of 14 characters, # = ink.
"""
import os, sys, time
import serial
here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [os.path.join(here, "..", "model"), os.path.join(here, "..", "test")]
from digits import DIGITS
from golden import Golden, frame

mode, port, what = sys.argv[1:4]
baud = int(sys.argv[4]) if len(sys.argv) > 4 else 9600
rows = DIGITS[int(what)] if what.isdigit() else open(what).read().splitlines()[:14]
img = [[int(c == "#") for c in r.ljust(14)[:14]] for r in rows]
expect = Golden().classify(img)
# Add rtscts=True to serial.Serial below (and set ui[4] = 1) to use RTS/CTS flow control.

if mode == "adapter":
    with serial.Serial(port, baud, timeout=4) as s:
        s.reset_input_buffer(); s.write(frame(img, Golden().w["G"]))
        print("chip:", s.read(1).decode() or "no answer", " model:", expect)
else:
    with serial.Serial(port, 115200, timeout=5) as s:
        s.write(b"\x03\x03\x05" + open(os.path.join(here, "tt_bridge.py"), "rb").read().replace(b"\n", b"\r") + b"\x04")
        t0 = time.time(); line = b""
        while not line.strip().startswith(b"LENET READY") and time.time() - t0 < 15:
            line = s.readline(); print("board:", line.decode(errors="replace").strip()) if b"LENET" in line else None
        s.write(("D" + "".join(str(v) for r in img for v in r) + "\n").encode())
        while True:
            line = s.readline().decode(errors="replace").strip()
            if not line or line.startswith(("DIGIT", "LENET ERROR")):
                print("chip:", line or "no answer", " model:", expect); break
