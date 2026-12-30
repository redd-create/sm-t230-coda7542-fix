#!/system/bin/sh
# Tab4 CODA7542 codec fix - post-fs-data
# No sepolicy.rule in module: apply SELinux rules live at boot.
# Never restart zygote or netd.
LOG=/data/local/tmp/tab4_codec_fix.log
MP=/data/adb/magisk/magiskpolicy
echo "post-fs-data: start $(date 2>/dev/null)" >> "$LOG"

if [ -x "$MP" ]; then
  "$MP" --live "allow mediacodec uio_device chr_file { read write open ioctl getattr }" >> "$LOG" 2>&1
  echo "post-fs-data: rule uio_device rc=$?" >> "$LOG"
  "$MP" --live "allow mediacodec sysfs file { read open getattr }" >> "$LOG" 2>&1
  echo "post-fs-data: rule sysfs rc=$?" >> "$LOG"
else
  echo "post-fs-data: magiskpolicy not found at $MP" >> "$LOG"
fi

# /dev/uio0 is created as media:system 0660, but mediacodec runs as uid 1046
# (not in media/system groups). Make it world rw; SELinux still restricts
# access to the mediacodec domain via the rules above.
i=0
while [ ! -e /dev/uio0 ] && [ "$i" -lt 10 ]; do
  sleep 1
  i=$((i + 1))
done

if [ -e /dev/uio0 ]; then
  chmod 0666 /dev/uio0 2>/dev/null
  echo "post-fs-data: chmod 0666 /dev/uio0 -> $(ls -l /dev/uio0 2>/dev/null)" >> "$LOG"
else
  echo "post-fs-data: /dev/uio0 not present yet (service.sh fallback will retry)" >> "$LOG"
fi
exit 0
