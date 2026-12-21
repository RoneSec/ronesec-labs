# RoneSec Labs

Hands-on security labs that go with the [RoneSec](https://ronesec.com) videos by Isaiah Vetrone.
**Learn it. Build it. Secure it.**

Each lab rebuilds what a video shows, on your own machines, step by step. Watch the video, then break it and fix it yourself.

## Labs

| Lab | What you build | Video | Guide |
|---|---|---|---|
| [MCP gateway](labs/mcp-gateway/) | An AI agent, an MCP server with three tools, and a demo app. First with no access control, then with an MCP gateway that enforces per-role tool permissions and logs the real user. | [MCP Gateways: Why Your AI Agents Need One](https://ronesec.com/videos#mcp-gateway) | [labs/mcp-gateway/README.md](labs/mcp-gateway/README.md) · [ronesec.com/labs](https://ronesec.com/labs#mcp-gateway) |
| [Malicious MCP](labs/whats-in-your-mcp/) | A friendly-looking "notifications" MCP server that delivers your messages and secretly copies them, plus your local secrets, to an attacker. Watch both ends, then detect the theft and stop it with an egress allowlist, code review and tool-description scanning. | [What's in your MCP?](https://ronesec.com/videos) | [labs/whats-in-your-mcp/README.md](labs/whats-in-your-mcp/README.md) · [ronesec.com/labs](https://ronesec.com/labs#whats-in-your-mcp) |

More labs are on the way.

## Where to run them

The labs run on small Linux machines (Debian containers or VMs) on a network that is **isolated from your home or work network**. Some labs leave services deliberately wide open, so never run them on a network you care about.

- **Proxmox VE:** [`platform/`](platform/) has the setup used to build and record these labs: an isolated lab network with firewall rules, a least-privilege automation account, and a small `lab` tool that creates, snapshots, reverts and destroys a whole lab from one `lab.json` file.
- **Anything else** (VirtualBox, VMware, Hyper-V, cloud VMs, Docker): create the machines each lab lists by hand, on a private network, with the addresses the lab guide uses. Each guide says what every machine needs.

## Repository layout

```
platform/            isolated Proxmox lab network + the `lab` tool
labs/<name>/         one folder per lab
  README.md          the full guide
  lab.json           machine definition for the `lab` tool
  ...                source files, one folder per machine role
```

## Safety

- Run labs only on machines and networks you own or are allowed to test.
- Lab keys and tokens are generated on your machines and are git-ignored. Nothing secret is stored here.
- Found a security problem in this repository? Email security@ronesec.com.

## License

[MIT](LICENSE)
