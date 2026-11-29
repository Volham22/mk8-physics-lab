# Session wall-v2 (item 41): speed writers with their callers, direction writes, per-record log. Set the log path in the session.
set $kart=0x216372ce68
set pagination off
set print thread-events off
set logging file captures/suyu-discovery-fw225-wall-v2/wall.log
set logging redirect on
set logging enabled on
set $manager=*(unsigned long*)($kart+320)
watch -location *(float*)($kart+892)
commands
silent
if $pc == 0x80190e00 || $pc == 0x80190fbc || $pc == 0x80189148 || $pc == 0x801891a8
printf "S %lx %.8g %.8g %.8g %.8g %.8g\n",$pc,*(float*)($kart+892),*(float*)($kart+44),*(float*)($kart+52),*(float*)($kart+764),*(float*)($kart+772)
else
set $fp1=*(unsigned long*)$x29
set $fp2=*(unsigned long*)$fp1
printf "S %lx %.8g %.8g %.8g %.8g %.8g | lr=%lx up1=%lx up2=%lx x0=%lx x19=%lx x20=%lx\n",$pc,*(float*)($kart+892),*(float*)($kart+44),*(float*)($kart+52),*(float*)($kart+764),*(float*)($kart+772),$x30,*(unsigned long*)($x29+8),*(unsigned long*)($fp1+8),$x0,$x19,$x20
end
continue &
end
watch -location *(float*)($kart+764)
commands
silent
printf "X %lx %.8g %.8g %.8g %.8g %.8g\n",$pc,*(float*)($kart+764),*(float*)($kart+772),*(float*)($kart+44),*(float*)($kart+52),*(float*)($kart+892)
continue &
end
awatch -location *(float *)($kart+208)
commands
silent
if $pc == 0x8018e444 || $pc == 0x8018e440
set $record=$x22+$x20*240
printf "P %lu %lx %x %.8g %.8g %.8g %.8g %.8g %.8g %x | %.8g %.8g\n",$x20,$record,*(unsigned int*)($record),*(float*)($record+52),*(float*)($record+56),*(float*)($record+60),*(float*)($record+68),*(float*)($record+72),*(float*)($record+80),*(unsigned short*)($record+216),*(float*)($kart+44),*(float*)($kart+52)
end
continue &
end
awatch -location *(unsigned long *)($manager+64)
commands
silent
if ($pc == 0x8018dbac || $pc == 0x8018dba8) && $x19 == $kart
printf "Q %lu %x | %.8g %.8g\n",$x20,$x0,*(float*)($kart+44),*(float*)($kart+52)
end
continue &
end
continue &
