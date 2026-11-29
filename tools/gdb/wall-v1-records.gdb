delete 5
awatch -location *(float *)($kart+208)
commands
silent
if $pc == 0x8018e444 || $pc == 0x8018e440
set $record=$x22+$x20*240
printf "P %lu %lx %x %.8g %.8g %.8g %.8g %.8g %.8g %x | %.8g %.8g\n",$x20,$record,*(unsigned int*)($record),*(float*)($record+52),*(float*)($record+56),*(float*)($record+60),*(float*)($record+68),*(float*)($record+72),*(float*)($record+80),*(unsigned short*)($record+216),*(float*)($kart+44),*(float*)($kart+52)
else
printf "A %lx %.8g\n",$pc,*(float*)($kart+208)
end
continue &
end
watch -location *(float*)($kart+764)
commands
silent
printf "X %lx %.8g %.8g %.8g %.8g %.8g\n",$pc,*(float*)($kart+764),*(float*)($kart+772),*(float*)($kart+44),*(float*)($kart+52),*(float*)($kart+892)
continue &
end
continue &
