-- Power-on reset generator: holds rst_n low for RESET_CYCLES clock cycles
-- after configuration, then releases. No external reset pin required.

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity reset_gen is
    generic (
        RESET_CYCLES : integer := 255
    );
    port (
        clk   : in  std_logic;
        rst_n : out std_logic
    );
end entity reset_gen;

architecture rtl of reset_gen is
    signal cnt     : integer range 0 to RESET_CYCLES := 0;
    signal rst_n_i : std_logic := '0';
begin

    process (clk)
    begin
        if rising_edge(clk) then
            if cnt = RESET_CYCLES then
                rst_n_i <= '1';
            else
                cnt     <= cnt + 1;
                rst_n_i <= '0';
            end if;
        end if;
    end process;

    rst_n <= rst_n_i;

end architecture rtl;
