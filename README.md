# TWRP for the Galaxy A55 5G (SM-A556B, `a55x`)

Made for firmware **A556BXXSABYI1** (One UI 7, Android 15, bootloader binary A).

**Status:** runs on a real phone. adb works there, and the menus work with the keys alone. The
touchscreen does nothing until its box is ticked with the keys, and works after that. A USB keyboard
works; that was tried with the [other USB modules](#with-other-usb-modules) installed. A zip went
through with adb sideload, started with the keys. Format Data worked too: Android started with the
new `/data`. The SD card is not tested.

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

An orange frame marks one place on the page. The touchscreen is off until you
[switch it on](#the-touchscreen), then both work at the same time.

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

### The touchscreen

A cracked screen, or a cheap replacement, can tap by itself, and TWRP has buttons that wipe the
phone. So the touchscreen does nothing when TWRP starts: a touch presses nothing, and it does not
keep the screen on.

To use it, tick **Use the touchscreen**, the first box in the settings. With the keys, right after
the start of TWRP: Volume Down 5 times, Power, Power. Power on the same box switches it off again.
From a PC, `adb shell twrp set tw_use_touch 1` switches it on and `0` off.

TWRP can only keep its settings if it can write to `/data`. While `/data` is encrypted, the
touchscreen is off again after every start. The switch does not affect the keys or a USB mouse.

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
- **Touchscreen on or off:** on place 1 of the main menu, press Volume Down 5 times, then Power.
  That opens the settings, with the frame where you left it last time. So hold Volume Up for 3
  seconds, press Volume Down 5 times, and the frame is on the box. Power ticks or unticks it. The
  box is at the left edge of the screen.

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
- **Touch:** the touch chip gets one of its supplies from the display. It sends nothing until
  that supply was off and on once while the chip was running. So TWRP turns the display off and on
  once, for half a second, before the main menu appears, and the chip keeps running while the screen
  is off. If touch stays dead after you switched it on, turn the screen off and on once with Power.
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

That the touchscreen starts switched off comes from `TW_TOUCH_OFF_BY_DEFAULT := true` in
[BoardConfig.mk](device/samsung/a55x/BoardConfig.mk). `pack.py` and `verify.py` insist on it.

### With other USB modules

One UI 7 restricts USB while the phone is locked. The code for that is in five of the kernel
modules in `vendor_boot`, and Samsung's kernel source has a switch to build them without it
(`CONFIG_DISABLE_LOCKSCREEN_USB_RESTRICTION`). The kernel builder
[Samsung_KernelSU_SUSFS](https://github.com/allmycodeisfromllm/Samsung_KernelSU_SUSFS/tree/a556b/.github/actions/a556b/usb-modules)
builds these five modules for A556BXXSABYI1, checks that the kernel and Samsung's other modules
accept them like the originals, and its `dlkm_swap.py` puts them into a `vendor_boot` image. Run
on the image from above, that gives a second image for people who want this.

Neither the modules nor that tool are part of this repository. What it has is a check for the
result. Apart from TWRP itself, everything but those modules still has to be Samsung's, byte for
byte:

```bash
tools/verify.py vendor_boot.img twrp-a55x-BYI1-usb.img --modules folder-with-the-five-modules
```

Android and the recovery load these modules right at their start, and a module that does not load
stops it. Keep the first image at hand: Download Mode still works then, and flashing the first
image, or Samsung's, undoes the change.

| Folder | Content |
|---|---|
| `device/samsung/a55x` | device tree for the `twrp-12.1` branch |
| `patches/bootable/recovery` | the changes to TWRP itself |
| `scripts/ci` | the steps of the GitHub build |
| `tools`, `tests` | packing, checking and their tests |

## License

GPL-3.0-or-later, like TWRP.
