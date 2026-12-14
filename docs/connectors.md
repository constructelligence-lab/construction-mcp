# Connections (Max edition)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../assets/week-dark.svg">
  <img src="../assets/week-light.svg" alt="A connected morning in Max: fetch the schedule from SharePoint, compare it, chase overdue Procore RFIs, write a summary. Not yet tried against live accounts." width="100%">
</picture>

Every connection is **read-only**: nothing is created or changed in the other system. Files and lists can be saved
into your project folder as new files.

> **Status:** every address has been confirmed to exist on the real service, and the code is tested against a local server
> that behaves like a busy or strict one. **No connection has yet been signed in to a real account.** Start with a sandbox
> or a test project, and please [report](../../issues) what fails.

## Check that it works

With the settings in your environment, this signs in to each service you have set up, reads one thing from it and
says what happened. It changes nothing.

```
python3 server.py --check
```

```
OK      smartsheet     signed in and read sheets
FAILED  microsoft365   HTTP 403 from microsoft365 /v1.0/sites: signed in, but not allowed ...
-       jira           not set up: needs JIRA_EMAIL, JIRA_API_TOKEN, JIRA_SITE
```

In a chat, ask "check my connections". A failure includes the service's own explanation, which usually names the
missing permission.

When a service is busy or rate limits you, requests wait and try again. If a long list fails part way, you get what
was read and are told it is incomplete.

What you connect is sent to the AI assistant you are using. Check that your contracts and company policy allow that.

## Procore

1. In the [Procore developer portal](https://developers.procore.com), create an app that uses a **service account**
   (client credentials).
2. Have a company admin install it and give the service account **read-only** permission on only the tools and
   projects you need.
3. Put the client ID, client secret and company ID in the extension's settings.

| Setting | Environment variable |
| --- | --- |
| Client ID | `PROCORE_CLIENT_ID` |
| Client secret | `PROCORE_CLIENT_SECRET` |
| Company ID | `PROCORE_COMPANY_ID` |
| `production` or `sandbox` | `PROCORE_ENVIRONMENT` |

Try: "Check my Procore connection", then "List open RFIs on project 12345 and how old each one is".

## Autodesk Construction Cloud / Forma

1. Create an app at [Autodesk Platform Services](https://aps.autodesk.com).
2. Have an account admin add its client ID under **Custom Integrations**.
3. Put the client ID and secret in the extension's settings.

| Setting | Environment variable |
| --- | --- |
| Client ID | `APS_CLIENT_ID` |
| Client secret | `APS_CLIENT_SECRET` |
| A signed-in user's token instead (optional) | `APS_ACCESS_TOKEN` |

Some Autodesk modules (forms, for example) answer only to a user's token, not an app's. If a call returns 403,
that is the usual reason. This server does not run the browser sign-in itself.

## What is covered

Procore: companies, projects, RFIs, submittals, change events, prime and commitment change orders, subcontracts,
requisitions, payment applications, direct costs, punch items, observations, meetings, manpower and work logs,
drawing revisions and schedule tasks, plus any other `GET /rest/...` path.

Autodesk: hubs, projects, issues, RFIs, submittals, forms, cost budgets and contracts, folders and files, plus any
other `GET` under `/construction`, `/cost`, `/project` or `/data`.

## Other built-in services

Set these (in the extension's settings or as environment variables). A service stays off until all its values are set.

| Service | Set | Where to get them |
| --- | --- | --- |
| Microsoft 365 (SharePoint, OneDrive for Business) | `MS_TENANT_ID`, `MS_CLIENT_ID`, `MS_CLIENT_SECRET` | An app registration in Microsoft Entra with read permission (`Sites.Read.All` or narrower) and admin consent |
| Google Drive | `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_REFRESH_TOKEN` | A Google Cloud OAuth client and a refresh token with the `drive.readonly` scope |
| Box | `BOX_CLIENT_ID`, `BOX_CLIENT_SECRET`, `BOX_ENTERPRISE_ID` | A Box app using client credentials, authorised by an admin |
| Smartsheet | `SMARTSHEET_TOKEN` | Account settings, API access |
| CompanyCam | `COMPANYCAM_TOKEN` | An access token from your CompanyCam account |
| Asana | `ASANA_TOKEN` | A personal access token |
| Jira Cloud | `JIRA_SITE` (the part before `.atlassian.net`), `JIRA_EMAIL`, `JIRA_API_TOKEN` | An API token from your Atlassian account |

Try: "What is connected?", then "Download the latest schedule from the Tower folder on SharePoint and tell me what
slipped".

Google Docs and Sheets made inside Drive are converted as they download: save them as `.docx`, `.xlsx` or `.pdf`.
For EU or government Smartsheet accounts, copy the `smartsheet` entry into your kit and change `base_url`.

## Your own API

See [Make it yours](make-it-yours.md#connecting-your-own-api).
