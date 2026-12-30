# SM-T230 / degaswifi — CODA7542 Hardware H.264 Decoder Fix

![Device](https://img.shields.io/badge/device-SM--T230%20%2F%20SM--T230NU%20(degaswifi)-blue)
![ROM](https://img.shields.io/badge/ROM-LineageOS%2014.1%20UNIFIED--V2%20(Android%207.1.2)-green)
![Platform](https://img.shields.io/badge/SoC-Marvell%20PXA1088%20(ARMv7)-orange)
![License](https://img.shields.io/badge/license-MIT-lightgrey)

Reversible fix that makes the **Marvell CODA7542 hardware H.264 decoder**
(`OMX.MARVELL.VIDEO.HW.CODA7542DECODER`) work on the Samsung Galaxy Tab 4 7.0
Wi-Fi (SM-T230 / SM-T230NU, `degaswifi`) running **LineageOS 14.1 UNIFIED-V2**
(Android 7.1.2, kernel 3.10.0) by The_Anomalist.

Tested on real hardware: H.264 High@L4.1 1280×534 now decodes on the VPU instead
of falling back to the 100%-CPU software decoder (`OMX.google.h264.decoder`).

```
=== VIDEO DECODER INITIALIZED: OMX.MARVELL.VIDEO.HW.CODA7542DECODER (took 112ms) ===
Coda7542Lib: _openfd_coda7542 succeed, fd 21
=== FIRST VIDEO FRAME RENDERED ===
```

## Problem

With the stock LineageOS 14.1 UNIFIED-V2 build, ExoPlayer / Media3 (e.g. WuPlay)
fails to configure the hardware decoder:

```
Decoder init failed: OMX.MARVELL.VIDEO.HW.CODA7542DECODER
android.media.MediaCodec$CodecException: Error 0xfffffc0e
```

and silently falls back to `OMX.google.h264.decoder` (software, high CPU load,
stuttering).

Logcat shows the failure inside `ACodec::configureCodec()`:

```
E OMXNodeInstance: getExtensionIndex(...OMX.google.android.index.enableAndroidNativeBuffers) ERROR: BadParameter(0x80001005)
E ACodec: [OMX.MARVELL.VIDEO.HW.CODA7542DECODER] configureCodec returning error -2147483648
```

## Root Causes & Fixes

Five independent issues prevent CODA7542 from running on this Nougat bring-up:

| # | Root cause | Fix |
|---|------------|-----|
| 1 | **ACodec 7.1.2 native-window path**: `OMX.MARVELL.*` decoders are not forced to the software-renderer path, so `initNativeWindow()` calls `enableNativeBuffers(..., OMX_TRUE)`. The KitKat Marvell blobs lack the `OMX.google.android.index.enableAndroidNativeBuffers` extension → configure fails. | Force `usingSwRenderer=true; haveNativeWindow=false` for `OMX.MARVELL.*` (AOSP patch in `patches/`; binary NOP at `libstagefright.so` offset `0x7cff4`). CODA7542 outputs `color-format=19` (YUV420Planar), rendered natively by `SoftwareRenderer`. |
| 2 | **ION_PHYS ABI mismatch**: kernel `struct ion_phys_data` is 8 bytes (`0xC0084909`), vendor `libmvmem.so` uses the old 12-byte struct (`0xC00C4909`) → `-EINVAL` → `Get vpu io address fail`. | Patch the ioctl number in `libmvmem.so` at offset `0x8b8` (`c00c4909` → `c0084909`); for ROM integration restore the 12-byte struct in the kernel. |
| 3 | **SELinux**: `mediacodec` denied access to `uio_device` (`/dev/uio0`) and `sysfs` (`/sys/class/uio/uio0/maps/*`). | `magiskpolicy --live` rules applied at boot by the module scripts. |
| 4 | **Device permissions**: `/dev/uio0` is `media:system 0660`, but `mediacodec` runs as uid 1046 (not in those groups). | `chmod 0666 /dev/uio0` at boot (or add the `system` group to the `mediacodec` service). |
| 5 | **`media_codecs.xml`**: secondary Marvell decoders (`H264DECODER`, `MPEG4ASPDECODER`, `H263DECODER`, `WMVDECODER`) report vendor color formats (`0x7f000006`, `0x2d`) that `SoftwareRenderer` cannot handle. | Remove those 4 entries; keep `CODA7542DECODER` (covers all their MIME types with color-format 19) and `OMX.google.*` fallbacks. |

Full technical write-up, exact offsets and SHA256 hashes:
[`docs/TECHNICAL_DETAILS.md`](docs/TECHNICAL_DETAILS.md) and
[`patches/binary_patches.md`](patches/binary_patches.md).

## Repository Layout

```
.
├── README.md
├── CHANGELOG.md
├── LICENSE
├── magisk_module/                 Magisk module source (scripts only, no blobs)
│   ├── module.prop
│   ├── post-fs-data.sh            SELinux rules + chmod 0666 /dev/uio0
│   └── service.sh                 rules fallback + restart mediacodec only
├── patches/
│   ├── 0001-ACodec-marvell-software-renderer.patch   AOSP 7.1.2 C++ patch
│   ├── media_codecs.xml.diff      4 vendor-format decoders removed
│   ├── binary_patches.md          exact offsets + hashes for libs
│   └── sepolicy_rules.txt         SELinux rules (Magisk + .te syntax)
├── tools/
│   ├── build_module.py            builds flashable module zip from originals
│   ├── rollback_codec_fix.sh      removes module in one command (Android/TWRP)
│   └── CodecProbeSurface.java     MediaCodec Surface verification probe
└── docs/
    ├── TECHNICAL_DETAILS.md       full analysis + verification logs
    └── ROM_INTEGRATION.md         source-level integration notes for maintainers
```

No proprietary binaries are stored in this repository. The flashable Magisk
module is generated on demand from the original files of your device.

## Build the Magisk Module

Requirements: Python 3, `adb` (for pulling originals from the device), and the
original ROM files. The builder verifies the SHA256 of both the originals and the
patched results before packaging.

```bash
# with the tablet connected over ADB (read-only pull, root not required)
python3 tools/build_module.py --adb /path/to/adb
# -> dist/sm-t230-coda7542-fix-v1.0.zip

# or from a local folder containing the original files
python3 tools/build_module.py --orig-dir ./originals
```

Install the resulting zip from the Magisk app (**Modules → Install from storage**)
or from TWRP, then reboot.

### Requirements & caveats

- **Magisk v27.0 is recommended** on this ROM/kernel. Magisk 30.7's TWRP
  installer repacked the boot ramdisk in a way that broke `init`
  (`SELinux: Could not set context for /init` → `Security failure; rebooting
  into recovery mode` loop; recovering only requires re-flashing the stock
  `boot.img` from the ROM zip, without wiping `/data`).
- Module file SELinux context is `u:object_r:system_file:s0`, matching the
  original `/system/lib/*` files on this ROM (`system_lib_file` does not exist
  in its Android 7 policy).
- The boot scripts restart **only `mediacodec`**; they never touch `zygote` or
  `netd`.
- 1080p H.264 may still fall back to `OMX.google.h264.decoder` depending on
  capability checks; the fix targets the formats CODA7542 advertises
  (normal 720p/534p content is hardware-decoded).

## For ROM Maintainers

See [`docs/ROM_INTEGRATION.md`](docs/ROM_INTEGRATION.md). Source-level
integration is preferred over the binary patches:

1. `frameworks/av/media/libstagefright/ACodec.cpp`: include `OMX.MARVELL.` in the
   software-renderer condition.
2. Kernel: restore the 12-byte `struct ion_phys_data` ABI (or accept the legacy
   ioctl in `ion.c`).
3. SELinux: allow `mediacodec` on `uio_device:chr_file` and `sysfs:file`.
4. init/ueventd: grant `mediacodec` access to `/dev/uio0`.
5. `media_codecs.xml`: remove the 4 secondary Marvell decoders.

## Verification

```bash
# after reboot
adb shell "su -c 'cat /data/local/tmp/tab4_codec_fix.log'"   # rules rc=0, chmod, mediacodec running
adb shell "su -c 'sha256sum /system/lib/libstagefright.so /system/lib/libmvmem.so'"
adb logcat | grep -E "CODA7542DECODER|Decoder init failed|using-sw-renderer"
```

Optional MediaCodec probe: [`tools/CodecProbeSurface.java`](tools/CodecProbeSurface.java)
(compile with `javac` + `d8`, run on device with `app_process`).

## Rollback

```bash
# from Android (root) or TWRP
sh tools/rollback_codec_fix.sh            # removes the module and reboots
sh tools/rollback_codec_fix.sh --no-reboot
```

## AI Assistance & Credits

- **AI assistance:** this fix was developed with the help of **DeepSeek V4.1
  Flash** (binary analysis, debugging, patch development and documentation).
  All builds, flashing and hardware validation were performed on a physical
  SM-T230NU (degaswifi) device.
- **ROM:** LineageOS 14.1 UNIFIED builds for degaswifi by **The_Anomalist**.
- **Author / testing:** redd-create.

## License

[MIT](LICENSE) for scripts, patches and documentation. No proprietary binaries
are included. The AOSP patch applies to code licensed under Apache-2.0.
