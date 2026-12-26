# For IT and security teams

What the server can reach, how to limit it, and how to see what it did.

## Policy file

One JSON file, in a place only administrators can write:

| System | Path |
| --- | --- |
| Windows | `C:\ProgramData\construction-mcp\policy.json` |
| macOS | `/Library/Application Support/construction-mcp/policy.json` |
| Linux | `/etc/construction-mcp/policy.json` |

Push it with the tool you already use (Intune, Jamf, Group Policy, Ansible). When it exists, it is the only policy:
a user's `--policy` or `CONSTRUCTION_MCP_POLICY` is ignored. Without it, those two name a policy file, which is
useful for trying one out but is not enforcement. A file that cannot be read, or has a setting the server does not
know, stops the server from starting.

Start from [`policy.example.json`](policy.example.json).

| Setting | Effect |
| --- | --- |
| `allow_max_edition` | `false` runs every install read-only with no network, including the Max download |
| `allow_company_code` | `false` stops a company kit's Python tools from loading |
| `allowed_folders` | Project folders must be inside one of these. `[]` allows none |
| `blocked_files` | Patterns never listed, opened or written: a file or folder name (`*payroll*`, `HR`) or a few in a row (`legal/*`). Case is ignored |
| `disabled_tools` | Tools removed by name. This hides the tool; to keep data out, use `blocked_files`, because `project_overview` runs checks itself |
| `allowed_connections` | Which of `procore`, `autodesk`, `microsoft365` and other connections may be used. `[]` allows none |
| `redact` | Masked in everything sent to the AI: `email`, `phone`, `ssn`, `ein`, `bank`, `card`. Page images are switched off |
| `audit_log` | File that gets one line per tool call. `{user}` becomes the user name. If it cannot be written, tools do not run |

Ask the assistant "what can this server access?" and the `server_status` tool answers with the policy in force.

## Audit log

Each line records the time, user, computer, AI app, tool, outcome, what was asked for and every file opened. It
never records file contents or credentials.

```bash
python3 server.py --verify-audit ~/construction-mcp-audit/jane.jsonl
```

Each line is chained to the one before by a hash, so a changed or removed line is reported. Someone who can write the
file could rebuild the chain or cut lines off the end, so collect it into your log system if it has to stand up.

## What this does not do

- **It is not a sandbox.** It limits this program as installed. A user who can install software can run another copy
  on another computer. Control which extensions and MCP servers run in the AI app itself:
  - Claude Desktop: the organisation's extension allowlist, and the `isDesktopExtensionEnabled` device policy
    ([Anthropic's guide](https://claude.com/docs/connectors/custom/desktop-extensions-admin)).
  - Claude Code: `managed-mcp.json` and `allowedMcpServers`
    ([Anthropic's guide](https://code.claude.com/docs/en/managed-mcp)).
- **The one-click files are not code-signed**, so a device policy that requires signed extensions will refuse them.
  Check them with their [build record](../SECURITY.md#check-what-you-install) instead.
- **Masking is pattern matching.** It does not find names or addresses.
- **The AI provider** receives what tools return. Your agreement with them covers that part.
