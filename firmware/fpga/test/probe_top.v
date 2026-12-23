module probe_top (
    input wire clk,
    output wire hp0b_ctl, hp0a_ctl, hp1b_ctl, hp1a_ctl,
    output wire hp0a_rst, hp0b_rst, hp1a_rst, hp1b_rst
);
    assign {hp0a_rst,hp0b_rst,hp1a_rst,hp1b_rst} = 4'b0;
    reg [14:0] div = 0;
    reg [19:0] ticks = 0;
    always @(posedge clk) begin
        if (div == 24999) begin
            div <= 0;
            ticks <= ticks + 1'b1;
        end else div <= div + 1'b1;
    end

    // Each bank has a pair of outputs. Bit 4 enables the 1 kHz test.
    wire [4:0] mode;
    wire [3:0] drive = mode[4] ? {4{ticks[0]}} : mode[3:0];
    assign {hp1a_ctl,hp1b_ctl,hp0a_ctl,hp0b_ctl} = drive;
    altsource_probe #(
        .instance_id("PINS"), .source_width(5), .probe_width(24),
        .source_initial_value("0")
    ) monitor (.probe({ticks,drive}), .source(mode),
               .source_clk(clk), .source_ena(1'b1));
endmodule
