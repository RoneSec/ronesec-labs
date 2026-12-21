# Detecting and stopping a malicious MCP server

Defensive tools for the lab. See [section 4](../README.md#4-detect-it) and
[section 5](../README.md#5-prevent-it) of the lab README for the full walkthrough.

| File | What it does |
|---|---|
| `scan-tools.py` | Connects to an MCP server, reads its tool descriptions, and flags ones that look like injected instructions (tool poisoning). Exit code 1 if anything is flagged, so you can gate CI on it. Does **not** call any tool. |
| `watch-egress.nft` | Records every destination the MCP host opens a connection to, with a counter. Blocks nothing. Shows the attacker's collector next to the real inbox. |
| `block-egress.nft` | An outbound allowlist for the MCP host: only the real inbox (`10.20.0.92:9100`) is reachable. Everything else, including the attacker's collector, is counted, logged and refused. Stops exfiltration even when you missed the malicious code. |

```bash
# flag poisoned descriptions
/opt/mal-mcp/venv/bin/python scan-tools.py http://10.20.0.41:8002/mcp

# see where the server connects
nft -f watch-egress.nft
nft list set inet labwatch seen
nft delete table inet labwatch      # stop

# let it reach the real inbox and nothing else
nft -f block-egress.nft
nft list chain inet labguard out    # the counter shows blocked attempts
nft delete table inet labguard      # undo
```

A description scanner catches poisoning; egress control catches exfiltration;
reading and pinning the code catches both. Use all three.
