#!/system/bin/sh
# rollback_codec_fix.sh
# Remove the tab4_codec_fix Magisk module in one command.
# Works from booted Android (root, e.g. adb shell su) and from TWRP
# (TWRP terminal or `adb shell` in recovery, already root).
#
# Usage:
#   sh rollback_codec_fix.sh              # remove the module and reboot
#   sh rollback_codec_fix.sh --no-reboot  # remove the module without rebooting
#
# From a PC (booted Android or TWRP with adb):
#   adb push rollback_codec_fix.sh /data/local/tmp/
#   adb shell "su -c 'sh /data/local/tmp/rollback_codec_fix.sh'"   # Android
#   adb shell "sh /tmp/rollback_codec_fix.sh"                      # TWRP

MOD=tab4_codec_fix
DO_REBOOT=1

for arg in "$@"; do
  case "$arg" in
    --no-reboot) DO_REBOOT=0 ;;
    -h|--help)
      echo "Usage: sh $0 [--no-reboot]"
      echo "  Removes /data/adb/modules/$MOD (and modules_update) and reboots."
      echo "  --no-reboot: remove the module only, no reboot."
      exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 1 ;;
  esac
done

# In TWRP /data may not be mounted: try to mount it
if [ ! -d /data/adb ] && command -v mount >/dev/null 2>&1; then
  mount /data 2>/dev/null
fi

FOUND=0
for BASE in /data/adb/modules /data/adb/modules_update; do
  if [ -d "$BASE/$MOD" ]; then
    rm -rf "$BASE/$MOD" && echo "Removed: $BASE/$MOD"
    FOUND=1
  fi
done

if [ "$FOUND" -eq 0 ]; then
  echo "Module $MOD not found in /data/adb/modules (or modules_update)."
  echo "Check that /data is mounted (TWRP: Mount -> Data)."
fi

# Restore original /dev/uio0 permissions if the device node exists
if [ -e /dev/uio0 ]; then
  chmod 0660 /dev/uio0 2>/dev/null
  echo "Restored /dev/uio0 permissions to 0660 (owner media:system)."
fi

# Clean up any temporary live bind mounts (non-persistent; reboot clears them)
if [ -e /system/lib/libstagefright.so ]; then
  if mount | grep -q 'libstagefright.so'; then
    umount /system/lib/libstagefright.so 2>/dev/null && echo "Unmounted libstagefright.so bind mount"
  fi
fi
if [ -e /system/lib/libmvmem.so ]; then
  if mount | grep -q 'libmvmem.so'; then
    umount /system/lib/libmvmem.so 2>/dev/null && echo "Unmounted libmvmem.so bind mount"
  fi
fi

sync

if [ "$DO_REBOOT" -eq 1 ]; then
  echo "Rebooting..."
  if command -v reboot >/dev/null 2>&1; then
    reboot
  else
    svc power reboot 2>/dev/null || echo "Automatic reboot unavailable: reboot manually."
  fi
else
  echo "Module removed. Reboot manually to unload the patched libraries."
fi
exit 0
