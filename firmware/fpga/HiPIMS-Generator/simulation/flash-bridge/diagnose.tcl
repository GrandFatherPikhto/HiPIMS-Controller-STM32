set paths [get_service_paths master]
if {[llength $paths] != 1} { error "Expected bridge: $paths" }
set m [claim_service master [lindex $paths 0] flash]
proc cmd {opcode count} {
    global m
    master_write_32 $m 0x1c [expr {$opcode | ($count ? 0x800 | ($count << 12) : 0)}]
    master_write_32 $m 0x20 1
    after 10
    if {$count} { puts [format "%02x: %s" $opcode [master_read_32 $m 0x30 1]] }
}
try {
    foreach {addr word} {0x00 1 0x04 16 0x10 0 0x14 3 0x18 0x502} { master_write_32 $m $addr $word }
    cmd 0x9f 3
    cmd 0x05 1
    cmd 0x35 1
    cmd 0x06 0
    cmd 0x05 1
    cmd 0x04 0
    cmd 0x05 1
    set a [master_read_memory $m 0x01000000 4096]
    set b [master_read_memory $m 0x01000000 4096]
    puts "read length=[llength $a] equal=[expr {$a eq $b}]"
    foreach i {0 255 256 511 512 1023 1024 2047 2048 4094} { puts "$i [lindex $a $i] [lindex $b $i]" }
} finally {
    close_service master $m
}
