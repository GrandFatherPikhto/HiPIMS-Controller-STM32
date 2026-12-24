-- Shared with LCD_Menu/include/hipims_spi.h. See docs/firmware-fpga.md (SPI v3).
-- Register values are raw 50 MHz clock cycles (pulse_gen_pkg convention) --
-- the STM32 does any human-unit conversion in C, where it's free; the FPGA
-- side stays exactly as validated on the oscilloscope, untouched by this.

library ieee;
use ieee.std_logic_1164.all;
use work.pulse_gen_pkg.all;

package spi_regs_pkg is

    constant REG_BOOT_INFO    : integer := 253;
    constant REG_BEGIN_CONFIG : integer := 254;
    constant BEGIN_CONFIG_KEY : integer := 16#43464731#; -- CFG1
    constant REG_STATUS       : integer := 255;
    constant REG_ENABLE      : integer := 0;
    constant REG_TEST        : integer := 1;
    -- The former START register accepted 1. Require a distinct command
    -- so older STM32 firmware and persisted START values cannot select Test.
    constant TEST_COMMAND    : integer := 16#54455354#;
    constant REG_PERIOD      : integer := 2; -- cycle length minus the pre/post margins
    constant REG_LEGA_WIDTH  : integer := 3;
    constant REG_LEGB_ENABLE : integer := 4;
    constant REG_LEGB_DELAY  : integer := 5;
    constant REG_LEGB_WIDTH  : integer := 6;
    constant REG_CH_BASE     : integer := 7; -- channel i (0-based): enable=+i*3, delay=+i*3+1, width=+i*3+2

    -- Anode channel (2026-08-18) -- see techdocs/notes/2026-08-17-start.md,
    -- "Анодный канал + протокол v2".
    constant REG_ANODE_ENABLE   : integer := REG_CH_BASE + 8 * 3; -- 31
    constant REG_ANODE_PERIOD   : integer := REG_ANODE_ENABLE + 1;                 -- 32
    constant REG_ANODE_DELAY    : integer := REG_ANODE_ENABLE + 2;                 -- 33
    constant REG_ANODE_DURATION : integer := REG_ANODE_ENABLE + 3;                 -- 34
    -- Extra dead time on TOP OF a fixed, hardcoded-safe 300ns floor (see
    -- anode_channel.vhd) -- NOT the absolute dead time, and NOT allowed to
    -- reduce it below the floor. raw cycles, unsigned; 0 is a valid value
    -- (means "just the floor, no extra").
    constant REG_ANODE_DEADTIME : integer := REG_ANODE_ENABLE + 4;                 -- 35

    constant REG_EXTRA_CH_BASE : integer := REG_ANODE_DEADTIME + 1; -- CH8..CH11
    -- Leg A (cathode) master enable (2026-12-24), appended after the CH block
    -- so the existing addresses 2..47 keep their meaning.
    constant REG_LEGA_ENABLE : integer := REG_EXTRA_CH_BASE + (NUM_PROBE_CHANNELS - 8) * 3; -- 48
    constant NUM_REGS : integer := REG_LEGA_ENABLE + 1; -- 49

    function probe_reg_base (channel : natural) return natural;

    type reg_array_t is array (0 to NUM_REGS - 1) of integer;

end package spi_regs_pkg;

package body spi_regs_pkg is
    function probe_reg_base (channel : natural) return natural is
    begin
        if channel < 8 then
            return REG_CH_BASE + channel * 3;
        end if;
        return REG_EXTRA_CH_BASE + (channel - 8) * 3;
    end function;
end package body spi_regs_pkg;
