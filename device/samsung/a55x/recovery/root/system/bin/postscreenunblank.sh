#!/system/bin/sh
# TWRP runs this after the display went on: the driver may check the touch chip again.
echo 1 2>/dev/null > /sys/devices/platform/goodix_ts.0/esd_info
exit 0
