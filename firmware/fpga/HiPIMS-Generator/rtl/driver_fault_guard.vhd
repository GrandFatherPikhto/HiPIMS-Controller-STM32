library ieee;
use ieee.std_logic_1164.all;

entity driver_fault_guard is
    generic (
        COOL_CYCLES  : positive := 5000;
        RESET_CYCLES : positive := 100
    );
    port (
        clk, rst_n       : in  std_logic;
        armed, restart  : in  std_logic;
        fault_a_n       : in  std_logic;
        fault_b_n       : in  std_logic;
        fault_a_live    : out std_logic;
        fault_b_live    : out std_logic;
        blocked         : out std_logic;
        driver_reset_n  : out std_logic
    );
end entity;

architecture rtl of driver_fault_guard is
    constant RECOVERY_CYCLES : positive := COOL_CYCLES + RESET_CYCLES;
    signal fa_meta, fa_sync, fb_meta, fb_sync : std_logic := '0';
    signal fault, latched, restart_prev : std_logic := '0';
    signal count : natural range 0 to RECOVERY_CYCLES := 0;
begin
    fault        <= not (fa_sync and fb_sync);
    fault_a_live <= not fa_sync;
    fault_b_live <= not fb_sync;
    blocked      <= fault or latched;

    driver_reset_n <= '0' when rst_n = '0' or
        (latched = '1' and count >= COOL_CYCLES and count < RECOVERY_CYCLES)
        else '1';

    process (clk, rst_n)
    begin
        if rst_n = '0' then
            fa_meta <= '0'; fa_sync <= '0';
            fb_meta <= '0'; fb_sync <= '0';
            restart_prev <= '0';
            latched <= '0';
            count <= 0;
        elsif rising_edge(clk) then
            fa_meta <= fault_a_n; fa_sync <= fa_meta;
            fb_meta <= fault_b_n; fb_sync <= fb_meta;
            restart_prev <= restart;

            if latched = '0' then
                if armed = '1' and fault = '1' then
                    latched <= '1';
                end if;
            elsif count < RECOVERY_CYCLES then
                count <= count + 1;
            elsif restart = '1' and restart_prev = '0' then
                count <= 0;
                latched <= fault;
            end if;
        end if;
    end process;
end architecture;
