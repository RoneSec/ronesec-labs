# Lab platform (Proxmox VE)

The setup used to build and record the RoneSec labs. It gives you:

- **labnet**, an isolated lab network (`10.20.0.0/24`) with internet access through NAT, but no route to your home network or to the Proxmox host.
- A **least-privilege automation account** that can only create and manage machines in one pool, and can only plug them into labnet. Scripts, or an AI agent you let run lab chores, use this account and nothing else.
- **`lab`**, a small command that builds a whole lab from a `lab.json` file and brings it up, down, snapshots it, reverts it and destroys it.

Tested on Proxmox VE 9.3 with Debian 13 containers.

```
 Internet
    │
 Your router  (no port forwards to Proxmox 8006/22)
    │
 Home network ─── Proxmox host (web UI :8006, SSH :22)
    │                 │
    │              labnet 10.20.0.1/24  (NAT to internet, DHCP .100-.250)
    │                 │
    └── management ───┤ 10.20.0.2   (optional: runs the `lab` tool)
        container     ├── lab machines (10.20.0.x)
                      └── ...
```

## Isolation rules

Lab machines **can** reach the internet and each other. They **cannot** reach:

- any private range (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `100.64.0.0/10`, `169.254.0.0/16`), apart from labnet itself
- the Proxmox host on any port (only DHCP and ping to `10.20.0.1`)
- anything over IPv6 routed through the host

The rules are an nftables table, `inet labiso` ([`nftables-labiso.nft`](nftables-labiso.nft)), loaded at boot by [`labiso.service`](labiso.service). They don't depend on the Proxmox firewall, which can stay off. If you turn the Proxmox firewall on later, test isolation again.

> [!IMPORTANT]
> Test isolation yourself after setup. From a throwaway container on labnet: `curl -sI https://example.com` should work, while pinging or connecting to your router, the Proxmox host (ports 8006 and 22) and your own PC should all fail.

## Set it up

Run these on the Proxmox host as root.

### 1. Pool and automation account

```bash
pvesh create /pools --poolid labs --comment 'Lab VMs and containers'
pveum user add lab-automation@pve --comment 'Lab automation (no password, token only)'
pveum acl modify /pool/labs --users lab-automation@pve --roles PVEVMAdmin
pveum acl modify /pool/labs --users lab-automation@pve --roles PVEPoolUser
pveum acl modify /storage/local-lvm --users lab-automation@pve --roles PVEDatastoreUser
pveum acl modify /storage/local --users lab-automation@pve --roles PVEDatastoreUser
```

| Path | Role | Why |
|---|---|---|
| `/pool/labs` | PVEVMAdmin, PVEPoolUser | full control of lab machines only |
| `/storage/local`, `/storage/local-lvm` | PVEDatastoreUser | create disks, use ISOs and templates |
| `/sdn/zones/labs/labnet` | PVESDNUser (added by `labnet.sh`) | plug machines into labnet only, never your home bridge |

The account can't touch anything outside the `labs` pool: not your other VMs, not host networking, not users.

### 2. Lab network

```bash
LAB_USER=lab-automation@pve ./labnet.sh
```

[`labnet.sh`](labnet.sh) installs dnsmasq (needed for SDN DHCP, its global service stays off), creates SDN zone `labs`, vnet `labnet` and subnet `10.20.0.0/24` (SNAT on, DHCP `.100–.250`, DNS `1.1.1.1`), applies SDN, installs and starts `labiso.service`, and grants the automation account `PVESDNUser` on labnet.

If you use a management container (step 4), pass its VMID as `MGMT_CT=<vmid>` and the script gives it a second network card on labnet at `10.20.0.2`, so it can SSH into lab machines.

> [!WARNING]
> That second card makes the management container the one bridge between labnet and your home network: lab machines can reach its SSH port. Allow key logins only, and keep anything deliberately malicious in a lab away from it.

### 3. API token

```bash
pveum user token add lab-automation@pve lab --privsep 0
```

Write the token straight into a file on the machine that runs `lab` (mode `600`), never into chat, notes or git:

```bash
# ~/.config/proxmox/proxmox.env
PROXMOX_URL=https://<proxmox-host>:8006/api2/json
PROXMOX_TOKEN_ID=lab-automation@pve!lab
PROXMOX_TOKEN_SECRET=<token secret>
PROXMOX_NODE=<node name>
```

### 4. Management container (optional)

Anywhere with `bash`, `curl` and `jq` can run `lab`. A small container keeps it next to the labs:

- Unprivileged Debian 13 container, 2 cores, 2 GB RAM, 16 GB disk, start on boot.
- `net0` on your home bridge (DHCP), `net1` on labnet `10.20.0.2/24` (from `labnet.sh`).
- **Not** in the `labs` pool, on purpose, so the lab token can't touch it.
- Packages: `curl git jq sudo openssh-client`.

### 5. The `lab` tool

```bash
install -m 755 lab /usr/local/bin/lab
mkdir -p ~/labs/_example && cp example/lab.json ~/labs/_example/
ssh-keygen -t ed25519 -f ~/.ssh/lab_ed25519 -N ''     # key injected into every lab container
cat >> ~/.ssh/config <<'EOF'
Host 10.20.0.*
  User root
  IdentityFile ~/.ssh/lab_ed25519
  StrictHostKeyChecking accept-new
EOF
```

## Using `lab`

A **lab** is a folder `~/labs/<name>/` holding a `lab.json`. Every machine `lab` builds goes in the `labs` pool, is plugged into labnet, and gets the tag `lab-<name>` (visible in the Proxmox web UI).

```bash
lab ls                     # machines per lab + defined labs
lab create <name>          # build machines from ~/labs/<name>/lab.json
lab up <name>              # start everything in the lab
lab down <name>            # clean shutdown
lab ip <name>              # addresses
lab snap <name> <snap>     # snapshot every machine
lab revert <name> <snap>   # roll every machine back
lab destroy <name>         # delete the machines (asks you to type the name; definition kept)
```

Typical loop: `create` → `up` → `snap clean` → work → `revert clean` → … → `down`, or `destroy` when you're finished.

### lab.json

```json
{
  "description": "What this lab is for",
  "vmid_base": 1000,
  "machines": [
    { "name": "attacker", "type": "lxc", "cores": 1, "memory": 1024, "disk": 8 },
    { "name": "target",   "type": "lxc", "cores": 1, "memory": 512,  "disk": 8, "ip": "10.20.0.50/24" },
    { "name": "win-dc",   "type": "qemu", "clone": 9001, "cores": 2, "memory": 4096 }
  ]
}
```

- `type`: `lxc` (default) or `qemu`.
- `lxc` options: `template` (default `local:vztmpl/debian-13-standard_13.6-1_amd64.tar.zst`), `cores`, `memory` (MB), `disk` (GB), `ip` (default DHCP; a static IP gets gateway `10.20.0.1`).
- `qemu` machines are clones of a VM template: `clone` is the template's VMID, `full_clone: 1` for a full copy (default linked).
- `vmid_base`: VMIDs start here and skip any in use. Give each lab its own hundred (1000, 1100, 1200 …) and keep 9000–9099 for templates.

### Templates

- Container templates are downloaded by root on the host: `pveam update && pveam available`, then `pveam download local <name>`. The automation account can't download them itself.
- VM templates (Kali, Windows, Ubuntu cloud images) go in the `labs` pool with VMIDs 9000–9099 and are turned into templates with `qm template <id>`. Install `qemu-guest-agent` in them so `lab ip` can see their address.

## Known gotchas

- Creating a guest with `tags` or `features` in the same API call fails for a pool-scoped account (permission is checked on `/vms/<id>` before the guest is in the pool). `lab` creates first, then sets tags and nesting.
- `/cluster/resources` lags a few seconds behind; `lab` asks each guest for its live status before starting or stopping it.
- Containers with a **static** IP inherit the host's DNS servers, which labnet can't reach, so `apt` hangs. Set DNS per container: `pct set <vmid> --nameserver "1.1.1.1 9.9.9.9"`, then restart it.

## Undo it

- Lab network: `systemctl disable --now labiso`, remove `net1` from the management container, then delete the subnet, vnet and zone under Datacenter → SDN and click **Apply**.
- Automation access: delete user `lab-automation@pve` (its token goes with it).
- Management container: `pct stop <vmid> && pct destroy <vmid>`.
