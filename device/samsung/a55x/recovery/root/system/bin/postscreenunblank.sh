#!/system/bin/sh
# TWRP runs this after the display went on. Start the touch chip again, in the background.
echo 2,1 2>/dev/null > /sys/class/sec/tsp/enabled &
exit 0
