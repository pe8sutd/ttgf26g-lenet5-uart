# MicroPython for the RP2040 on the Tiny Tapeout demo board.
# USB serial <-> chip UART (ui[3] = RX of the chip, uo[4] = TX of the chip, 9600 baud).
#
# The writing pad page and pad/send_digit.py paste this file into the board's
# REPL themselves.  To run it by hand:  mpremote run pad/tt_bridge.py
#
# PC -> board:  "D" + 196 characters 0/1 (14 rows of 14 pixels, 1 = ink) + newline
# board -> PC:  "DIGIT n", or "LENET ERROR ..." lines
import sys, time
from machine import UART, Pin

GROUPS = 4                           # map groups in the chip: 10 x GROUPS passes per image

try:
    from ttboard.demoboard import DemoBoard
    from ttboard.mode import RPMode
    tt = DemoBoard.get()
    tt.shuttle.tt_um_pe8sutd_lenet5_q32.enable()
    tt.mode = RPMode.ASIC_RP_CONTROL
    tt.ui_in.value = 0x08            # ui[3] idle high, ui[2] = 0: 9600 baud, ui[0] = 0: RX on ui[3]
    tt.clock_project_PWM(10_000_000)
    tt.reset_project(True)
    time.sleep_ms(10)
    tt.reset_project(False)
except Exception as e:
    print("LENET ERROR setup:", e)

# GPIO12 drives ui[3], GPIO13 reads uo[4]: UART0 of the RP2040
uart = UART(0, baudrate=9600, tx=Pin(12), rx=Pin(13), timeout=10)


def frame(bits):
    body = bytearray()
    for r in range(14):
        for h in (0, 7):
            v = 0
            for i in range(7):
                if bits[14 * r + h + i] == "1":
                    v |= 1 << (i + 1)
            body.append(v)
    out = bytearray()
    for c in range(10):
        for g in range(GROUPS):
            out.append(c << 3 | g << 1 | 1)
            out.extend(body)
    return out


print("LENET READY")
while True:
    line = sys.stdin.readline().strip()
    if not line.startswith("D") or len(line) != 197:
        continue
    while uart.any():
        uart.read()
    uart.write(frame(line[1:]))     # 1160 bytes: about 1.2 s at 9600 baud
    t0 = time.ticks_ms()
    ans = None
    while ans is None and time.ticks_diff(time.ticks_ms(), t0) < 3000:
        b = uart.read(1)
        # uo[4] doubles as display segment E: ignore the noise it makes between answers
        if b and 0x30 <= b[0] <= 0x39:
            ans = b[0] - 0x30
    print("DIGIT %d" % ans if ans is not None else "LENET ERROR no answer from the chip")
