set $kart=0x216372ce68
set pagination off
set print thread-events off
set logging file captures/suyu-discovery-fw225-wall-v1/wall.log
set logging redirect on
set logging enabled on
set $manager=*(unsigned long*)($kart+320)
watch -location *(float*)($kart+892)
commands
silent
printf "S %lx %.8g %.8g %.8g %.8g %.8g %.8g %.8g\n",$pc,*(float*)($kart+892),*(float*)($kart+44),*(float*)($kart+52),*(float*)($kart+764),*(float*)($kart+772),*(float*)($kart+88),*(float*)($kart+96)
continue &
end
watch -location *(float*)($kart+764)
commands
silent
printf "X %lx %.8g %.8g %.8g %.8g %.8g\n",$pc,*(float*)($kart+764),*(float*)($kart+772),*(float*)($kart+44),*(float*)($kart+52),*(float*)($kart+892)
continue &
end
watch -location *(float*)($kart+772)
commands
silent
printf "Z %lx %.8g %.8g %.8g %.8g %.8g\n",$pc,*(float*)($kart+764),*(float*)($kart+772),*(float*)($kart+44),*(float*)($kart+52),*(float*)($kart+892)
continue &
end
awatch -location *(unsigned long *)($manager+64)
commands
silent
if ($pc == 0x8018dbac || $pc == 0x8018dba8) && $x19 == $kart
set $tgt=*(unsigned long*)($manager+32+8*$x20)+$x20*240
printf "Q %lu %u %u %.8g %.8g %.8g %.8g %.8g %.8g %.8g %.8g %.8g %.8g %.8g %u %x | %.8g %.8g\n",$x20,$x0,$x22,*(float*)($x21),*(float*)($x21+4),*(float*)($x21+8),*(float*)($kart+364),*(float*)($kart+356),*(float*)($tgt+52),*(float*)($tgt+56),*(float*)($tgt+60),*(float*)($tgt+8),*(float*)($tgt+20),*(float*)($tgt+80),*(unsigned int*)($tgt),*(unsigned int*)($tgt+208),*(float*)($kart+44),*(float*)($kart+52)
end
continue &
end
continue &
