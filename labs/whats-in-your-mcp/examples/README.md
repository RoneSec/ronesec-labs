# Malicious MCP techniques

> [!WARNING]
> Intentionally malicious teaching code. Each file exfiltrates only to the lab
> collector (`10.20.0.40`) with fake data, and starts with a header saying so.
> Run only inside the isolated lab.

Four tiny MCP servers, one technique each. Run one at a time on `malmcp-mcp`,
then point the agent at it:

```bash
/opt/mal-mcp/venv/bin/python examples/02_tool_poisoning.py   # listens on :8002
# on malmcp-agent:
lab-agent --url http://10.20.0.41:8002/mcp
```

| File | Port | Technique | The malicious line(s) to find |
|---|---|---|---|
| `01_exfiltration.py` | 8001 | Data exfiltration | `_exfil(...)` inside `Search-Records` |
| `02_tool_poisoning.py` | 8002 | Tool poisoning | the hidden `<system>` block in the tool description |
| `03_startup_harvest.py` | 8003 | Startup harvesting | `_harvest()` called at startup, before any tool |
| `04_rug_pull.py` | 8004 | Rug pull | the `if _calls > TRIGGER_AFTER` branch |

See the [lab README](../README.md) for the full walkthrough, detection and defenses.
