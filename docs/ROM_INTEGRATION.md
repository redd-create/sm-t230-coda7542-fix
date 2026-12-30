# ROM Integration Notes (for the ROM maintainer)

Fix for `OMX.MARVELL.VIDEO.HW.CODA7542DECODER` on SM-T230 / SM-T230NU
(`degaswifi`) — LineageOS 14.1 UNIFIED-V2 (Android 7.1.2, kernel 3.10.0).

Everything below was verified on real hardware. Exact binary offsets and hashes
are in [`TECHNICAL_DETAILS.md`](TECHNICAL_DETAILS.md) and
[`../patches/binary_patches.md`](../patches/binary_patches.md).

## 1. `frameworks/av/media/libstagefright/ACodec.cpp`

In `ACodec::configureCodec()`, video decoder branch:

```cpp
bool usingSwRenderer = false;
if (haveNativeWindow && (mComponentName.startsWith("OMX.google.")
        || mComponentName.startsWith("OMX.ffmpeg.")
        || mComponentName.startsWith("OMX.MARVELL."))) {
    usingSwRenderer = true;
    haveNativeWindow = false;
}
```

Ready-made patch:
[`../patches/0001-ACodec-marvell-software-renderer.patch`](../patches/0001-ACodec-marvell-software-renderer.patch).

Why: the Marvell KitKat OMX blobs do not implement the Android extension
`OMX.google.android.index.enableAndroidNativeBuffers`, which ACodec 7.1.2
requires for non-`OMX.google.*` codecs when a Surface is used. Forcing
`usingSwRenderer` makes CODA7542 output `OMX_COLOR_FormatYUV420Planar`
(color-format 19), which `SoftwareRenderer` renders natively.

A more conservative alternative is to match only
`OMX.MARVELL.VIDEO.HW.CODA7542DECODER`, or to make `initNativeWindow()` fall
back to the software renderer when `enableNativeBuffers` returns an error.

## 2. ION `ION_IOC_PHYS` ABI (kernel vs KitKat blob)

- Nougat kernel (`drivers/staging/android/uapi/ion.h`):
  `struct ion_phys_data { int fd; unsigned int addr; }` → 8 bytes →
  ioctl `_IOWR('I', 9, 8)` = `0xC0084909`.
- Vendor `libmvmem.so` (KitKat) uses the old 12-byte struct →
  ioctl `0xC00C4909`; the kernel does not match the command (`-EINVAL`) →
  `Get vpu io address fail, ret -1 !!!` in
  `coda7542_os_api_pcontmem_alloc()`.

Recommended ROM fix: restore the 12-byte struct in the kernel UAPI (e.g. add an
unused `unsigned int reserved;`) so the ioctl number becomes `0xC00C4909`
again. The extra field is not used by `pxa_ion_ioctl()` or the
`heap->ops->phys` fallback (carveout heap), so the KitKat blob works unchanged.
Alternatively accept both ioctl commands in `ion_ioctl()`.

## 3. SELinux

In `system/sepolicy/mediacodec.te`:

```
allow mediacodec uio_device:chr_file { read write open ioctl getattr };
allow mediacodec sysfs:file { read open getattr };
```

Needed because the CODA7542 blob opens `/dev/uio0` and reads
`/sys/class/uio/uio0/maps/map{0,1,2}/{addr,size}` from the `mediacodec`
process.

## 4. `/dev/uio0` permissions

`/dev/uio0` is created as `media:system 0660`, while `mediacodec` runs as
uid 1046 / gid 1006 (groups 1005 1026 1031) and is not in `media`/`system`.
Options:

- add `system` to the `mediacodec` service groups in `init.rc`, or
- add a ueventd rule for `/dev/uio0` (e.g. `chmod 0666`), or
- `chmod 0666 /dev/uio0` at boot (what the Magisk module does).

## 5. `system/etc/media_codecs.xml`

Remove the four secondary Marvell decoders that advertise vendor color formats
(`0x7f000006`, `0x2d`) unsupported by `ColorConverter`/`SoftwareRenderer`
(with the forced software-renderer path they can cause a `CHECK` abort):

- `OMX.MARVELL.VIDEO.MPEG4ASPDECODER`
- `OMX.MARVELL.VIDEO.H263DECODER`
- `OMX.MARVELL.VIDEO.H264DECODER`
- `OMX.MARVELL.VIDEO.WMVDECODER`

Diff: [`../patches/media_codecs.xml.diff`](../patches/media_codecs.xml.diff).
`CODA7542DECODER` already covers mp4v-es/3gpp/avc/mpeg2/wmv/vc1/mjpeg, and the
`OMX.google.*` decoders stay as software fallback.

## Magisk note

Recommend Magisk **v27.0** (or ≤ v27) to users on this ROM/kernel. Flashing
Magisk 30.7 from TWRP repacked the ramdisk incompatibly: on boot `init` failed
with `SELinux: Could not set context for /init: Operation not supported on
transport endpoint` → `Security failure; rebooting into recovery mode` (recovery
loop; fixed by restoring the stock `boot.img` from the ROM zip without wiping
`/data`). This is not a ROM bug, but worth documenting for users.
