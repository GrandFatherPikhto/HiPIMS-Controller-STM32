set m [claim_service master [lindex [get_service_paths master] 0] flash]
proc get_reg {setting} {
    global m
    master_write_32 $m 0x1c $setting
    master_write_32 $m 0x20 1
    after 10
    return [lindex [master_read_32 $m 0x30 1] 0]
}
try {
    master_write_32 $m 0x24 0
    for {set i 0} {$i < 3} {incr i} {
        puts "SR1=[get_reg 0x1805] SR2=[get_reg 0x1835] SR3=[get_reg 0x1815] LOCK0=[get_reg 0x1b3d]"
    }
} finally { close_service master $m }
