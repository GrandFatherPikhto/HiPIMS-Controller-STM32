-- SPI slave, register file with CRC-8 write verification and a status/ACK
-- readback byte. STM32 is the SPI master (Mode 0: CPOL=0/CPHA=0, sample
-- MOSI on SCK rising edge), FPGA is the slave.
--
-- Wire protocol, per register write, MSB-first throughout, CS held low for
-- the whole burst (multiple 7-byte units may follow back-to-back under one
-- CS assertion; CS high at any point aborts/resets the current byte):
--   byte 0     : register address (0..NUM_REGS-1; 0xFD reads boot info, 0xFE starts configuration,
--                0xFF polls status. Other unmapped addresses are
--                accepted for framing -- all 7 bytes are still consumed --
--                but the write is never committed)
--   bytes 1..4 : 32-bit signed value, big-endian (byte1=MSB .. byte4=LSB)
--   byte 5     : CRC-8 (poly x^8+x^2+x^1+1 = 0x07, init 0x00, MSB-first, no
--                reflection, no final XOR -- the common "CRC-8"/SMBus PEC
--                variant) computed over bytes 0..4. On mismatch the write
--                is dropped (regs_i unchanged).
--   byte 6     : master sends a dummy byte (ignored) while this slave shifts
--                out a status byte on MISO, MSB-first, changing on SCK's
--                falling edge so it is stable before the master's next
--                rising-edge sample:
--                  bit0 = ACK (CRC matched; only mapped addresses are written)
--                  bit1 = fault_a_live (from the anode channel, continuous,
--                               not tied to this transaction)
--                  bit2 = fault_b_live
--                  bit3/4 = HP0 fault A/B; bits5..7 = configured, test, run (before write)
--                On NACK the caller is expected to resend the same 7-byte
--                unit -- this slave never retries anything itself.
--
-- SCK/MOSI/CS_N are asynchronous to CLK50, double-flop synchronized against
-- metastability, and then glitch-filtered: a candidate value must hold for
-- FILTER_CYCLES consecutive CLK50 cycles before it is accepted. This is
-- separate from (and in addition to) the double-flop stage -- 2FF sync only
-- prevents metastability from propagating, it does not reject a short noise
-- spike that happens to land on a sample edge. With 50 MHz CLK50 against SPI
-- in the sub-MHz range there is ample oversampling margin for this without
-- risking real edges (see techdocs/notes/2026-08-17-start.md, 2026-08-18
-- "живая наводка" -- added once the anode driver's switching noise turned
-- out to be substantial enough to corrupt SPI framing on real hardware).

library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.spi_regs_pkg.all;

entity spi_slave_regs is
    generic (WATCHDOG_CYCLES : positive := 50_000_000);
    port (
        clk      : in  std_logic;
        rst_n    : in  std_logic;

        spi_sck  : in  std_logic;
        spi_mosi : in  std_logic;
        spi_miso : out std_logic;
        spi_cs_n : in  std_logic;

        fault_a_live : in std_logic;
        fault_b_live : in std_logic;
        hp0_fault_a_live : in std_logic;
        hp0_fault_b_live : in std_logic;

        test_active, run_active : in std_logic;
        config_valid, mode_selected : out std_logic;
        regs     : out reg_array_t := (others => 0)
    );
end entity spi_slave_regs;

architecture rtl of spi_slave_regs is

    constant CRC_POLY : std_logic_vector(7 downto 0) := x"07";

    -- Glitch filter: a candidate value must hold for FILTER_CYCLES
    -- consecutive CLK50 cycles (80 ns at the default) before it is accepted
    -- as the real line state. Real SPI edges, even at a few MHz, sit stable
    -- for far longer than this.
    constant FILTER_CYCLES : integer := 4;

    signal sck_meta,  sck_sync,  sck_cand,  sck_filt,  sck_prev : std_logic := '0';
    signal mosi_meta, mosi_sync, mosi_cand, mosi_filt            : std_logic := '0';
    signal csn_meta,  csn_sync,  csn_cand,  csn_filt             : std_logic := '1';

    signal sck_filt_cnt  : integer range 0 to FILTER_CYCLES - 1 := 0;
    signal mosi_filt_cnt : integer range 0 to FILTER_CYCLES - 1 := 0;
    signal csn_filt_cnt  : integer range 0 to FILTER_CYCLES - 1 := 0;

    signal bit_cnt   : integer range 0 to 7 := 0;
    signal byte_cnt  : integer range 0 to 6 := 0;
    signal shift_reg : std_logic_vector(7 downto 0) := (others => '0');

    signal addr_reg       : integer range 0 to 255 := 0;
    signal value_upper    : std_logic_vector(23 downto 0) := (others => '0'); -- bytes 1..3, accumulated
    signal pending_value  : std_logic_vector(31 downto 0) := (others => '0'); -- full value, latched when byte 4 completes

    signal crc_reg : std_logic_vector(7 downto 0) := (others => '0');


    signal status_byte : std_logic_vector(7 downto 0);
    signal miso_shift   : std_logic_vector(7 downto 0) := (others => '0');

    signal received : std_logic_vector(NUM_REGS-1 downto REG_PERIOD) := (others => '0');
    signal fresh_boot : std_logic := '1';
    signal session, configured, selected : std_logic := '0';
    signal elapsed : natural range 0 to WATCHDOG_CYCLES-1 := 0;
    signal regs_i : reg_array_t := (others => 0);

begin

    configured <= '1' when received = (received'range => '1') else '0';
    config_valid <= configured;
    mode_selected <= selected;
    regs     <= regs_i;
    spi_miso <= miso_shift(7);

    status_byte <= (1 => fault_a_live, 2 => fault_b_live, 3 => hp0_fault_a_live,
                    4 => hp0_fault_b_live, 5 => configured,
                    6 => test_active, 7 => run_active, others => '0');

    -- Stage 1: double-flop metastability sync (mandatory minimum for any
    -- async input crossing into this clock domain).
    process (clk, rst_n)
    begin
        if rst_n = '0' then
            sck_meta  <= '0'; sck_sync <= '0';
            mosi_meta <= '0'; mosi_sync <= '0';
            csn_meta  <= '1'; csn_sync <= '1';
        elsif rising_edge(clk) then
            sck_meta  <= spi_sck;  sck_sync <= sck_meta;
            mosi_meta <= spi_mosi; mosi_sync <= mosi_meta;
            csn_meta  <= spi_cs_n; csn_sync <= csn_meta;
        end if;
    end process;

    -- Stage 2: glitch filter -- a candidate must match FILTER_CYCLES
    -- consecutive synced samples before it is accepted into *_filt. sck_prev
    -- tracks sck_filt (not sck_sync) so edge detection below only ever sees
    -- filtered, glitch-free transitions.
    process (clk, rst_n)
    begin
        if rst_n = '0' then
            sck_cand  <= '0'; sck_filt  <= '0'; sck_filt_cnt  <= 0; sck_prev <= '0';
            mosi_cand <= '0'; mosi_filt <= '0'; mosi_filt_cnt <= 0;
            csn_cand  <= '1'; csn_filt  <= '1'; csn_filt_cnt  <= 0;
        elsif rising_edge(clk) then
            sck_prev <= sck_filt;

            if sck_sync /= sck_cand then
                sck_cand <= sck_sync;
                sck_filt_cnt <= 0;
            elsif sck_filt_cnt < FILTER_CYCLES - 1 then
                sck_filt_cnt <= sck_filt_cnt + 1;
            else
                sck_filt <= sck_cand;
            end if;

            if mosi_sync /= mosi_cand then
                mosi_cand <= mosi_sync;
                mosi_filt_cnt <= 0;
            elsif mosi_filt_cnt < FILTER_CYCLES - 1 then
                mosi_filt_cnt <= mosi_filt_cnt + 1;
            else
                mosi_filt <= mosi_cand;
            end if;

            if csn_sync /= csn_cand then
                csn_cand <= csn_sync;
                csn_filt_cnt <= 0;
            elsif csn_filt_cnt < FILTER_CYCLES - 1 then
                csn_filt_cnt <= csn_filt_cnt + 1;
            else
                csn_filt <= csn_cand;
            end if;
        end if;
    end process;

    process (clk, rst_n)
        variable sck_rising  : boolean;
        variable sck_falling : boolean;
        variable next_byte   : std_logic_vector(7 downto 0);
        variable crc_fb      : std_logic;
    begin
        if rst_n = '0' then
            bit_cnt      <= 0;
            byte_cnt     <= 0;
            shift_reg    <= (others => '0');
            addr_reg      <= 0;
            value_upper   <= (others => '0');
            pending_value <= (others => '0');
            crc_reg       <= (others => '0');
            miso_shift   <= (others => '0');
            regs_i       <= (others => 0);
            fresh_boot <= '1';
            received <= (others => '0');
            selected <= '0';
            session <= '0';
            elapsed <= 0;

        elsif rising_edge(clk) then
            sck_rising  := (sck_filt = '1') and (sck_prev = '0');
            sck_falling := (sck_filt = '0') and (sck_prev = '1');

            if session = '1' and elapsed < WATCHDOG_CYCLES-1 then
                elapsed <= elapsed + 1;
            end if;

            if csn_filt = '1' then
                bit_cnt  <= 0;
                byte_cnt <= 0;
                crc_reg <= (others => '0');

            else
                if sck_rising then
                    next_byte := shift_reg(6 downto 0) & mosi_filt;
                    shift_reg <= next_byte;

                    -- CRC-8 runs over bytes 0..4 only (addr + value), one
                    -- bit per SCK rising edge, MSB-first.
                    if byte_cnt <= 4 then
                        crc_fb := crc_reg(7) xor mosi_filt;
                        if crc_fb = '1' then
                            crc_reg <= (crc_reg(6 downto 0) & '0') xor CRC_POLY;
                        else
                            crc_reg <= crc_reg(6 downto 0) & '0';
                        end if;
                    end if;

                    if bit_cnt = 7 then
                        bit_cnt <= 0;

                        case byte_cnt is
                            when 0 =>
                                addr_reg <= to_integer(unsigned(next_byte));
                            when 1 =>
                                value_upper(23 downto 16) <= next_byte;
                            when 2 =>
                                value_upper(15 downto 8) <= next_byte;
                            when 3 =>
                                value_upper(7 downto 0) <= next_byte;
                            when 4 =>
                                -- next_byte (the variable) holds byte 4 as
                                -- just shifted in this cycle; value_upper
                                -- (the signal) still holds bytes 1..3 from
                                -- their own earlier cycles -- both valid here.
                                pending_value <= value_upper & next_byte;
                            when 5 =>
                                if next_byte = crc_reg then
                                    -- A status poll is the heartbeat. Noise, retries of
                                    -- parameter writes and bad CRCs cannot keep a run alive.
                                    if addr_reg = REG_STATUS and signed(pending_value) = 0 then
                                        elapsed <= 0;
                                    elsif addr_reg = REG_BEGIN_CONFIG and
                                          signed(pending_value) = BEGIN_CONFIG_KEY then
                                        regs_i(REG_ENABLE) <= 0;
                                        regs_i(REG_TEST) <= 0;
                                        received <= (others => '0');
                                        selected <= '0';
                                        session <= '1';
                                        fresh_boot <= '0';
                                        elapsed <= 0;
                                    elsif addr_reg = REG_ENABLE then
                                        -- Never queue an early start, even during a retry.
                                        if configured = '1' and selected = '1' and
                                           ((signed(pending_value) = 1 and regs_i(REG_TEST) = 0) or
                                            (signed(pending_value) = TEST_COMMAND and
                                             regs_i(REG_TEST) = TEST_COMMAND)) then
                                            regs_i(REG_ENABLE) <= 1;
                                        else
                                            regs_i(REG_ENABLE) <= 0;
                                        end if;
                                    elsif addr_reg = REG_TEST then
                                        regs_i(REG_TEST) <= to_integer(signed(pending_value));
                                        if configured = '1' and regs_i(REG_ENABLE) = 0 then
                                            selected <= '1';
                                        end if;
                                    elsif addr_reg < NUM_REGS and session = '1' then
                                        regs_i(addr_reg) <= to_integer(signed(pending_value));
                                        received(addr_reg) <= '1';
                                    end if;
                                end if;
                                crc_reg <= (others => '0');
                                miso_shift <= status_byte;
                                if next_byte = crc_reg then
                                    if addr_reg = REG_BOOT_INFO then
                                        -- A reset is distinct from watchdog expiry. Both
                                        -- signatures have ACK set and reject stuck MISO.
                                        if fresh_boot = '1' then
                                            miso_shift <= x"A5";
                                        else
                                            miso_shift <= x"5B";
                                        end if;
                                    else
                                        miso_shift(0) <= '1';
                                    end if;
                                end if;
                            when others =>
                                null; -- byte 6 consumed, nothing to capture
                        end case;

                        if byte_cnt = 6 then
                            byte_cnt <= 0;
                        else
                            byte_cnt <= byte_cnt + 1;
                        end if;
                    else
                        bit_cnt <= bit_cnt + 1;
                    end if;
                end if;

                -- bit_cnt /= 0 excludes the one sck_falling edge that lands
                -- immediately after miso_shift is loaded (end of byte 5) --
                -- without it, that edge shifts once before the master ever
                -- samples anything, discarding status_byte(7) and leaving
                -- every subsequent bit one position early. Found from the
                -- STM32 side seeing a permanent NACK despite matching CRC --
                -- see techdocs/notes/2026-08-18-status-byte-shift-bug.md.
                if sck_falling and byte_cnt = 6 and bit_cnt /= 0 then
                    miso_shift <= miso_shift(6 downto 0) & '0';
                end if;
            end if;

            -- Expiry wins over any frame arriving on the same clock.
            if session = '1' and elapsed = WATCHDOG_CYCLES-1 then
                session <= '0';
                received <= (others => '0');
                selected <= '0';
                regs_i(REG_ENABLE) <= 0;
                regs_i(REG_TEST) <= 0;
                elapsed <= 0;
            end if;
        end if;
    end process;

end architecture rtl;



