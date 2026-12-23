set p [lindex [get_service_paths master] 0]
set m [claim_service master $p flash]
proc cmd {setting} {
    global m
    master_write_32 $m 0x1c $setting
    after 5
    master_write_32 $m 0x20 1
    after 5
    return [lindex [master_read_32 $m 0x30 1] 0]
}
try {
    master_write_32 $m 0x24 0x20
    master_write_32 $m 0x28 0x6a
    for {set i 0} {$i<10} {incr i} {
        set before [cmd 0x1b03]
        cmd 0x06
        set status [cmd 0x1805]
        if {$status != 2} { puts "attempt=$i WEL=$status"; continue }
        cmd 0x1302
        set afterValue [cmd 0x1b03]
        puts "attempt=$i before=$before after=$afterValue status=[cmd 0x1805]"
        if {($afterValue & 0xff) == 0x6a} { puts "ONE_BYTE_OK"; break }
    }
    puts "window=[master_read_32 $m 0x01000020 2]"
} finally { close_service master $m }
