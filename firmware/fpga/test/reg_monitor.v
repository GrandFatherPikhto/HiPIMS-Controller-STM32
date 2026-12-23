module reg_monitor(input clk, cs, ctl_a, ctl_b, input [4:0] flags,
                   input [22:0] period_i, width_a, width_b);
    reg [2:0] sync = 7;
    reg [15:0] frames = 0, a = 0, b = 0;
    reg prev_a = 0, prev_b = 0;
    always @(posedge clk) begin
        sync <= {sync[1:0],cs};
        if (sync[2:1] == 2'b10) frames <= frames + 1'b1;
        prev_a <= ctl_a;
        prev_b <= ctl_b;
        if (ctl_a && !prev_a) a <= a + 1'b1;
        if (ctl_b && !prev_b) b <= b + 1'b1;
    end
    altsource_probe #(.instance_id("REGS"),.probe_width(122),.source_width(1))
      taps (.probe({frames,a,b,flags,period_i,width_a,width_b}),
            .source_clk(clk), .source_ena(1'b1), .source());
endmodule
