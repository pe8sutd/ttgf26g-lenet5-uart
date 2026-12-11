/*
 * Copyright (c) 2026 pe8sutd
 * SPDX-License-Identifier: Apache-2.0
 *
 * Decimal digit to 7-segment decoder, {g,f,e,d,c,b,a}, active high.
 */
`default_nettype none

module seg7 (
    input  wire [3:0] digit,
    input  wire       on,
    output wire [6:0] seg
);
    reg [6:0] s;
    always @* begin
        case (digit)
            4'd0:    s = 7'b0111111;
            4'd1:    s = 7'b0000110;
            4'd2:    s = 7'b1011011;
            4'd3:    s = 7'b1001111;
            4'd4:    s = 7'b1100110;
            4'd5:    s = 7'b1101101;
            4'd6:    s = 7'b1111101;
            4'd7:    s = 7'b0000111;
            4'd8:    s = 7'b1111111;
            4'd9:    s = 7'b1101111;
            default: s = 7'bxxxxxxx;
        endcase
    end
    assign seg = s & {7{on}};
endmodule
