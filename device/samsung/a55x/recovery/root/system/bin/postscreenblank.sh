#!/system/bin/sh
# TWRP runs this before the display goes off. The touch chip loses its power then, so
# stop its driver first, as Android does.
echo 1,0 2>/dev/null > /sys/class/sec/tsp/enabled
exit 0
