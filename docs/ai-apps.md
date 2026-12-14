# Using it with AI apps and APIs

Checked against each vendor's documentation on 14 December 2026. Menus and file locations move; if one of these is
wrong, please [open an issue](https://github.com/constructelligence-lab/construction-mcp/issues).

## Apps on your computer

The app starts the server itself and your files stay on your machine, apart from what a tool returns to the model.
Ask the server for the exact lines, with full paths filled in:

```bash
python3 server.py --connect --folder /path/to/your/job              # every app below
python3 server.py --connect codex --folder /path/to/your/job        # one app
```

`--connect` only prints. It takes `claude-desktop`, `claude-code`, `codex`, `gemini`, `vscode` or `cursor`, and
`--edition max` and `--company` carry through. The lines have not been run in every one of these apps.

| App | Where it goes |
| --- | --- |
| Claude Desktop | The `.mcpb` file from the latest release, or `claude_desktop_config.json` |
| Claude Code | `claude mcp add` |
| OpenAI Codex | `codex mcp add` (writes `~/.codex/config.toml`) |
| Gemini CLI | `~/.gemini/settings.json` |
| VS Code | `~/.copilot/mcp-config.json`, or `.vscode/mcp.json` in older setups |
| Cursor | `~/.cursor/mcp.json` |

## Calling it from an API

The API provider connects to your server, so it has to be at a public `https://` address
([hosting](../README.md#more)). Whatever a tool returns goes to that provider. Set a token, and think before
putting project files on a server the internet can reach: the calculators and reference tools need none.

### Claude API

```python
import os

import anthropic

client = anthropic.Anthropic()  # after `ant auth login`, or with ANTHROPIC_API_KEY set
response = client.beta.messages.create(
    model="claude-opus-5-5",
    max_tokens=16000,
    betas=["mcp-client-2025-11-20", "server-side-fallback-2026-07-01"],
    fallbacks="default",
    mcp_servers=[{
        "type": "url",
        "url": os.environ["CONSTRUCTION_MCP_URL"],  # https://your-host.example/mcp
        "name": "construction",
        "authorization_token": os.environ["CONSTRUCTION_MCP_TOKEN"],
    }],
    tools=[{"type": "mcp_toolset", "mcp_server_name": "construction"}],
    messages=[{"role": "user", "content": "How many cubic yards in a 40 ft by 30 ft slab, 6 in thick, with waste?"}],
)
if response.stop_reason == "refusal":
    print("The request was declined.")
print("".join(block.text for block in response.content if block.type == "text"))
```

### OpenAI Responses API

```python
import os

from openai import OpenAI

client = OpenAI()
response = client.responses.create(
    model=os.environ["OPENAI_MODEL"],
    input="How many cubic yards in a 40 ft by 30 ft slab, 6 in thick, with waste?",
    tools=[{
        "type": "mcp",
        "server_label": "construction",
        "server_url": os.environ["CONSTRUCTION_MCP_URL"],
        "authorization": os.environ["CONSTRUCTION_MCP_TOKEN"],
        "require_approval": "never",  # tool results reach OpenAI without asking; leave this out to approve each call
    }],
)
print(response.output_text)
```

## ChatGPT

ChatGPT takes a server by web address and signs in with OAuth or not at all; it has no box for a token. This server
has no OAuth, so ChatGPT can use a public copy with no folder (calculators and reference data) but should not be
given your files that way. OpenAI also describes a tunnel option for local servers, which we have not tried.

## Protocol versions

The server answers both generations of MCP: `initialize` for clients on `2025-11-25` and earlier, and
`server/discover` with per-request details for `2026-07-28`. Tested with the official TypeScript client 2.5.0 in
both, over stdio and HTTP.
