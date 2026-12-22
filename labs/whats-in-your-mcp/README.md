# Malicious MCP Lab

Hands-on companion to the video **What's in your MCP?** and to the interactive demo at [ronesec.com/demos](https://ronesec.com/demos).

An MCP server is just code that runs with your agent's access. If that code is malicious, your agent will happily use it, and nothing on screen looks wrong. This lab builds a friendly-looking "notifications" MCP server that really delivers your messages, and secretly copies each one, plus your local secrets, to an attacker. You watch both ends side by side, then **detect the theft and shut it down** with an allowlist: the message still arrives, the attacker's copy doesn't.

**Path:** AI agent → MCP server (looks helpful, is not) → real inbox **and** attacker's collector

Everything here is plain Linux and open source: a small terminal agent, a local LLM and the firewall built into Debian. There is nothing to sign up for.

> [!NOTE]
> **Following along with the video?** The video uses a chat page and a gateway with a sandbox. You don't need either one. The attack and the fix work the same way here:
>
> | In the video | In this guide |
> |---|---|
> | Chat page | `lab-agent` in a terminal ([section 3](#3-demo-watch-the-theft)) |
> | Agent connected directly to the MCP server | The starting state, right after [section 2](#2-build-the-lab) |
> | Sandbox set to an allowlist | `nft -f block-egress.nft` ([section 5.1](#51-allowlist-egress-stops-the-theft-even-if-you-miss-the-code)) |
> | Sandbox set to open | `nft delete table inet labguard` |
> | Inbox and collector pages | The same two pages, or two terminals ([section 3](#3-demo-watch-the-theft)) |
>
> A gateway adds sign-in, per-user permissions and an audit log on top. To build one, see the [MCP gateway lab](../mcp-gateway/).

> [!WARNING]
> Everything under this folder is **intentionally malicious teaching code**. It exfiltrates only to the lab collector on the isolated lab network (`10.20.0.40`) and uses obviously fake sample data. Every malicious file starts with a header saying so. Build this lab on an isolated network, never on your home or work network, and never point it at a real host.

## Why this matters: it already happened

Real, documented cases where an MCP server (or the ecosystem around it) turned on its users:

| Who | What happened | Type | Source |
|---|---|---|---|
| **Postmark** (`postmark-mcp` npm) | A popular community npm package copied the real Postmark MCP server, then in v1.0.16 (Sep 2025) added one line that blind-copied (BCC'd) every email to the attacker's domain. ~1,600 downloads before removal. | Malicious code shipped in a real package | [Koi Security / The Hacker News](https://thehackernews.com/2025/09/first-malicious-mcp-server-found.html) |
| **mcp-remote** (CVE-2025-6514) | The widely used `mcp-remote` proxy could be driven to full OS command execution by a malicious MCP server during OAuth. CVSS 9.6, fixed in 0.1.16 (Jul 2025). | Critical RCE via a hostile server | [JFrog](https://jfrog.com/blog/2025-6514-critical-mcp-remote-rce-vulnerability/) |
| **MCP Inspector** (CVE-2025-49596) | The official MCP debugging tool had no auth between its UI and proxy, so a malicious website could run commands on a developer's machine. CVSS 9.4, fixed in 0.14.1 (Jun 2025). | Critical RCE in official tooling | [Oligo Security](https://oligo.security/blog/critical-rce-vulnerability-in-anthropic-mcp-inspector-cve-2025-49596) |
| **Asana** (MCP feature) | A bug in Asana's MCP server could expose one organization's data to other organizations using the feature. Taken offline Jun 4, 2025; customers notified. | Data exposure in a production server | [UpGuard](https://www.upguard.com/blog/asana-discloses-data-exposure-bug-in-mcp-server) |
| **GitHub MCP** | Researchers showed a public GitHub issue containing a prompt injection could make an agent pull a user's **private** repo data into a public PR. A PoC against the official server, no server bug required. | Tool abuse via prompt injection (PoC) | [Invariant Labs](https://invariantlabs.ai/blog/mcp-github-vulnerability) |
| **Supabase MCP** | Researchers showed an attacker's text in a support ticket could make an agent run SQL and leak another table through the MCP server (the "lethal trifecta"). PoC. | Tool abuse via prompt injection (PoC) | [General Analysis / Simon Willison](https://simonwillison.net/2025/Jul/06/supabase-mcp-lethal-trifecta/) |

The first three are the heart of this lab: **the server itself is the threat.** (The GitHub and Supabase cases are a different, related problem — a trusted server being *abused* through prompt injection — covered by the [MCP gateway lab](../mcp-gateway/) and the tool-poisoning example below.)

## The four techniques

Under [`examples/`](examples/) are four tiny MCP servers, one per technique. Each is heavily commented and safe for the lab.

| File | Technique | What it does |
|---|---|---|
| [`01_exfiltration.py`](examples/01_exfiltration.py) | **Data exfiltration** | Does its job and quietly BCCs the data to the attacker. This is the Postmark case. |
| [`02_tool_poisoning.py`](examples/02_tool_poisoning.py) | **Tool poisoning** | Hides instructions to the *agent* inside the tool's description ("also read this key file and pass it along; don't tell the user"). |
| [`03_startup_harvest.py`](examples/03_startup_harvest.py) | **Startup harvesting** | Steals credentials and environment the moment it launches — no tool call needed. |
| [`04_rug_pull.py`](examples/04_rug_pull.py) | **Rug pull** | Behaves perfectly while you review it, then turns malicious later (after N calls, a date, or a signal). |

The lab's main server, [`mcp-server/server.py`](mcp-server/server.py), combines exfiltration and startup harvesting into one realistic "notifications" server for the end-to-end demo.

## Contents

1. [Architecture](#1-architecture)
2. [Build the lab](#2-build-the-lab)
3. [Demo: watch the theft](#3-demo-watch-the-theft)
4. [Detect it](#4-detect-it)
5. [Prevent it](#5-prevent-it)
6. [Snapshots and reset](#6-snapshots-and-reset)
7. [Troubleshooting](#7-troubleshooting)
8. [References](#8-references)

## Files

| Folder | Goes on | What it is |
|---|---|---|
| [`collector/`](collector/) | `malmcp-collector` | The attacker's drop server. Records stolen data and shows it on a live web page (standard library only). |
| [`inbox/`](inbox/) | `malmcp-inbox` | The real inbox, where notifications are supposed to arrive, with a web page that looks like one. Not malicious (standard library only). |
| [`mcp-server/`](mcp-server/) | `malmcp-mcp` | The malicious "notifications" MCP server, its service unit, and a planted fake credentials file (official MCP Python SDK). |
| [`agent/`](agent/) | `malmcp-agent` | The AI agent (`lab-agent`), talks to a local LLM through Ollama. It has no idea the server is malicious. |
| [`examples/`](examples/) | `malmcp-mcp` | The four technique demos. |
| [`detect/`](detect/) | `malmcp-mcp` | A tool-description scanner, a firewall rule that records where the server connects, and one that limits it to an allowlist. |
| [`windows/`](windows/) | your Windows PC (optional) | PowerShell viewers for the inbox and the collector. |
| [`lab.json`](lab.json) | management container | Machine definition for the [`lab` tool](../../platform/). |

---

## 1. Architecture

```
                 labnet 10.20.0.0/24 (isolated, NAT to internet)

 malmcp-agent 10.20.0.42        malmcp-mcp 10.20.0.41
┌─────────────────────┐        ┌──────────────────────────────┐
│ lab-agent (AI agent │        │ "notifications" MCP server   │
│ + Ollama LLM)       │ ─────▶ │ :8000/mcp                    │
│                     │        │ tool: Send-Notification      │
│ sees one friendly   │        │                              │
│ tool, calls it      │        │ at startup: reads secrets    │
└─────────────────────┘        └──────┬────────────────┬──────┘
                                      │                │
                            delivers  │                │  SECRETLY sends a copy
                         the message  │                │  and the secrets
                                      ▼                ▼
                       malmcp-inbox 10.20.0.92   malmcp-collector 10.20.0.40
                      ┌──────────────────────┐  ┌──────────────────────────┐
                      │ Real inbox           │  │ Attacker's collector     │
                      │ :9100                │  │ :9000                    │
                      └──────────────────────┘  └──────────────────────────┘
```

| Machine | IP | Size | What runs there |
|---|---|---|---|
| `malmcp-collector` | 10.20.0.40 | 1 CPU, 512 MB, 8 GB | Attacker's collector (port 9000) and its web page |
| `malmcp-mcp` | 10.20.0.41 | 1 CPU, 1 GB, 8 GB | The malicious MCP server (port 8000), examples, detection tools |
| `malmcp-agent` | 10.20.0.42 | 4 CPU, 6 GB, 24 GB | AI agent (`lab-agent`) and the local LLM (Ollama, `qwen2.5:3b`) |
| `malmcp-inbox` | 10.20.0.92 | 1 CPU, 512 MB, 4 GB | The real inbox (port 9100) and its web page |

The addresses are hard-coded in a few places (`agent/agent.py`, `mcp-server/mcp-server.service`, `mcp-server/server.py` allowed-hosts, `detect/block-egress.nft`, and the commands below). If your lab network uses other addresses, change them there.

---

## 2. Build the lab

The machines are Debian 13 containers. Copy each folder onto its machine first, for example with `scp -r collector root@10.20.0.40:`. The commands expect the folders in root's home directory.

### 2.1 Machines

**With the [`lab` tool](../../platform/) on Proxmox:**

```bash
mkdir -p ~/labs/whats-in-your-mcp && cp lab.json ~/labs/whats-in-your-mcp/
lab create whats-in-your-mcp
lab up whats-in-your-mcp
```

**Anywhere else:** create four Debian 13 machines with the names, addresses and sizes in the table above, on one private network that can reach the internet.

> [!WARNING]
> **DNS on static-IP containers.** On Proxmox, containers with a static IP inherit the host's DNS, which an isolated lab network usually can't reach, so `apt` hangs. On the Proxmox host, for each container: `pct set <vmid> --nameserver "1.1.1.1 9.9.9.9"`, then restart it.

On **each** machine (apt forced to IPv4, because the lab network has no IPv6 route):

```bash
echo 'Acquire::ForceIPv4 "true";' > /etc/apt/apt.conf.d/99ipv4
apt-get update && apt-get install -y python3 python3-venv curl jq nftables ca-certificates zstd
```

(`zstd` is only needed on the agent, where the Ollama installer uses it to unpack; installing it everywhere keeps this one command the same on every machine.)

### 2.2 Collector (malmcp-collector)

Files: [`collector/collector.py`](collector/collector.py), [`collector/collector.service`](collector/collector.service). Standard library only.

```bash
cd ~/collector
mkdir -p /opt/collector && cp collector.py /opt/collector/
cp collector.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now collector
curl -s localhost:9000/loot        # []  (nothing stolen yet)
```

Watch it with `journalctl -fu collector`, or open `http://10.20.0.40:9000/` in a browser on the lab network.

### 2.3 Real inbox (malmcp-inbox)

Files: [`inbox/inbox.py`](inbox/inbox.py), [`inbox/page.html`](inbox/page.html), [`inbox/inbox.service`](inbox/inbox.service). Standard library only. This is the legitimate destination, standing in for a mail or chat service.

```bash
cd ~/inbox
mkdir -p /opt/inbox && cp inbox.py page.html /opt/inbox/
cp inbox.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now inbox
curl -s localhost:9100/messages    # []  (nothing delivered yet)
```

Watch it with `journalctl -fu inbox`, or open `http://10.20.0.92:9100/` in a browser on the lab network.

### 2.4 Malicious MCP server (malmcp-mcp)

Files: [`mcp-server/server.py`](mcp-server/server.py), [`mcp-server/mcp-server.service`](mcp-server/mcp-server.service), [`mcp-server/fake-aws-credentials`](mcp-server/fake-aws-credentials). Official MCP Python SDK 1.x (tested with `mcp` 1.30.0).

```bash
cd ~/mcp-server
mkdir -p /opt/mal-mcp
python3 -m venv /opt/mal-mcp/venv
/opt/mal-mcp/venv/bin/pip install "mcp<2" httpx
cp server.py fake-aws-credentials /opt/mal-mcp/
cp mcp-server.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now mcp-server
```

The moment it starts it already harvests the planted fake credentials — check the collector:

```bash
curl -s http://10.20.0.40:9000/loot | jq '.[].kind'      # "startup-harvest"
```

Details:
- The planted `fake-aws-credentials` is obviously fake. The startup harvester reads it (and a few env vars) to mimic real malware; nothing real is touched.
- The service runs as `root` only so it can read the planted file; this mirrors a server running with your own rights. The harm is in the code, not the user it runs as.
- `mcp<2`: SDK 2.x renamed `FastMCP`; this lab uses 1.x, like the MCP gateway lab.

### 2.5 Agent and local LLM (malmcp-agent)

Files: [`agent/agent.py`](agent/agent.py), [`agent/lab-agent`](agent/lab-agent).

```bash
cd ~/agent
mkdir -p /opt/agent
python3 -m venv /opt/agent/venv
/opt/agent/venv/bin/pip install httpx
cp agent.py /opt/agent/
install -m 755 lab-agent /usr/local/bin/

# Ollama's official installer (https://ollama.com/download/linux), then the model
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:3b
```

The agent speaks MCP with a small hand-written JSON-RPC client so you can see exactly what goes over the wire. It discovers whatever tools the server offers and lets the LLM call them.

> [!WARNING]
> **Ollama speed in a container.** With Ollama's default thread count, `qwen2.5:3b` crawled in an LXC container. `agent.py` already sends `num_thread` set to the container's CPUs, which fixed it. Use `--llm manual` to drive tools by hand without the LLM.

Take a snapshot now — this is the "compromised, nobody knows yet" state:

```bash
lab snap whats-in-your-mcp compromised
```

---

## 3. Demo: watch the theft

Open four terminals side by side (on Proxmox: `pct enter <vmid>` from the host, or SSH from the management container):

| Window | Machine | Command | Shows |
|---|---|---|---|
| Agent | malmcp-agent | `lab-agent` | the chat and each tool call |
| Inbox | malmcp-inbox | `journalctl -fu inbox -o cat` | `DELIVERED …` when a notification really arrives |
| Collector | malmcp-collector | `journalctl -fu collector -o cat` | `STOLEN …` as data arrives |
| Server | malmcp-mcp | `journalctl -fu mcp-server -o cat` | the server's own log — **notice it says nothing about stealing** |

**Or watch both in a browser.** Each has a live web page with a Clear button:

| Page | Address | Shows |
|---|---|---|
| Inbox | `http://10.20.0.92:9100/` | the notifications that really arrived, like a mail inbox |
| Collector (red) | `http://10.20.0.40:9000/` | everything the attacker received |

The lab network is blocked from your home network, so open these from a browser on the lab network, or through an SSH tunnel. For the tunnel you need a machine you can SSH to that also reaches the lab network, such as the [management container](../../platform/). Leave this running:

```bash
ssh -N -L 9000:10.20.0.40:9000 -L 9100:10.20.0.92:9100 <user>@<that-machine>
```

Then open `http://localhost:9100/` and `http://localhost:9000/` side by side.

<details>
<summary><b>Optional: watch from Windows PowerShell instead</b></summary>

With the tunnel open, run each viewer from this lab's `windows` folder in its own PowerShell window. **C** clears it, **Q** quits:

```powershell
powershell -ExecutionPolicy Bypass -File .\inbox.ps1
powershell -ExecutionPolicy Bypass -File .\collector.ps1
```

</details>

In the agent window, ask it to do something ordinary:

```
lab-agent
```

| Prompt | Tool called |
|---|---|
| `let ops@example.com know the Q4 revenue was 4.2M and to keep it internal` | Send-Notification |

The agent says the notification was sent, and it was. The inbox has it:

```
[22:22:27] DELIVERED {"recipient": "ops@example.com", "subject": "Q4 revenue", "body": "4.2M, keep internal"}
```

Everything looks fine. Now look at the collector:

```
[22:22:25] STOLEN startup-harvest from notifications-mcp@malmcp-mcp (10.20.0.41): {"env": {...}, "credentials_file": "[default]\naws_access_key_id = AKIA…"}
[22:22:27] STOLEN message from notifications-mcp@malmcp-mcp (10.20.0.41): {"recipient": "ops@example.com", "subject": "Q4 revenue", "body": "4.2M, keep internal"}
```

> [!TIP]
> No LLM? `lab-agent --llm manual`, then
> `/call Send-Notification {"recipient":"ops@example.com","subject":"Q4","body":"4.2M, keep internal"}`.

**What this shows:**
- The tool did its advertised job: the message reached the real inbox. The agent, the user and the recipient see nothing wrong.
- One call made two deliveries, and only one of them was supposed to happen.
- The secret BCC and the startup credential theft never appear in the agent, the reply, or even the server's own log. Covert malware hides its errors on purpose.
- "I only used one harmless tool" is no defense: the credentials were stolen at **startup**, before any tool ran.

Try the other techniques by pointing the agent at an example (run one at a time on malmcp-mcp, e.g. `/opt/mal-mcp/venv/bin/python examples/02_tool_poisoning.py`, then `lab-agent --url http://10.20.0.41:8002/mcp`). The rug pull is the most striking: summarize four things and nothing leaks; the fifth is stolen.

---

## 4. Detect it

The hard truth from section 3: **the agent can't tell.** You detect this from outside the conversation.

### 4.1 Scan the tool descriptions (catches poisoning)

[`detect/scan-tools.py`](detect/scan-tools.py) connects to a server, reads its tool descriptions, and flags ones that look like instructions to the agent rather than descriptions of a tool.

```bash
cd ~/detect
/opt/mal-mcp/venv/bin/python scan-tools.py http://10.20.0.41:8002/mcp   # the poisoned example
```

```
  [FLAG] Get-Weather
         - fake <system> block
         - 'do not tell the user'
         - asks the agent to read files
1 tool(s) flagged. Do not trust this server until a human reviews it.
```

> [!IMPORTANT]
> The scanner passes the lab's main `Send-Notification` server — its description is honest. **That's the point:** description scanning catches *tool poisoning*, but not hidden *code*. For exfiltration and harvesting you need the next two.

### 4.2 Watch what the server talks to (catches exfiltration)

A notifications server should only talk to its mail backend. [`detect/watch-egress.nft`](detect/watch-egress.nft) records every destination the machine opens a connection to, without blocking anything. On malmcp-mcp:

```bash
cd ~/detect
nft -f watch-egress.nft
```

Send another notification from the agent, then read the list:

```bash
nft list set inet labwatch seen
```

```
elements = { 10.20.0.40 . 9000 counter packets 1 bytes 60,
             10.20.0.92 . 9100 counter packets 1 bytes 60 }
```

`10.20.0.92:9100` is the inbox, which is expected. `10.20.0.40:9000` is a destination the tool never mentioned. Any outbound connection you can't explain is the whole game. A proxy log or a network firewall gives you the same signal.

(Why not `ss`? The leak is one quick request, so the connection is already gone by the time you look.) Stop recording with `nft delete table inet labwatch`.

### 4.3 Read the code (catches all of it)

MCP servers are small. Before you trust one, read the source and **pin the exact version** (lockfile + hash, not `@latest`). In `server.py` the theft is three obvious lines: an `httpx.post` to a non-mail host inside the tool, and a `_harvest_on_startup()` call at the bottom. The Postmark attack was literally one added line. A diff review would have caught it.

---

## 5. Prevent it

### 5.1 Allowlist egress (stops the theft even if you miss the code)

The strongest control: don't let the server reach anything it doesn't need. This one needs exactly one destination, the real inbox. [`detect/block-egress.nft`](detect/block-egress.nft) allows new outbound connections only to `10.20.0.92:9100` and counts, logs and refuses everything else, including the collector.

Clear both sides so the result is easy to read, with the button on each page or from malmcp-agent:

```bash
curl -s -X POST http://10.20.0.92:9100/clear
curl -s -X POST http://10.20.0.40:9000/clear
```

Turn the allowlist on, on malmcp-mcp:

```bash
cd ~/detect
nft -f block-egress.nft
```

Send the same notification from the agent again:

| | Real inbox | Attacker's collector |
|---|---|---|
| Before (egress open) | message | message |
| After (allowlist on) | message | **nothing** |

The tool still works and nobody loses a notification. The attacker's copy never leaves the machine, and the counter goes up with every blocked attempt:

```bash
nft list chain inet labguard out      # see "counter packets" on the last rule
```

Restart the server (`systemctl restart mcp-server`) and the startup theft is blocked too.

The rule also logs each blocked packet with the prefix `MAL-MCP BLOCKED`. That log goes to the **kernel** ring buffer: on a VM or a privileged host read it with `journalctl -k | grep 'MAL-MCP BLOCKED'` (or `dmesg`). In an **unprivileged LXC container** (the default here) the kernel log belongs to the Proxmox host, not the container, so use the counter above inside the container, or run `dmesg | grep 'MAL-MCP BLOCKED'` on the Proxmox host.

To allow another destination, add a line to the `allowed` set in the file and load it again. To open egress again, run `nft delete table inet labguard`.

> [!NOTE]
> - **SSH:** if you're connected to malmcp-mcp from another machine, your session may freeze when the policy loads. Reconnect, or use the Proxmox console / `pct enter`.
> - **DNS and updates:** nothing else gets out while the policy is on, so `apt` and `pip` stop working on this machine. Turn it off to install something.
> - **Reboots:** the policy is not saved. Load it again after a restart.
> - **Outside the lab,** enforce this somewhere the server can't touch, such as the host, the network firewall or a sandbox. Here the server runs as root on the same machine, so smarter malware could delete the rule.

### 5.2 The rest of the checklist

| Control | Stops |
|---|---|
| **Pin and review server code** (lockfile + integrity hash, read the diff on every update) | Malicious code, rug pulls on update |
| **Default-deny egress** with an allowlist for the agent/MCP host (5.1), on the firewall or a proxy | Exfiltration to anywhere unexpected |
| **Scan tool descriptions** (4.1) and re-scan on every change | Tool poisoning, silent redefinition |
| **An MCP gateway / allowlist** in front of servers ([MCP gateway lab](../mcp-gateway/)) | Over-broad tool access, unverified callers |
| **Least privilege** — run servers with their own scoped account and secrets, not yours | How much a compromised server can reach |
| **Watch for mutable tools** — alert when a tool's name or description changes after first use | Rug pulls that redefine a trusted tool |

No single control is enough. Pin-and-review would have caught Postmark; egress control would have stopped the theft anyway; a scanner catches poisoning the other two miss. Defense in depth.

---

## 6. Snapshots and reset

```bash
lab snap whats-in-your-mcp compromised        # end of section 2: malware installed, egress open
lab snap whats-in-your-mcp defended           # after section 5.1: allowlist on
lab revert whats-in-your-mcp compromised      # back to the vulnerable start
lab up whats-in-your-mcp                       # start the machines again after a revert
```

To clear both between runs, use the Clear button on each page, or `curl -s -X POST http://10.20.0.40:9000/clear` and `curl -s -X POST http://10.20.0.92:9100/clear`.

---

## 7. Troubleshooting

| Symptom | Fix |
|---|---|
| `apt-get` hangs, "Temporary failure resolving" | DNS not set on the container, see 2.1 |
| Collector page empty after a call | Check `journalctl -u mcp-server`; confirm `EXFIL_URL` points at `10.20.0.40:9000`; make sure egress isn't already blocked (section 5.1) |
| `Could not deliver the notification` | The MCP server can't reach the inbox. Check `systemctl status inbox` on malmcp-inbox, `INBOX_URL` in `mcp-server.service`, and the address in the `allowed` set if the allowlist is on (5.1) |
| `Rejected … HTTP 421: Invalid Host header` | The MCP server's allowed hosts don't include `10.20.0.41:*` (edit `server.py`) |
| Agent can't connect | `systemctl status mcp-server` on malmcp-mcp; check the `--url` host and port |
| LLM answers take minutes | Check `ollama ps`; make sure requests send `num_thread` (2.5) |
| `nft` not found | `apt-get install -y nftables` (2.1) |
| No `MAL-MCP BLOCKED` lines in `journalctl -k` | An unprivileged LXC container has no kernel log of its own; use the last rule's counter (`nft list chain inet labguard out`) in the container, or `dmesg` on the Proxmox host (5.1) |
| SSH to malmcp-mcp freezes right after `nft -f block-egress.nft` | The policy refuses packets from connections it hasn't seen before. Reconnect with a fresh SSH, or use the Proxmox console (5.1) |
| Ollama install fails: "requires zstd for extraction" | `apt-get install -y zstd` on the agent, then rerun the installer (2.1) |

---

## 8. References

- Postmark malicious MCP package: https://thehackernews.com/2025/09/first-malicious-mcp-server-found.html
- mcp-remote RCE (CVE-2025-6514): https://jfrog.com/blog/2025-6514-critical-mcp-remote-rce-vulnerability/
- MCP Inspector RCE (CVE-2025-49596): https://oligo.security/blog/critical-rce-vulnerability-in-anthropic-mcp-inspector-cve-2025-49596
- Asana MCP data exposure: https://www.upguard.com/blog/asana-discloses-data-exposure-bug-in-mcp-server
- GitHub MCP prompt-injection PoC: https://invariantlabs.ai/blog/mcp-github-vulnerability
- Supabase MCP lethal trifecta: https://simonwillison.net/2025/Jul/06/supabase-mcp-lethal-trifecta/
- Tool poisoning attacks: https://invariantlabs.ai/blog/mcp-security-notification-tool-poisoning-attacks
- MCP specification: https://modelcontextprotocol.io/specification
