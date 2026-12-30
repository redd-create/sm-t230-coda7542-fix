# Binary patches reference

All offsets are file offsets in the unpatched files from
**LineageOS 14.1 UNIFIED-V2 (`lineage-14.1-20261227-UNOFFICIAL-UNIFIED-V2.zip`)** for
Samsung Galaxy Tab 4 7.0 Wi-Fi (SM-T230 / SM-T230NU, `degaswifi`).

## 1. `system/lib/libmvmem.so`

| | |
|---|---|
| Original SHA256 | `d8210c0b3880c5023abea35c9baa52fda1fe26e676adb91fbf9ec5435f1ac476` |
| Patched SHA256 | `dfda223f046a8bb0d01c174ffdd4304ef5ffd380262e9c48d219f3c77cc7d680` |
| Size | 5180 bytes |

**Cause:** `mvmem_get_phys()` calls `ioctl(fd, _IOWR('I', 9, struct ion_phys_data))`.
The KitKat vendor blob was built with a 12-byte struct → ioctl `0xC00C4909`;
the Nougat kernel's `struct ion_phys_data { int fd; unsigned int addr; }` is
8 bytes → ioctl `0xC0084909`. The kernel does not match the old command and returns
`-EINVAL`, so `coda7542_os_api_pcontmem_alloc()` fails with
`Get vpu io address fail, ret -1 !!!`.

**Patch:**

```
offset 0x8b8, 4 bytes little-endian:
  before: 09 49 0c c0   (0xC00C4909)
  after : 09 49 08 c0   (0xC0084909)
```

## 2. `system/lib/libstagefright.so`

| | |
|---|---|
| Original SHA256 | `318237e9b54c5fcf6a24ef96eea70b665204da5b627859661ca77856509ef388` |
| Patched SHA256 | `04107d2f8fc0226f96ec09d3f187689773a6d59b47a027b0970c14a768e0c5f5` |
| Size | 1539256 bytes |

**Cause:** in `ACodec::configureCodec()` (Thumb-2), the check

```cpp
if (haveNativeWindow && mComponentName.startsWith("OMX.google.")) {
    usingSwRenderer = true;
    haveNativeWindow = false;
}
```

(plus the CyanogenMod `OMX.ffmpeg.` check) sends every `OMX.MARVELL.*` decoder to
the native-window path. `initNativeWindow()` then calls
`mOMX->enableNativeBuffers(..., OMX_TRUE)` which requires the Android OMX extension
`OMX.google.android.index.enableAndroidNativeBuffers`. The Marvell KitKat blobs do
not implement it (BadParameter 0x80001005) and `configureCodec()` fails with
`-2147483648`.

**Patch:**

```
offset 0x7cff4 (VA 0x8fff4), 4 bytes:
  before: 40 f0 23 81   bne.w 0x9023e  ("not a software renderer" branch)
  after : 00 bf 00 bf   nop ; nop      (fall-through to 0x8fff8)
```

At `0x8fff8` the code sets `usingSwRenderer = true; haveNativeWindow = false;`.
CODA7542 then outputs standard `color-format=19` (`OMX_COLOR_FormatYUV420Planar`),
which `SoftwareRenderer` in `libstagefright.so` renders natively on the Surface.

A source-level patch for AOSP 7.1.2 is in
[`0001-ACodec-marvell-software-renderer.patch`](0001-ACodec-marvell-software-renderer.patch).

## 3. `system/etc/media_codecs.xml`

| | |
|---|---|
| Original SHA256 | `450496b0cb611cc8dbe59afd62c9a74959afeaf847f4f60fb3b8e2317c4b4230` |
| Patched SHA256 | `1fe66eb80d5c5d464d64f976a0d1d39ef9e80a6ad0958a5f3a0e637a24f371bf` |

Removed the Marvell decoders that advertise vendor color formats (`0x7f000006`,
`0x2d`) unsupported by `ColorConverter`/`SoftwareRenderer`:

- `OMX.MARVELL.VIDEO.MPEG4ASPDECODER`
- `OMX.MARVELL.VIDEO.H263DECODER`
- `OMX.MARVELL.VIDEO.H264DECODER`
- `OMX.MARVELL.VIDEO.WMVDECODER`

`OMX.MARVELL.VIDEO.HW.CODA7542DECODER` (which handles all those MIME types with
color-format 19) and the `OMX.google.*` software fallbacks are kept.
See [`media_codecs.xml.diff`](media_codecs.xml.diff).

## 4. SELinux + device permissions (runtime)

Not file patches: applied by the Magisk module boot scripts.

```
allow mediacodec uio_device chr_file { read write open ioctl getattr }
allow mediacodec sysfs file { read open getattr }
```

and `/dev/uio0` originally `media:system 0660` is made `0666` because the
`mediacodec` service runs as uid 1046 / gid 1006 (not in `media`/`system` groups).
