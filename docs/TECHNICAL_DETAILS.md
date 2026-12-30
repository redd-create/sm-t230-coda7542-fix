# SM-T230 / degaswifi — Marvell CODA7542 hardware H.264 decoder fix

**Device:** Samsung Galaxy Tab 4 7.0 Wi-Fi (SM-T230 / SM-T230NU, `degaswifi`,
Marvell PXA1088, ARMv7 32-bit)
**ROM:** LineageOS 14.1 UNIFIED-V2 (`lineage-14.1-20261227-UNOFFICIAL-UNIFIED-V2.zip`,
Android 7.1.2, API 25, kernel 3.10.0) by The_Anomalist
**Root:** Magisk v27.0

## Symptom

ExoPlayer / Media3 (WuPlay) fails to initialize the hardware decoder:

```
Decoder init failed: OMX.MARVELL.VIDEO.HW.CODA7542DECODER
android.media.MediaCodec$CodecException: Error 0xfffffc0e
```

and falls back to `OMX.google.h264.decoder` (software, 100% CPU, lag).
Logcat shows the failure inside `ACodec::configureCodec()`:

```
E OMXNodeInstance: getExtensionIndex(...OMX.google.android.index.enableAndroidNativeBuffers) ERROR: BadParameter(0x80001005)
E ACodec: [OMX.MARVELL.VIDEO.HW.CODA7542DECODER] configureCodec returning error -2147483648
```

## Root causes and fixes

### 1. ACodec 7.1.2 native-window path vs Marvell KitKat blobs

`ACodec::configureCodec()` (AOSP 7.1.2):

```cpp
bool usingSwRenderer = false;
if (haveNativeWindow && mComponentName.startsWith("OMX.google.")) {
    usingSwRenderer = true;
    haveNativeWindow = false;
}
```

(the CyanogenMod tree also checks `OMX.ffmpeg.`). For any other codec,
`haveNativeWindow` stays true and `initNativeWindow()` calls
`mOMX->enableNativeBuffers(..., OMX_TRUE)`, which requires the
`OMX.google.android.index.enableAndroidNativeBuffers` extension. The Marvell
blobs do not implement it (`BadParameter 0x80001005`) → `configureCodec` fails.

**Fix (C++ for ROM integration):**

```cpp
if (haveNativeWindow && (mComponentName.startsWith("OMX.google.")
        || mComponentName.startsWith("OMX.ffmpeg.")
        || mComponentName.startsWith("OMX.MARVELL."))) {
    usingSwRenderer = true;
    haveNativeWindow = false;
}
```

CODA7542 outputs `OMX_COLOR_FormatYUV420Planar` (`color-format=19`), which
`SoftwareRenderer` renders natively on the Surface (YV12 output buffer).

**Binary patch used by the Magisk module** in `libstagefright.so`:

- offset `0x7cff4` (VA `0x8fff4`): `40 f0 23 81` (`bne.w 0x9023e`) →
  `00 bf 00 bf` (two NOPs, falls through to `0x8fff8`:
  `usingSwRenderer = true; haveNativeWindow = false`).
- Original SHA256: `318237e9b54c5fcf6a24ef96eea70b665204da5b627859661ca77856509ef388`
- Patched SHA256:  `04107d2f8fc0226f96ec09d3f187689773a6d59b47a027b0970c14a768e0c5f5`

### 2. `ION_IOC_PHYS` ABI mismatch (kernel Nougat vs `libmvmem.so` KitKat)

The kernel defines:

```c
struct ion_phys_data {
    int fd;
    unsigned int addr;
};  // 8 bytes -> _IOWR('I', 9, 8) = 0xC0084909
```

The vendor `libmvmem.so` was built with the old 12-byte struct:

```
ioctl = _IOWR('I', 9, 12) = 0xC00C4909
```

`ion_ioctl()` does not match the old command → `-EINVAL` →
`mvmem_get_phys()` fails → `coda7542_os_api_pcontmem_alloc()` returns -1
(`Get vpu io address fail, ret -1 !!!`), so the VPU cannot allocate contiguous
memory.

**Fix (binary, module):** patch the ioctl number in `libmvmem.so`, offset
`0x8b8`: `c00c4909` → `c0084909` (little-endian).

- Original SHA256: `d8210c0b3880c5023abea35c9baa52fda1fe26e676adb91fbf9ec5435f1ac476`
- Patched SHA256:  `dfda223f046a8bb0d01c174ffdd4304ef5ffd380262e9c48d219f3c77cc7d680`

**Preferred ROM fix:** restore the 12-byte `struct ion_phys_data` (e.g. add an
unused `unsigned int reserved;`) so the ioctl number matches the KitKat blob
again, or accept both ioctl commands in `ion_ioctl()`.

### 3. SELinux: `mediacodec` denied `uio_device` and `sysfs`

```
avc: denied { read write } for name="uio0" scontext=u:r:mediacodec:s0 tcontext=u:object_r:uio_device:s0 tclass=chr_file
avc: denied { read } for name="size" scontext=u:r:mediacodec:s0 tcontext=u:object_r:sysfs:s0 tclass=file
```

`libcoda7542.so` opens `/dev/uio0` and reads
`/sys/class/uio/uio0/maps/map{0,1,2}/{addr,size}` (register base, firmware and
SRAM addresses).

**Fix:**

```
allow mediacodec uio_device chr_file { read write open ioctl getattr }
allow mediacodec sysfs file { read open getattr }
```

(AOSP `.te`: `allow mediacodec uio_device:chr_file ...;` and
`allow mediacodec sysfs:file ...;`)

### 4. Device node permissions (DAC)

`/dev/uio0` is created as `media:system 0660`, while `mediacodec` runs as
uid 1046 / gid 1006, supplementary groups 1005 1026 1031 — not in
`media`/`system`. `open("/dev/uio0")` failed with EACCES even before SELinux.

**Fix:** `chmod 0666 /dev/uio0` at boot (module scripts), or add the `system`
group to the `mediacodec` service / adjust ueventd permissions in the ROM.

### 5. `media_codecs.xml`: secondary Marvell decoders use vendor color formats

`OMX.MARVELL.VIDEO.H264DECODER`, `MPEG4ASPDECODER`, `H263DECODER` and
`WMVDECODER` advertise color formats `0x7f000006` and `0x2d`, which
`ColorConverter`/`SoftwareRenderer` do not support (`CHECK` failure if the
software-renderer path is forced). With the ACodec fix above they can be
selected and crash the app process.

**Fix:** remove those 4 entries from `/system/etc/media_codecs.xml`; keep
`OMX.MARVELL.VIDEO.HW.CODA7542DECODER` (covers mp4v-es, 3gpp, avc, mpeg2, wmv,
vc1, mjpeg with color-format 19) and the `OMX.google.*` fallbacks.

## Magisk module implementation (tested)

`magisk_module/` contains only scripts; the flashable zip is built from the
device's original files by `tools/build_module.py`:

- `post-fs-data.sh`: applies the two `magiskpolicy --live` rules and
  `chmod 0666 /dev/uio0`.
- `service.sh`: re-applies the rules (idempotent), chmod fallback, and restarts
  **only** `mediacodec` (`stop mediacodec; sleep 1; start mediacodec`).
  It never touches `zygote` or `netd` (restarting those separately desyncs
  netd's `netId` state and breaks Wi-Fi on this ROM).
- No `sepolicy.rule` file (rules applied live from the scripts).
- Module file SELinux context: `u:object_r:system_file:s0` — matching the
  original `/system/lib/*` files on this ROM. (`system_lib_file` is not used in
  its Android 7 policy.)
- **Magisk v27.0 recommended.** Magisk 30.7's TWRP installer repacked the boot
  ramdisk in a way that made `init` abort with
  `SELinux: Could not set context for /init: Operation not supported on transport
  endpoint` → `Security failure; rebooting into recovery mode` (recovery loop;
  recover by restoring `boot.img` from the ROM zip without wiping `/data`).

## Verification results

- `appCoda7542Dec` CLI with patched `libmvmem.so`: High@L4.1 1280x534, 10 frames
  in 57 ms (173 fps), 10,252,800 bytes YUV output — VPU and firmware healthy.
- MediaCodec ByteBuffer probe: `configure OK`, `color-format=19`,
  `stride=1280`, `slice-height=544`, 10 frames decoded.
- MediaCodec Surface probe (`CodecProbeSurface.java`):
  `OUTPUT_FORMAT_CHANGED: ... using-sw-renderer=1, color-format=19`,
  `SoftwareRenderer: setting dataspace on output surface to #104`, 3 frames
  rendered.
- WuPlay real playback (logcat):
  ```
  === VIDEO DECODER INITIALIZED: OMX.MARVELL.VIDEO.HW.CODA7542DECODER (took 112ms) ===
  Coda7542Lib: _openfd_coda7542 succeed, fd 21
  === FIRST VIDEO FRAME RENDERED ===
  ```
  (A later 1080p `avc1.4D4028` stream used `OMX.google.h264.decoder`, expected
  capability fallback for that format.)

## Rollback

Run `tools/rollback_codec_fix.sh` as root on the device (or from TWRP), or
delete `/data/adb/modules/tab4_codec_fix/` and reboot. No persistent change was
made to `/system`.
