# MicroPython for the RP2040/RP2350 on the Tiny Tapeout demo board.
# USB serial <-> chip UART (ui[3] = RX of the chip, uo[4] = TX of the chip, 9600 baud).
#
# The chip link page (pad/index.html) and pad/send_digit.py paste this file into
# the board's REPL themselves.  To run it by hand:  mpremote run pad/tt_bridge.py
#
# PC -> board:  "D" + 196 characters 0/1 (14 rows of 14 pixels, 1 = ink) + newline
# board -> PC:  "DIGIT n", or "LENET ERROR ..." lines
import sys, time
from machine import UART, Pin

GROUPS = 4                           # map groups in the chip: 10 x GROUPS passes per image
BAUD = 9600                          # chip UART with ui[2] = 0 and a 10 MHz clock

try:
    from ttboard.demoboard import DemoBoard
    from ttboard.mode import RPMode
    tt = DemoBoard.get()
    tt.shuttle.tt_um_pe8sutd_lenet5_q32.enable()
    tt.mode = RPMode.ASIC_RP_CONTROL     # the RP drives ui_in (DIP switches must be off)
    tt.ui_in.value = 0x08            # ui[3] idle high, ui[2] = 0: 9600 baud, ui[0] = 0: RX on ui[3], ui[4] = 0
    tt.clock_project_PWM(10_000_000)
    tt.reset_project(True)
    time.sleep_ms(10)
    tt.reset_project(False)
except Exception as e:
    print("LENET ERROR setup:", e)

# RP GPIOs wired to ui_in[3] and uo_out[4]: taken from the board's own pin map,
# because they differ between demo boards (RP2040: GPIO12/13, TT DB v3 RP2350B: GPIO20/37).
try:
    from ttboard.pins.gpio_map import GPIOMap
    TX, RX = GPIOMap.UI_IN3, GPIOMap.UO_OUT4
except Exception:
    TX, RX = 12, 13


class PioUart:
    """8N1 UART in PIO, for boards whose ui[3]/uo[4] GPIOs are not hardware UART pins."""
    def __init__(self, tx, rx, baud):
        import rp2

        @rp2.asm_pio(sideset_init=rp2.PIO.OUT_HIGH, out_init=rp2.PIO.OUT_HIGH, out_shiftdir=rp2.PIO.SHIFT_RIGHT)
        def uart_tx():
            pull()
            set(x, 7).side(0)[7]
            label("bit")
            out(pins, 1)[6]
            jmp(x_dec, "bit")
            nop().side(1)[6]

        @rp2.asm_pio(in_shiftdir=rp2.PIO.SHIFT_RIGHT)
        def uart_rx():
            label("start")
            wait(0, pin, 0)
            set(x, 7)[10]
            label("bit")
            in_(pins, 1)
            jmp(x_dec, "bit")[6]
            jmp(pin, "stop")
            wait(1, pin, 0)
            jmp("start")
            label("stop")
            push(block)

        self.t = rp2.StateMachine(4, uart_tx, freq=8 * baud, sideset_base=Pin(tx), out_base=Pin(tx))
        self.r = rp2.StateMachine(5, uart_rx, freq=8 * baud, in_base=Pin(rx, Pin.IN), jmp_pin=Pin(rx, Pin.IN))
        self.t.active(1); self.r.active(1)

    def write(self, data):
        for b in data:
            self.t.put(b)

    def any(self):
        return self.r.rx_fifo()

    def read(self, n=1):
        t0 = time.ticks_ms()
        while not self.r.rx_fifo():
            if time.ticks_diff(time.ticks_ms(), t0) > 10:
                return None
        return bytes([self.r.get() >> 24])


try:
    uart = UART(((TX + 4) >> 3) & 1, baudrate=BAUD, tx=Pin(TX), rx=Pin(RX), timeout=10)
except Exception:
    try:
        uart = PioUart(TX, RX, BAUD)
    except Exception as e:
        print("LENET ERROR uart on GPIO%d/%d: %s" % (TX, RX, e))
        raise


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


print("LENET READY GPIO%d/%d" % (TX, RX))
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
