#!/bin/bash
# Fallback hotspot for the Pi: home Wi-Fi when it is in range, own access point otherwise.
#
# client mode: netplan's wpa_supplicant (netplan-wpa-wlan0.service) joins the home Wi-Fi.
#   If it has no connection for CLIENT_LOST_S seconds -> AP mode.
# AP mode: hostapd (SSID from /etc/summit-hotspot/hostapd.conf) + dnsmasq DHCP on 10.42.0.1/24.
#   If no phone is associated for AP_IDLE_S seconds -> try home Wi-Fi for CLIENT_TRY_S seconds.
#
# Manual override:  summit-hotspot.sh test   -> AP for 180 s, then back to client mode.
set -u
IF=wlan0
AP_IP=10.42.0.1
CONF=/etc/summit-hotspot/hostapd.conf
CLIENT_LOST_S=${CLIENT_LOST_S:-90}
AP_IDLE_S=${AP_IDLE_S:-300}
CLIENT_TRY_S=${CLIENT_TRY_S:-60}
RUN=/run/summit-hotspot
mkdir -p "$RUN"

log() { echo "$(date '+%F %T') $*"; }

client_connected() {
    [ "$(wpa_cli -i "$IF" status 2>/dev/null | sed -n 's/^wpa_state=//p')" = COMPLETED ]
}

ap_stations() {
    iw dev "$IF" station dump 2>/dev/null | grep -c '^Station'
}

start_ap() {
    log "-> AP mode"
    systemctl stop netplan-wpa-$IF.service
    sleep 1
    ip addr replace "$AP_IP/24" dev "$IF"
    hostapd -B -P "$RUN/hostapd.pid" -f "$RUN/hostapd.log" "$CONF" || { log "hostapd failed"; return 1; }
    sleep 1
    ip addr replace "$AP_IP/24" dev "$IF"
    dnsmasq --conf-file=/dev/null --interface="$IF" --bind-interfaces --except-interface=lo \
        --listen-address="$AP_IP" --dhcp-range=10.42.0.10,10.42.0.100,255.255.255.0,12h \
        --dhcp-option=option:router --dhcp-leasefile="$RUN/leases" \
        --address=/summit.cam/$AP_IP --no-resolv --pid-file="$RUN/dnsmasq.pid" \
        --log-facility="$RUN/dnsmasq.log"
    echo ap > "$RUN/mode"
}

stop_ap() {
    log "-> client mode"
    for p in dnsmasq hostapd; do
        [ -f "$RUN/$p.pid" ] && kill "$(cat "$RUN/$p.pid")" 2>/dev/null
        rm -f "$RUN/$p.pid"
    done
    sleep 1
    ip addr del "$AP_IP/24" dev "$IF" 2>/dev/null
    systemctl start --no-block netplan-wpa-$IF.service
    networkctl reconfigure "$IF" 2>/dev/null
    echo client > "$RUN/mode"
}

wait_client() {  # wait up to $1 s for the home Wi-Fi
    for ((i = 0; i < $1; i += 5)); do client_connected && return 0; sleep 5; done
    return 1
}

trap '[ "$(cat "$RUN/mode" 2>/dev/null)" = ap ] && stop_ap; exit 0' TERM INT

if [ "${1:-}" = test ]; then
    start_ap; log "test: AP for 180 s"; sleep 180; stop_ap; exit 0
fi

echo client > "$RUN/mode"
lost=0
idle=0
while true; do
    if [ "$(cat "$RUN/mode")" = client ]; then
        if client_connected; then lost=0; else lost=$((lost + 10)); fi
        if [ "$lost" -ge "$CLIENT_LOST_S" ]; then
            start_ap; idle=0; lost=0
        fi
    else
        ip addr replace "$AP_IP/24" dev "$IF"  # networkd may drop it when the link changes
        if [ "$(ap_stations)" -gt 0 ]; then idle=0; else idle=$((idle + 10)); fi
        if [ "$idle" -ge "$AP_IDLE_S" ]; then
            stop_ap
            if wait_client "$CLIENT_TRY_S"; then log "home Wi-Fi back"; else start_ap; fi
            idle=0
        fi
    fi
    sleep 10 & wait $!
done
