/*
 * Copyright (c) 2026 pe8sutd
 * SPDX-License-Identifier: Apache-2.0
 *
 * Clock gate: the GF180 integrated cell in the ASIC, a latch + AND elsewhere.
 */
`default_nettype none

module clk_gate (
    input  wire clk,
    input  wire en,
    output wire gclk
);
`ifdef SCL_gf180mcu_fd_sc_mcu7t5v0
    (* keep *) gf180mcu_fd_sc_mcu7t5v0__icgtp_1 icg (.TE(1'b0), .E(en), .CLK(clk), .Q(gclk));
`else
    reg en_l;
    always @* if (!clk) en_l = en;
    assign gclk = clk & en_l;
`endif
endmodule
