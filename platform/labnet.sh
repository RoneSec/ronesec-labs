#!/bin/bash
# labnet.sh - create the isolated lab network on a Proxmox VE host.
# Run once on the Proxmox host as root. Creates SDN zone "labs", vnet "labnet"
# (10.20.0.0/24, NAT to the internet, DHCP .100-.250) and nftables rules that
# block lab machines from your home network and from the host itself.
#
#   LAB_USER  Proxmox user that may attach guests to labnet (default lab-automation@pve)
#   MGMT_CT   optional: VMID of a management container to give a leg on labnet
#             (10.20.0.2) so it can SSH into lab machines. Leave empty to skip.
set -e
LAB_USER="${LAB_USER:-lab-automation@pve}"
MGMT_CT="${MGMT_CT:-}"
export DEBIAN_FRONTEND=noninteractive
# dnsmasq is required for SDN DHCP; the global instance stays off
if ! dpkg -s dnsmasq >/dev/null 2>&1; then
  apt-get install -y -qq dnsmasq >/dev/null
  systemctl disable --now dnsmasq
fi

pvesh get /cluster/sdn/zones/labs >/dev/null 2>&1 || \
  pvesh create /cluster/sdn/zones --zone labs --type simple --dhcp dnsmasq --ipam pve
pvesh get /cluster/sdn/vnets/labnet >/dev/null 2>&1 || \
  pvesh create /cluster/sdn/vnets --vnet labnet --zone labs --alias "Isolated lab network"
pvesh get /cluster/sdn/vnets/labnet/subnets/labs-10.20.0.0-24 >/dev/null 2>&1 || \
  pvesh create /cluster/sdn/vnets/labnet/subnets --subnet 10.20.0.0/24 --type subnet \
    --gateway 10.20.0.1 --snat 1 --dhcp-dns-server 1.1.1.1 \
    --dhcp-range start-address=10.20.0.100,end-address=10.20.0.250
pvesh set /cluster/sdn
sleep 5

# Isolation: lab traffic may go to the internet only, not to private networks or the host
cat > /etc/nftables-labiso.nft <<'EOF'
table inet labiso
delete table inet labiso
table inet labiso {
  set private4 {
    type ipv4_addr; flags interval
    elements = { 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 100.64.0.0/10, 169.254.0.0/16 }
  }
  chain forward {
    type filter hook forward priority -10; policy accept;
    iifname "labnet" ip daddr 10.20.0.0/24 accept
    iifname "labnet" ip daddr @private4 counter drop
    iifname "labnet" meta nfproto ipv6 counter drop
  }
  chain input {
    type filter hook input priority -10; policy accept;
    iifname "labnet" udp dport 67 accept
    iifname "labnet" icmp type echo-request accept
    iifname "labnet" ct state established,related accept
    iifname "labnet" counter drop
  }
}
EOF
cat > /etc/systemd/system/labiso.service <<'EOF'
[Unit]
Description=Isolate Proxmox lab network (labnet) from home LAN and host
After=network-online.target pve-cluster.service
Wants=network-online.target

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/sbin/nft -f /etc/nftables-labiso.nft
ExecStop=/usr/sbin/nft delete table inet labiso

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable --now labiso.service
systemctl restart labiso.service

# The automation user may attach guests to labnet only
if pveum user list --output-format json | grep -q "\"$LAB_USER\""; then
  pveum acl modify /sdn/zones/labs/labnet --users "$LAB_USER" --roles PVESDNUser
fi

# Optional: the management container gets a leg on labnet (no gateway there)
if [ -n "$MGMT_CT" ]; then
  pct set "$MGMT_CT" --net1 name=eth1,bridge=labnet,ip=10.20.0.2/24
  sleep 3
fi

echo "--- check"
ip -br addr show labnet
nft list table inet labiso | head -5
if [ -n "$MGMT_CT" ]; then
  pct exec "$MGMT_CT" -- ip -br addr show eth1
  pct exec "$MGMT_CT" -- ping -c1 -W2 10.20.0.1 | tail -2
fi
