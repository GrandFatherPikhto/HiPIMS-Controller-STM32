-- Full pulse generator core: shared extended time-base counter, the two
-- half-bridge legs (through leg_interlock for shoot-through safety), and
-- NUM_PROBE_CHANNELS probe/scope channels -- all built from the same
-- pulse_channel primitive. Purely combinational/register config inputs:
-- the menu (not yet built) is expected to just write these registers, per
-- techdocs/notes/2026-08-17-start.md "Порядок работы" item 4.
--
-- 'global_enable' is the menu's Enable item (gates generation itself).
-- Start (the separate physical permit pin) is NOT wired in here at all --
-- see notes, "Enable и Start — два независимых флага".

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.pulse_gen_pkg.all;

entity pulse_generator is
    port (
        clk           : in  std_logic;
        rst_n         : in  std_logic;

        global_enable : in  std_logic; -- menu "Enable"

        period        : in  time_t;    -- clock cycles; caller keeps <= MAX_PERIOD_CYCLES

        leg_a_width   : in  time_t;    -- leg A (cathode) starts at time 0 (= MARGIN_PRE)
        leg_a_enable  : in  std_logic; -- leg A (cathode) master on/off; Off = run without cathode
        leg_b_enable  : in  std_logic; -- leg B (currently unused) master on/off
        leg_b_delay   : in  delay_t;   -- relative to leg A start, may be negative
        leg_b_width   : in  time_t;

        probe_cfg     : in  probe_cfg_array_t;
        cathode_blocked : in std_logic;
        test_mode      : in std_logic;

        -- Anode channel (2026-08-18) -- see techdocs/notes/2026-08-17-start.md,
        -- "Анодный канал + протокол v2". Shares leg A's start event via the
        -- same time_cnt/resolve_start_time as leg_b/probes.
        anode_enable         : in  std_logic;
        anode_delay          : in  delay_t;
        anode_duration       : in  time_t;
        anode_period         : in  time_t;
        anode_deadtime_extra : in  time_t; -- REG_ANODE_DEADTIME, extra on top of anode_channel's fixed floor
        anode_fault_a_n      : in  std_logic;
        anode_fault_b_n      : in  std_logic;

        leg_a_out     : out std_logic;
        leg_b_out     : out std_logic;
        probe_out     : out std_logic_vector(NUM_PROBE_CHANNELS - 1 downto 0);

        anode_rst_a_n      : out std_logic;
        anode_rst_b_n      : out std_logic;
        anode_pwm_h        : out std_logic;
        anode_pwm_l        : out std_logic;
        anode_fault_a_live : out std_logic;
        anode_fault_b_live : out std_logic
    );
end entity pulse_generator;

architecture rtl of pulse_generator is

    signal time_cnt  : time_t := (others => '0');
    signal cycle_top : time_t;

    signal leg_a_req, leg_b_req : std_logic;
    signal leg_b_start          : time_t;

    signal anode_start      : time_t;

    signal anode_blocked, probe_enable, effective_enable : std_logic;

begin

    -- Register 2 excludes the margins. Count from zero to the full period minus one.
    cycle_top <= period + to_unsigned(MARGIN_PRE_CYCLES + MARGIN_POST_CYCLES - 1, TIME_WIDTH);

    process (clk, rst_n)
    begin
        if rst_n = '0' then
            time_cnt <= (others => '0');
        elsif rising_edge(clk) then
            if time_cnt >= cycle_top then
                time_cnt <= (others => '0');
            else
                time_cnt <= time_cnt + 1;
            end if;
        end if;
    end process;

    -- An enabled anode stage keeps the original shared fault inhibit.
    -- A disconnected, disabled HP1 does not inhibit the cathode or probes.
    probe_enable <= global_enable and (test_mode or not (anode_enable and anode_blocked));
    effective_enable <= probe_enable and (test_mode or not cathode_blocked);

    u_leg_a : entity work.pulse_channel
        generic map (TIME_WIDTH => TIME_WIDTH)
        port map (
            clk        => clk,
            rst_n      => rst_n,
            enable     => effective_enable and leg_a_enable,
            time_cnt   => time_cnt,
            start_time => to_unsigned(MARGIN_PRE_CYCLES, TIME_WIDTH),
            width      => leg_a_width,
            pulse_out  => leg_a_req
        );

    leg_b_start <= resolve_start_time(leg_b_delay);

    u_leg_b : entity work.pulse_channel
        generic map (TIME_WIDTH => TIME_WIDTH)
        port map (
            clk        => clk,
            rst_n      => rst_n,
            enable     => effective_enable and leg_b_enable,
            time_cnt   => time_cnt,
            start_time => leg_b_start,
            width      => leg_b_width,
            pulse_out  => leg_b_req
        );

    u_interlock : entity work.leg_interlock
        port map (
            clk       => clk,
            rst_n     => rst_n,
            leg_a_req => leg_a_req and effective_enable and leg_a_enable,
            leg_b_req => leg_b_req and effective_enable,
            leg_a_out => leg_a_out,
            leg_b_out => leg_b_out
        );

    gen_probes : for i in 0 to NUM_PROBE_CHANNELS - 1 generate
        signal probe_start : time_t;
        signal probe_en    : std_logic;
    begin
        probe_start <= resolve_start_time(probe_cfg(i).delay);
        probe_en    <= probe_enable and probe_cfg(i).enable;

        u_probe : entity work.pulse_channel
            generic map (TIME_WIDTH => TIME_WIDTH)
            port map (
                clk        => clk,
                rst_n      => rst_n,
                enable     => probe_en,
                time_cnt   => time_cnt,
                start_time => probe_start,
                width      => probe_cfg(i).width,
                pulse_out  => probe_out(i)
            );
    end generate;

    anode_start <= resolve_start_time(anode_delay);

    u_anode : entity work.anode_channel
        generic map (TIME_WIDTH => TIME_WIDTH)
        port map (
            clk           => clk,
            rst_n         => rst_n,
            enable        => global_enable and anode_enable,
            global_enable => global_enable,
            test_mode     => test_mode,
            time_cnt        => time_cnt,
            start_time      => anode_start,
            duration        => anode_duration,
            pwm_top         => anode_period,
            extra_dead_time => anode_deadtime_extra,
            fault_a_n    => anode_fault_a_n,
            fault_b_n    => anode_fault_b_n,
            rst_a_n      => anode_rst_a_n,
            rst_b_n      => anode_rst_b_n,
            pwm_h        => anode_pwm_h,
            pwm_l        => anode_pwm_l,
            fault_any    => anode_blocked,
            fault_a_live => anode_fault_a_live,
            fault_b_live => anode_fault_b_live
        );

end architecture rtl;


