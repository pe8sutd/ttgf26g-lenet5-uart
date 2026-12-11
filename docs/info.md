## How it works

A digit (14x14 pixels, 1 bit each) arrives over a UART. A small LeNet-5-style convolutional network in the chip recognises it, shows it on the 7-segment display, puts it on four pins and sends it back as one ASCII character.

The network is the LeNet-5 of [pe8sutd/tt-gf26g-lenet5](https://github.com/pe8sutd/tt-gf26g-lenet5), rebuilt with the simplified ANN arithmetic of [pe8sutd/ttgf-xor-nn](https://github.com/pe8sutd/ttgf-xor-nn) (T. H. Teo, SSRN 5384544):

- **Fixed point.** Weights are Q3.2 (6 bits, -8.00 to +7.75 in steps of 0.25), biases Q5.2 (8 bits).
- **Multiplexer multipliers.** The input pixels are 0 or 1, so a C1 multiplier is just `pixel ? w : 0`, the `mux_multiplier` of the XOR network.
- **Piecewise-linear sigmoid.** Every neuron uses 0.5 + s/8, clamped to 0 and 1, like `sigmoid_a1`/`sigmoid_a2`. Its output is kept as 2 bits (0, 0.25, 0.5, 0.75): `a = clamp(floor(2 + s/2), 0, 3) / 4`.
- **Fixed-point multipliers.** C3 and the output layer multiply a 2-bit activation by a Q3.2 weight (`fp_multiplier`).

| LeNet-5 | This chip |
|---|---|
| Input 32x32, grey | 14x14, 1 bit |
| C1 5x5 conv + S2 subsampling | 4x4 conv, stride 2: 4 maps of 6x6 |
| C3 5x5 conv, partly connected | 3x3 conv, 8 maps of 4x4 in four separate groups (1 C1 map -> 2 C3 maps each) |
| S4 average pooling | 2x2 sum pooling |
| C5 + F6 + OUT | one fully connected layer, 32 inputs to 10 scores, then argmax |
| tanh-like squashing | piecewise-linear sigmoid, 2-bit output |
| about 60,000 real weights | 456 weights in Q3.2, plus 22 biases, stored as logic |

It recognises 91.9 % of the 10,000 MNIST test images. The integer model in `model/golden.py` gives exactly the same scores as the trained network, and the RTL gives the same answer as the model in every test.

**No image memory.** The chip keeps the last 46 pixels (the C1 window and its line buffer) and the last 15 C1 results of the map of one group (the C3 window). The host sends the picture 40 times, once for each of the 10 classes and 4 groups; each pass adds the part of one group to the score of one class.

**One multiplier, one adder.** All layers share a single multiply-add unit. C1 takes 16 clocks per position and C3 20 clocks, well inside the 87 clocks of one bit at 115200 baud, so the chip keeps up without flow control. (C3 may even run on while the next pixel, never a C1 position, comes in.)

### Serial protocol

8 data bits, no parity, 1 stop bit, LSB first. With a 10 MHz clock: 9600 baud, or 115200 baud when `ui[2]` is 1. One picture is 40 passes of 29 bytes, class 0 to 9 and, inside each class, group 0 to 3:

| Byte | bit 0 | bits 1-7 |
|---|---|---|
| Header | 1 | bits 2:1 = group, bits 6:3 = class, bit 7 = 0 |
| 28 pixel bytes | 0 | seven pixels from left to right, 1 = ink, two bytes per row, top row first |

Every header restarts the pass, so an interrupted transfer does no harm. After the last pass the chip answers with the digit as one ASCII character.

### UART links

Both follow the Tiny Tapeout pinout conventions.

| Link | RXD (into chip) | TXD (from chip) | Flow control |
|---|---|---|---|
| UART to USB (demo board RP2040) | `ui[3]` | `uo[4]` | none |
| UART Pmod, top row | `uio[2]` (set `ui[0]` = 1) | `uio[1]` | `uio[0]` CTS in, `uio[3]` RTS out |

- **RTS** (`uio[3]`, active low) is low while the chip can take data. It goes high while the answer waits or is sent, because the UART is half duplex.
- **CTS** (`uio[0]`, active low) is used when `ui[4]` = 1: the chip waits for CTS low before it sends the answer. With `ui[4]` = 0 CTS is ignored.
- TXD always appears on `uio[1]`, and also on `uo[4]` while the answer is sent. `uo[4]` is display segment E the rest of the time (the RP2040 reads its UART there); the 1 ms flicker is too short to see.

### Other pins

| Pin | Use |
|---|---|
| `uo[6:0]`, `uo[7]` | 7-segment display; the decimal point flips on every result |
| `uio[7:4]` | recognised digit in binary, 15 while none is valid |
| `ui[2]` | 0 = 9600 baud, 1 = 115200 baud (10 MHz clock) |

## How to test

### Demo board only (UART to USB)

1. Plug the demo board into the computer. Turn DIP switches 1 to 5 off, so they do not fight the RP2040.
2. Open `pad/index.html` from the project repository in Chrome or Edge. Leave **Link** on "Demo board USB", press **Connect chip** and choose the board's serial port. The page pastes `pad/tt_bridge.py` into the board's MicroPython prompt; the bridge selects this project, sets a 10 MHz clock, resets it and joins the chip's UART (9600 baud) to the USB port.
3. Write a digit, or pick an MNIST example. The page shows the 14x14 pixels and the bytes it sends (40 passes), then the chip's answer on its own 7-segment display, the DIGIT pins and the result next to the page's own copy of the network. After about 1.2 s the board's display shows the same digit.

Without a browser: `python3 pad/send_digit.py board /dev/ttyACM0 7` (`COM3` or similar on Windows). A drawing instead of a stored digit: a text file of 14 lines of 14 characters, `#` = ink, in place of `7`.

### USB-UART adapter on the Pmod (with optional RTS/CTS)

Connect a 3.3 V adapter: adapter TX to `uio[2]`, adapter RX to `uio[1]`, GND to GND, and for flow control adapter RTS to `uio[0]` (CTS) and adapter CTS to `uio[3]` (RTS).

The chip must see `ui[0]` = 1, `ui[2]` = 0 for 9600 baud (1 for 115200), `ui[4]` = 1 only with flow control, and a 10 MHz clock. On `pad/index.html` choose **Link** "USB-UART adapter", the baud rate and flow control, then press **Set up demo board for Pmod**: it asks for the demo board's own USB port and lets its RP drive those `ui` pins and the clock (`pad/tt_pmod_setup.py`; by hand: `mpremote run pad/tt_pmod_setup.py`). Then press **Connect chip** and choose the adapter's port. Without a browser: `python3 pad/send_digit.py adapter /dev/ttyUSB0 7 9600`.

### Settings of the `ui` pins

| Link | `ui[0]` RX_SEL | `ui[2]` BAUD_SEL | `ui[4]` FLOW_EN | Set by |
|---|---|---|---|---|
| Demo board USB, 9600 baud | 0 | 0 | 0 | `tt_bridge.py` (`ui_in = 0x08`, `ui[3]` idles high) |
| Pmod adapter, 9600 baud | 1 | 0 | 0 or 1 | `tt_pmod_setup.py` (`ui_in = 0x01` or `0x11`) |
| Pmod adapter, 115200 baud | 1 | 1 | 0 or 1 | `tt_pmod_setup.py` (`ui_in = 0x05` or `0x15`) |

Keep the DIP switches off while the RP drives the `ui` pins; with the RP in manual-input mode the DIP switches set the same values (switch n = `ui[n-1]`).

The bridge takes the RP GPIOs for `ui[3]` and `uo[4]` from the board firmware's pin map: GPIO12/13 (hardware UART0) on the RP2040 demo board, GPIO20/37 (UART1) on the RP2350B demo board v3. Elsewhere it falls back to a PIO UART.

## External hardware

- The Tiny Tapeout demo board (its RP2040 is the USB link, its 7-segment display shows the result)
- Computer with Chrome or Edge for `pad/index.html` (Web Serial)
- Optional: a 3.3 V USB-UART adapter with RTS/CTS on the Pmod header
