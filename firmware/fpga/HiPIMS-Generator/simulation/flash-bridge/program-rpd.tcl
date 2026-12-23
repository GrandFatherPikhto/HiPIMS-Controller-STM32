set paths [get_service_paths master]
if {[llength $paths] != 1} { error "Expected one flash bridge master, got $paths" }
set m [claim_service master [lindex $paths 0] flash]
set mem 0x01000000
set sectorSize 4096
set pageSize 256

proc flash_cmd {opcode addr addrBytes resultBytes} {
    global m
    set setting [expr {$opcode | ($addrBytes << 8) | ($resultBytes ? (0x800 | ($resultBytes << 12)) : 0)}]
    if {$addrBytes} { master_write_32 $m 0x24 $addr }
    master_write_32 $m 0x1c $setting
    master_write_32 $m 0x20 1
    after 3
    if {$resultBytes} { return [lindex [master_read_32 $m 0x30 1] 0] }
}

proc wait_ready {} {
    set deadline [expr {[clock milliseconds] + 5000}]
    while {[flash_cmd 0x05 0 0 1] & 1} {
        if {[clock milliseconds] >= $deadline} { error "Flash busy timeout" }
        after 5
    }
}

proc read_block {addr n} {
    global m mem
    set seen [dict create]
    for {set attempt 0} {$attempt < 6} {incr attempt} {
        set bytes [master_read_memory $m [expr {$mem + $addr}] $n]
        if {[llength $bytes] == $n} {
            dict incr seen $bytes
            if {[dict get $seen $bytes] >= 2} { return [binary format c* $bytes] }
        }
    }
    if {$n <= 4} { error [format "Unstable flash read at 0x%06x" $addr] }
    set half [expr {$n / 2}]
    return "[read_block $addr $half][read_block [expr {$addr + $half}] $half]"
}

proc read_sector {addr} {
    global sectorSize pageSize
    set result {}
    for {set off 0} {$off < $sectorSize} {incr off $pageSize} {
        append result [read_block [expr {$addr + $off}] $pageSize]
    }
    return $result
}

try {
    master_write_32 $m 0x00 0x00000001
    master_write_32 $m 0x04 0x00000010
    master_write_32 $m 0x10 0x00000000
    master_write_32 $m 0x14 0x00000003
    master_write_32 $m 0x18 0x00000502
    wait_ready
    set id [expr {[flash_cmd 0x9f 0 0 3] & 0xffffff}]
    set idHex [format "%06x" $id]
    if {$argc != 3} { error "Expected RPD path, previously read JEDEC word, and capacity in bytes" }
    lassign $argv image expected capacity
    if {$idHex ne $expected} { error "JEDEC ID changed: expected $expected, read $idHex" }
    set status [flash_cmd 0x05 0 0 1]
    set status2 [flash_cmd 0x35 0 0 1]
    if {($status & 0x1c) || ($status2 & 0x40)} { error "Flash block protection enabled" }

    set f [open $image rb]
    set data [string trimright [read $f] "\xff"]
    close $f
    set used [string length $data]
    set end [expr {(($used + $sectorSize - 1) / $sectorSize) * $sectorSize}]
    if {$used == 0 || $end > $capacity} { error "Image exceeds capacity or is empty" }

    set backup [open flash-before.bin {WRONLY CREAT EXCL}]
    fconfigure $backup -translation binary
    set before {}
    try {
        for {set addr 0} {$addr < $end} {incr addr $sectorSize} {
            set old [read_sector $addr]
            puts -nonewline $backup $old
            append before $old
            if {$addr % 65536 == 0} { puts "Backed up through [expr {$addr + $sectorSize}] / $end bytes"; flush stdout }
        }
    } finally {
        close $backup
    }
    append data [string range $before $used end]
    puts "JEDEC=$idHex; programming $used image bytes; backed up $end bytes"

    for {set addr 0} {$addr < $end} {incr addr $sectorSize} {
        set last [expr {$addr + $sectorSize - 1}]
        set old [string range $before $addr $last]
        set wanted [string range $data $addr $last]
        if {$old ne $wanted} {
            if {$old ne [string repeat "\xff" $sectorSize]} {
                flash_cmd 0x06 0 0 0
                if {![expr {[flash_cmd 0x05 0 0 1] & 2}]} { error "Write enable failed at $addr" }
                flash_cmd 0x20 $addr 3 0
                wait_ready
                set blank [read_sector $addr]
                if {$blank ne [string repeat "\xff" $sectorSize]} {
                    error "Sector erase verification failed at $addr"
                }
            }
            for {set off 0} {$off < $sectorSize} {incr off $pageSize} {
                set page [string range $wanted $off [expr {$off + $pageSize - 1}]]
                if {$page eq [string repeat "\xff" $pageSize]} { continue }
                binary scan $page cu* bytes
                master_write_memory $m [expr {$mem + $addr + $off}] $bytes
                wait_ready
            }
        }
        set actual [read_sector $addr]
        if {$actual ne $wanted} {
            error [format "Verify failed at sector 0x%06x" $addr]
        }
        if {$addr % 32768 == 0 || $addr + $sectorSize == $end} {
            puts [format "Verified %d / %d bytes" [expr {$addr + $sectorSize}] $end]
            flush stdout
        }
    }
    puts "FLASH_VERIFY_OK"
} finally {
    close_service master $m
}
