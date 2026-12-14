# Make it yours

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/company-dark.svg">
  <img src="../assets/company-light.svg" alt="Write rules, prompts and tables, add APIs and tools in Max, build one installer, and your team double-clicks it." width="100%">
</picture>

Two ways to change what the server does. Start with the first: you keep getting updates.

## 1. A company kit (no fork)

A kit is one folder of your own. Copy [`company-kit-example/`](../company-kit-example/), edit it, and point the
server at it:

```bash
construction-mcp --edition max --folder ~/jobs/tower --company ~/acme-kit
```

(or set `CONSTRUCTION_MCP_COMPANY`).

| File | What it changes | Editions |
| --- | --- | --- |
| `company.json` | Your name, house rules the assistant follows, tools to switch off | both |
| `prompts.json` | Your own slash-command workflows; `{name}` in the text is filled from the arguments | both |
| `company-data/*.csv` | Your waste factors, cost codes and other tables. Same file names and columns as [`construction_mcp/data/`](../construction_mcp/data/) | both |
| `connections.json` | Your own APIs, or changes to the built-in connections | Max |
| `tools/*.py` | Your own tools in Python. One with the same name as a built-in tool replaces it | Max |

Delete anything you don't need. A project's own `company-data/` still wins over the kit's.

**Give it to your staff as one file.** This packs the kit into the Claude Desktop installer:

```bash
python3 scripts/build_bundles.py --company ~/acme-kit
```

They double-click it, pick a project folder and enter their own keys. Passwords and keys are never in the kit.

### Rules for a kit

- Treat it like a program. Its tools run with your rights, so use only a kit you or your firm wrote or reviewed.
- Keep it outside your project folders. The server refuses a kit inside one.
- Keep secrets out. `connections.json` holds the *names* of environment variables, and a file with a key written
  into its sign-in settings is refused.

## Connecting your own API

Any API that answers `GET` with JSON can be added without code.

```json
{
  "field_app": {
    "title": "Our field app",
    "base_url": "https://api.example.com/v1",
    "auth": {"type": "header", "header": "X-API-Key", "token_env": "FIELD_APP_KEY"},
    "paging": {"type": "page", "param": "page", "size_param": "per_page", "size": 100},
    "items": "data",
    "resources": {
      "timesheets": {"path": "/jobs/{job_id}/timesheets"}
    },
    "download": "/documents/{document_id}/file",
    "paths": ["/jobs"]
  }
}
```

| Setting | Meaning |
| --- | --- |
| `base_url` | Where the API lives. HTTPS (plain HTTP only for `localhost`). `${VARIABLE}` is filled from the environment |
| `auth.type` | `none`, `bearer` (`token_env`), `header` (`header`, `token_env`), `query` (`param`, `token_env`), `basic` (`user_env`, `password_env`), or `oauth2` (`token_url`, `client_id_env`, `client_secret_env`, and `grant`: `client_credentials` or `refresh_token` with `refresh_token_env`) |
| `resources` | Named lists. `{name}` in a path or query is a value the assistant supplies. Each can set its own `items`, `paging`, `query` and `defaults` |
| `items` | Where the list sits in the reply, e.g. `data` or `result.rows`. Leave out if the reply is the list |
| `paging.type` | `page`, `offset`, `cursor` (`next` = where the next cursor is) or `next_url` |
| `download` | Path that returns a file, to save into the project folder |
| `paths` | Path beginnings the assistant may read directly with `api_get`. Leave out to allow none |

Use a read-only key. The server only sends `GET`, but the key should not be able to do more either.

Services that need `POST` to read (Dropbox, GraphQL APIs such as monday.com) don't fit a JSON definition: write a
tool in `tools/` for them.

## 2. Fork it

MIT licence: use it, change it, ship it. The code is plain Python with no framework and no build step.

| To change | Look in |
| --- | --- |
| A tool | the matching file in `construction_mcp/` (`money.py`, `documents.py`, ...). Each has `TOOLS` and `HANDLERS` |
| Which files are in which edition | `construction_mcp/catalog.py` |
| What the assistant is told | `construction_mcp/protocol.py` |
| Built-in connections | `construction_mcp/presets.json` |
| The installers | `scripts/build_bundles.py` |

Run `python3 -m unittest discover -s tests` after a change. To pick up later improvements, merge from the original
repository; keeping your changes in a kit makes that painless.
