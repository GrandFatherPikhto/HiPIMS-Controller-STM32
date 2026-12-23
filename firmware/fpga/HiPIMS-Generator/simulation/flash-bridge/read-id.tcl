set paths [get_service_paths master]
if {[llength $paths] != 1} { error "Expected one flash bridge master, got $paths" }
set m [claim_service master [lindex $paths 0] flash]
try {
    master_write_32 $m 0x00 0x00000001
    master_write_32 $m 0x04 0x00000010
    master_write_32 $m 0x1c 0x0000389f
    master_write_32 $m 0x20 1
    set id [lindex [master_read_32 $m 0x30 1] 0]
    puts [format "JEDEC_WORD=0x%08x" $id]
    puts "FLASH_FIRST_WORDS=[master_read_32 $m 0x01000000 8]"
} finally {
    close_service master $m
}
