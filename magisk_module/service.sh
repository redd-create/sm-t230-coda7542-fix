#!/system/bin/sh
# Tab4 CODA7542 codec fix - late_start service
# Fallback for /dev/uio0, re-apply SELinux rules (idempotent), and restart
# ONLY mediacodec so it loads the patched libs and picks up the new policy.
# NEVER restart zygote or netd (would desync netd/netId and break Wi-Fi).
LOG=/data/local/tmp/tab4_codec_fix.log
MP=/data/adb/magisk/magiskpolicy
echo "service: start $(date 2>/dev/null)" >> "$LOG"

if [ -x "$MP" ]; then
  "$MP" --live "allow mediacodec uio_device chr_file { read write open ioctl getattr }" >> "$LOG" 2>&1
  echo "service: rule uio_device rc=$?" >> "$LOG"
  "$MP" --live "allow mediacodec sysfs file { read open getattr }" >> "$LOG" 2>&1
  echo "service: rule sysfs rc=$?" >> "$LOG"
fi

i=0
while [ ! -e /dev/uio0 ] && [ "$i" -lt 30 ]; do
  sleep 1
  i=$((i + 1))
done

if [ -e /dev/uio0 ]; then
  chmod 0666 /dev/uio0 2>/dev/null
  echo "service: chmod 0666 /dev/uio0 -> $(ls -l /dev/uio0 2>/dev/null)" >> "$LOG"
else
  echo "service: /dev/uio0 still missing after 30s" >> "$LOG"
fi

echo "service: restarting mediacodec only" >> "$LOG"
/system/bin/stop mediacodec >> "$LOG" 2>&1
sleep 1
/system/bin/start mediacodec >> "$LOG" 2>&1
sleep 2
echo "service: mediacodec state=$(getprop init.svc.mediacodec)" >> "$LOG"
exit 0
