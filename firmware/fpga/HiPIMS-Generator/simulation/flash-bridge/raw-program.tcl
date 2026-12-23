source raw-spi.tcl
proc read_sector {base} {
    set data {}
    for {set off 0} {$off < 4096} {incr off 256} {
        append data [read_flash [expr {$base + $off}] 256]
    }
    return $data
}
proc need_erase {before after} {
    binary scan $before cu* a
    binary scan $after cu* b
    foreach src $a dst $b {
        if {($src & $dst) != $dst} {return 1}
    }
    return 0
}
try {
    identify
    wait_ready
    if {([status] & 0x1c) || ([lindex [spi {53 0}] 1] & 0x40)} {
        error "Flash block protection enabled"
    }
    set f [open v099-generic.rpd rb]
    set image [string trimright [read $f] "\xff"]
    close $f
    set n [string length $image]
    set end [expr {(($n + 4095) / 4096) * 4096}]
    if {$n == 0 || $end > 4194304} {error "Invalid image size $n"}
    # Back up the region about to be changed. The backup is reused as the
    # source of the untouched tail bytes after an interrupted write, but only
    # if it belongs to this very flash: flash-before.bin.meta records the
    # JEDEC ID, the Winbond unique ID (4Bh) and the region size.
    set meta [format "jedec=%s uid=%s size=%d" [jedec_id] [read_uid] $end]
    set reuse 0
    if {[file exists flash-before.bin]} {
        if {[file exists flash-before.bin.meta] && [file size flash-before.bin] == $end} {
            set mf [open flash-before.bin.meta r]
            set saved [string trim [read $mf]]
            close $mf
            if {$saved eq $meta} { set reuse 1 }
        }
        if {!$reuse} {
            error "flash-before.bin does not match this flash ($meta); move it away and rerun"
        }
    }
    if {!$reuse} {
        puts "Backing up $end bytes to flash-before.bin"
        set f [open flash-before.bin {WRONLY CREAT TRUNC}]
        fconfigure $f -translation binary
        try {
            for {set base 0} {$base < $end} {incr base 4096} {
                puts -nonewline $f [read_sector $base]
                if {$base % 32768 == 0} {
                    puts "Backed up [expr {$base + 4096}]/$end bytes"
                    flush stdout
                }
            }
        } finally {
            close $f
        }
        set mf [open flash-before.bin.meta w]
        puts $mf $meta
        close $mf
    }
    set f [open flash-before.bin rb]
    set original [read $f]
    close $f
    if {[string length $original] != $end} {error "Original backup is incomplete"}
    append image [string range $original $n end]
    set blank [string repeat "\xff" 4096]
    puts "Image bytes=$n, sector region=$end"
    for {set base 0} {$base < $end} {incr base 4096} {
        set old [read_sector $base]
        set want [string range $image $base [expr {$base + 4095}]]
        if {$old ne $want} {
            if {[need_erase $old $want]} {
                set again [read_sector $base]
                if {$again ne $old} { error [format "Unstable sector at 0x%06x" $base] }
                write_enable
                spi [concat 32 [addr_bytes $base]]
                wait_ready
                set old [read_sector $base]
                if {$old ne $blank} {error [format "Erase failed at 0x%06x" $base]}
            }
            for {set off 0} {$off < 4096} {incr off 256} {
                set page [string range $want $off [expr {$off + 255}]]
                if {$page eq [string range $old $off [expr {$off + 255}]]} {continue}
                set address [expr {$base + $off}]
                binary scan $page cu* bytes
                write_enable
                spi [concat 2 [addr_bytes $address] $bytes]
                wait_ready
                if {[read_flash $address 256] ne $page} {
                    error [format "Page verification failed at 0x%06x" $address]
                }
            }
        }
        if {[read_sector $base] ne $want} {
            error [format "Sector verification failed at 0x%06x" $base]
        }
        if {$base % 32768 == 0 || $base + 4096 == $end} {
            puts "Verified [expr {$base + 4096}]/$end bytes"
            flush stdout
        }
    }
    puts "FLASH_VERIFY_OK"
} finally {
    close_service master $m
}
