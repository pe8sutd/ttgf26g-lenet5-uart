# SPDX-FileCopyrightText: © 2026 pe8sutd
# SPDX-License-Identifier: Apache-2.0
"""Sends images over the UART exactly as the host does and checks the
7-segment display, the digit pins and the UART answer against the integer
reference model in model/golden.py.  Covers both UART links: the demo board's
RP2040 (UART to USB, ui[3] / uo[4]) and the Pmod with RTS/CTS flow control."""
import os
import random
import sys

import cocotb
from cocotb.clock import Clock
from cocotb.triggers import ClockCycles, with_timeout

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "model"))
from golden import Golden, frame  # noqa: E402

from digits import DIGITS  # noqa: E402

FAST, SLOW = 87, 1042  # clock cycles per UART bit at 10 MHz: 115200 and 9600 baud
SEG = [0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F]
GL = os.environ.get("GATES") == "yes"
golden = Golden()
GROUPS = golden.w["G"]


def pin(dut, i):
    """One uio output."""
    return int(dut.uio_out.value[i])


def to_bits(img):
    return [[int(c == "#") for c in row] for row in img]


class Host:
    """UART host: the demo board's RP2040 (RX ui[3], TX uo[4]) or a Pmod
    (RXD uio[2], TXD uio[1], CTS uio[0] driven by the host, RTS uio[3])."""

    def __init__(self, dut, pmod=False, slow=False, flow=False):
        self.dut, self.pmod, self.bit = dut, pmod, SLOW if slow else FAST
        self.ui = (0 if slow else 4) | (1 if pmod else 0) | (16 if flow else 0)
        self.cts_n = 0
        self.rx = 1

    def apply(self):
        if self.pmod:
            self.dut.ui_in.value = self.ui
            self.dut.uio_in.value = self.rx << 2 | self.cts_n
        else:
            self.dut.ui_in.value = self.ui | self.rx << 3
            self.dut.uio_in.value = self.cts_n

    def drive(self, v):
        self.rx = v
        self.apply()

    def set_cts_n(self, v):
        self.cts_n = v
        self.apply()

    async def send(self, data):
        for byte in data:
            if self.pmod:
                assert pin(self.dut, 3) == 0, "RTS must say ready while the host sends"
            for bit in [0] + [byte >> i & 1 for i in range(8)] + [1]:
                self.drive(bit)
                await ClockCycles(self.dut.clk, self.bit)

    async def receive(self):
        """One character, read where the RP2040 reads it (uo[4]); uio[1] must agree."""
        dut, bit = self.dut, self.bit
        txd = lambda: int(dut.uo_out.value[4])  # noqa: E731
        both = lambda: (txd(), pin(dut, 1))  # noqa: E731
        while pin(dut, 1):  # uio[1] idles high: wait for its start bit
            await ClockCycles(dut.clk, 2)
        await ClockCycles(dut.clk, bit // 2)
        assert both() == (0, 0), "start bit"
        ch = 0
        for i in range(8):
            await ClockCycles(dut.clk, bit)
            b = txd()
            assert pin(dut, 1) == b, "uio[1] and uo[4] carry the same TXD"
            ch |= b << i
        await ClockCycles(dut.clk, bit)
        assert both() == (1, 1), "stop bit"
        return ch


async def start(dut, **kw):
    cocotb.start_soon(Clock(dut.clk, 100, unit="ns").start())
    host = Host(dut, **kw)
    dut.ena.value = 1
    host.apply()
    dut.rst_n.value = 0
    await ClockCycles(dut.clk, 60)  # long enough to flush the shift registers
    dut.rst_n.value = 1
    await ClockCycles(dut.clk, 10)
    assert dut.uio_oe.value == 0xFA
    assert dut.uo_out.value == 0, "display must be blank after reset"
    assert pin(dut, 1) == 1, "TXD idles high"
    assert pin(dut, 3) == 0, "RTS asserted (low): ready"
    assert int(dut.uio_out.value) >> 4 == 0xF, "no digit yet"
    return host


async def recognise(dut, host, img, name):
    """Send one image and check everything the chip shows."""
    expect = golden.classify(img)
    dp = int(dut.uo_out.value) >> 7
    answer = cocotb.start_soon(host.receive())
    await host.send(frame(img, GROUPS))
    ch = await with_timeout(answer, 4 * host.bit, "us")
    await ClockCycles(dut.clk, host.bit)  # stop bit over: uo[4] is segment E again
    out, uio = int(dut.uo_out.value), int(dut.uio_out.value)
    dut._log.info(f"{name}: chip says {chr(ch)}, model says {expect}")
    assert ch == ord("0") + expect
    assert uio >> 4 == expect
    assert out & 0x7F == SEG[expect]
    assert out >> 7 == 1 - dp, "decimal point flips on every result"
    return expect


@cocotb.test()
async def test_digits(dut):
    """Handwritten digits are recognised (also at gate level)."""
    host = await start(dut)
    for d in range(10):
        assert await recognise(dut, host, to_bits(DIGITS[d]), f"digit {d}") == d


@cocotb.test(skip=GL)
async def test_noise(dut):
    """Random images give the same class as the reference model."""
    rnd = random.Random(1)
    host = await start(dut)
    for i in range(4):
        p = rnd.random()
        img = [[int(rnd.random() < p) for _ in range(14)] for _ in range(14)]
        await recognise(dut, host, img, f"noise {i}")


@cocotb.test()
async def test_pmod_flow_control(dut):
    """Pmod UART (ui[0] = 1, RXD uio[2]) with RTS/CTS (ui[4] = 1): the answer waits for CTS;
    an aborted image does no harm.  Also at gate level."""
    host = await start(dut, pmod=True, flow=True)
    await host.send(frame(to_bits(DIGITS[8]), GROUPS)[:300])
    host.set_cts_n(1)  # host not ready to receive
    expect = golden.classify(to_bits(DIGITS[5]))
    await host.send(frame(to_bits(DIGITS[5]), GROUPS))
    await ClockCycles(dut.clk, 20 * host.bit)
    assert pin(dut, 1) == 1, "no answer while CTS is high"
    assert pin(dut, 3) == 1, "RTS released while the answer waits"
    assert int(dut.uio_out.value) >> 4 == expect, "digit pins show the result"
    answer = cocotb.start_soon(host.receive())
    host.set_cts_n(0)
    ch = await with_timeout(answer, 20 * host.bit, "us")
    assert ch == ord("0") + expect
    await ClockCycles(dut.clk, host.bit)
    assert pin(dut, 3) == 0, "RTS ready again"


@cocotb.test(skip=GL)
async def test_glitch(dut):
    """A short low pulse on RX is not taken for a start bit."""
    host = await start(dut)
    for _ in range(3):
        host.drive(0)
        await ClockCycles(dut.clk, host.bit // 4)
        host.drive(1)
        await ClockCycles(dut.clk, host.bit // 3)
    await ClockCycles(dut.clk, host.bit)
    await recognise(dut, host, to_bits(DIGITS[2]), "after glitches")


@cocotb.test()
async def test_9600_baud(dut):
    """The default 9600 baud (ui[2] = 0) through the demo board pins (ui[3] / uo[4]).  Also at gate level."""
    host = await start(dut, slow=True)
    await recognise(dut, host, to_bits(DIGITS[4]), "9600 baud")
