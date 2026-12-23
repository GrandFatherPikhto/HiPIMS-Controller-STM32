-- Generic pulse channel: compares a shared free-running time-base counter
-- against a runtime-configurable [start_time, start_time+width) window and
-- drives pulse_out high while inside it. Used both for the half-bridge legs
-- and the probe/scope channels -- they are the same primitive, only the
-- interlock wrapper around the two leg instances differs.
--
-- start_time/width are already resolved to absolute clock-cycle counts (see
-- techdocs/notes/2026-08-17-start.md, "Конвенция по единицам времени" for how
-- negative probe delays are resolved, and "Разрешительный пин" for how this
-- differs from the separate, unrelated Start->physical-pin path: 'enable'
-- here is the menu's Enable item, gating generation itself; Start is not
-- wired into this entity at all -- it only drives a dedicated output pin).

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity pulse_channel is
    generic (
        TIME_WIDTH : integer := 23
    );
    port (
        clk        : in  std_logic;
        rst_n      : in  std_logic;

        enable     : in  std_logic; -- menu Enable item; '0' forces pulse_out low

        time_cnt   : in  unsigned(TIME_WIDTH - 1 downto 0); -- shared time-base counter
        start_time : in  unsigned(TIME_WIDTH - 1 downto 0); -- absolute start, in clock cycles
        width      : in  unsigned(TIME_WIDTH - 1 downto 0); -- pulse width, in clock cycles

        pulse_out  : out std_logic
    );
end entity pulse_channel;

architecture rtl of pulse_channel is

    signal start_ext : unsigned(TIME_WIDTH downto 0);
    signal end_ext    : unsigned(TIME_WIDTH downto 0);
    signal now_ext     : unsigned(TIME_WIDTH downto 0);

begin

    start_ext <= resize(start_time, TIME_WIDTH + 1);
    end_ext   <= resize(start_time, TIME_WIDTH + 1) + resize(width, TIME_WIDTH + 1);
    now_ext   <= resize(time_cnt, TIME_WIDTH + 1);

    process (clk, rst_n)
    begin
        if rst_n = '0' then
            pulse_out <= '0';
        elsif rising_edge(clk) then
            if enable = '1' and now_ext >= start_ext and now_ext < end_ext then
                pulse_out <= '1';
            else
                pulse_out <= '0';
            end if;
        end if;
    end process;

end architecture rtl;
