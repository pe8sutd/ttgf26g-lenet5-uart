![](../../workflows/gds/badge.svg) ![](../../workflows/docs/badge.svg) ![](../../workflows/test/badge.svg) ![](../../workflows/fpga/badge.svg)

# LeNet-5 digit recogniser with Q3.2 weights and a UART — Tiny Tapeout GF 26g

A LeNet-5-style CNN for handwritten digits in one GF180 tile, built with the simplified ANN method of
[pe8sutd/ttgf-xor-nn](https://github.com/pe8sutd/ttgf-xor-nn) (Q3.2 fixed point, multiplexer multipliers,
piecewise-linear sigmoid), starting from [pe8sutd/tt-gf26g-lenet5](https://github.com/pe8sutd/tt-gf26g-lenet5).
Images arrive over a UART: the demo board's RP2040 (UART to USB) or a Pmod UART with optional RTS/CTS flow control.

- [Datasheet: how it works, pins, protocol, how to test](docs/info.md)
- `src/` RTL: `project.v` (top, protocol, UART pins), `lenet.v` (network), `uart_rx_tx.v`, `weights.v` (generated)
- `model/` training (`train.py`), ROM generator (`gen_rom.py`), integer reference model (`golden.py`)
- `test/` cocotb tests against the reference model, both UART links, flow control, 9600 and 115200 baud
- `pad/` host side: `index.html` (Web Serial page: draw or pick a digit, see the bytes sent, the chip's 7-segment display and result), `send_digit.py`, and the RP2040 bridge `tt_bridge.py`

## Rebuild the weights

```
python3 model/train.py --data <mnist dir> --g 4 --n1 1 --n2 2 --lr 3e-2 --epochs 80 --seed 4 --out model/weights.json
python3 model/gen_rom.py
python3 model/make_test_digits.py <mnist dir>
python3 model/gen_pad.py
cd test && make
```

## What is Tiny Tapeout?

Tiny Tapeout is an educational project that makes it easier and cheaper than ever to get your digital and analog designs manufactured on a real chip. Visit https://tinytapeout.com.
