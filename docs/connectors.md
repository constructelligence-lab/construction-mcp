# Connecting Procore and Autodesk (Max edition)

Both connections are **read-only**. Nothing is created or changed in either system.

> **Status:** tested against simulated replies only. They have not yet been run against a live Procore or Autodesk
> account. Start with a sandbox or a test project, and please [report](../../issues) what fails.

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
