library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.env.all;
use work.spi_regs_pkg.all;

entity tb_generator_v099 is
end entity;

architecture sim of tb_generator_v099 is
    signal clk, sck, mosi, miso : std_logic := '0';
    signal cs_n : std_logic := '1';
    signal hp0_fa_n, hp1_fb_n : std_logic := '1';
    signal hp0_a, hp0_b, hp1_a, hp1_b, hp0_reset_n : std_logic;
    signal hp0_b_reset_n, hp1_a_reset_n, hp1_b_reset_n : std_logic;
    signal expect_test_resets : boolean := false;
    signal ch : std_logic_vector(11 downto 0);
    signal seen_hp0_a, seen_hp0_b, seen_hp1_a, seen_hp1_b, seen_ch11 : boolean := false;
begin
    clk <= not clk after 10 ns;

    dut : entity work.Generator
        generic map (WATCHDOG_CYCLES => 1_000_000) -- 20 ms for simulation
        port map (
            CLK50 => clk, SPI_SCK => sck, SPI_MOSI => mosi, SPI_MISO => miso,
            SPI_CS_N => cs_n, SPI_IRQ => open,
            HP0_A_FLT_N => hp0_fa_n, HP0_B_FLT_N => '1',
            HP0_A_RST_N => hp0_reset_n, HP0_B_RST_N => hp0_b_reset_n,
            HP0_A_CTL => hp0_a, HP0_B_CTL => hp0_b,
            HP1_A_FLT_N => '1', HP1_B_FLT_N => hp1_fb_n,
            HP1_A_RST_N => hp1_a_reset_n, HP1_B_RST_N => hp1_b_reset_n,
            HP1_A_CTL => hp1_a, HP1_B_CTL => hp1_b, CH_OUT => ch
        );

    monitor : process (clk)
        variable hp0_a_last, hp0_b_last, hp1_a_last, hp1_b_last : time := 0 ns;
    begin
        if rising_edge(clk) then
            if expect_test_resets then
                assert hp0_reset_n = '0' and hp0_b_reset_n = '0' and
                    hp1_a_reset_n = '0' and hp1_b_reset_n = '0'
                    report "All four RST outputs must stay low in Test" severity failure;
            end if;
            assert not (hp0_a = '1' and hp0_b = '1') report "HP0 overlap" severity failure;
            assert not (hp1_a = '1' and hp1_b = '1') report "HP1 overlap" severity failure;
            if hp0_a = '1' then
                assert now - hp0_b_last > 1 us report "HP0 B to A dead time" severity failure;
                hp0_a_last := now;
                seen_hp0_a <= true;
            end if;
            if hp0_b = '1' then
                assert now - hp0_a_last > 1 us report "HP0 A to B dead time" severity failure;
                hp0_b_last := now;
                seen_hp0_b <= true;
            end if;
            if hp1_a = '1' then
                assert now - hp1_b_last > 300 ns report "HP1 B to A dead time" severity failure;
                hp1_a_last := now;
                seen_hp1_a <= true;
            end if;
            if hp1_b = '1' then
                assert now - hp1_a_last > 300 ns report "HP1 A to B dead time" severity failure;
                hp1_b_last := now;
                seen_hp1_b <= true;
            end if;
            if ch(11) = '1' then
                seen_ch11 <= true;
            end if;
        end if;
    end process;

    stimulus : process
        subtype byte_t is std_logic_vector(7 downto 0);
        procedure transfer(tx : byte_t; variable rx : out byte_t) is
        begin
            for i in tx'range loop
                mosi <= tx(i);
                wait for 500 ns;
                sck <= '1';
                rx(i) := miso;
                wait for 500 ns;
                sck <= '0';
            end loop;
        end procedure;

        procedure write_reg(addr : natural; value : integer;
                            expected : byte_t := x"21"; corrupt_crc : boolean := false) is
            variable payload : std_logic_vector(39 downto 0);
            variable crc, rx : byte_t := x"00";
        begin
            payload := std_logic_vector(to_unsigned(addr, 8)) &
                       std_logic_vector(to_signed(value, 32));
            for i in payload'range loop
                if crc(7) /= payload(i) then
                    crc := (crc(6 downto 0) & '0') xor x"07";
                else
                    crc := crc(6 downto 0) & '0';
                end if;
            end loop;
            if corrupt_crc then
                crc := crc xor x"01";
            end if;
            cs_n <= '0';
            wait for 500 ns;
            for i in 4 downto 0 loop
                transfer(payload(i * 8 + 7 downto i * 8), rx);
            end loop;
            transfer(crc, rx);
            transfer(x"00", rx);
            assert rx = expected report "Got " & to_hstring(rx) & " expected " & to_hstring(expected) & " at register " & integer'image(addr)
                severity failure;
            wait for 500 ns;
            cs_n <= '1';
            wait for 1 us;
        end procedure;
        variable rx : byte_t;
        variable edge_time : time;
    begin
        wait for 10 us;
        assert hp0_a = '0' and hp0_b = '0' and hp1_a = '0' and hp1_b = '0'
            report "Power outputs must boot off" severity failure;
        write_reg(0, 1, x"00", corrupt_crc => true);

        -- An aborted frame must not contaminate the next frame's CRC.
        cs_n <= '0';
        wait for 500 ns;
        transfer(x"FF", rx);
        wait for 500 ns;
        cs_n <= '1';
        wait for 1 us;

        write_reg(REG_BOOT_INFO, 0, x"A5");
        write_reg(REG_BEGIN_CONFIG, BEGIN_CONFIG_KEY, x"00", true);
        write_reg(REG_BOOT_INFO, 0, x"A5");
        -- Missing even one parameter must inhibit both modes. Repeating
        -- another address or sending a bad CRC cannot fill the gap.
        write_reg(REG_BEGIN_CONFIG, BEGIN_CONFIG_KEY, x"01");
        for addr in REG_PERIOD to NUM_REGS-2 loop
            write_reg(addr, 0, x"01");
        end loop;
        write_reg(2, 0, x"01");
        write_reg(REG_LEGA_ENABLE, 0, x"00", true);
        write_reg(REG_ENABLE, 1, x"01");
        write_reg(REG_LEGA_ENABLE, 0, x"01");
        write_reg(REG_STATUS, 0, x"21");
        assert hp0_reset_n = '0' and hp1_b_reset_n = '0' severity failure;
        write_reg(REG_TEST, 0);
        write_reg(REG_ENABLE, TEST_COMMAND);
        write_reg(REG_STATUS, 0, x"21");
        write_reg(2, 10000);
        write_reg(3, 2000);
        write_reg(REG_LEGA_ENABLE, 1);
        write_reg(4, 1);
        write_reg(5, 1000);
        write_reg(6, 4000);
        write_reg(31, 1);
        write_reg(32, 199);
        write_reg(34, 4000);
        write_reg(45, 1);
        write_reg(47, 4000);
        assert not (seen_hp0_a or seen_hp0_b or seen_hp1_a or seen_hp1_b or seen_ch11)
            report "Corrupt enable write was applied" severity failure;
        write_reg(0, 1);
        wait for 1300 us;
        assert seen_hp0_a and seen_hp0_b and seen_hp1_a and seen_hp1_b and seen_ch11
            report "Expected both legs of each bridge and CH11 to pulse" severity failure;

        hp0_fa_n <= '0';
        wait for 1 us;
        assert hp0_a = '0' and hp0_b = '0' report "HP0 fault did not stop the outputs" severity failure;
        write_reg(1, 0, x"A9");
        hp0_fa_n <= '1';
        wait until hp0_reset_n = '0' for 100 us;
        assert hp0_reset_n = '0' report "Missing HP0 reset pulse" severity failure;
        wait until hp0_reset_n = '1' for 3 us;
        assert hp0_reset_n = '1' report "HP0 reset pulse did not end" severity failure;
        for i in 1 to 60010 loop
            wait until falling_edge(clk);
            assert hp0_a = '0' and hp0_b = '0'
                report "HP0 rearmed without a new enable edge" severity failure;
        end loop;

        write_reg(0, 0, x"A1");
        write_reg(0, 1);
        wait until hp0_a = '1' for 1300 us;
        assert hp0_a = '1' report "HP0 did not rearm after an explicit enable edge" severity failure;

        hp1_fb_n <= '0';
        wait for 1 us;
        assert hp1_a = '0' and hp1_b = '0' report "HP1 fault did not stop the outputs" severity failure;
        write_reg(1, 0, x"A5");
        for i in 1 to 60010 loop
            wait until falling_edge(clk);
            assert hp0_a = '0' and hp0_b = '0' and hp1_a = '0' and hp1_b = '0' and ch = x"000"
                report "Enabled HP1 fault did not inhibit generation" severity failure;
        end loop;
        hp0_fa_n <= '0';
        wait for 1 us;
        write_reg(REG_TEST, 1, x"AD"); -- legacy START On must not enter Test
        wait for 1300 us;
        assert hp0_reset_n = '1' and hp1_b_reset_n = '1'
            report "Legacy START value entered Test" severity failure;

        write_reg(REG_TEST, TEST_COMMAND, x"AD");
        wait for 1300 us;
        assert hp0_reset_n = '0' and hp1_b_reset_n = '0'
            report "Mode mismatch did not hold drivers in reset"  severity failure;
        write_reg(REG_ENABLE, 0, x"2D");
        expect_test_resets <= true;
        write_reg(REG_ENABLE, TEST_COMMAND, x"6D");
        wait until hp0_a = '1' for 1300 us;
        assert hp0_a = '1' report "Test did not exercise HP1 with FLT low" severity failure;
        wait until hp1_a = '1' for 1300 us;
        assert hp1_a = '1' report "Test did not exercise Anode with FLT low" severity failure;

        write_reg(255, 0, x"ED"); -- status polling must not write to Test
        wait until hp1_b = '1' for 1300 us;
        assert hp1_b = '1' report "Status polling stopped Test" severity failure;
        write_reg(REG_TEST, 0, x"ED");
        for i in 1 to 60010 loop
            wait until falling_edge(clk);
            assert hp0_a = '0' and hp0_b = '0' and hp1_a = '0' and hp1_b = '0'
                report "Exiting Test must inhibit CTL before releasing RST" severity failure;
        end loop;
        expect_test_resets <= false;
        write_reg(REG_ENABLE, 0, x"6D");
        write_reg(REG_ENABLE, 1, x"2D");
        for i in 1 to 60010 loop
            wait until falling_edge(clk);
            assert hp0_a = '0' and hp0_b = '0' and hp1_a = '0' and hp1_b = '0'
                report "FLT must inhibit CTL in normal operation after Test" severity failure;
        end loop;
        write_reg(REG_ENABLE, 0, x"AD");
        write_reg(REG_TEST, TEST_COMMAND, x"2D");
        write_reg(REG_PERIOD, 450000, x"6D"); -- Menu shows the full 10000us
        write_reg(REG_ENABLE, TEST_COMMAND, x"6D");
        write_reg(REG_STATUS, 0, x"ED");
        wait until rising_edge(ch(11)) for 11 ms;
        assert ch(11) = '1' report "Missing CH11 pulse at 100Hz" severity failure;
        edge_time := now;
        write_reg(REG_STATUS, 0, x"ED");
        wait until rising_edge(ch(11)) for 11 ms;
        assert ch(11) = '1' and now - edge_time = 10 ms
            report "Configured 10000us must be exactly 10ms between pulses" severity failure;

        write_reg(REG_PERIOD, 0, x"ED"); -- Minimum full period is 1000us
        wait until rising_edge(ch(11)) for 2 ms;
        assert ch(11) = '1' report "Missing CH11 pulse at minimum period" severity failure;
        edge_time := now;
        wait until rising_edge(ch(11)) for 2 ms;
        assert ch(11) = '1' and now - edge_time = 1 ms
            report "Minimum full period must be exactly 1ms" severity failure;

        -- Leg A Off: HP0 A stays low while Test/CH11 keeps running.
        write_reg(REG_LEGA_ENABLE, 0, x"ED");
        wait until rising_edge(ch(11)) for 2 ms;
        assert ch(11) = '1' report "CH11 stopped with Leg A Off" severity failure;
        for i in 1 to 60000 loop
            wait until falling_edge(clk);
            assert hp0_a = '0'
                report "Leg A Off must keep HP0 A low" severity failure;
        end loop;

        -- Last good poll extends the deadline. Damaged polls do not.
        write_reg(REG_STATUS, 0, x"ED");
        wait for 12 ms;
        write_reg(REG_STATUS, 0, x"EC", true);
        wait for 9 ms;
        write_reg(REG_STATUS, 0, x"0D");
        write_reg(REG_ENABLE, 1, x"0D");
        write_reg(REG_STATUS, 0, x"0D");
        assert hp0_a = '0' and hp0_b = '0' and hp1_a = '0' and hp1_b = '0'
            and ch = x"000" and hp0_reset_n = '0' and hp0_b_reset_n = '0'
            and hp1_a_reset_n = '0' and hp1_b_reset_n = '0'
            report "Watchdog failed to shut down" severity failure;
        expect_test_resets <= false;
        hp0_fa_n <= '1'; hp1_fb_n <= '1';
        wait for 1 us;
        write_reg(REG_BEGIN_CONFIG, BEGIN_CONFIG_KEY, x"01");
        for addr in REG_PERIOD to NUM_REGS-1 loop
            write_reg(addr, 0, x"01");
        end loop;
        write_reg(REG_LEGA_WIDTH, 10000);
        write_reg(REG_LEGA_ENABLE, 1);
        write_reg(REG_TEST, 0);
        write_reg(REG_STATUS, 0, x"21");
        write_reg(REG_ENABLE, 1);
        wait until rising_edge(hp0_a) for 2 ms;
        assert hp0_a = '1' report "Missing On pulse before timeout" severity failure;
        -- Align the 20 ms deadline with an active 200 us pulse.
        write_reg(REG_STATUS, 0, x"A1");
        wait for 19970 us;
        assert hp0_a = '1' and hp0_reset_n = '1' report "Watchdog early" severity failure;
        wait for 40 us;
        assert hp0_a = '0' and hp0_reset_n = '0' report "Live pulse not cut off" severity failure;
        write_reg(REG_BOOT_INFO, 0, x"5B");
        write_reg(REG_STATUS, 0, x"01");
        assert hp0_reset_n = '0' and hp1_a_reset_n = '0' severity failure;
        report "v099 SPI, half-bridges, CH11, Test and period passed" severity note;
        finish;
    end process;
end architecture;

