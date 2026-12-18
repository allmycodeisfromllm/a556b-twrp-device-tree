#!/system/bin/sh
# TWRP runs this before the display goes off. The touch chip keeps running, but it gets one of its
# supplies from the display. The driver checks the chip every 2 seconds and would restart it again
# and again, so pause this check.
echo 0 2>/dev/null > /sys/devices/platform/goodix_ts.0/esd_info
exit 0
