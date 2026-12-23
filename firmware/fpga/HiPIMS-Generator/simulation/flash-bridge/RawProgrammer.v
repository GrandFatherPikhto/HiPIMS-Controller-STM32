module RawProgrammer (
    input CLK50,
    output HP0_A_CTL, HP0_B_CTL, HP1_A_CTL, HP1_B_CTL,
    output HP0_A_RST_N, HP0_B_RST_N, HP1_A_RST_N, HP1_B_RST_N
);
    reg [7:0] startup = 0;
    always @(posedge CLK50)
        if (!(&startup))
            startup <= startup + 1'b1;
    wire ready = &startup;

    assign {HP0_A_CTL, HP0_B_CTL, HP1_A_CTL, HP1_B_CTL,
            HP0_A_RST_N, HP0_B_RST_N, HP1_A_RST_N, HP1_B_RST_N} = 8'b0;

    wire [31:0] address, write_data, read_data;
    wire read, write;
    reg read_valid = 0;
    reg read_buffer, busy_sample;
    reg [7:0] ram [0:511];
    reg [7:0] ram_out;

    raw_bridge bridge (
        .clk_clk(CLK50), .reset_reset_n(ready),
        .avm_address(address), .avm_read(read), .avm_write(write),
        .avm_writedata(write_data), .avm_readdata(read_data),
        .avm_readdatavalid(read_valid), .avm_waitrequest(1'b0)
    );

    localparam IDLE=0, FETCH=1, LOAD=2, SHIFT=3, HOLD=4;
    reg [2:0] state = IDLE;
    reg [8:0] index = 0, last_index = 0;
    reg [2:0] bit_index = 0;
    reg [5:0] delay_count = 0;
    reg cs_n = 1, sck = 0, mosi = 0;
    reg [7:0] tx, rx;
    wire miso;
    wire write_rx = state == SHIFT && delay_count == 0 && sck && bit_index == 0;
    wire write_tx = state == IDLE && write && address[11];
    wire [8:0] read_addr = read && address[11] ? address[10:2] : index;

    assign read_data = read_buffer ? {24'b0, ram_out} : {31'b0, busy_sample};
    cyclone_asmiblock flash (.dclkin(sck), .scein(cs_n), .oe(1'b0),
                             .sdoin(mosi), .data0out(miso));

    always @(posedge CLK50) begin
        read_valid <= read;
        read_buffer <= address[11];
        busy_sample <= state != IDLE;
        ram_out <= ram[read_addr];
        if (write_rx)
            ram[index] <= rx;
        else if (write_tx)
            ram[address[10:2]] <= write_data[7:0];

        if (!ready) begin
            state <= IDLE;
            cs_n <= 1;
            sck <= 0;
        end else case (state)
            IDLE: if (write && address == 0 && write_data[8:0] != 0) begin
                index <= 0;
                last_index <= write_data[8:0] - 1'b1;
                cs_n <= 0;
                state <= FETCH;
            end
            FETCH: state <= LOAD;
            LOAD: begin
                tx <= ram_out;
                mosi <= ram_out[7];
                bit_index <= 7;
                delay_count <= 49;
                state <= SHIFT;
            end
            SHIFT: if (delay_count != 0) begin
                delay_count <= delay_count - 1'b1;
            end else begin
                delay_count <= 49;
                sck <= !sck;
                if (!sck) begin
                    rx <= {rx[6:0], miso};
                end else if (bit_index != 0) begin
                    bit_index <= bit_index - 1'b1;
                    mosi <= tx[bit_index - 1'b1];
                end else if (index == last_index) begin
                    state <= HOLD;
                end else begin
                    index <= index + 1'b1;
                    state <= FETCH;
                end
            end
            HOLD: if (delay_count == 0) begin
                cs_n <= 1;
                state <= IDLE;
            end else begin
                delay_count <= delay_count - 1'b1;
            end
        endcase
    end
endmodule
