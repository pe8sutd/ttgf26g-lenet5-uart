/*
 * Copyright (c) 2026 pe8sutd
 * SPDX-License-Identifier: Apache-2.0
 *
 * Streaming LeNet-5-style classifier for a 14x14 1-bit image, built with the
 * simplified ANN arithmetic of pe8sutd/ttgf-xor-nn:
 *   - Q3.2 weights and Q5.2 biases (steps of 0.25), one multiply-add per clock
 *   - binary pixels, so the C1 multipliers are multiplexers (mux_multiplier)
 *   - 2-bit activations times Q3.2 weights in C3 and OUT (fp_multiplier)
 *   - the piecewise-linear sigmoid 0.5 + s/8, clamped to [0, 1], quantised
 *     to 2 bits: a = clamp(floor(2 + s/2), 0, 3) / 4
 *
 *   C1/S2  4x4 conv, stride 2               14x14 -> 6x6 x 2 bit
 *   C3     3x3 conv, LeNet-style groups      6x6  -> 4x4 x 2 bit
 *   S4+OUT 2x2 sum pooling, fully connected        -> class scores, argmax
 *
 * The maps form G independent groups of N1 C1 maps and N2 C3 maps.  The host
 * sends the image once per class and group; one pass adds the part of one
 * group to the score of one class.  So the chip keeps no image, only
 *   line[]   last 46 pixels        = the 4x4 window of C1 and its line buffer
 *   chain[]  last 15 C1 positions  = the 3x3 window of C3 and its line buffer
 * C1 (32 clocks) finishes before the next pixel arrives; C3 (76 clocks) may run
 * on into the next pixel, which is never a C1 position.
 */
`default_nettype none

module lenet (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       new_pass,      // start of a pass: cls and group are valid
    input  wire [3:0] cls,
    input  wire [1:0] group,
    input  wire       pix_stb,       // one pixel, raster order, 1 = ink
    input  wire       pix,
    output wire       busy,          // C1 still reads the line buffer
    output reg  [3:0] digit,
    output reg        done           // one-cycle pulse, digit is final
);
`include "weights.vh"                // G_LAST, N1, N2_LAST, SW

    localparam [1:0] IDLE = 2'd0, C1 = 2'd1, C3 = 2'd2, ARG = 2'd3;
    localparam       CW   = 30 * N1; // chain: 15 positions x N1 maps x 2 bits
    localparam [0:0] M_LAST = N1 - 1;
    localparam       AW   = (SW > 13) ? SW : 13;   // accumulator and score width

    reg [1:0]  state;
    reg [3:0]  row, col;             // position of the next pixel
    reg        c3h, last;            // latched when C1 starts
    reg [1:0]  quad;
    reg [1:0]  i, j;                 // kernel row and column
    reg        m;                    // input map within the group
    reg [1:0]  n;                    // C3 map within the group
    reg        ostep;                // C3: add the activation to the score
    reg [45:0] line;
    reg [CW-1:0] chain;
    reg [AW-1:0] acc;                // C1: units 1/4, C3: units 1/16
    reg [AW-1:0] score;              // units 1/16
    reg [AW-1:0] best;

    wire is_c1  = (state == C1);
    wire is_c3  = (state == C3);
    wire c3_mac = is_c3 && !ostep;
    wire c3_out = is_c3 && ostep;
    assign busy = is_c1;

    // ------------------------------------------------------------ control
    wire c1_hit  = row[0] && col[0] && (row[3:1] != 3'd0) && (col[3:1] != 3'd0);
    wire col_end = (col == 4'd13);
    wire m_end   = (m == M_LAST);
    wire j_end   = is_c1 ? (j == 2'd3) : (j == 2'd2);
    wire i_end   = is_c1 ? (i == 2'd3) : (i == 2'd2);
    wire k_end   = i_end && j_end;   // last weight of a kernel
    wire start   = pix_stb && c1_hit && (state == IDLE);

    always @(posedge clk) begin
        if (!rst_n) begin
            state <= IDLE;
            row   <= 4'd0;
            col   <= 4'd0;
            c3h   <= 1'b0;
            last  <= 1'b0;
            quad  <= 2'd0;
            i     <= 2'd0;
            j     <= 2'd0;
            m     <= 1'b0;
            n     <= 2'd0;
            ostep <= 1'b0;
            done  <= 1'b0;
        end else begin
            done <= (state == ARG) && (cls == 4'd9);
            if (new_pass) begin
                row <= 4'd0;
                col <= 4'd0;
            end else if (pix_stb) begin
                col <= col_end ? 4'd0 : col + 4'd1;
                if (col_end) row <= row + 4'd1;
            end
            if (start) begin
                c3h  <= (row >= 4'd7) && (col >= 4'd7);
                last <= (row == 4'd13) && col_end;
                quad <= {row >= 4'd11, col >= 4'd11};
            end

            if (is_c1 || c3_mac) begin       // step through a kernel
                j <= j_end ? 2'd0 : j + 2'd1;
                if (j_end) i <= i_end ? 2'd0 : i + 2'd1;
                if (k_end) m <= m_end ? 1'b0 : !m;
            end

            case (state)
                IDLE: begin
                    i <= 2'd0; j <= 2'd0; m <= 1'b0; n <= 2'd0; ostep <= 1'b0;
                    if (start) state <= C1;
                end
                C1:                                  // N1 maps x 16 weights
                    if (k_end && m_end) state <= c3h ? C3 : IDLE;
                C3:                                  // N2 x (N1 maps x 9 weights + 1)
                    if (ostep) begin
                        ostep <= 1'b0;
                        n     <= n + 2'd1;
                        if (n == N2_LAST)
                            state <= (last && group == G_LAST) ? ARG : IDLE;
                    end else if (k_end && m_end) ostep <= 1'b1;
                default: state <= IDLE;              // ARG
            endcase
        end
    end

    // ------------------------------------------------------------ operands
    // C1: pixel (i, j) of the 4x4 window is line[14*(3-i) + 3-j]
    reg x;
    always @* x = line[14 * (3 - i) + 3 - j];

    // C3: activation (i, j) of the 3x3 window of input map m is at C1 position
    // p = 6*(2-i) + 2-j, chain[2*(N1*p + N1-1-m) +: 2]
    wire [1:0] cand [0:31];          // index {m, i, j}
    genvar gm, gi, gj;
    generate
        for (gm = 0; gm < 2; gm = gm + 1) begin : g_m
            for (gi = 0; gi < 4; gi = gi + 1) begin : g_i
                for (gj = 0; gj < 4; gj = gj + 1) begin : g_j
                    if (gi < 3 && gj < 3 && gm < N1)
                        assign cand[16 * gm + 4 * gi + gj] = chain[2 * (N1 * (6 * (2 - gi) + 2 - gj) + N1 - 1 - gm) +: 2];
                    else
                        assign cand[16 * gm + 4 * gi + gj] = 2'bxx;
                end
            end
        end
    endgenerate
    wire [1:0] ax = cand[{m, i, j}];

    wire [5:0] w1, w3, wo;
    wire [7:0] b1, b3, bo;
    rom_c1  u_rom_c1  (.g(group), .m(m), .i(i), .j(j), .w(w1));
    rom_b1  u_rom_b1  (.g(group), .m(m), .b(b1));
    rom_c3  u_rom_c3  (.g(group), .n(n), .m(m), .i(i), .j(j), .w(w3));
    rom_b3  u_rom_b3  (.g(group), .n(n), .b(b3));
    rom_out u_rom_out (.g(group), .n(n), .quad(quad), .c(cls), .w(wo));
    rom_bo  u_rom_bo  (.c(cls), .b(bo));

    // ------------------------------------------------------------ multiplier
    // One fp_multiplier: 2-bit activation (units 1/4) x Q3.2 weight -> units 1/16.
    // In C1 the input is a binary pixel, so it becomes the mux_multiplier
    // x ? w : 0 (activation 1/4 of a pixel would be wrong: C1 uses units 1/4).
    wire [1:0] fa = is_c1 ? {1'b0, x} : (ostep ? a3 : ax);
    wire [5:0] fw = is_c1 ? w1 : (ostep ? wo : w3);
    wire [7:0] prod = (fa[0] ? {{2{fw[5]}}, fw} : 8'd0) + (fa[1] ? {fw[5], fw, 1'b0} : 8'd0);

    // ------------------------------------------------------------ accumulator
    // One adder for C1, C3 and the class score:
    //   C1:   acc   = b1   + sum of 16 pixel-selected weights
    //   C3:   acc   = 4*b3 + sum of N1 x 9 activation x weight products
    //   OUT:  score = score + C3 activation x OUT weight
    wire          first   = (i == 2'd0) && (j == 2'd0) && (is_c1 || !m);
    wire [AW-1:0] bias    = is_c1 ? {{(AW-8){b1[7]}}, b1} : {{(AW-10){b3[7]}}, b3, 2'b00};
    wire [AW-1:0] base    = ostep ? score : (first ? bias : acc);
    wire [AW-1:0] acc_nxt = base + {{(AW-8){prod[7]}}, prod};

    // Piecewise-linear sigmoid, 2 bits: C1 clamp((y >>> 3) + 2, 0, 3),
    // C3 clamp((z >>> 5) + 2, 0, 3)
    wire [1:0] a1 = acc_nxt[AW-1] ? ((&acc_nxt[AW-2:4]) ? {1'b0, acc_nxt[3]} : 2'd0)
                                  : ((|acc_nxt[AW-2:3]) ? 2'd3 : 2'd2);
    wire [1:0] a3 = acc[AW-1]     ? ((&acc[AW-2:6])     ? {1'b0, acc[5]}     : 2'd0)
                                  : ((|acc[AW-2:5])     ? 2'd3 : 2'd2);

    // ------------------------------------------------------------ argmax
    // First maximum wins.
    wire load   = new_pass && group == 2'd0;
    wire better = (state == ARG) && (cls == 4'd0 || $signed(score) > $signed(best));

    // Registers with enables use gated clocks instead of enable multiplexers.
    // In reset the clocks run and load zeros, so gate-level simulation starts
    // from known values.
    wire clk_acc, clk_score, clk_best;
    clk_gate u_cg_acc   (.clk(clk), .en(is_c1 || c3_mac || !rst_n), .gclk(clk_acc));
    clk_gate u_cg_score (.clk(clk), .en(load || c3_out || !rst_n),  .gclk(clk_score));
    clk_gate u_cg_best  (.clk(clk), .en(better || !rst_n),          .gclk(clk_best));
    always @(posedge clk_acc)   acc   <= acc_nxt & {AW{rst_n}};
    always @(posedge clk_score) score <= (load ? {{(AW-10){bo[7]}}, bo, 2'b00} : acc_nxt) & {AW{rst_n}};
    always @(posedge clk_best) begin
        best  <= score & {AW{rst_n}};
        digit <= cls & {4{rst_n}};
    end

    // ------------------------------------------------------------ shift registers
    // Gated clocks instead of enable muxes.  In reset the clocks run and zeros
    // flush both registers, so gate-level simulation starts from known values.
    wire clk_line, clk_chain;
    clk_gate u_cg_line  (.clk(clk), .en(pix_stb || !rst_n),          .gclk(clk_line));
    clk_gate u_cg_chain (.clk(clk), .en((is_c1 && k_end) || !rst_n), .gclk(clk_chain));
    always @(posedge clk_line)  line  <= {line[44:0], pix && rst_n};
    always @(posedge clk_chain) chain <= {chain[CW-3:0], a1 & {2{rst_n}}};
endmodule
