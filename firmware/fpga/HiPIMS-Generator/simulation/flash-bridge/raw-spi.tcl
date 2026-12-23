set paths [get_service_paths master]
if {[llength $paths] != 1} { error "Expected one raw SPI bridge, got $paths" }
set m [claim_service master [lindex $paths 0] raw_spi]

proc spi {tx} {
    global m
    set n [llength $tx]
    master_write_32 $m 0x800 $tx
    master_write_32 $m 0 $n
    set timeout [expr {[clock milliseconds] + 1000}]
    while {[lindex [master_read_32 $m 0 1] 0]} {
        if {[clock milliseconds] > $timeout} {error "SPI bridge timeout"}
        after 1
    }
    set rx [master_read_32 $m 0x800 $n]
    if {[llength $rx] != $n} { error "Short SPI response" }
    return $rx
}

proc status {} { return [lindex [spi {5 0}] 1] }
proc addr_bytes {addr} {
    return [list [expr {($addr >> 16) & 255}] [expr {($addr >> 8) & 255}] [expr {$addr & 255}]]
}
proc read_flash {addr n} {
    # Network order command header, followed by bytes clocked out of MISO.
    set tx [concat 3 [addr_bytes $addr] [lrepeat $n 0]]
    return [binary format c* [lrange [spi $tx] 4 end]]
}
proc wait_ready {} {
    set timeout [expr {[clock milliseconds] + 5000}]
    while {[status] & 1} {
        if {[clock milliseconds] > $timeout} { error "Flash busy timeout" }
        after 2
    }
}
proc write_enable {} {
    spi {6}
    if {!([status] & 2)} { error "Winbond did not set WEL" }
}
proc identify {} {
    set id [binary format c* [lrange [spi {159 0 0 0}] 1 end]]
    set idHex [binary encode hex $id]
    puts "JEDEC=$idHex SR1=[status] SR2=[lindex [spi {53 0}] 1]"
    if {$idHex ne "ef4015"} { error "Unexpected Winbond JEDEC ID $idHex" }
}
