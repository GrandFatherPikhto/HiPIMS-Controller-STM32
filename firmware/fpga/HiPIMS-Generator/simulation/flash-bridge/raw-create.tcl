package require qsys
create_system raw_bridge
set_project_property DEVICE_FAMILY "Cyclone 10 LP"
set_project_property DEVICE 10CL006YE144C8G
add_instance clock clock_source
set_instance_parameter_value clock clockFrequency 50000000
add_instance jtag altera_jtag_avalon_master
add_connection clock.clk jtag.clk
add_connection clock.clk_reset jtag.clk_reset
add_interface clk clock sink
set_interface_property clk EXPORT_OF clock.clk_in
add_interface reset reset sink
set_interface_property reset EXPORT_OF clock.clk_in_reset
add_interface avm avalon master
set_interface_property avm EXPORT_OF jtag.master
save_system raw_bridge.qsys
