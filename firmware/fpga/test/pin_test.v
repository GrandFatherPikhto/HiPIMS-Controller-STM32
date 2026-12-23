module pin_test (
    input wire clk,
    output reg hp0b_ctl = 1'b0,
    output wire hp0a_ctl, hp1a_ctl, hp1b_ctl,
    output wire hp0a_rst, hp0b_rst, hp1a_rst, hp1b_rst
);
    // Bench only. Keep all four drivers in reset.
    assign {hp0a_rst, hp0b_rst, hp1a_rst, hp1b_rst} = 4'b0;
    assign {hp1a_ctl, hp1b_ctl} = 2'b0;
`ifdef DIAG_STATIC
    assign hp0a_ctl = 1'b1;
`else
    assign hp0a_ctl = hp0b_ctl;
`endif

    // 50 MHz / (2 * 25000) = 1 kHz
    reg [14:0] count = 15'd0;
    always @(posedge clk) begin
        if (count == 15'd24999) begin
            count <= 15'd0;
            hp0b_ctl <= ~hp0b_ctl;
        end else begin
            count <= count + 15'd1;
        end
    end
endmodule
