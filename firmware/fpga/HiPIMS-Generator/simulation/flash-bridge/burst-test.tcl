set p [lindex [get_service_paths master] 0]
set m [claim_service master $p flash]
try {
    foreach n {64 128 256 512 1024 4096} {
        set wrong 0
        for {set i 0} {$i < 12} {incr i} {
            set a [master_read_memory $m [expr {0x01000000 + 4096 * $i}] $n]
            incr wrong [llength [lsearch -all -not -exact $a 0xff]]
        }
        puts "bytes/$n deviations=$wrong"
    }
    foreach n {16 64 256 1024} {
        set wrong 0
        for {set i 0} {$i < 12} {incr i} {
            set a [master_read_32 $m [expr {0x01000000 + 4096 * $i}] $n]
            incr wrong [llength [lsearch -all -not -exact $a 0xffffffff]]
        }
        puts "words/$n deviations=$wrong"
    }
} finally { close_service master $m }
