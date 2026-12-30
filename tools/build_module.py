#!/usr/bin/env python3
"""
build_module.py - Build a flashable Magisk module for the SM-T230 (degaswifi)
CODA7542 hardware decoder fix, starting from the ORIGINAL ROM files.

No proprietary binaries are stored in this repository: the script pulls the
original files from a connected device via adb (or takes them from a local
directory), verifies their SHA256, applies the documented binary/XML patches,
and packages a ready-to-flash Magisk module zip.

Usage:
  python3 tools/build_module.py --adb /path/to/adb
  python3 tools/build_module.py --orig-dir ./originals
  python3 tools/build_module.py --orig-dir ./originals --out dist/sm-t230-coda7542-fix-v1.0.zip

Original files needed (names in --orig-dir):
  libstagefright.so, libmvmem.so, media_codecs.xml
"""

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
MODULE_SRC = REPO_ROOT / "magisk_module"

EXPECTED_ORIG = {
    "libmvmem.so": "d8210c0b3880c5023abea35c9baa52fda1fe26e676adb91fbf9ec5435f1ac476",
    "libstagefright.so": "318237e9b54c5fcf6a24ef96eea70b665204da5b627859661ca77856509ef388",
    "media_codecs.xml": "450496b0cb611cc8dbe59afd62c9a74959afeaf847f4f60fb3b8e2317c4b4230",
}
EXPECTED_PATCHED = {
    "libmvmem.so": "dfda223f046a8bb0d01c174ffdd4304ef5ffd380262e9c48d219f3c77cc7d680",
    "libstagefright.so": "04107d2f8fc0226f96ec09d3f187689773a6d59b47a027b0970c14a768e0c5f5",
    "media_codecs.xml": "1fe66eb80d5c5d464d64f976a0d1d39ef9e80a6ad0958a5f3a0e637a24f371bf",
}

# Binary patch 1: libmvmem.so ION_IOC_PHYS ioctl number (struct size 12 -> 8 bytes)
# file offset 0x8b8: 09 49 0c c0 (0xC00C4909) -> 09 49 08 c0 (0xC0084909)
MVMEM_PATCH_OFFSET = 0x8B8
MVMEM_PATCH_OLD = bytes.fromhex("09490cc0")
MVMEM_PATCH_NEW = bytes.fromhex("094908c0")

# Binary patch 2: libstagefright.so ACodec::configureCodec()
# file offset 0x7cff4 (VA 0x8fff4): bne.w 0x9023e (40 f0 23 81) -> 2x nop (00 bf 00 bf)
STAGEFRIGHT_PATCH_OFFSET = 0x7CFF4
STAGEFRIGHT_PATCH_OLD = bytes.fromhex("40f02381")
STAGEFRIGHT_PATCH_NEW = bytes.fromhex("00bf00bf")

# Decoders removed from media_codecs.xml: they advertise vendor color formats
# (0x7f000006 / 0x2d) that SoftwareRenderer/ColorConverter cannot handle.
MARVELL_DECODERS_TO_REMOVE = [
    "OMX.MARVELL.VIDEO.MPEG4ASPDECODER",
    "OMX.MARVELL.VIDEO.H263DECODER",
    "OMX.MARVELL.VIDEO.H264DECODER",
    "OMX.MARVELL.VIDEO.WMVDECODER",
]


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def run(cmd, **kwargs):
    return subprocess.run(cmd, check=True, **kwargs)


def pull_from_adb(adb: str, workdir: Path) -> None:
    """Pull original files from a connected device (read-only)."""
    pulls = [
        ("/system/lib/libstagefright.so", "libstagefright.so"),
        ("/system/lib/libmvmem.so", "libmvmem.so"),
        ("/system/etc/media_codecs.xml", "media_codecs.xml"),
    ]
    for remote, name in pulls:
        print(f"[adb] pulling {remote}")
        run([adb, "pull", remote, str(workdir / name)], stdout=subprocess.DEVNULL)


def patch_mvmem(data: bytes) -> bytes:
    if data[MVMEM_PATCH_OFFSET:MVMEM_PATCH_OFFSET + 4] != MVMEM_PATCH_OLD:
        raise RuntimeError("libmvmem.so: unexpected bytes at patch offset 0x8b8")
    out = bytearray(data)
    out[MVMEM_PATCH_OFFSET:MVMEM_PATCH_OFFSET + 4] = MVMEM_PATCH_NEW
    return bytes(out)


def patch_stagefright(data: bytes) -> bytes:
    if data[STAGEFRIGHT_PATCH_OFFSET:STAGEFRIGHT_PATCH_OFFSET + 4] != STAGEFRIGHT_PATCH_OLD:
        raise RuntimeError("libstagefright.so: unexpected bytes at patch offset 0x7cff4")
    out = bytearray(data)
    out[STAGEFRIGHT_PATCH_OFFSET:STAGEFRIGHT_PATCH_OFFSET + 4] = STAGEFRIGHT_PATCH_NEW
    return bytes(out)


def patch_media_codecs(xml_text: str) -> str:
    out = xml_text
    for name in MARVELL_DECODERS_TO_REMOVE:
        out2 = re.sub(r'[ \t]*<MediaCodec name="' + re.escape(name) + r'"[^>]*/>\r?\n', "", out)
        if out2 == out:
            out2 = re.sub(
                r'[ \t]*<MediaCodec name="' + re.escape(name) + r'"[^>]*>.*?</MediaCodec>\r?\n',
                "", out, flags=re.S,
            )
        if out2 == out:
            raise RuntimeError(f"media_codecs.xml: entry not found: {name}")
        out = out2
    root = ET.fromstring(out)
    names = {m.get("name") for m in root.findall(".//MediaCodec")}
    if "OMX.MARVELL.VIDEO.HW.CODA7542DECODER" not in names:
        raise RuntimeError("media_codecs.xml: CODA7542DECODER missing after patch")
    for name in MARVELL_DECODERS_TO_REMOVE:
        if name in names:
            raise RuntimeError(f"media_codecs.xml: failed to remove {name}")
    return out


def add_to_zip(zf: zipfile.ZipFile, arcname: str, data: bytes, mode: int = 0o644) -> None:
    info = zipfile.ZipInfo(arcname)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = (0o100000 | mode) << 16
    info.date_time = (2009, 1, 1, 0, 0, 0)
    zf.writestr(info, data)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--adb", help="path to adb executable (default: adb from PATH)")
    ap.add_argument("--orig-dir", help="directory with original libstagefright.so, libmvmem.so, media_codecs.xml")
    ap.add_argument("--out", default=str(REPO_ROOT / "dist" / "sm-t230-coda7542-fix-v1.0.zip"))
    ap.add_argument("--skip-hash-check", action="store_true", help="only for development")
    args = ap.parse_args()

    if not MODULE_SRC.is_dir():
        print(f"ERROR: module source dir not found: {MODULE_SRC}", file=sys.stderr)
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="coda7542_build_"))
    try:
        if args.orig_dir:
            src = Path(args.orig_dir)
            for name in EXPECTED_ORIG:
                if not (src / name).is_file():
                    print(f"ERROR: missing {src / name}", file=sys.stderr)
                    return 1
            for name in EXPECTED_ORIG:
                shutil.copyfile(src / name, tmp / name)
        else:
            adb = args.adb or shutil.which("adb")
            if not adb:
                print("ERROR: adb not found. Pass --adb PATH or --orig-dir DIR.", file=sys.stderr)
                return 1
            pull_from_adb(adb, tmp)

        originals = {}
        for name, expected in EXPECTED_ORIG.items():
            data = (tmp / name).read_bytes()
            originals[name] = data
            actual = sha256_bytes(data)
            if actual != expected and not args.skip_hash_check:
                print(f"ERROR: {name} SHA256 mismatch.\n  expected {expected}\n  actual   {actual}\n"
                      f"Wrong ROM/version? Use --skip-hash-check at your own risk.", file=sys.stderr)
                return 1
            print(f"[ok] {name} original verified ({actual[:16]}...)")

        mvmem = patch_mvmem(originals["libmvmem.so"])
        stagefright = patch_stagefright(originals["libstagefright.so"])
        xml_text = patch_media_codecs(originals["media_codecs.xml"].decode("utf-8"))
        xml_bytes = xml_text.encode("utf-8")

        patched = {
            "libmvmem.so": mvmem,
            "libstagefright.so": stagefright,
            "media_codecs.xml": xml_bytes,
        }
        for name, expected in EXPECTED_PATCHED.items():
            actual = sha256_bytes(patched[name])
            if actual != expected and not args.skip_hash_check:
                print(f"ERROR: patched {name} SHA256 mismatch: {actual} != {expected}", file=sys.stderr)
                return 1
            print(f"[ok] {name} patched verified ({actual[:16]}...)")

        # Read module scripts from repo
        module_files = {}
        for path in sorted(MODULE_SRC.iterdir()):
            if path.is_file():
                mode = 0o755 if path.suffix == ".sh" else 0o644
                module_files[path.name] = (path.read_bytes(), mode)

        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(out_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for name, (data, mode) in module_files.items():
                add_to_zip(zf, name, data, mode)
            add_to_zip(zf, "system/lib/libmvmem.so", mvmem, 0o644)
            add_to_zip(zf, "system/lib/libstagefright.so", stagefright, 0o644)
            add_to_zip(zf, "system/etc/media_codecs.xml", xml_bytes, 0o644)

        print(f"\nBuilt: {out_path} ({out_path.stat().st_size} bytes)")
        print(f"SHA256: {sha256_file(out_path)}")
        return 0
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
