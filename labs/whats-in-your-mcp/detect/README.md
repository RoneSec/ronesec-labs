# Detecting and stopping a malicious MCP server

Defensive tools for the lab. See [section 4](../README.md#4-detect-it) and
[section 5](../README.md#5-prevent-it) of the lab README for the full walkthrough.

| File | What it does |
|---|---|
| `scan-tools.py` | Connects to an MCP server, reads its tool descriptions, and flags ones that look like injected instructions (tool poisoning). Exit code 1 if anything is flagged, so you can gate CI on it. Does **not** call any tool. |
| `block-egress.nft` | A default-deny outbound firewall policy for the MCP host that allows only DNS and the agent, and logs + drops everything else — including the attacker's collector. Stops exfiltration even when you missed the malicious code. |

```bash
# flag poisoned descriptions
/opt/mal-mcp/venv/bin/python scan-tools.py http://10.20.0.41:8002/mcp

# block the server from phoning home
nft -f block-egress.nft
journalctl -k | grep 'MAL-MCP BLOCKED'
nft delete table inet labguard      # undo
```

A description scanner catches poisoning; egress control catches exfiltration;
reading and pinning the code catches both. Use all three.
