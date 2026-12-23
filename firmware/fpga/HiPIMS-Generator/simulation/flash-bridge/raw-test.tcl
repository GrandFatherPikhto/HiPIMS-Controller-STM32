source raw-spi.tcl
try {
    identify
    set f [open v099-generic.rpd rb]
    seek $f 32
    set want [read $f 8]
    close $f
    set before [read_flash 32 8]
    puts "BEFORE=[binary encode hex $before]"
    if {$before ne $want} {
        binary scan $want cu* bytes
        write_enable
        spi [concat 2 [addr_bytes 32] $bytes]
        wait_ready
    }
    set actual [read_flash 32 8]
    puts "GOT=[binary encode hex $actual] WANT=[binary encode hex $want]"
    if {$actual ne $want} { error "Direct SPI write verify failed" }
    puts "RAW_PROBE_OK"
} finally {
    close_service master $m
}
