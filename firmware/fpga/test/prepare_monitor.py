from pathlib import Path
src = Path('../HiPIMS-Generator')
out = Path('generator_monitor')
out.mkdir(exist_ok=True)
v = (src/'rtl/Generator.vhd').read_text(encoding='utf8')
decl = """
    component reg_monitor is
        port (clk, cs, ctl_a, ctl_b : in std_logic;
              flags : in std_logic_vector(4 downto 0);
              period_i, width_a, width_b : in std_logic_vector(22 downto 0));
    end component;
    signal mon_a, mon_b : std_logic;
begin
    HP0_A_CTL <= mon_a;
    HP0_B_CTL <= mon_b;
    monitor: reg_monitor port map (CLK50, SPI_CS_N, mon_a, mon_b,
        enable_requested & test_requested & test_active & run_enable & leg_b_enable,
        std_logic_vector(period), std_logic_vector(leg_a_width), std_logic_vector(leg_b_width));
"""
v = v.replace('\nbegin\n', decl, 1).replace('=> HP0_A_CTL','=> mon_a').replace('=> HP0_B_CTL','=> mon_b')
assert '=> mon_a' in v and '=> mon_b' in v
(out/'Generator.vhd').write_text(v,encoding='utf8')
q = (src/'Generator.qsf').read_text().replace('rtl/Generator.vhd','Generator.vhd').replace(' rtl/', ' ../../HiPIMS-Generator/rtl/').replace(' Generator.sdc',' ../../HiPIMS-Generator/Generator.sdc')
(out/'monitor.qsf').write_text(q+'\nset_global_assignment -name VERILOG_FILE ../reg_monitor.v\n')
(out/'monitor.qpf').write_text('PROJECT_REVISION = "monitor"\n')
