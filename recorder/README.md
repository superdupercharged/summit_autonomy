# Phone recorder for the Pi

Record sidewalk clips with the USB webcam (Vitade AF, MJPEG 1080p30) on the Pi 5, controlled from a phone.

## Use on the street
1. Power on the Pi and wait about 2 minutes (it looks for the home Wi-Fi for 90 s, then opens its own).
2. Phone: join Wi-Fi `summit-cam`, open http://10.42.0.1:8000 (at home: http://<pi-ip>:8000).
3. START / STOP. The page shows fps, size, free space and minutes left.
4. Finish with "Pi ausschalten" and remove the battery only after the green LED is off.

## Output
`~/recordings/<YYYYmmdd_HHMMSS>/`
- `video.mjpeg`: the camera's own JPEG frames, not re-encoded; survives power loss
- `frames.csv`: frame, wall_time_s, byte offset, size
- `meta.json`: device info and v4l2 controls at start

About 4.7 MB/s at 1080p. Convert on heavy: `ffmpeg -framerate 30 -i video.mjpeg -c copy video.mkv`

## Files
- `recorder.py` + `index.html`: web UI and recorder (only stdlib + `v4l2-ctl`), installed to `~/summit_recorder`, systemd unit `summit-recorder`
- `hotspot/summit-hotspot.sh`: fallback AP watchdog, installed to `/usr/local/sbin`, unit `summit-hotspot.service`.
  Needs `hostapd dnsmasq-base iw` (hostapd.service masked) and `/etc/summit-hotspot/hostapd.conf`
  (ssid, wpa_passphrase, country_code=DE, channel 6; mode 600, not in git).
  Home Wi-Fi missing for 90 s -> AP on 10.42.0.1; no phone for 5 min -> retry home Wi-Fi.
  `summit-hotspot.sh test` (with the service stopped) runs the AP for 180 s and then switches back.
