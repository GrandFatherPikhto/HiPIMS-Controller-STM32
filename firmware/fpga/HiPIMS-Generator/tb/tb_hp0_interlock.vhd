-- Exact HP0 A/B waveform check for pulse_channel + leg_interlock.
--
-- Covers the cases the GUI timing strip must calculate: a single leg,
-- coincident requests where leg A has priority, partial overlap where leg B
-- resumes after the 50-cycle dead time, leg B already active when leg A takes
-- over, Leg A disabled, the exact 50-cycle boundary (B window of 51 vs 52
-- cycles), and a window crossing the period boundary. No hardware access.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use std.env.all;
use work.pulse_gen_pkg.all;

entity tb_hp0_interlock is
end entity;

architecture sim of tb_hp0_interlock is
    signal clk : std_logic := '0';
    signal rst_n : std_logic := '0';
    signal global_enable : std_logic := '1';
    signal period         : time_t  := (others => '0');
    signal leg_a_width    : time_t  := (others => '0');
    signal leg_b_width    : time_t  := (others => '0');
    signal leg_b_delay    : delay_t := (others => '0');
    signal leg_a_enable   : std_logic := '1';
    signal leg_b_enable   : std_logic := '0';
    signal probe_cfg      : probe_cfg_array_t :=
        (others => (enable => '0', delay => (others => '0'),
                    width => (others => '0')));
    signal hp0_a, hp0_b   : std_logic;
    signal phase          : time_t := (others => '0');
    signal cycle_top      : time_t;

    function expected(p : natural;
                      lo1, hi1, lo2, hi2 : natural) return boolean is
    begin
        return (p >= lo1 and p < hi1) or (p >= lo2 and p < hi2);
    end function;
begin
    clk <= not clk after 10 ns;
    cycle_top <= period +
        to_unsigned(MARGIN_PRE_CYCLES + MARGIN_POST_CYCLES - 1, TIME_WIDTH);

    -- Mirror pulse_generator's free-running time_cnt to name output phases.
    process (clk, rst_n)
    begin
        if rst_n = '0' then
            phase <= (others => '0');
        elsif rising_edge(clk) then
            if phase >= cycle_top then
                phase <= (others => '0');
            else
                phase <= phase + 1;
            end if;
        end if;
    end process;

    dut : entity work.pulse_generator
        port map (
            clk => clk, rst_n => rst_n,
            global_enable => global_enable,
            period => period,
            leg_a_width => leg_a_width,
            leg_a_enable => leg_a_enable,
            leg_b_enable => leg_b_enable,
            leg_b_delay => leg_b_delay,
            leg_b_width => leg_b_width,
            probe_cfg => probe_cfg,
            cathode_blocked => '0',
            test_mode => '0',
            anode_enable => '0',
            anode_delay => (others => '0'),
            anode_duration => (others => '0'),
            anode_period => (others => '0'),
            anode_deadtime_extra => (others => '0'),
            anode_fault_a_n => '1',
            anode_fault_b_n => '1',
            leg_a_out => hp0_a,
            leg_b_out => hp0_b,
            probe_out => open,
            anode_rst_a_n => open,
            anode_rst_b_n => open,
            anode_pwm_h => open,
            anode_pwm_l => open,
            anode_fault_a_live => open,
            anode_fault_b_live => open
        );

    stimulus : process
        procedure run_case(constant name : in string;
                           constant p_raw : in natural;
                           constant a_width : in natural;
                           constant a_enable : in std_logic;
                           constant b_delay : in integer;
                           constant b_width : in natural;
                           constant b_enable : in std_logic;
                           constant a_lo1, a_hi1, a_lo2, a_hi2 : in natural;
                           constant b_lo1, b_hi1, b_lo2, b_hi2 : in natural) is
            constant l : natural :=
                p_raw + MARGIN_PRE_CYCLES + MARGIN_POST_CYCLES;
        begin
            report "HP0 case " & name;
            rst_n <= '0';
            period <= to_unsigned(p_raw, TIME_WIDTH);
            leg_a_width <= to_unsigned(a_width, TIME_WIDTH);
            leg_a_enable <= a_enable;
            leg_b_delay <= to_signed(b_delay, TIME_WIDTH + 1);
            leg_b_width <= to_unsigned(b_width, TIME_WIDTH);
            leg_b_enable <= b_enable;
            wait until falling_edge(clk);
            wait until falling_edge(clk);
            assert hp0_a = '0' and hp0_b = '0'
                report name & ": outputs must be low in reset"
                severity failure;
            rst_n <= '1';
            -- Two full periods to reach the periodic steady state, then
            -- align to phase 0 and check one complete period cycle by cycle.
            for i in 1 to 2 * l loop
                wait until falling_edge(clk);
            end loop;
            loop
                wait until falling_edge(clk);
                exit when to_integer(phase) = 0;
            end loop;
            for p in 0 to l - 1 loop
                assert (hp0_a = '1') = expected(p, a_lo1, a_hi1, a_lo2, a_hi2)
                    report name & ": HP0 A mismatch at phase " &
                        integer'image(p) & " value " & std_logic'image(hp0_a)
                    severity failure;
                assert (hp0_b = '1') = expected(p, b_lo1, b_hi1, b_lo2, b_hi2)
                    report name & ": HP0 B mismatch at phase " &
                        integer'image(p) & " value " & std_logic'image(hp0_b)
                    severity failure;
                wait until falling_edge(clk);
            end loop;
        end procedure;
    begin
        -- A only; a disabled Leg B with a configured width cannot drive HP0 B.
        run_case("single_a", 0, 2000, '1', 0, 500, '0',
                 25002, 27002, 0, 0, 0, 0, 0, 0);

        -- Coincident requests: leg A wins, leg B never appears.
        run_case("coincident", 0, 2000, '1', 0, 2000, '1',
                 25002, 27002, 0, 0, 0, 0, 0, 0);

        -- Partial overlap: B resumes after A ends and the dead time expires.
        run_case("partial_b_extends", 0, 1000, '1', 0, 1200, '1',
                 25002, 26002, 0, 0, 26053, 26202, 0, 0);

        -- B request starts right when A ends; same 50-cycle dead time.
        run_case("b_after_a", 0, 1000, '1', 1000, 600, '1',
                 25002, 26002, 0, 0, 26053, 26602, 0, 0);

        -- B is already high when A requests; A interrupts B, then B resumes.
        run_case("b_before_a", 0, 1000, '1', -1000, 2500, '1',
                 25053, 26002, 0, 0, 24002, 25002, 26053, 26502);

        -- Leg A disabled: B is no longer blocked by A's request window.
        run_case("leg_a_off", 0, 2000, '0', 0, 1000, '1',
                 0, 0, 0, 0, 25002, 26002, 0, 0);

        -- Exact dead-time boundary for B starting at A's request end:
        -- 51 raw cycles still miss the 50-cycle counter, 52 produce one cycle.
        run_case("dead_boundary_miss", 0, 1000, '1', 1000, 51, '1',
                 25002, 26002, 0, 0, 0, 0, 0, 0);
        run_case("dead_boundary_one_cycle", 0, 1000, '1', 1000, 52, '1',
                 25002, 26002, 0, 0, 26053, 26054, 0, 0);

        -- A window truncated by the period end wraps by the pipeline delay.
        run_case("wrap_a", 0, 30000, '1', 0, 500, '0',
                 0, 2, 25002, 50000, 0, 0, 0, 0);

        report "HP0 interlock timing passed" severity note;
        finish;
    end process;
end architecture;
