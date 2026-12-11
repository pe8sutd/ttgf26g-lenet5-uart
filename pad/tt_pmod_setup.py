# MicroPython for the Tiny Tapeout demo board: prepare the chip for a USB-UART
# adapter on the Pmod (uio[2] = RXD in, uio[1] = TXD out, uio[0] CTS, uio[3] RTS).
# The chip link page pastes it with UI_IN filled in; by hand:  mpremote run pad/tt_pmod_setup.py
#   ui[0] = 1  RXD from uio[2]
#   ui[2] = 0  9600 baud  (1: 115200)    with a 10 MHz clock
#   ui[4] = 0  CTS ignored (1: wait for CTS low before answering)
UI_IN = 0x01
import time
try:
    from ttboard.demoboard import DemoBoard
    from ttboard.mode import RPMode
    tt = DemoBoard.get()
    tt.shuttle.tt_um_pe8sutd_lenet5_q32.enable()
    tt.mode = RPMode.ASIC_RP_CONTROL     # the RP drives ui_in (DIP switches must be off)
    tt.ui_in.value = UI_IN
    tt.clock_project_PWM(10_000_000)
    tt.reset_project(True)
    time.sleep_ms(10)
    tt.reset_project(False)
    print("LENET PMOD READY ui_in=0x%02x" % UI_IN)
except Exception as e:
    print("LENET ERROR setup:", e)
