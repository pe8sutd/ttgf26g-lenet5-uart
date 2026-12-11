/*
 * Copyright (c) 2026 pe8sutd
 * SPDX-License-Identifier: Apache-2.0
 *
 * Handwritten digit recogniser: UART -> LeNet-5-style CNN with Q3.2 weights and
 * a piecewise-linear sigmoid (the simplified ANN method of pe8sutd/ttgf-xor-nn)
 * -> 7-segment display and UART answer.
 *
 * UART links, following the Tiny Tapeout pinout conventions:
 *   UART to USB (demo board RP2040):   RXD ui[3], TXD uo[4]
 *   UART Pmod, top row, optional hardware flow control:
 *                                      uio[0] CTS in, uio[1] TXD, uio[2] RXD, uio[3] RTS
 */
`default_nettype none

module tt_um_pe8sutd_lenet5_q32 (
    input  wire [7:0] ui_in,    // Dedicated inputs
    output wire [7:0] uo_out,   // Dedicated outputs
    input  wire [7:0] uio_in,   // IOs: Input path
    output wire [7:0] uio_out,  // IOs: Output path
    output wire [7:0] uio_oe,   // IOs: Enable path (active high: 0=input, 1=output)
    input  wire       ena,      // always 1 when the design is powered, so you can ignore it
    input  wire       clk,      // clock, 10 MHz
    input  wire       rst_n     // reset_n - low to reset
);
    wire rx_sel  = ui_in[0];         // 0: RXD on ui[3] (RP2040), 1: RXD on uio[2] (Pmod)
    wire fast    = ui_in[2];         // 0: 9600 baud, 1: 115200 baud at 10 MHz
    wire flow_en = ui_in[4];         // 1: hardware flow control on the Pmod
    wire cts     = !uio_in[0];       // CTS is active low
    wire rxd     = rx_sel ? uio_in[2] : ui_in[3];

    wire       rx_bit, rx_stb, rx_busy, txd, tx_busy;
    wire [2:0] rx_idx;
    wire [3:0] digit;
    wire       done, busy;
    wire       tx_go;

    uart_rx_tx u_uart (
        .clk(clk), .rst_n(rst_n), .fast(fast), .rxd(rxd), .txd(txd), .tx_busy(tx_busy),
        .rx_bit(rx_bit), .rx_stb(rx_stb), .rx_idx(rx_idx), .rx_busy(rx_busy),
        .tx_start(tx_go), .tx_digit(digit)
    );

    // ------------------------------------------------------------ protocol
    // First bit on the line (LSB) = 1: header byte {0, class[3:0], group[1:0], 1}.
    // First bit = 0: the other seven bits are pixels, left to right.
    // An image is G x 10 passes of header + 28 pixel bytes (class-major).
    reg       is_hdr;
    reg [1:0] group;
    reg [3:0] cls;
    reg       new_pass;
    reg       valid, beat, tx_wait;

    always @(posedge clk) begin
        if (!rst_n) begin
            is_hdr   <= 1'b0;
            group    <= 2'd0;
            cls      <= 4'd0;
            new_pass <= 1'b0;
            valid    <= 1'b0;
            beat     <= 1'b0;
            tx_wait  <= 1'b0;
        end else begin
            if (rx_stb && rx_idx == 3'd0) is_hdr <= rx_bit;
            if (rx_stb && is_hdr && rx_idx != 3'd0 && rx_idx != 3'd7)
                {cls, group} <= {rx_bit, cls, group[1]};
            new_pass <= rx_stb && is_hdr && (rx_idx == 3'd7);

            if (new_pass)  valid <= 1'b0;
            else if (done) valid <= 1'b1;
            if (done) beat <= ~beat;

            // answer after the stop bit of the last byte, once CTS allows it
            if (done)       tx_wait <= 1'b1;
            else if (tx_go) tx_wait <= 1'b0;
        end
    end
    assign tx_go = tx_wait && !rx_busy && (cts || !flow_en);

    lenet u_lenet (
        .clk(clk), .rst_n(rst_n),
        .new_pass(new_pass), .cls(cls), .group(group),
        .pix_stb(rx_stb && !is_hdr && rx_idx != 3'd0), .pix(rx_bit),
        .busy(busy), .digit(digit), .done(done)
    );

    // RTS (active low): asserted while the chip can take data.  It is released
    // while the answer waits or is sent, because the UART is half-duplex.
    wire rts_n = !rst_n || tx_wait || tx_busy;

    // -------------------------------------------------------------- outputs
    // uo[4] is segment E and also the demo board's UART RX pin.  It carries TXD
    // while the answer is sent (about 1 ms at 9600 baud, too short to see).
    wire [6:0] seg;
    seg7 u_seg7 (.digit(digit), .on(valid), .seg(seg));
    assign uo_out = {beat, seg[6:5], tx_busy ? txd : seg[4], seg[3:0]};

    // Pmod: uio[3:0] = RTS, RXD, TXD, CTS; uio[7:4] = recognised digit (15 = none)
    assign uio_out = {valid ? digit : 4'hf, rts_n, 1'b0, txd, 1'b0};
    assign uio_oe  = 8'b1111_1010;

    wire _unused = &{ena, ui_in[7:5], ui_in[1], uio_in[7:3], uio_in[1], busy, 1'b0};
endmodule
