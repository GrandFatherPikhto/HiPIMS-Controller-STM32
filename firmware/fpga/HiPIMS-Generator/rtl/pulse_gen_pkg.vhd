-- Shared types/constants for the pulse generator core. See
-- techdocs/notes/2026-08-17-start.md, "Конвенция по единицам времени" for the
-- rationale: everything is raw 50 MHz clock cycles (1 LSB = 20 ns), and
-- negative probe delays are resolved into an absolute start_time via a fixed
-- pre/post margin around the nominal period window rather than modulo math.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

package pulse_gen_pkg is

    constant TIME_WIDTH         : integer := 23; -- up to 2^23-1 cycles = ~168 ms @ 50 MHz
    constant NUM_PROBE_CHANNELS : integer := 12;

    constant MARGIN_PRE_CYCLES  : integer := 25_000; -- 500 us @ 50 MHz: headroom before leg A start
    constant MARGIN_POST_CYCLES : integer := 25_000; -- 500 us @ 50 MHz: headroom after period end

    -- Caller (menu/config layer) is responsible for keeping 'period' within
    -- [0, MAX_PERIOD_CYCLES] so that period + MARGIN_PRE + MARGIN_POST never
    -- overflows TIME_WIDTH bits.
    constant MAX_PERIOD_CYCLES : integer := 2 ** TIME_WIDTH - 1 - MARGIN_PRE_CYCLES - MARGIN_POST_CYCLES;

    subtype time_t is unsigned(TIME_WIDTH - 1 downto 0);
    subtype delay_t is signed(TIME_WIDTH downto 0); -- one extra bit over time_t for signed range

    type probe_cfg_t is record
        enable : std_logic;
        delay  : delay_t; -- relative to leg A start (i.e. to MARGIN_PRE), may be negative
        width  : time_t;
    end record;

    type probe_cfg_array_t is array (0 to NUM_PROBE_CHANNELS - 1) of probe_cfg_t;

    -- Resolves a signed delay (relative to leg A's start) into an absolute
    -- start_time on the extended [0, period+MARGIN_PRE+MARGIN_POST) counter.
    function resolve_start_time (delay : delay_t) return time_t;

end package pulse_gen_pkg;

package body pulse_gen_pkg is

    function resolve_start_time (delay : delay_t) return time_t is
        variable sum : signed(TIME_WIDTH + 1 downto 0);
    begin
        sum := resize(to_signed(MARGIN_PRE_CYCLES, TIME_WIDTH + 2), TIME_WIDTH + 2) + resize(delay, TIME_WIDTH + 2);
        return unsigned(sum(TIME_WIDTH - 1 downto 0));
    end function;

end package body pulse_gen_pkg;

