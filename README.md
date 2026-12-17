# TWRP for the Galaxy A55 5G (SM-A556B, `a55x`)

Made for firmware **A556BXXSABYI1** (One UI 7, Android 15, bootloader binary A).

**Status:** an earlier build starts on a real phone. adb works there, and a zip went through with
adb sideload. The navigation with keys is only tested on a PC so far. The SD card and USB
keyboards are not tested yet.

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

## Use it without touch

An orange frame marks one place on the page. Touch works at the same time.

| Key | What it does |
|---|---|
| Volume Up, Volume Down | move the frame, hold to go on |
| Power | select |
| Power, held for 1.5 seconds | on a "Swipe to ..." slider: swipe. A short press does nothing there |
| Power, held for 1 second | everywhere else: screen off. Press Power to turn it on again |
| both volume keys together | back |
| Power + Volume Down | screenshot |

- **Numbers**, for example the brightness: press Power on the slider, change the number with the
  volume keys, press Power again.
- **Long texts** scroll with the volume keys while the frame is around them.
- **Text fields:** select the letters on the screen one by one, then its Enter key. Power on the
  field itself does not confirm the text.
- **While something is running**, Power turns the screen off and on, and the volume keys scroll
  the log. If there is a Cancel button, the first press of a volume key shows the frame around
  it. Then Power cancels.
- **USB keyboard:** the arrow keys and Tab move, Enter selects (hold it to swipe), Esc goes back.
  In text fields and in the terminal, just type. Enter confirms the text.

To practise, turn on "Simulate actions for theme testing" in the settings. Until you turn it off
or restart TWRP, the menus flash and wipe nothing then. The terminal and adb still work for real.

### Without seeing the screen

The places of a page are counted from left to right, then down. TWRP starts in the main menu on
place 1. Hold Power only if you know where the frame is: on a slider, that starts the action.

- **First place:** hold Volume Up for 3 seconds. The frame stops there.
- **Last place:** hold Volume Down for 5 seconds, longer in a long list of files. The last three
  places are back, home and log.
- **The slider**, or Enter on the keyboard of the screen: go to the last place, then press Volume
  Up three times.
- **Lost?** Press both volume keys together five times, then hold Volume Up for 3 seconds. Now you
  are on place 1 of the main menu.
- **Screen off?** Press Power, then hold it for 2 seconds to unlock.

| Page | Places, starting with 1 |
|---|---|
| Main menu | Install, Wipe, Backup, Restore, Mount, Settings, Advanced, Reboot |
| Wipe | Advanced Wipe, Format Data, slider for the factory reset |
| Advanced | Copy Log, ADB Sideload, Terminal, File Manager |
| Reboot | System, Power Off, Recovery, Download |

To type "yes" for Format Data, start on place 1: Volume Down 6 times, Power, Volume Up 3 times,
Power, Volume Down 9 times, Power. Then go to Enter as described above and press Power.

## What to know

- **Slot A only.** This TWRP cannot switch slots and never writes to slot B. Google's A/B
  update zips (the ones with a `payload_properties.txt`) are refused, because they would go to
  the other slot. Zips with an installer script work as usual.
- **No decryption.** If `/data` is encrypted, TWRP cannot read it. Flashing, adb, sideload
  and the SD card work without it.
- **Touch after the screen was off:** the touch chip loses its power together with the display.
  Two small scripts stop and start its driver, as Android does.
- **USB keyboards and sticks:** Samsung blocks them until the lock screen is unlocked. This TWRP
  lifts the block when it starts.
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
