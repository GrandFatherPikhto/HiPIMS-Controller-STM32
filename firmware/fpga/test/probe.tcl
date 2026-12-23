package require ::quartus::insystem_source_probe
set hw [lindex [get_hardware_names] 0]
set dev [lindex [get_device_names -hardware_name $hw] 0]
puts "$hw $dev"
set info [get_insystem_source_probe_instance_info -hardware_name $hw -device_name $dev]
puts $info
if {[lindex $info 0] ne "0 5 24 PINS"} {error "Unexpected probe"}
start_insystem_source_probe -hardware_name $hw -device_name $dev
foreach mode {00000 00101 01010 10000} {
    write_source_data -instance_index 0 -value $mode
    foreach delay {20 503 501} {
        after $delay
        set bits [read_probe_data -instance_index 0]
        scan [string range $bits 0 19] %b ticks
        puts "[clock milliseconds] mode=$mode ticks=$ticks drive=[string range $bits 20 end]"
    }
}
end_insystem_source_probe
