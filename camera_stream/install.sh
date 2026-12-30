#!/bin/bash
# Install the camera page and the Pi's own Wi-Fi. Safe to run again.
#   sudo ./install.sh                  own Wi-Fi only when no known Wi-Fi is around
#   sudo HOTSPOT=always ./install.sh   own Wi-Fi after every boot
# Other settings: SSID, PASSWORD (8-63 letters or digits), COUNTRY.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"

CON=summit-camera
SSID=${SSID:-Summit-Kamera}
COUNTRY=${COUNTRY:-DE}
HOTSPOT=${HOTSPOT:-auto}
DEST=/opt/summit-camera

fail() { echo "FEHLER: $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fail "Bitte mit sudo ausführen."
[[ "$HOTSPOT" == auto || "$HOTSPOT" == always ]] || fail "HOTSPOT muss auto oder always sein."
[[ "$SSID" =~ ^[A-Za-z0-9_-]{1,32}$ ]] || fail "SSID: nur Buchstaben, Ziffern, - und _."
command -v nmcli >/dev/null || fail "NetworkManager fehlt. Raspberry Pi OS Bookworm oder neuer verwenden."

apt-get update
apt-get install -y --no-install-recommends python3-picamera2 dnsmasq-base avahi-daemon qrencode

# Keep the password when the installer runs again.
PASSWORD=${PASSWORD:-$(nmcli -s -g 802-11-wireless-security.psk connection show "$CON" 2>/dev/null || true)}
PASSWORD=${PASSWORD:-$(python3 -c 'import secrets; print("".join(secrets.choice("abcdefghjkmnpqrstuvwxyz23456789") for _ in range(12)))')}
[[ "$PASSWORD" =~ ^[A-Za-z0-9]{8,63}$ ]] || fail "PASSWORD: 8 bis 63 Buchstaben oder Ziffern."

# The access point does not start while the Wi-Fi country is unset.
if command -v raspi-config >/dev/null && [[ -z "$(raspi-config nonint get_wifi_country 2>/dev/null || true)" ]]; then
  raspi-config nonint do_wifi_country "$COUNTRY"
fi
rfkill unblock wifi || true

# Changing the stored profile does not touch the active connection, so an SSH
# session over the home Wi-Fi survives the installation.
nmcli -g connection.id connection show "$CON" >/dev/null 2>&1 ||
  nmcli connection add type wifi ifname wlan0 con-name "$CON" ssid "$SSID" autoconnect no
# 2.4 GHz for range. WPA2/CCMP without PMF is what the Pi's Wi-Fi chip supports reliably.
nmcli connection modify "$CON" \
  connection.autoconnect no \
  802-11-wireless.ssid "$SSID" 802-11-wireless.mode ap 802-11-wireless.band bg 802-11-wireless.channel 6 \
  802-11-wireless-security.key-mgmt wpa-psk 802-11-wireless-security.psk "$PASSWORD" \
  802-11-wireless-security.proto rsn 802-11-wireless-security.pairwise ccmp \
  802-11-wireless-security.group ccmp 802-11-wireless-security.pmf disable \
  ipv4.method shared ipv4.addresses 10.42.0.1/24 ipv6.method disabled

id summit-camera >/dev/null 2>&1 ||
  useradd --system --no-create-home --shell /usr/sbin/nologin --groups video summit-camera
install -d "$DEST"
install -m 644 camera_stream.py index.html "$DEST/"
install -m 755 pi-camera-hotspot /usr/local/sbin/pi-camera-hotspot
install -m 644 systemd/summit-camera.service systemd/summit-camera-hotspot.service /etc/systemd/system/
[[ -e /etc/default/summit-camera ]] ||
  echo 'CAMERA_ARGS="--port 80 --width 960 --fps 25 --quality 60"' > /etc/default/summit-camera
echo "HOTSPOT=$HOTSPOT" > /etc/default/summit-camera-hotspot

systemctl daemon-reload
systemctl enable summit-camera.service summit-camera-hotspot.service
systemctl restart summit-camera.service
# "always" takes effect at the next boot, so it cannot cut this SSH session.
[[ "$HOTSPOT" == always ]] || systemctl restart summit-camera-hotspot.service

echo
echo "Fertig. Im Heim-WLAN: http://$(hostname).local"
echo "Eigenes WLAN des Pi:"
pi-camera-hotspot info
