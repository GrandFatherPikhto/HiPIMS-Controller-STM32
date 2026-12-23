-- Shoot-through interlock for the two half-bridge legs (IR2213). Guarantees
-- by construction that leg_a_out and leg_b_out are never both '1', and that
-- a leg only turns on after the other has been off for at least
-- DEAD_TIME_CYCLES -- regardless of what leg_a_req/leg_b_req do (even if
-- menu parameters would have them overlap). Leg A has priority on a tie.
--
-- Proof sketch (see techdocs/notes/2026-08-17-start.md): b_out can only be
-- '1' in a cycle where leg_a_req = '0', and a_out in that same cycle
-- requires leg_a_req = '1' -- so a_out='1' and b_out='1' can never coincide.

library ieee;
use ieee.std_logic_1164.all;

entity leg_interlock is
    generic (
        DEAD_TIME_CYCLES : integer := 50 -- 1 us @ 50 MHz; also the max/default for 'dead_time' below
    );
    port (
        clk       : in  std_logic;
        rst_n     : in  std_logic;

        leg_a_req : in  std_logic; -- requested state from pulse_channel A (already Enable-gated)
        leg_b_req : in  std_logic; -- requested state from pulse_channel B

        -- Runtime dead-time override, 0..DEAD_TIME_CYCLES. Left unconnected
        -- by a caller, it defaults to DEAD_TIME_CYCLES -- the original,
        -- oscilloscope-validated fixed-generic behaviour, unchanged for the
        -- leg A/B instantiation in pulse_generator.vhd. Added 2026-08-18 so
        -- the anode channel's instance can take its dead time from an SPI
        -- register instead -- see anode_channel.vhd.
        dead_time : in  integer range 0 to DEAD_TIME_CYCLES := DEAD_TIME_CYCLES;

        leg_a_out : out std_logic;
        leg_b_out : out std_logic
    );
end entity leg_interlock;

architecture rtl of leg_interlock is

    signal a_out : std_logic := '0';
    signal b_out : std_logic := '0';

    -- saturating "cycles since this leg was last high" counters; a leg may
    -- only turn on once the OTHER leg's counter has reached DEAD_TIME_CYCLES
    signal a_off_cnt : integer range 0 to DEAD_TIME_CYCLES := 0;
    signal b_off_cnt : integer range 0 to DEAD_TIME_CYCLES := 0;

begin

    leg_a_out <= a_out;
    leg_b_out <= b_out;

    process (clk, rst_n)
    begin
        if rst_n = '0' then
            a_out     <= '0';
            b_out     <= '0';
            a_off_cnt <= 0;
            b_off_cnt <= 0;

        elsif rising_edge(clk) then
            if a_out = '0' then
                if a_off_cnt < dead_time then
                    a_off_cnt <= a_off_cnt + 1;
                end if;
            else
                a_off_cnt <= 0;
            end if;

            if b_out = '0' then
                if b_off_cnt < dead_time then
                    b_off_cnt <= b_off_cnt + 1;
                end if;
            else
                b_off_cnt <= 0;
            end if;

            -- A has priority. A lower runtime threshold may be below the
            -- current counter, so a count at or above it is sufficient.
            if leg_a_req = '1' and b_out = '0' and b_off_cnt >= dead_time then
                a_out <= '1';
            else
                a_out <= '0';
            end if;

            -- B additionally backs off whenever A is currently requested,
            -- which is what makes the mutual-exclusion proof hold on ties
            if leg_b_req = '1' and leg_a_req = '0' and a_out = '0' and a_off_cnt >= dead_time then
                b_out <= '1';
            else
                b_out <= '0';
            end if;
        end if;
    end process;

end architecture rtl;

