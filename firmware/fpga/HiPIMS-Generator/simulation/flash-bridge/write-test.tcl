set p [lindex [get_service_paths master] 0]
set m [claim_service master $p flash]
proc transaction {setting} {
    global m
    master_write_32 $m 0x1c $setting
    master_write_32 $m 0x20 1
    after 5
    return [lindex [master_read_32 $m 0x30 1] 0]
}
try {
    foreach {addr word} {0x00 1 0x04 16 0x10 0 0x14 3 0x18 0x502} { master_write_32 $m $addr $word }
    puts "before=[master_read_32 $m 0x01000020 2]"; flush stdout
    puts "id=[transaction 0x389f]"
    transaction 6
    puts "wel=[transaction 0x1805]"; flush stdout
    master_write_32 $m 0x24 0x20
    master_write_32 $m 0x28 0xf7f7f76a
    transaction 0x4302
    puts "after direct=[master_read_32 $m 0x01000020 2]"; flush stdout
    master_write_32 $m 0x01000024 0xf3f7f7f7
    puts "after memory word=[master_read_32 $m 0x01000020 2]"; flush stdout
} finally {
    close_service master $m
}
