# Security

## Reporting a vulnerability

Please do not open a public issue for a security problem. Use a
[private security advisory](https://github.com/constructelligence-lab/construction-mcp/security/advisories/new)
and include what you found, how to reproduce it and what you think the impact is.

We aim to acknowledge reports within a week. This is a small open source project: there is no bug bounty and
no guaranteed fix time, but reports are taken seriously and credited if you wish.

## Check what you install

- **One-click files.** Each release lists SHA-256 checksums in `SHA256SUMS`. From 0.8.0, GitHub also signs a record of
  the commit and workflow that built each file. With the [GitHub CLI](https://cli.github.com):

  ```bash
  gh attestation verify construction-mcp-0.8.0.mcpb --repo constructelligence-lab/construction-mcp
  ```

  They carry a lock file, so the PDF and image libraries install at the exact versions and hashes chosen at release.
- **Plugins and `uvx` commands** name a release tag, so a later change to the repository does not reach you until you
  change the tag. To pin harder, use the commit id in place of the tag.

## What each edition can do

| | Offline (default) | Max |
| --- | --- | --- |
| Open files | only in folders you choose | only in folders you choose |
| Create files | no | new files only, never overwrites or deletes |
| Network | no network code is loaded; not in the bundle | read-only calls to the services you connect |

## Protections

- **Files.** Nothing is readable until you name a folder. Paths are resolved, symlinks included, and must stay
  inside it. Hidden files and folders are never opened. Your whole home folder or drive cannot be chosen.
- **Writing.** New files only. `company-data/`, which can change calculator results, cannot be written, and
  results say when a number came from it.
- **The report.** `--report` is a command you type, not a tool the assistant can call, in either edition. It writes one
  new HTML file and never overwrites. The page holds names, amounts and dates from your files and loads nothing from
  the network. The same page is what MCP Apps clients show for `project_overview`; its only request back to the chat
  is the message sent when you press Explain.
- **Hostile documents.** XML with a DOCTYPE or entities is refused, unpacked size and file size are capped, and
  text written to Excel is stored as text, never as a formula.
- **Connectors.** Fixed hosts over HTTPS, redirects refused, `GET` only apart from sign-in and Autodesk's RFI
  search. Credentials stay out of results, errors and logs.
- **Other APIs.** A connection fixes its own host, over HTTPS. The assistant supplies ids, never addresses, and may
  read other paths only where the connection allows. `GET` only apart from sign-in. A download follows a redirect
  over HTTPS with no credentials attached.
- **Company kits.** A kit's tools are Python that runs with your rights, and its connections can send the values you
  set to the hosts it names. Use only one your firm wrote or reviewed. A kit inside a project folder is refused, and
  secrets written into a kit's sign-in settings are refused.
- **HTTP mode.** Binds to this machine by default; origin checks, size and rate limits. Serving project folders, a
  company kit or the max edition requires a token.
- **Audit.** Each tool call is logged to stderr with the file it touched, never its contents.
- **Company policy.** An administrator's [policy file](docs/for-it.md) can block files, limit folders, force the
  offline edition, switch off tools and connections, mask personal details and require a hash-chained audit log.
- **Tested.** `tests/test_tools.py` tries the escapes above. CI actions are pinned to commits, and
  CodeQL scans the code on every change and weekly.

## Limits you should know

- **Prompt injection.** A PDF, spreadsheet or Procore record can contain text written to steer an AI. The server
  tells the assistant to treat it as data, but cannot guarantee it will. Keep your client's tool approval on,
  especially in Max, and open documents from strangers in a folder of their own.
- **Your AI provider.** The offline edition sends nothing anywhere itself, but what a tool returns goes into your
  conversation with whichever AI assistant you use.
- **Shared HTTP server.** Everyone with the token sees the same folders and the same connected services.
  It is not per-user sign-in. Put it behind HTTPS.
- **Dependencies.** PDF reading uses `pypdf`, `pypdfium2` and `Pillow`, which parse untrusted files. Keep up to date.
