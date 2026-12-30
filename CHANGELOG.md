# Changelog

## [v1.0.0] — 2026-12-30

Initial release.

### Fixed
- `OMX.MARVELL.VIDEO.HW.CODA7542DECODER` fails to initialize in
  `ACodec::configureCodec()` with `Error 0xfffffc0e` (fallback to software
  `OMX.google.h264.decoder`):
  - ACodec 7.1.2: force the software-renderer path for `OMX.MARVELL.*`
    decoders (AOSP patch + binary patch for `libstagefright.so`).
  - `libmvmem.so`: fix `ION_IOC_PHYS` ioctl ABI mismatch (old 12-byte
    `struct ion_phys_data`, `0xC00C4909` → kernel 8-byte `0xC0084909`).
  - SELinux: allow `mediacodec` access to `uio_device` (`/dev/uio0`) and
    `sysfs` (`/sys/class/uio/uio0/maps/*`).
  - DAC: make `/dev/uio0` accessible to the `mediacodec` uid (0666 at boot).
  - `media_codecs.xml`: remove 4 secondary Marvell decoders advertising vendor
    color formats unsupported by `SoftwareRenderer`.

### Added
- Reversible Magisk module source (`magisk_module/`) with live SELinux rules,
  `/dev/uio0` permissions and mediacodec-only restart.
- `tools/build_module.py`: reproducible module builder that pulls originals
  from the device, verifies SHA256 hashes and packages the flashable zip.
- `tools/rollback_codec_fix.sh`: one-command rollback (Android root or TWRP).
- `tools/CodecProbeSurface.java`: MediaCodec Surface verification probe.
- Documentation: `docs/TECHNICAL_DETAILS.md`, `docs/ROM_INTEGRATION.md`,
  `patches/binary_patches.md`, `patches/sepolicy_rules.txt`.

### Verified
- VPU CLI test: High@L4.1 1280×534, 10 frames in 57 ms (173 fps), 10,252,800
  bytes YUV output.
- MediaCodec Surface probe: `using-sw-renderer=1`, `color-format=19`, frames
  rendered without errors.
- Real playback: `VIDEO DECODER INITIALIZED:
  OMX.MARVELL.VIDEO.HW.CODA7542DECODER (took 112ms)` and first frame rendered.

### Notes
- Developed with AI assistance (DeepSeek V4.1 Flash); hardware validation
  performed on a physical SM-T230NU (degaswifi).
- Tested with Magisk v27.0. Magisk 30.7 is known to break boot on this
  kernel/ramdisk.
