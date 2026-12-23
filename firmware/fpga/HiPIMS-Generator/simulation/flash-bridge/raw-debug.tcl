source raw-spi.tcl
try {
    master_write_32 $m 0x800 {159 1 2 3}
    puts "buffer [master_read_32 $m 0x800 4]"
    puts "stat [master_read_32 $m 0 1]"
    master_write_32 $m 0 4
    after 20
    puts "stat [master_read_32 $m 0 1]"
    puts "data [master_read_32 $m 0x800 4]"
    puts "rawID [spi {159 0 0 0}]"
} finally {close_service master $m}
