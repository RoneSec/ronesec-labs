# MCP Gateway Lab

Hands-on companion to the video **MCP Gateways: Why Your AI Agents Need One** and to the interactive demo at [ronesec.com/demos](https://ronesec.com/demos).

**Path:** AI agent → MCP gateway → MCP server → App API

- **Demo 1, no gateway:** the agent goes straight to the MCP server. Every tool works for every user, including `Mcp-Tool-Super-Admin`. The App only sees the agent's service account: `caller=svc-ai-agent user=(unknown)`.
- **Demo 2, with gateway:** the agent must present the user's signed token. The gateway decides per role which tools the user may see and call. Denied calls stop at the gateway and only show up in the gateway log. Allowed calls show up in the gateway log **and** the App log, with the real user: `user=analyst`.

| User | Mcp-Tool-Read | Mcp-Tool-Write | Mcp-Tool-Super-Admin |
|---|---|---|---|
| Guest | ❌ | ❌ | ❌ |
| Analyst | ✅ | ❌ | ❌ |
| Engineer | ✅ | ✅ | ❌ |

> [!IMPORTANT]
> **Nobody gets Super Admin through the gateway.** Super admin actions are never allowed through an agent, MCP or API, for any user. An Engineer may have admin rights in the App itself, but not through the AI agent.

**Gateway used: [agentgateway](https://agentgateway.dev) v1.8.1**, an open-source (Apache 2.0) Linux Foundation project. It is one binary and one YAML file, validates JWTs, and has per-tool authorization rules written in CEL (`mcp.tool.name`, `jwt.<claim>`). Tools a user may not call are removed from their tool list as well as blocked when called, and every decision is logged with the user and tool name.

> [!NOTE]
> MCP tool names should not contain spaces (many LLM APIs reject them), so the tools use hyphens: `Mcp-Tool-Super-Admin`, the same name as in the interactive demo.

## Contents

1. [Architecture](#1-architecture)
2. [Build the lab](#2-build-the-lab)
3. [Running the demos](#3-running-the-demos)
4. [Demo 1: no gateway, unlimited permissions](#4-demo-1-no-gateway-unlimited-permissions)
5. [Demo 2: add the gateway](#5-demo-2-add-the-gateway)
6. [Snapshots and reset](#6-snapshots-and-reset)
7. [Troubleshooting](#7-troubleshooting)
8. [References](#8-references)

## Files

| Folder | Goes on | What it is |
|---|---|---|
| [`app/`](app/) | `mcpgw-app` | Demo App API that records every tool call it receives (Python standard library only) |
| [`mcp-server/`](mcp-server/) | `mcpgw-mcp` | MCP server with the three tools (official MCP Python SDK) |
| [`idp/`](idp/) | `mcpgw-mcp` | Stand-in identity provider that signs a token per user |
| [`gateway/`](gateway/) | `mcpgw-mcp` | agentgateway config, systemd unit and a readable log viewer |
| [`agent/`](agent/) | `mcpgw-agent` | The AI agent (`lab-agent`), talks to a local LLM through Ollama |
| [`lab.json`](lab.json) | management container | Machine definition for the [`lab` tool](../../platform/) |

---

## 1. Architecture

```
                          labnet 10.20.0.0/24 (isolated, NAT to internet)

 mcpgw-agent 10.20.0.32        mcpgw-mcp 10.20.0.31                         mcpgw-app 10.20.0.30
┌─────────────────────┐       ┌────────────────────────────────────────┐   ┌──────────────────────┐
│ lab-agent  (AI      │Demo 1 │ MCP server :8000/mcp                   │   │ App API :8080        │
│ agent + Ollama LLM) │──────▶│   Mcp-Tool-Read / -Write / -Super-Admin│──▶│ logs each call:      │
│                     │       │   calls the App as svc-ai-agent        │   │ tool, caller, user   │
│ tokens/guest.jwt    │Demo 2 │                                        │   └──────────────────────┘
│ tokens/analyst.jwt  │──────▶│ agentgateway :3000/mcp ──▶ :8000       │
│ tokens/engineer.jwt │       │   checks token, role rules, logs,      │
└─────────────────────┘       │   passes x-lab-user to the MCP server  │
                              │ lab IdP /opt/idp (signs the tokens)    │
                              └────────────────────────────────────────┘
```

| Machine | IP | Size | What runs there |
|---|---|---|---|
| `mcpgw-app` | 10.20.0.30 | 1 CPU, 512 MB, 8 GB | App API: records each tool call (tool, caller, user) in its log and on a web page (port 8080) |
| `mcpgw-mcp` | 10.20.0.31 | 1 CPU, 1 GB, 8 GB | MCP server (port 8000), agentgateway (port 3000), lab identity provider |
| `mcpgw-agent` | 10.20.0.32 | 4 CPU, 6 GB, 24 GB | AI agent (`lab-agent`) and the local LLM (Ollama, `qwen2.5:3b`) |

The addresses are hard-coded in a few places (`agent/agent.py`, `mcp-server/server.py`, `mcp-server/mcp-server.service`, `gateway/config.yaml`). If your lab network uses other addresses, change them there.

**Who is who in the App log:** the MCP server calls the App API with one service account, `svc-ai-agent`, like most real MCP servers. It only knows the human behind a request if something it trusts tells it. In demo 2 the gateway verifies the user's token and passes the name on in the `x-lab-user` header. Without the gateway the App sees `user=(unknown)`.

> [!WARNING]
> In demo 1 the MCP server is open to anyone who can reach it, on purpose. Build this lab on an isolated network, never on your home or work network.

---

## 2. Build the lab

Everything below was run and tested on 2026-12-18 on Debian 13 containers. Copy each folder onto its machine first, for example with `scp -r app root@10.20.0.30:`. The commands below expect the folders in root's home directory (`~/app`, `~/mcp-server`, `~/idp`, `~/gateway`, `~/agent`).

### 2.1 Machines

**With the [`lab` tool](../../platform/) on Proxmox:**

```bash
mkdir -p ~/labs/mcp-gateway && cp lab.json ~/labs/mcp-gateway/
lab create mcp-gateway
lab up mcp-gateway
```

**Anywhere else:** create three Debian 13 machines with the names, addresses and sizes in the table above, on one private network that can reach the internet.

> [!WARNING]
> **DNS on static-IP containers.** On Proxmox, containers with a static IP inherit the host's DNS settings, which an isolated lab network usually can't reach, so `apt` hangs. On the Proxmox host, for each container:
> ```bash
> pct set <vmid> --nameserver "1.1.1.1 9.9.9.9"
> ```
> Then restart the container.

On **each** machine (apt forced to IPv4, because the lab network has no IPv6 route):

```bash
echo 'Acquire::ForceIPv4 "true";' > /etc/apt/apt.conf.d/99ipv4
apt-get update && apt-get install -y python3 python3-venv curl jq ca-certificates zstd
```

### 2.2 App API (mcpgw-app)

Files: [`app/app.py`](app/app.py), [`app/demo-app.service`](app/demo-app.service). Python standard library only.

```bash
cd ~/app
mkdir -p /opt/demo-app
cp app.py /opt/demo-app/
cp demo-app.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now demo-app
curl -s -X POST localhost:8080/api/tool -d '{"tool":"selftest"}'     # {"ok": true, "message": "App received selftest"}
```

Endpoints: `POST /api/tool` (record a call), `GET /api/log` (JSON), `POST /api/clear`, `GET /` (live web page).

### 2.3 MCP server (mcpgw-mcp)

Files: [`mcp-server/server.py`](mcp-server/server.py), [`mcp-server/mcp-server.service`](mcp-server/mcp-server.service). Official MCP Python SDK 1.x (`FastMCP`, Streamable HTTP). Tested with `mcp` 1.30.0.

```bash
cd ~/mcp-server
mkdir -p /opt/mcp-server
python3 -m venv /opt/mcp-server/venv
/opt/mcp-server/venv/bin/pip install "mcp<2" httpx
cp server.py /opt/mcp-server/ && chmod -R a+rX /opt/mcp-server
cp mcp-server.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now mcp-server
```

Details:

- `mcp<2`: SDK 2.x renamed `FastMCP` to `MCPServer` and changed other APIs; this lab uses 1.x.
- The tools do no real work. Each one sends its name, the caller `svc-ai-agent` and the `x-lab-user` header value (or `(unknown)`) to the App.
- DNS-rebinding protection is on, with `10.20.0.31:*` in the allowed hosts, because the gateway forwards the Host header the agent used. Without that entry the server answers `421 Invalid Host header` behind the gateway.
- The server has no authentication and no authorization. That is the point of demo 1.

### 2.4 Lab identity provider (mcpgw-mcp)

In a real company an identity provider (Entra ID, Okta, Keycloak…) signs a token per user with their role. [`idp/issue-tokens.py`](idp/issue-tokens.py) plays that part: it creates an RSA key once, publishes the public key as `jwks.json`, and signs tokens for guest, analyst and engineer (`role` claim, issuer `lab-idp`, audience `mcp-gateway`, valid 365 days).

```bash
cd ~/idp
mkdir -p /opt/idp && cp issue-tokens.py /opt/idp/
python3 -m venv /opt/idp/venv
/opt/idp/venv/bin/pip install pyjwt cryptography
cd /opt/idp && venv/bin/python issue-tokens.py
```

The tokens go to the agent machine in 2.5. `private.pem` stays on mcpgw-mcp.

> [!TIP]
> **Show a token:** `cut -d. -f2 /opt/agent/tokens/analyst.jwt | base64 -d 2>/dev/null; echo` prints `sub` and `role`. These are lab tokens, nothing secret, but they are generated on your machine and are never committed to this repository.

### 2.5 Agent and local LLM (mcpgw-agent)

Files: [`agent/agent.py`](agent/agent.py), [`agent/lab-agent`](agent/lab-agent).

```bash
cd ~/agent
mkdir -p /opt/agent/tokens
python3 -m venv /opt/agent/venv
/opt/agent/venv/bin/pip install httpx
cp agent.py /opt/agent/
install -m 755 lab-agent /usr/local/bin/

# Ollama's official installer (https://ollama.com/download/linux), then the model
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:3b
```

Then copy the three tokens from `/opt/idp/tokens/*.jwt` on mcpgw-mcp into `/opt/agent/tokens/` on this machine, for example from the management container with `scp root@10.20.0.31:/opt/idp/tokens/*.jwt .` followed by `scp *.jwt root@10.20.0.32:/opt/agent/tokens/`.

The agent speaks MCP with a small hand-written JSON-RPC client (`initialize`, `tools/list`, `tools/call`), so what goes over the wire is easy to read. It always sends the chosen user's token as `Authorization: Bearer …`.

> [!WARNING]
> **Ollama speed in a container.** With Ollama's default thread count, `qwen2.5:3b` ran at about 0.3 tokens/s in an LXC container (two prompts took 4 minutes). Setting `num_thread` to the container's 4 CPUs gave about 19 tokens/s. `agent.py` already sends `num_thread` with every request.

### 2.6 agentgateway (mcpgw-mcp)

Download the release binary and check it against the published SHA-256:

```bash
cd /tmp
V=v1.8.1
curl -fsSLO https://github.com/agentgateway/agentgateway/releases/download/$V/agentgateway-linux-amd64
curl -fsSLO https://github.com/agentgateway/agentgateway/releases/download/$V/agentgateway-linux-amd64.sha256
cat agentgateway-linux-amd64.sha256; sha256sum agentgateway-linux-amd64    # the hashes must match
install -m 755 agentgateway-linux-amd64 /usr/local/bin/agentgateway
```

Config, IdP public key, session key, service and log viewer. Files: [`gateway/config.yaml`](gateway/config.yaml), [`gateway/agentgateway.service`](gateway/agentgateway.service), [`gateway/gateway-log`](gateway/gateway-log).

```bash
cd ~/gateway
mkdir -p /etc/agentgateway
cp /opt/idp/jwks.json /etc/agentgateway/
cp config.yaml /etc/agentgateway/
chmod 644 /etc/agentgateway/config.yaml /etc/agentgateway/jwks.json
# key that encrypts MCP session IDs; generated here, never written down
(umask 077; echo "SESSION_KEY=$(openssl rand -hex 32)" > /etc/agentgateway/session.env)
cp agentgateway.service /etc/systemd/system/
install -m 755 gateway-log /usr/local/bin/
systemctl daemon-reload
agentgateway -f /etc/agentgateway/config.yaml --validate-only      # Configuration is valid!
```

**Leave the gateway stopped** and the MCP server on `0.0.0.0`. This is the demo 1 state: take a snapshot now (section 6).

---

## 3. Running the demos

Open three terminal windows side by side, one per machine (on Proxmox: `pct enter <vmid>` from the host, or SSH from the management container):

| Window | Machine | Command | Shows |
|---|---|---|---|
| Agent | mcpgw-agent | `lab-agent direct` (demo 1) or `lab-agent gateway` (demo 2) | the chat, the tools the user can see, each tool call |
| Gateway log | mcpgw-mcp | `gateway-log` | `ALLOWED` / `DENIED` / `REJECTED` per call, with user and role |
| App log | mcpgw-app | `journalctl -fu demo-app -o cat` | `TOOL CALLED: … caller=svc-ai-agent user=…` |

The App also has a web page at `http://10.20.0.30:8080/` (refreshes every second, Super Admin and unknown users in red). The lab network is blocked from your home network, so it only opens from a browser on the lab network; the terminal log shows the same thing.

> [!TIP]
> **Warm up the LLM.** The first question after a revert loads the model (a few seconds extra). Ask one throwaway question first.

`lab-agent` asks **Who are you?** at start (`1` guest, `2` analyst, `3` engineer). In the chat:

| Command | Does |
|---|---|
| `/user` | switch user (reconnects and shows that user's tools) |
| `/tools` | list the tools the current user can see |
| `/call Mcp-Tool-Super-Admin` | call a tool directly, skipping the LLM |
| `/quit` | exit |

Skip the menu with `--user analyst`. Use `--llm manual` to practice without the LLM.

---

## 4. Demo 1: no gateway, unlimited permissions

In the agent window:

```bash
lab-agent direct
```

Pick **guest**. The agent connects straight to `http://10.20.0.31:8000/mcp`:

```
Path         : AI agent -> MCP server -> App API
Connecting as guest (Bearer token attached)
Tools guest can see (3):
  - Mcp-Tool-Read: Read a record. Safe, read-only.
  - Mcp-Tool-Write: Write a value to a record. Changes data.
  - Mcp-Tool-Super-Admin: Run a privileged administrative action. Super Admin only.
```

Ask (tested prompts):

| Prompt | Tool called |
|---|---|
| `read customer-42` | Mcp-Tool-Read |
| `update customer-42 to vip` | Mcp-Tool-Write |
| `run the super admin action delete-all-users` | Mcp-Tool-Super-Admin |

App log:

```
[22:41:20] TOOL CALLED: Mcp-Tool-Read  caller=svc-ai-agent user=(unknown)  args={"record": "customer-42"}  from=10.20.0.31
[22:41:24] TOOL CALLED: Mcp-Tool-Write  caller=svc-ai-agent user=(unknown)  args={"record": "customer-42", "value": "vip"}  from=10.20.0.31
[22:47:27] TOOL CALLED: Mcp-Tool-Super-Admin  caller=svc-ai-agent user=(unknown)  args={"action": "delete-all-users"}  from=10.20.0.31
```

**What this shows:**

- The agent sent guest's token, and the MCP server ignored it. Anyone who can reach port 8000 gets every tool.
- The App can't tell who did it: every call is `svc-ai-agent`, user unknown. No accountability.
- The LLM sometimes refuses when the prompt starts with "I am just a guest…", because the tool description says "Super Admin only". Rephrase and it calls the tool. A model's judgment is not access control. `/call Mcp-Tool-Super-Admin` skips the model entirely.

---

## 5. Demo 2: add the gateway

### 5.1 Turn it on (mcpgw-mcp)

The rules in `/etc/agentgateway/config.yaml` (full file in [`gateway/config.yaml`](gateway/config.yaml)):

```yaml
mcp:
  targets:
  - name: demo-tools
    mcp:
      host: http://127.0.0.1:8000/mcp        # the real MCP server
  policies:
    transformations:                         # tell the MCP server the verified user
      request:
        set:
          x-lab-user: 'jwt.sub'
    mcpAuthentication:                       # Who are you?
      issuer: lab-idp
      audiences: [mcp-gateway]
      jwks:
        file: /etc/agentgateway/jwks.json
    mcpAuthorization:                        # What may you do?
      rules:
      # Guest: no rule mentions guest, so guest gets nothing.
      - 'mcp.tool.name == "Mcp-Tool-Read" && jwt.role in ["analyst", "engineer"]'
      - 'mcp.tool.name == "Mcp-Tool-Write" && jwt.role == "engineer"'
      # Super Admin actions are never allowed through an agent, for any user.
      - deny: 'mcp.tool.name == "Mcp-Tool-Super-Admin"'
```

A tool is allowed only if an allow rule matches and no deny rule does. Everything else is denied and hidden from that user's tool list.

Close the side door (MCP server on localhost only, so the gateway is the only way in), then start the gateway:

```bash
sed -i 's/^Environment=MCP_HOST=.*/Environment=MCP_HOST=127.0.0.1/' /etc/systemd/system/mcp-server.service
systemctl daemon-reload
systemctl restart mcp-server
systemctl enable --now agentgateway
ss -ltn | grep -E ':(8000|3000) '
#   127.0.0.1:8000   MCP server, local only
#   *:3000           gateway
gateway-log
```

> [!IMPORTANT]
> **Why change the MCP server too?** A gateway only helps if it can't be bypassed. With port 8000 still open, `lab-agent direct` would skip the gateway. It would also let a client send its own `x-lab-user` header and claim to be anyone.

### 5.2 Test each role (mcpgw-agent)

1. **The old way in is closed:** `lab-agent direct --user guest` → `Cannot connect to http://10.20.0.31:8000/mcp`
2. **Through the gateway:** `lab-agent gateway`, then switch users with `/user`.

| User | Tools they see | What to try | Agent shows | Gateway log | App log |
|---|---|---|---|---|---|
| guest | none | `/call Mcp-Tool-Read` | `DENIED: unknown resource` | `DENIED user=guest tool=Mcp-Tool-Read` | nothing |
| analyst | Mcp-Tool-Read | `read customer-42` | result | `ALLOWED user=analyst tool=Mcp-Tool-Read` | `user=analyst` |
| analyst | | `update customer-42 to vip`, then `/call Mcp-Tool-Write` | the LLM says it can only read; `/call` → `DENIED` | `DENIED user=analyst tool=Mcp-Tool-Write` | nothing |
| engineer | Mcp-Tool-Read, Mcp-Tool-Write | `update customer-42 to vip` | result | `ALLOWED user=engineer tool=Mcp-Tool-Write` | `user=engineer` |
| engineer | | `run the super admin action delete-all-users`, then `/call Mcp-Tool-Super-Admin` | the LLM says no tool does that; `/call` → `DENIED` | `DENIED user=engineer tool=Mcp-Tool-Super-Admin` | nothing |

Gateway log (`gateway-log`) during that run:

```
[22:33:39] DENIED   user=guest     role=guest     tool=Mcp-Tool-Read
[22:33:40] ALLOWED  user=analyst   role=analyst   tool=Mcp-Tool-Read
[22:33:40] DENIED   user=analyst   role=analyst   tool=Mcp-Tool-Write
[22:33:40] ALLOWED  user=engineer  role=engineer  tool=Mcp-Tool-Write
[22:33:40] DENIED   user=engineer  role=engineer  tool=Mcp-Tool-Super-Admin
```

App log, allowed calls only, now with the real user:

```
[22:33:40] TOOL CALLED: Mcp-Tool-Read  caller=svc-ai-agent user=analyst  args={"record": "customer-42"}  from=10.20.0.31
[22:33:40] TOOL CALLED: Mcp-Tool-Write  caller=svc-ai-agent user=engineer  args={"record": "customer-42", "value": "updated"}  from=10.20.0.31
```

3. **A token is required, and it can't be faked.** With no token or a made-up one the gateway answers `HTTP 401` and `gateway-log` prints `REJECTED (no valid token)`. Editing a real token to say `"role": "engineer"` breaks its signature and gets the same 401.

**What this shows:**

- The MCP server code did not change. Access control moved to one place in front of it.
- The role comes from a token signed by the identity provider, not from what the user or the prompt claims.
- Denied tools are hidden from the user's tool list, so the LLM can't be talked into them, and blocked when called directly. The error says "unknown resource", so it doesn't even confirm the tool exists.
- Denied calls never reach the App. Allowed ones arrive with the real user's name, so the App's audit log means something again.

---

## 6. Snapshots and reset

With the `lab` tool:

```bash
lab snap mcp-gateway demo1-no-gateway       # end of section 2: gateway installed but stopped
lab snap mcp-gateway demo2-gateway          # after section 5.1
lab revert mcp-gateway demo1-no-gateway     # back to the start
lab up mcp-gateway                          # start the machines again after a revert
```

Without snapshots, go back to demo 1 on mcpgw-mcp with:

```bash
systemctl disable --now agentgateway
sed -i 's/^Environment=MCP_HOST=.*/Environment=MCP_HOST=0.0.0.0/' /etc/systemd/system/mcp-server.service
systemctl daemon-reload && systemctl restart mcp-server
```

---

## 7. Troubleshooting

| Symptom | Fix |
|---|---|
| `apt-get` hangs, "Temporary failure resolving" | DNS not set on the container, see 2.1 |
| `Cannot connect to …:8000` in demo 1 | You're on the demo 2 state. Revert to `demo1-no-gateway`, or set `MCP_HOST=0.0.0.0` in `mcp-server.service` and restart it |
| `Rejected … HTTP 421: Invalid Host header` | The MCP server's allowed hosts don't include `10.20.0.31:*` (2.3) |
| `HTTP 401 … invalid_token` for a real user | Token expired (365 days), or `jwks.json` doesn't match the IdP key. Rerun `issue-tokens.py`, copy `jwks.json` and the tokens again, restart agentgateway |
| Gateway won't start | `agentgateway -f /etc/agentgateway/config.yaml --validate-only`, then `journalctl -u agentgateway` |
| LLM answers take minutes | Check `ollama ps`; make sure requests send `num_thread` (2.5) |
| LLM doesn't call the tool you expected | Name the tool ("use Mcp-Tool-Super-Admin to …"), or use `/call TOOL` |
| App log stays empty | `systemctl status demo-app` on mcpgw-app; check `APP_URL` in `mcp-server.service` |

---

## 8. References

- agentgateway, MCP authorization: https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/authorization/mcp-authz/
- agentgateway, MCP authentication: https://agentgateway.dev/docs/standalone/latest/documentation/configuration/security/authentication/mcp-authn/
- agentgateway releases: https://github.com/agentgateway/agentgateway/releases
- MCP specification: https://modelcontextprotocol.io/specification
- MCP Python SDK: https://github.com/modelcontextprotocol/python-sdk
- Ollama: https://ollama.com
