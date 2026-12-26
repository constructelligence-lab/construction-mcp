# construction-mcp: construction MCP server for Claude, Cursor and AI assistants

<!-- mcp-name: io.github.constructelligence-lab/construction-mcp -->

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/hero-dark.svg">
  <img src="assets/hero-light.svg" alt="Ask your project anything. A chat asks what slipped between two schedules; the answer is 10 working days, because excavation finished late and footings grew longer." width="100%">
</picture>

**Ask your AI to check the schedule, the pay app, the bids, the spec and the contract.** Free, open source (MIT),
runs on your computer. The picture above uses the made-up sample project in [`examples/`](examples/).

[**Install**](#install) · [Report](#see-what-your-own-job-folder-says) · [What you can ask](#what-you-can-ask) · [Connections](#connections) · [Security](#security) ·
[Guide](https://constructelligence.co/guides/construction-mcp-server/)

![tools](https://img.shields.io/badge/tools-56-141413) ![prompts](https://img.shields.io/badge/prompts-10-141413) ![offline edition](https://img.shields.io/badge/offline%20edition-no%20network-1b7a52) ![licence](https://img.shields.io/badge/licence-MIT%20%2B%20CC%20BY%204.0-8c8b85)

## See what your own job folder says

One command, no AI account needed. It reads the folder and writes a one-page report you can open in any browser or forward.

```
uvx --from "construction-mcp[plans] @ git+https://github.com/constructelligence-lab/construction-mcp@v0.8.0" \
  construction-mcp --report /path/to/your/job
```

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/report-dark.png">
  <img src="assets/report-light.png" alt="The report for the sample project: 12 things need attention, including 37,000 paid without an unconditional lien waiver, 30,000 billed over the scheduled value and a finish that slipped 10 working days." width="100%">
</picture>

That is the real output for the made-up project in [`examples/`](examples/). Yours may list more, less or nothing:
it recognises spreadsheets by name or column headings, lists what it did not check, and is a screen, not advice.

In chat apps that support [MCP Apps](https://modelcontextprotocol.io/extensions/apps/overview), "What needs my
attention?" shows the same page inside the conversation, with a button on each finding to ask about it.

`--report` writes that one HTML file and never overwrites one. The report contains names, amounts and dates from
your files, so share it as carefully as the files themselves.

## Install

### Claude Desktop (no terminal)

1. Download `construction-mcp-*.mcpb` (Offline) or `construction-mcp-max-*.mcpb` from the
   [latest release](https://github.com/constructelligence-lab/construction-mcp/releases/latest).
2. Double-click it and press **Install**.
3. In its settings, choose your **project folder**.

To check the file is the one built from this repository, see [Check what you install](SECURITY.md#check-what-you-install).

### Claude Code

```
/plugin marketplace add constructelligence-lab/construction-mcp
/plugin install construction@constructelligence
```

Use `construction-max@constructelligence` for Max. Both need [uv](https://docs.astral.sh/uv/).

### Cursor, VS Code and other clients

```json
{
  "mcpServers": {
    "construction": {
      "command": "uvx",
      "args": ["--from", "construction-mcp[plans] @ git+https://github.com/constructelligence-lab/construction-mcp@v0.8.0",
               "construction-mcp", "--folder", "/path/to/your/project"]
    }
  }
}
```

Add `"--edition", "max"` for Max. Without uv: clone the repository and run `python3 server.py --folder /path`
(Python 3.9 or later; everything except PDF reading works with nothing installed).

### Codex, Gemini CLI and the APIs

```bash
python3 server.py --connect --folder /path/to/your/job
```

prints the exact lines for each app, with full paths, and changes nothing. [Using it with AI apps and
APIs](docs/ai-apps.md) also covers the Claude and OpenAI APIs, and ChatGPT.

## Try it

Point the project folder at [`examples/`](examples/) and ask:

> What needs my attention?

One answer across everything: the slipped finish, two pay application errors, overdue RFIs, expired insurance,
missing waivers and a 5-day notice clause.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/answers-dark.svg">
  <img src="assets/answers-light.svg" alt="Six sample answers: two pay application errors, Apex cheapest after leveling, 5 days to give notice, an expired insurance policy, 3 overdue RFIs and 5 concrete submittals." width="100%">
</picture>

## What you can ask

| You say | You get |
| --- | --- |
| "Is this schedule any good?" (P6 `.xer` or MS Project XML) | DCMA 14-point check, driving path, bad statusing |
| "What slipped since last month, and why?" | Days the finish moved and the activities that drove it |
| "Did the sub overbill?" (Excel pay apps) | Arithmetic errors, previous amounts that don't carry forward, lines over value |
| "Who's actually cheapest?" | Bids leveled, with every exclusion and gap |
| "What do I have to submit?" (specs) | A submittal register with section, paragraph and page |
| "What do I lose if I miss it?" (contract) | Notice periods quoted by clause, dated from the event |
| "What changed in this drawing set?" | Sheets added and removed, notes changed, a red and blue overlay |
| "Who's sitting on our RFIs?" | Overdue items and days late by person |
| "Whose insurance has lapsed? Who owes a lien waiver?" | Expired and expiring cover, payments with no waiver |
| "What change orders are still pending? Which cost codes are over?" | Pending exposure with ages, over-budget lines, cost with no budget |
| "How much do I order?" | Quantities, truck loads and bags, imperial or metric, with the working shown |

## For companies

IT can set one [policy file](docs/for-it.md) that users cannot loosen: which folders and files may be opened, whether
it may use the network, which tools and connections run, what personal details are masked, and a tamper-evident audit
log of every call. [The guide for IT and security teams](docs/for-it.md).

## Two editions

| | **Offline** | **Max** |
| --- | --- | --- |
| Tools | 56 | 69 |
| Reads the folders you pick | Yes | Yes |
| Network | No network code in the download | Reads from the services you connect |
| Files | Creates none | Creates new Word, Excel and XER files, never overwrites |
| Your own APIs and tools | No | Yes |

Start with Offline. Move to Max when you want it to produce files or read your project system.

## How it connects

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/connect-dark.svg">
  <img src="assets/connect-light.svg" alt="Your AI app, such as Claude Desktop, Claude Code, Cursor or VS Code, talks to construction-mcp on your computer, which reads your project folder. In Max it also reads Procore, Autodesk, drives, trackers and your own APIs. ChatGPT cannot run a local server." width="100%">
</picture>

Your question and whatever a tool returns go to the AI model your app uses. The Offline server itself sends nothing.
ChatGPT connects to a web address and cannot send a token: [hosted](#more), it could use the calculators and
reference tools, but should not be given your files. [Details](docs/ai-apps.md#chatgpt).

## Tools

<details>
<summary>All 69 tools, by job</summary>

### Start here

| Tool | What it does |
| --- | --- |
| `server_status` | What this server may do: edition, folders, network, and any company policy. |
| `project_overview` | "What needs my attention?" Checks every schedule, pay application, RFI or submittal log, insurance and waiver register, change order log, job cost report and contract it recognises in the folder, worst first, and says what it did not check. |

### Schedules

| Tool | What it does |
| --- | --- |
| `schedule_check` | Open a P6 .xer or MS Project .xml and assess it: DCMA 14-point check, driving path, lowest float, forecast finish, and whether the update was statused properly (out-of-sequence progress, bad dates). |
| `schedule_compare` | What changed between two versions: how far the finish moved, likely drivers, slipped activities, float erosion, critical path changes, added and removed activities, and edits to logic, durations, constraints and actual dates. |
| `schedule_trend` | Finish date, completion, critical and negative-float counts across a series of updates, ordered by data date. |
| `schedule_activities` | Search activities by words, status or date window (for a lookahead), with dates, float, predecessors and successors. |
| `schedule_costs` | Budget, earned value, actual cost, CPI and estimate at completion from a cost-loaded schedule, by WBS. |
| `schedule_resources` | Who and what is needed when, from a resource-loaded schedule: budget, actual and remaining hours (or material units) per resource, by month or week, with average and peak numbers on site. |
| `critical_path` | Run a critical path method forward and backward pass over a list of activities with durations and predecessors (FS, SS, FF or SF, with lags). |

### Pay applications, bids and cost

| Tool | What it does |
| --- | --- |
| `pay_app_check_file` | Read a pay application spreadsheet, recompute every line and total, and report arithmetic errors, over-billed lines and the payment due. |
| `pay_app_compare` | This month against last month: previous amounts that do not carry forward, changed or new or removed lines, over-billing, and what was billed most. |
| `bid_collect` | Read every sub quote in a folder (PDF, Word, .eml or Outlook .msg email with attachments, Excel, text) and pull out totals, line prices, alternates, inclusions, exclusions, qualifications and risky terms, ready for bid_level. |
| `bid_level` | Compare subcontractor quotes on the same scope list: fill excluded or unstated items with a plug, rank on leveled totals, and flag gaps and outliers. |
| `change_order_log_check` | From a change order or PCO log: approved, pending and declined totals, days requested, the oldest pending items and numbers used twice. |
| `job_cost_check` | From a job cost or budget report: lines over budget by forecast, committed or actual cost, cost with no budget, and spending ahead of progress. |
| `pay_application` | Check or build a progress payment from schedule of values lines: completed and stored to date, percent complete, balance to finish and retainage per line, and the summary (total earned less retainage, less previous certificates, current payment due, balance to finish including retainage). |
| `change_order_markup` | Price a change order from direct costs (labor, material, equipment, subcontract) by applying labor burden, overhead, profit, subcontract markup, bond and insurance in a stated order, so the total is reproducible. |
| `earned_value` | From budget at completion, earned value and actual cost (and optionally planned value), compute cost and schedule variance, CPI, SPI, two estimates at completion, ETC, VAC and TCPI, with warnings when the numbers are not yet meaningful. |
| `retainage` | Retainage held, released and outstanding on work billed to date, and optionally the amount due this application after previous payments. |
| `markup_margin` | From a cost and either a markup percent or a margin percent, compute the price, the profit and the other percentage. |

### Specs, contracts and drawings

| Tool | What it does |
| --- | --- |
| `list_files` | The folders the user opened to this server and the files in them. |
| `read_document` | Text of a PDF, Word, Excel, CSV or text file, by page. |
| `search_documents` | Find words across specs, contracts, minutes and logs in the project folder, with file, page and snippet to cite. |
| `submittal_register` | Extract every submittal requirement from CSI-format spec files, with section, paragraph, type, quoted requirement and page. |
| `contract_notices` | Find every clause with a time period (notices, claims, changes, payment, defects, termination), quoted with clause number and page, flagging those that can waive rights. |
| `deadline_date` | The date N calendar or working days after an event, skipping your holidays, with the day to send by. |
| `drawing_compare` | Which sheets were added or removed between two sets, and what text and notes changed on each sheet, matched by sheet number. |
| `drawing_overlay` | An image of one sheet with removed linework in red and added in blue, so you can see what moved. |
| `plan_quantities` | Written quantities (LF, SF, CY, EA and metric) in a drawing PDF's text, with page and context, and a sheet index. |
| `pdf_markups` | Markups and takeoff measurements saved in a PDF by Bluebeam Revu or Acrobat, totalled by subject. |
| `view_page` | Render one PDF page, or a cropped part of it, as an image you can see: drawings, scans, details and title blocks. |

### Logs and compliance

| Tool | What it does |
| --- | --- |
| `log_aging` | Who is late and by how long, from an RFI or submittal log export or from Procore or Autodesk records: overdue items, totals per responsible person, age bands and average turnaround. |
| `compliance_expiry` | Expired and soon-to-expire insurance, from a vendor register (an 'expiry' column, or one per policy) or from certificate PDFs. |
| `lien_waiver_check` | From a payment and waiver register: payments made without a waiver or with only a conditional one, and amounts at risk by vendor. |

### Takeoff

| Tool | What it does |
| --- | --- |
| `concrete_volume` | Neat and order volume of concrete for rectangular slabs, footings or walls, in cubic feet and cubic yards. |
| `concrete_order` | Truck loads, the size of the last load, and bag count for a concrete volume (CY or m3). |
| `rebar_weight` | Weight of US reinforcing bars (#3 to #11) from bar size, length and count, in pounds and tons, with the planning waste range. |
| `rebar_grid` | Bars each way, laps, total length, weight and stock bars for a slab mat. |
| `masonry_units` | Number of 8x8x16 CMU or modular brick for a single-wythe wall area, less openings, with the planning waste range. |
| `asphalt_tonnage` | Tons of hot-mix asphalt for a paved area and compacted thickness, with the planning waste range. |
| `earthwork_volume` | Convert a bank (in-place) volume of soil to loose (hauled) and compacted volumes, as ranges, for common earth, sand and gravel, clay, silty clay, blasted rock, topsoil or crushed stone. |
| `aggregate_order` | Volume, tons and truck loads for gravel, crushed stone, sand, topsoil or fill, from a volume or an area and depth (SF and inches, or m2 and mm). |
| `roofing` | Slope factor, roof area, squares, bundles and underlayment from plan area and pitch. |
| `board_feet` | Board feet, and cost if priced, for a lumber list. |
| `fence` | Posts, rails, pickets and post-hole concrete for a fence run. |
| `metric_quantities` | Metric takeoff for concrete (m, mm), rebar (mm diameter), blockwork or brickwork (UK/Irish unit sizes) and asphalt. |
| `convert_units` | Convert between common construction units: LF/FT/M, SF/SY/SQ/ACRE/M2, CF/CY/M3/GAL, LB/TON/TONNE, PSI/FT_HEAD, PSF/KSF, PCF/KG_M3, KWH/BTU, HP/W, TON_REFRIG/BTU_HR. Refuses conversions that need more information, such as LF to SF. |

### Reference

| Tool | What it does |
| --- | --- |
| `lookup_cost_code` | Search a starter construction cost code list (about 140 codes, mapped to CSI divisions) by scope words or by division. |
| `define_term` | Look up a construction term or abbreviation (e.g. 'retainage', 'RFI', 'AHJ') in a glossary of contract, cost control, field, safety and finance terms. |
| `waste_factor` | Planning waste range (low and high percent) for a construction material, with its basis and the drivers that push it up or down. |
| `pay_unit` | The typical pay unit and measurement basis for a scope item (for example bulk excavation is paid by the CY, bank measure), with what is usually excluded. |
| `trade_sequence` | A typical commercial building sequence: each step's trade, activity, usual predecessor, what drives its duration, and the constraint that usually delays it. |
| `metric_formula` | The formula, inputs, interpretation and caveats for a cost or schedule metric: CPI, SPI, EAC, TCPI, over/under billing, DSO, float consumed and others. |

### Project records

| Tool | What it does |
| --- | --- |
| `schema_describe` | The construction schema's entities (project, RFI, submittal, change event, change order, commitment, budget line, cost line, billing, schedule activity, daily log, observation, punch item, asset and more), or one entity's fields, allowed values and the links that point at it. |
| `records_validate` | Check construction project records against the schema: required fields, types, allowed values, duplicate ids, broken or cross-project links, provenance (a value read from a document or by a model must carry a confidence), classification codes and date order. |
| `records_trace` | Follow the links from one record in both directions: from an RFI to the spec sections it cites, the submittals and assets on them, the change events the answer raised, the change orders that priced them and the costs and pay applications behind those. |

### Max edition only

| Tool | What it does |
| --- | --- |
| `schedule_update_xer` | Copy a .xer with actual dates, percent complete and remaining durations filled in for named activities. |
| `pay_app_fill_template` | Make next month's application inside the user's own Excel layout: roll this period into previous, enter new progress by line, set header cells. |
| `pay_app_next_month` | Write a new .xlsx continuation sheet with this month rolled into 'previous', live formulas, and an empty 'This period' column. |
| `save_document` | Write a new .docx in the project folder: daily report, RFI, notice letter, meeting minutes, schedule narrative. |
| `save_spreadsheet` | Write a new .xlsx in the project folder: submittal register, bid leveling sheet, takeoff, action log. |
| `connection_status` | Which services are set up, and what each can list. |
| `api_list` | Records from any other connected service or your own API, optionally saved as a new CSV. |
| `api_get` | GET another path of a connected service, within the paths it allows. |
| `api_download` | Fetch a file from a connected drive into the project folder as a new file. |
| `procore_list` | Read records from Procore: companies, projects, rfis, submittals, change_events, prime_change_orders, commitment_change_orders, subcontracts, requisitions, payment_applications, direct_costs, punch_items, observations, meetings, manpower_logs, work_logs, drawing_revisions, schedule_tasks. |
| `procore_get` | GET any other Procore REST path, for example one record's detail. |
| `autodesk_list` | Read records from Autodesk Construction Cloud / Forma: hubs, projects, issues, rfis, submittals, forms, budgets, contracts, folders, folder_contents. |
| `autodesk_get` | GET any other Autodesk Platform Services path under /construction, /cost, /project or /data. |

</details>

<details>
<summary>Prompts your app offers as slash commands</summary>

Ready-made workflows that clients offer as slash commands.

| Prompt | What it does |
| --- | --- |
| `draft_rfi` | Turn a field question or document conflict into a clear, single-issue request for information. |
| `check_pay_application` | Check a progress payment: totals, retainage, over-billed lines, front-loading and backup for stored materials. |
| `review_change_order` | Recompute a change order's markups, check them against the contract, and list what is missing. |
| `schedule_review` | Find the critical path, near-critical work and logic problems in a list of activities. |
| `quantity_takeoff` | Turn a described scope into quantities with waste and pay units, using the calculators. |
| `schedule_update_review` | One-page review of a P6 or MS Project update: what slipped, why, and what to ask. |
| `level_bids` | Compare subcontractor quotes, fill the gaps and rank them fairly. |
| `build_submittal_register` | Every submittal in the spec, with section, paragraph and page. |
| `contract_deadlines` | Notice periods and time bars, quoted from the contract. |
| `daily_report` | Turn rough site notes into a clean daily report without inventing anything. |

The datasets and record schema are also exposed as read-only MCP resources.

</details>

## Your own numbers

Put your tables in `company-data/` inside the project folder, with the same file names and columns as
[`construction_mcp/data/`](construction_mcp/data/) (for example `waste-factors.csv` or `cost-codes.csv`). They replace
the built-in ones, and results say so.

## Connections

Max edition, all read-only:

- **Project systems:** Procore, Autodesk Construction Cloud / Forma
- **Files:** SharePoint and OneDrive for Business, Google Drive, Box
- **Trackers and photos:** Smartsheet, Jira, Asana, CompanyCam
- **Anything else:** [your own API](docs/make-it-yours.md#connecting-your-own-api), described in a JSON file

Set one up with [docs/connectors.md](docs/connectors.md), then run `python3 server.py --check` to see what works.
Every address has been checked on the real service and the code against a server that misbehaves on purpose,
**but none has yet been signed in to a live account**.

## Make it yours

Point `--company` at a folder of your own to add house rules, your prompts, your tables, your APIs and your own
tools, without forking. You can pack it into the one-click installer for your staff. Start from
[`company-kit-example/`](company-kit-example/) and read [docs/make-it-yours.md](docs/make-it-yours.md). Or fork it:
MIT, plain Python, no framework.

## Security

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="assets/privacy-dark.svg">
  <img src="assets/privacy-light.svg" alt="Your files stay on your computer; your question and tool results go to your AI model; in Max only, read requests go to services you connect." width="100%">
</picture>

The offline edition never loads network code. File access is limited to folders you choose. See
[SECURITY.md](SECURITY.md) for every protection and its limits.

## What it does not do

- **No advice.** Not legal, engineering or cost advice. Factors and densities are planning values.
- **No forensic delay analysis** and no resource levelling (`schedule_resources` shows the loading as scheduled). Scheduling results are a screen, not a verdict.
- **No measuring from drawings.** It reads written quantities and saved markups, and lets the assistant look at pages.
  For scale takeoff see [open-takeoff](https://github.com/constructelligence-lab/open-takeoff); for change order
  tracking, [OpenChangeOrder](https://github.com/constructelligence-lab/openchangeorder).
- **No `.mpp` or OCR.** Save as MS Project XML.
- **No writing to Procore, Autodesk or any connected service.**

## More

<details>
<summary>Host it online</summary>

The same server speaks MCP's Streamable HTTP transport, so you can run it once and let everyone connect by URL:
your team, Claude Code with `--transport http`, or claude.ai as a custom connector.

```bash
python3 server.py --http                      # http://127.0.0.1:8000/mcp, this machine only
python3 server.py --http --host 0.0.0.0 --token "$(openssl rand -hex 24)"
```

Or with Docker, which listens on `$PORT` (default 8000):

```bash
docker build -t construction-mcp .
docker run -p 8000:8000 -e CONSTRUCTION_MCP_TOKEN=your-long-random-token construction-mcp
```

Then connect a client:

```bash
claude mcp add --transport http construction-reference https://your-host.example/mcp \
  --header "Authorization: Bearer your-long-random-token"
```

| Option | Environment variable | Default | What it does |
| --- | --- | --- | --- |
| `--http` | `CONSTRUCTION_MCP_HTTP=1` | off (stdio) | Serve HTTP instead of stdio |
| `--host` | `HOST` | `127.0.0.1` | Address to listen on. Use `0.0.0.0` in a container |
| `--port` | `PORT` | `8000` | Port |
| `--path` | `CONSTRUCTION_MCP_PATH` | `/mcp` | Endpoint path |
| `--token` | `CONSTRUCTION_MCP_TOKEN` | none | Require `Authorization: Bearer <token>` |
| `--allowed-origin` | `CONSTRUCTION_MCP_ALLOWED_ORIGINS` (comma-separated) | none | Browser origins allowed to call it |
| `--rate-limit` | `CONSTRUCTION_MCP_RATE_LIMIT` | `120` | Requests per minute per client IP; `0` turns it off |
| `--trust-proxy` | `CONSTRUCTION_MCP_TRUST_PROXY=1` | off | Rate-limit by `X-Forwarded-For`; only behind a proxy you run |

What the HTTP mode does to stay safe when it is reachable:

- **Local by default.** It binds to `127.0.0.1` unless you choose another address, and warns if you expose it with no token.
- **Origin checks.** Browser requests from an origin you haven't allowed get a 403, which blocks DNS rebinding.
  On a local bind, `localhost` pages are allowed so the MCP Inspector works.
- **Limits.** Bodies over 1 MB get a 413, stalled connections time out after 30 seconds, and each client IP has a
  request budget per minute (429 when spent).
- **Stateless.** No sessions and no server-to-client stream, so `GET /mcp` returns 405. Every request stands alone,
  which makes it easy to run behind a load balancer. `GET /health` is a token-free health check.

Use HTTPS in front of it (your platform's load balancer, Caddy or nginx) for anything beyond your own machine. The
token is a shared secret, not per-user sign-in. claude.ai custom connectors expect either no authentication or
OAuth, so to add it there, run it without a token. The tools are read-only and the data is public, so the rate limit is
then the main protection.

Over HTTP, a project folder (`--folder`) or `--edition max` is refused without `--token`.

</details>

<details>
<summary>Protocol</summary>

JSON-RPC 2.0, either over stdio (one message per line) or over Streamable HTTP (stateless, one JSON response per
POST, 202 for notifications). Both generations of MCP are answered: `initialize` for clients on `2025-11-25`,
`2025-06-18`, `2025-03-26` or `2024-11-05`, and `server/discover` with per-request details for `2026-07-28`
(including its `Mcp-Method` and `Mcp-Name` header checks). Tools, resources and prompts are the same in both.
Tool results carry both a JSON text block and `structuredContent`. Input problems come back as tool results with
`isError: true`, so the model can correct its call. Logging goes to stderr.

</details>

<details>
<summary>Where the data comes from</summary>

The reference data is copied from
[construction-data](https://github.com/constructelligence-lab/construction-data), which is where corrections
belong. See [`construction_mcp/data/SOURCE.md`](construction_mcp/data/SOURCE.md). The cost codes use an
independent numbering mapped to CSI division titles only; they are a starting point, not a standard.

The schema and the code that reads it are copied from
[construction-schema](https://github.com/constructelligence-lab/construction-schema); see
[`construction_mcp/cschema/SOURCE.md`](construction_mcp/cschema/SOURCE.md).

</details>

Run the tests with `python3 -m unittest discover -s tests` and build the one-click installers with
`python3 scripts/build_bundles.py`.

<!-- begin:family -->

<!-- begin:family -->
## More from Constructelligence

Open construction resources from the same team, all maintained alongside this one:

| Repository | What it is |
| --- | --- |
| [AI in construction](https://github.com/constructelligence-lab/ai-in-construction) | A practical guide to AI in construction: what works today, what the data has to look like, the risks, and a 90-day plan. |
| [Construction data migration](https://github.com/constructelligence-lab/construction-data-migration) | A guide and toolkit for moving a contractor between systems, and proving nothing was lost. |
| [Construction project records](https://github.com/constructelligence-lab/construction-project-records) | Open schemas, templates and a checker for RFIs, submittals, change events, daily reports and punch lists. |
| [Construction schema](https://github.com/constructelligence-lab/construction-schema) | One record format for construction project data, with provenance, classifications and links, built for AI. |
| [Construction reference data](https://github.com/constructelligence-lab/construction-data) | Cost codes, units, waste factors, pay units, trade sequence, glossary and metric formulas in CSV. |
| [Construction prompts](https://github.com/constructelligence-lab/construction-prompts) | 28 prompts for ChatGPT, Claude and Gemini, from bid go/no-go to notice letters. |
| [Construction agent skills](https://github.com/constructelligence-lab/construction-agent-skills) | 28 installable agent skills for Claude Code and any agent that reads SKILL.md. |
| [Open source construction tools](https://github.com/constructelligence-lab/open-source-construction-tools) | Open source software for BIM, CAD, scheduling and site work, verified against the GitHub API. |
| [Awesome construction takeoff and estimating AI](https://github.com/constructelligence-lab/awesome-construction-takeoff-and-estimating-ai) | 44 verified open source projects for takeoff, estimating and bills of quantities, each with an honest caveat. |
| [Revit MCP server](https://github.com/constructelligence-lab/revit-mcp) | Connect Autodesk Revit to Claude, Cursor and any MCP client: read the model, render photoreal pictures with Blender, export PDF/IFC/glTF. Read-only until you allow writes. |
| [bim2data](https://github.com/constructelligence-lab/bim2data) | Convert IFC, DXF and DWG to Excel, CSV, JSON, SQLite and GLB, with quantity take-off, cost estimates, data-quality and IDS checks, model diff and an MCP server. MIT. |

<!-- end:family -->

## Licence

Code: **MIT**. Data and documentation: **CC BY 4.0**. See [`LICENSE`](LICENSE).

## Related on constructelligence.co

- [open models, datasets and tools](https://constructelligence.co/open-source/)
- [construction intelligence, defined](https://constructelligence.co/guides/construction-intelligence/)

---

*Maintained by [Constructelligence](https://constructelligence.co) — building the AI infrastructure for
construction.*
