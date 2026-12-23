library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.pulse_gen_pkg.all;

entity anode_channel is
    generic (
        TIME_WIDTH          : integer := 23;
        MIN_DEAD_TIME_CYCLES : integer := 15;   -- 300 ns @ 50 MHz -- hardcoded
                                                 -- floor, NOT reducible via SPI (shoot-through safety)
        MAX_DEAD_TIME_CYCLES : integer := 5000;  -- 100 us @ 50 MHz -- ceiling for
                                                 -- MIN_DEAD_TIME_CYCLES + extra_dead_time, saturates above this
        FAULT_COOL_CYCLES   : integer := 5000; -- 100 us @ 50 MHz
        FAULT_PULSE_CYCLES  : integer := 100   -- 2 us @ 50 MHz
    );
    port (
        clk        : in  std_logic;
        rst_n      : in  std_logic;

        enable        : in  std_logic; -- caller-combined global_enable and REG_ANODE_ENABLE
        global_enable : in  std_logic; -- raw REG_ENABLE, unaffected by fault_any -- see fault-latch clear below

        test_mode     : in  std_logic;

        time_cnt   : in  time_t; -- shared time-base counter (pulse_generator's)
        start_time : in  time_t; -- resolve_start_time(REG_ANODE_DELAY)
        duration   : in  time_t; -- REG_ANODE_DURATION
        pwm_top    : in  time_t; -- REG_ANODE_PERIOD; PWM period = pwm_top + 1 cycles

        -- REG_ANODE_DEADTIME: extra dead time ON TOP OF MIN_DEAD_TIME_CYCLES,
        -- raw cycles. Never reduces dead time below the floor -- see the
        -- saturating sum below and techdocs/notes, 2026-08-18 "deadtime
        -- регулировка".
        extra_dead_time : in time_t;

        fault_a_n  : in  std_logic;
        fault_b_n  : in  std_logic;

        rst_a_n    : out std_logic;
        rst_b_n    : out std_logic;

        pwm_h      : out std_logic;
        pwm_l      : out std_logic;

        fault_any     : out std_logic; -- synchronized fault or recovery latch
        fault_a_live  : out std_logic; -- raw synchronized fault state, for SPI status byte
        fault_b_live  : out std_logic
    );
end entity anode_channel;

architecture rtl of anode_channel is

    signal window : std_logic;

    signal blocked, driver_reset_n : std_logic;

    signal burst_active : std_logic;

    -- MIN_DEAD_TIME_CYCLES + extra_dead_time, saturating at MAX_DEAD_TIME_CYCLES
    -- (plain integer add/compare -- cheap, not the runtime-multiply mistake
    -- from earlier in this project).
    signal extra_dead_time_i  : natural range 0 to 2 ** TIME_WIDTH - 1 := 0;
    signal effective_dead_time : integer range 0 to MAX_DEAD_TIME_CYCLES;

    signal sq_cnt   : time_t := (others => '0');
    signal duty_top : time_t;
    signal sq_out   : std_logic := '0';

    signal h_req, l_req : std_logic;

begin

    u_window : entity work.pulse_channel
        generic map (TIME_WIDTH => TIME_WIDTH)
        port map (
            clk        => clk,
            rst_n      => rst_n,
            enable     => enable,
            time_cnt   => time_cnt,
            start_time => start_time,
            width      => duration,
            pulse_out  => window
        );

    u_fault_guard : entity work.driver_fault_guard
        generic map (COOL_CYCLES => FAULT_COOL_CYCLES, RESET_CYCLES => FAULT_PULSE_CYCLES)
        port map (
            clk => clk, rst_n => rst_n, armed => enable and not test_mode, restart => global_enable and not test_mode,
            fault_a_n => fault_a_n, fault_b_n => fault_b_n,
            fault_a_live => fault_a_live, fault_b_live => fault_b_live,
            blocked => blocked, driver_reset_n => driver_reset_n
        );

    rst_a_n <= driver_reset_n;
    rst_b_n <= driver_reset_n;
    fault_any <= blocked;

    -- ---- Free-running 50% square wave, gated to the window and to
    -- fault-free operation ----
    burst_active <= window and enable and (test_mode or not blocked);
    duty_top     <= '0' & pwm_top(TIME_WIDTH - 1 downto 1); -- pwm_top / 2, free (shift, not divide)

    process (clk, rst_n)
    begin
        if rst_n = '0' then
            sq_cnt <= (others => '0');
            sq_out <= '0';
        elsif rising_edge(clk) then
            if burst_active = '1' then
                if sq_cnt = pwm_top then
                    sq_cnt <= (others => '0');
                else
                    sq_cnt <= sq_cnt + 1;
                end if;

                if sq_cnt < duty_top then
                    sq_out <= '1';
                else
                    sq_out <= '0';
                end if;
            else
                sq_cnt <= (others => '0');
                sq_out <= '0';
            end if;
        end if;
    end process;

    h_req <= burst_active and sq_out;
    l_req <= burst_active and not sq_out;

    extra_dead_time_i   <= to_integer(extra_dead_time);
    effective_dead_time <= MAX_DEAD_TIME_CYCLES when MIN_DEAD_TIME_CYCLES + extra_dead_time_i > MAX_DEAD_TIME_CYCLES
                            else MIN_DEAD_TIME_CYCLES + extra_dead_time_i;

    u_interlock : entity work.leg_interlock
        generic map (DEAD_TIME_CYCLES => MAX_DEAD_TIME_CYCLES)
        port map (
            clk       => clk,
            rst_n     => rst_n,
            leg_a_req => h_req,
            leg_b_req => l_req,
            dead_time => effective_dead_time,
            leg_a_out => pwm_h,
            leg_b_out => pwm_l
        );

end architecture rtl;



