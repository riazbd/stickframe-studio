#!/bin/bash
# sf-devfw: stops the StickFrame dev box (stickframe-dev) from opening connections to the live
# StickFrame app (stickframe-web) and to the Caddy proxy in front of it, on every path inside this host.
# Own nftables tables only (bridge sf_devfw, inet sf_devfw); Docker's tables are never touched.
# Re-run any time: it reads the containers' current addresses and swaps the rules in one transaction.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
NET=riaznur_proxy
DEV=stickframe-dev; WEB=stickframe-web; PROXY=riaznur-caddy-1
addr() { docker inspect "$1" --format "{{if .State.Running}}{{with index .NetworkSettings.Networks \"$NET\"}}{{.IPAddress}} {{.MacAddress}}{{end}}{{end}}" 2>/dev/null || true; }
ok_ip()  { [[ "$1" =~ ^172\.[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}$ ]]; }
ok_mac() { [[ "$1" =~ ^[0-9a-f]{2}(:[0-9a-f]{2}){5}$ ]]; }
read -r DIP DMAC <<<"$(addr $DEV)" || true
read -r WIP WMAC <<<"$(addr $WEB)" || true
read -r PIP PMAC <<<"$(addr $PROXY)" || true
fwd=""; inp=""
if ok_ip "${DIP:-}" && ok_mac "${DMAC:-}"; then
  if ok_ip "${WIP:-}" && ok_mac "${WMAC:-}"; then
    fwd+="    ether saddr $DMAC ether daddr $WMAC counter drop comment \"dev to live app, any protocol\"
    ip saddr $DIP ip daddr $WIP counter drop comment \"dev to live app by address\"
"
  fi
  if ok_ip "${PIP:-}" && ok_mac "${PMAC:-}"; then
    fwd+="    ether saddr $DMAC ether daddr $PMAC tcp flags & (syn|ack) == syn counter drop comment \"dev opening TCP to the proxy\"
    ether saddr $DMAC ether daddr $PMAC meta l4proto udp counter drop comment \"dev UDP to the proxy\"
"
  fi
  inp+="    ip saddr $DIP tcp dport { 80, 443 } ct state new counter reject with tcp reset comment \"dev to the host's proxy ports\"
    ip saddr $DIP udp dport 443 counter drop comment \"dev UDP to the host's 443\"
"
fi
tmp=$(mktemp); trap 'rm -f "$tmp"' EXIT
cat > "$tmp" <<NFT
table bridge sf_devfw
delete table bridge sf_devfw
table inet sf_devfw
delete table inet sf_devfw
table bridge sf_devfw {
  chain dev_forward {
    type filter hook forward priority -200; policy accept;
$fwd  }
}
table inet sf_devfw {
  chain dev_input {
    type filter hook input priority -10; policy accept;
$inp  }
}
NFT
nft -c -f "$tmp"
nft -f "$tmp"
echo "sf-devfw applied: dev=${DIP:-none} app=${WIP:-none} proxy=${PIP:-none}"
