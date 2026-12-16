# TWRP for the Galaxy A55 5G (SM-A556B, `a55x`)

Made for firmware **A556BXXSABYI1** (One UI 7, Android 15, bootloader binary A).

**Status: not tested on a phone yet.**

Other TWRP images for this phone replace the whole `vendor_boot` partition. That partition
also holds kernel modules for Android, and with modules from another firmware Android has no
Wi-Fi and no Bluetooth. Here only the recovery part is replaced. Everything that Android
uses stays byte-identical to Samsung's original.

## Flash

You need an unlocked bootloader, firmware A556BXXSABYI1 on the phone and
[Heimdall](https://github.com/Benjamin-Dobell/Heimdall) on the PC. Keep Samsung's
`vendor_boot.img` of the same firmware at hand, it is the way back.

1. Start Download Mode: switch the phone off, hold Volume Up + Volume Down, plug in the USB
   cable, then confirm with Volume Up.
2. Flash:

   ```bash
   heimdall flash --VENDOR_BOOT_A twrp-a55x-BYI1.img
   ```

3. The phone restarts into Android. To start TWRP, run `adb reboot recovery`, or switch the
   phone off and hold Power + Volume Up with the USB cable connected.

**Back to Samsung's recovery:** the same steps with the original image.

```bash
heimdall flash --VENDOR_BOOT_A vendor_boot.img
```

## What to know

- **Slot A only.** This TWRP cannot switch slots and never writes to slot B. Zips with a
  `payload.bin` are refused, because they would go to the other slot.
- **No decryption.** If `/data` is encrypted, TWRP cannot read it. Flashing, adb, sideload
  and the SD card work without it.
- **Format Data** uses the settings of the installed system and works for an encrypted and
  an unencrypted `/data`.
- Not included: fastbootd, vibration, the phone as a USB drive (use MTP or adb).

## Build

GitHub Actions builds the recovery ramdisk ([build.yml](.github/workflows/build.yml)).
There are no files from Samsung in this repository, so the last step happens on your PC. It
needs Python 3 and `lz4`:

```bash
tools/pack.py vendor_boot.img recovery.cpio.lz4 twrp-a55x-BYI1.img
```

`vendor_boot.img` is Samsung's original, `recovery.cpio.lz4` comes from the build.
`pack.py` checks the result and writes nothing if a check fails. `tools/verify.py` runs the
same checks on a finished image.

| Folder | Content |
|---|---|
| `device/samsung/a55x` | device tree for the `twrp-12.1` branch |
| `patches/bootable/recovery` | the changes to TWRP itself |
| `scripts/ci` | the steps of the GitHub build |
| `tools`, `tests` | packing, checking and their tests |

## License

GPL-3.0-or-later, like TWRP.
