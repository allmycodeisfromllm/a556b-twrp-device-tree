# TWRP for the Galaxy A55 5G (SM-A556B, a55x, Exynos 1480).
#
# Only the recovery ramdisk of this build is used. tools/pack.py puts it into
# Samsung's own vendor_boot, so kernel modules, dtb and bootconfig stay stock.

# The source tree is a minimal one, many unused modules lack their dependencies.
ALLOW_MISSING_DEPENDENCIES := true
BUILD_BROKEN_DUP_RULES := true
BUILD_BROKEN_ELF_PREBUILT_PRODUCT_COPY_FILES := true

# Architecture
TARGET_ARCH := arm64
TARGET_ARCH_VARIANT := armv8-a
TARGET_CPU_ABI := arm64-v8a
TARGET_CPU_VARIANT := generic
TARGET_CPU_VARIANT_RUNTIME := cortex-a76

# Platform
TARGET_BOARD_PLATFORM := erd8845
TARGET_BOOTLOADER_BOARD_NAME := s5e8845
TARGET_NO_BOOTLOADER := true
TARGET_NO_RADIOIMAGE := true
TARGET_NO_KERNEL := true

# There is no AB_OTA_UPDATER on purpose. Slot B does not boot on the phone this is
# made for, and without that switch TWRP has no slot menu, no boot control HAL and
# no update_engine. patches/ takes care of the rest.

# vendor_boot: header v4 with the recovery as a ramdisk of its own
BOARD_USES_GENERIC_KERNEL_IMAGE := true
BOARD_BOOT_HEADER_VERSION := 4
BOARD_RAMDISK_USE_LZ4 := true
BOARD_VENDOR_BOOTIMAGE_PARTITION_SIZE := 67108864
BOARD_MOVE_RECOVERY_RESOURCES_TO_VENDOR_BOOT := true
BOARD_INCLUDE_RECOVERY_RAMDISK_IN_VENDOR_BOOT := true

# Partitions and file systems
BOARD_USES_METADATA_PARTITION := true
BOARD_VENDORIMAGE_FILE_SYSTEM_TYPE := erofs
BOARD_USERDATAIMAGE_FILE_SYSTEM_TYPE := f2fs
TARGET_COPY_OUT_VENDOR := vendor
TARGET_USERIMAGES_USE_EXT4 := true
TARGET_USERIMAGES_USE_F2FS := true
TARGET_USES_MKE2FS := true
TARGET_RECOVERY_FSTAB := device/samsung/a55x/recovery.fstab

# High values, so that no version check stops an older or newer system.
PLATFORM_VERSION := 99.87.36
PLATFORM_VERSION_LAST_STABLE := $(PLATFORM_VERSION)
PLATFORM_SECURITY_PATCH := 2099-12-31
VENDOR_SECURITY_PATCH := 2099-12-31

# Display: 1080x2340, the camera hole ends 89 pixels below the upper edge.
TARGET_SCREEN_DENSITY := 390
TARGET_SCREEN_WIDTH := 1080
TARGET_SCREEN_HEIGHT := 2340
TARGET_RECOVERY_PIXEL_FORMAT := RGBX_8888
TW_THEME := portrait_hdpi
TW_FRAMERATE := 60
TW_Y_OFFSET := 92
TW_H_OFFSET := -92
TW_SCREEN_BLANK_ON_BOOT := true
# Touch does nothing until "Use the touchscreen" is ticked in the settings, which the keys can do.
# A cracked or cheap replacement screen can tap by itself. tools/verify.py insists on this line.
TW_TOUCH_OFF_BY_DEFAULT := true

# 255 is the normal maximum of the panel, everything above is sunlight mode.
TW_BRIGHTNESS_PATH := "/sys/class/backlight/panel/brightness"
TW_MAX_BRIGHTNESS := 255
TW_DEFAULT_BRIGHTNESS := 128

# Samsung has Download Mode instead of fastboot.
TW_HAS_DOWNLOAD_MODE := true
TW_NO_REBOOT_BOOTLOADER := true

# Storage
RECOVERY_SDCARD_ON_DATA := true
TW_ENABLE_FS_COMPRESSION := true
TW_INCLUDE_NTFS_3G := true
TW_NO_EXFAT_FUSE := true

# USB rules are in recovery/root/init.recovery.usb.rc.
TW_EXCLUDE_DEFAULT_USB_INIT := true
TW_NO_USB_STORAGE := true

# Battery status straight from sysfs, no health HAL needed.
TW_USE_LEGACY_BATTERY_SERVICES := true

# Logs
TARGET_USES_LOGD := true
TWRP_INCLUDE_LOGCAT := true

# Tools
TW_USE_TOOLBOX := true
TW_INCLUDE_RESETPROP := true
TW_INCLUDE_LIBRESETPROP := true

# Not needed, or able to change slots and super behind TWRP's back
TW_EXCLUDE_APEX := true
TW_EXCLUDE_LPDUMP := true
TW_EXCLUDE_LPTOOLS := true
TW_NO_FLASH_CURRENT_TWRP := true
TW_NO_HAPTICS := true

TW_DEVICE_VERSION := a55x-BYI1
