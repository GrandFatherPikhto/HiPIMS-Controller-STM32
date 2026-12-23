set p [lindex [get_service_paths master] 0]
set m [claim_service master $p flash]
proc cmd {setting} {
    global m
    master_write_32 $m 0x1c $setting
    set actual [lindex [master_read_32 $m 0x1c 1] 0]
    if {$actual != $setting} { error "Command writeback mismatch $setting $actual" }
    master_write_32 $m 0x20 1
    after 10
    return [lindex [master_read_32 $m 0x30 1] 0]
}
try {
    puts "id [cmd 0x389f]"
    set ok 0
    for {set i 0} {$i<12} {incr i} {
        cmd 6
        set status [cmd 0x1805]
        puts "WREN $i status=$status"
        if {$status == 2} { set ok 1; break }
    }
    if {!$ok} { error "WEL never set" }
    master_write_32 $m 0x24 0x20
    master_write_32 $m 0x28 0xf7f7f76a
    puts "operands [master_read_32 $m 0x24 2]"
    cmd 0x4302
    puts "post-command [cmd 0x1805]"
    puts "array [master_read_32 $m 0x01000020 2]"
    puts "direct [cmd 0x4b03]"
    flush stdout
} finally { close_service master $m }
