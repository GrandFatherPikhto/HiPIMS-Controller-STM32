package require ::quartus::insystem_source_probe
set hw [lindex [get_hardware_names] 0]
set dev [lindex [get_device_names -hardware_name $hw] 0]
puts "$hw $dev"
set info [get_insystem_source_probe_instance_info -hardware_name $hw -device_name $dev]
puts $info
if {[lindex $info 0] ne "0 1 122 REGS"} {error "Unexpected probe"}
start_insystem_source_probe -hardware_name $hw -device_name $dev
for {set i 0} {$i < 3} {incr i} {
    set bits [read_probe_data -instance_index 0]
    set pos 0
    set result {}
    foreach key {CS A B enable request test running legB period widthA widthB} size {16 16 16 1 1 1 1 1 23 23 23} {
        scan [string range $bits $pos [expr {$pos+$size-1}]] %b val
        lappend result "$key=$val"
        incr pos $size
    }
    puts $result
    after 500
}
end_insystem_source_probe
