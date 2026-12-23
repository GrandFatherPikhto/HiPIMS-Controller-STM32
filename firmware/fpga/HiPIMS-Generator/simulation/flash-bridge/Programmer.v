module Programmer (
    input CLK50,
    output HP0_A_CTL, HP0_B_CTL, HP1_A_CTL, HP1_B_CTL,
    output HP0_A_RST_N, HP0_B_RST_N, HP1_A_RST_N, HP1_B_RST_N
);
    reg [7:0] startup = 0;
    always @(posedge CLK50)
        if (!(&startup))
            startup <= startup + 1'b1;

    assign {HP0_A_CTL, HP0_B_CTL, HP1_A_CTL, HP1_B_CTL,
            HP0_A_RST_N, HP0_B_RST_N, HP1_A_RST_N, HP1_B_RST_N} = 8'b0;

    flash_bridge bridge (
        .clk_clk(CLK50),
        .reset_reset_n(&startup)
    );
endmodule
