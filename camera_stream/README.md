# Kamera live aufs Handy

Der Pi zeigt sein Kamerabild live auf einer Webseite. Unterwegs macht er dafür ein eigenes WLAN auf.

## Voraussetzungen

- Raspberry Pi mit WLAN und Raspberry Pi OS Bookworm oder neuer
- Raspberry-Pi-Kamera (z. B. Camera Module V2.1). Am Pi 5 braucht sie das Kamerakabel 15-auf-22-polig.
- Internet auf dem Pi, nur für die Installation

## Installieren

Den Ordner `camera_stream` auf den Pi kopieren, dann dort:

```bash
cd camera_stream
sudo bash install.sh
```

Am Ende stehen WLAN-Name, Passwort und ein QR-Code im Terminal. `sudo pi-camera-hotspot info` zeigt sie wieder an.

## Benutzen

- **Unterwegs:** Findet der Pi 45 Sekunden lang kein bekanntes WLAN, startet er `Summit-Kamera`. Handy verbinden, dann `http://10.42.0.1` öffnen. Meldet das Handy "Kein Internet", trotzdem verbunden bleiben.
- **Zu Hause:** Der Pi bleibt im Heim-WLAN. Dort `http://<hostname>.local` öffnen. Die Seite hat kein Passwort, jeder im selben WLAN kann zusehen.
- **Von Hand umschalten:** `sudo pi-camera-hotspot on` und `off`. `on` trennt eine SSH-Verbindung über das Heim-WLAN.
- **Zurück zu Hause:** Läuft das eigene WLAN schon, wechselt der Pi erst nach `off` oder einem Neustart ins Heim-WLAN.
- **Immer eigenes WLAN nach dem Start:** `sudo HOTSPOT=always bash install.sh`

## Einstellen

Größe, Bildrate und Qualität stehen in `/etc/default/summit-camera`. Steht das Bild auf dem Kopf, dort `--rotate-180` ergänzen. Danach `sudo systemctl restart summit-camera`.

Kleinere Werte für `--width` und `--quality` helfen, wenn das Bild bei schwachem Empfang ruckelt.

## Fehlersuche

```bash
rpicam-hello --list-cameras
journalctl -u summit-camera -u summit-camera-hotspot -n 50
```

Die Kamera kann nur ein Programm gleichzeitig nutzen. Vor eigenen Aufnahmen: `sudo systemctl stop summit-camera`.
