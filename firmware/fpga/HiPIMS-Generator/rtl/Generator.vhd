library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;
use work.pulse_gen_pkg.all;
use work.spi_regs_pkg.all;

entity Generator is
    generic (WATCHDOG_CYCLES : positive := 50_000_000);
    port (
        CLK50     : in  std_logic; -- 50 MHz oscillator

        SPI_SCK   : in  std_logic; -- from STM32 (SPI master), Mode 0
        SPI_MOSI  : in  std_logic;
        SPI_MISO  : out std_logic; -- status/ACK byte, protocol v3
        SPI_CS_N  : in  std_logic;

        SPI_IRQ     : out std_logic;
        HP0_A_FLT_N : in  std_logic;
        HP0_B_FLT_N : in  std_logic;
        HP0_A_RST_N : out std_logic;
        HP0_B_RST_N : out std_logic;
        HP0_A_CTL : out std_logic;
        HP0_B_CTL : out std_logic;
        CH_OUT : out std_logic_vector(NUM_PROBE_CHANNELS - 1 downto 0);

        -- Anode channel (2026-08-18), see rtl/anode_channel.vhd and
        -- techdocs/notes/2026-08-17-start.md "Анодный канал + протокол v2".
        HP1_A_FLT_N : in  std_logic;
        HP1_B_FLT_N : in  std_logic;
        HP1_A_RST_N   : out std_logic;
        HP1_B_RST_N   : out std_logic;
        HP1_A_CTL     : out std_logic;
        HP1_B_CTL     : out std_logic
    );
end entity Generator;

architecture rtl of Generator is

    signal hp0_reset_n, hp0_blocked : std_logic;
    signal hp0_fault_a_live, hp0_fault_b_live : std_logic;

    signal config_valid, mode_selected, drivers_ready : std_logic;
    signal rst_n : std_logic;

    signal regs : reg_array_t := (others => 0);

    signal enable_requested, run_enable, normal_enable : std_logic;
    signal test_requested : std_logic;
    signal test_active : std_logic := '0';
    signal hp1_a_reset_n, hp1_b_reset_n : std_logic;
    signal period        : time_t;
    signal leg_a_width   : time_t;
    signal leg_a_enable  : std_logic;
    signal leg_b_enable  : std_logic;
    signal leg_b_delay   : delay_t;
    signal leg_b_width   : time_t;
    signal probe_cfg     : probe_cfg_array_t;

    signal anode_enable         : std_logic;
    signal anode_period         : time_t;
    signal anode_delay          : delay_t;
    signal anode_duration       : time_t;
    signal anode_deadtime_extra : time_t := (others => '0');

    signal anode_fault_a_live : std_logic;
    signal anode_fault_b_live : std_logic;

begin

    u_reset : entity work.reset_gen
        generic map (RESET_CYCLES => 255)
        port map (clk => CLK50, rst_n => rst_n);

    u_spi : entity work.spi_slave_regs
        generic map (WATCHDOG_CYCLES => WATCHDOG_CYCLES)
        port map (
            clk          => CLK50,
            rst_n        => rst_n,
            spi_sck      => SPI_SCK,
            spi_mosi     => SPI_MOSI,
            spi_miso     => SPI_MISO,
            spi_cs_n     => SPI_CS_N,
            fault_a_live => anode_fault_a_live,
            fault_b_live => anode_fault_b_live,
            hp0_fault_a_live => hp0_fault_a_live,
            hp0_fault_b_live => hp0_fault_b_live,
            test_active => test_active, run_active => run_enable,
            config_valid => config_valid, mode_selected => mode_selected,
            regs         => regs
        );

    -- regs are already raw 50 MHz clock cycles (spi_regs_pkg convention,
    -- matching pulse_gen_pkg) -- plain type conversion, no arithmetic.
    enable_requested <= '1' when regs(REG_ENABLE) = 1 else '0';
    test_requested <= '1' when regs(REG_TEST) = TEST_COMMAND else '0';

    -- Select the mode only with generation disabled. A change requested
    -- while running inhibits CTL until Enable is cycled through Off.
    process (CLK50, rst_n)
    begin
        if rst_n = '0' then
            test_active <= '0';
        elsif rising_edge(CLK50) then
            if enable_requested = '0' then
                test_active <= test_requested;
            end if;
        end if;
    end process;

    run_enable <= enable_requested and config_valid and mode_selected when test_active = test_requested else '0';
    normal_enable <= run_enable and not test_active;

    drivers_ready <= config_valid and mode_selected and not test_active and not test_requested;
    SPI_IRQ <= '0';
    HP0_A_RST_N <= hp0_reset_n and drivers_ready;
    HP0_B_RST_N <= hp0_reset_n and drivers_ready;
    HP1_A_RST_N <= hp1_a_reset_n and drivers_ready;
    HP1_B_RST_N <= hp1_b_reset_n and drivers_ready;

    u_hp0_guard : entity work.driver_fault_guard
        port map (
            clk => CLK50, rst_n => rst_n,
            armed => normal_enable, restart => normal_enable,
            fault_a_n => HP0_A_FLT_N, fault_b_n => HP0_B_FLT_N,
            fault_a_live => hp0_fault_a_live, fault_b_live => hp0_fault_b_live,
            blocked => hp0_blocked, driver_reset_n => hp0_reset_n
        );

    period       <= to_unsigned(regs(REG_PERIOD), TIME_WIDTH);
    leg_a_width  <= to_unsigned(regs(REG_LEGA_WIDTH), TIME_WIDTH);
    leg_a_enable <= '1' when regs(REG_LEGA_ENABLE) = 1 else '0';
    leg_b_enable <= '1' when regs(REG_LEGB_ENABLE) = 1 else '0';
    leg_b_delay  <= to_signed(regs(REG_LEGB_DELAY), TIME_WIDTH + 1);
    leg_b_width  <= to_unsigned(regs(REG_LEGB_WIDTH), TIME_WIDTH);

    gen_cfg : for i in 0 to NUM_PROBE_CHANNELS - 1 generate
        constant BASE : natural := probe_reg_base(i);
    begin
        probe_cfg(i).enable <= '1' when regs(BASE) = 1 else '0';
        probe_cfg(i).delay  <= to_signed(regs(BASE + 1), TIME_WIDTH + 1);
        probe_cfg(i).width  <= to_unsigned(regs(BASE + 2), TIME_WIDTH);
    end generate;

    anode_enable         <= '1' when regs(REG_ANODE_ENABLE) = 1 else '0';
    anode_period         <= to_unsigned(regs(REG_ANODE_PERIOD), TIME_WIDTH);
    anode_delay          <= to_signed(regs(REG_ANODE_DELAY), TIME_WIDTH + 1);
    anode_duration       <= to_unsigned(regs(REG_ANODE_DURATION), TIME_WIDTH);
    anode_deadtime_extra <= to_unsigned(regs(REG_ANODE_DEADTIME), TIME_WIDTH);

    u_pulse_gen : entity work.pulse_generator
        port map (
            clk             => CLK50,
            rst_n           => rst_n,
            global_enable   => run_enable,
            test_mode       => test_active,
            period          => period,
            leg_a_width     => leg_a_width,
            leg_a_enable    => leg_a_enable,
            leg_b_enable    => leg_b_enable,
            leg_b_delay     => leg_b_delay,
            leg_b_width     => leg_b_width,
            probe_cfg       => probe_cfg,
            cathode_blocked => hp0_blocked,
            anode_enable         => anode_enable,
            anode_delay          => anode_delay,
            anode_duration       => anode_duration,
            anode_period         => anode_period,
            anode_deadtime_extra => anode_deadtime_extra,
            anode_fault_a_n => HP1_A_FLT_N,
            anode_fault_b_n => HP1_B_FLT_N,
            leg_a_out       => HP0_A_CTL,
            leg_b_out       => HP0_B_CTL,
            probe_out       => CH_OUT,
            anode_rst_a_n      => hp1_a_reset_n,
            anode_rst_b_n      => hp1_b_reset_n,
            anode_pwm_h        => HP1_A_CTL,
            anode_pwm_l        => HP1_B_CTL,
            anode_fault_a_live => anode_fault_a_live,
            anode_fault_b_live => anode_fault_b_live
        );

end architecture rtl;



