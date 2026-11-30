# HN Freelance & Remote Radar

HN Freelance & Remote Radar extracts structured remote, freelance, and contract engineering opportunities from Hacker News using the official Firebase API (`https://hacker-news.firebaseio.com/v0/`). It scans the latest `Ask HN: Who is hiring?` thread, the latest `Ask HN: Freelancer? Seeking freelancer?` thread, and live `jobstories` postings, then normalizes contact emails (including `[at]` / `[dot]` obfuscations), external application URLs, tech-stack tags, and remote-work status into clean JSON records.

## Why B2B Teams Use HN Freelance & Remote Radar (Pay-per-Event Pricing)

Software agencies, technical recruiters, boutique consultancies, and outbound automation teams often spend hours manually parsing monthly Hacker News threads or paying flat SaaS subscriptions for generic job boards. This Actor is built for **Pay-per-Event (PPE)** billing on Apify:

- **Pay only for qualified opportunities:** You are billed per structured item pushed to your dataset—zero charge for skipped threads, dead comments, or non-matching posts.
- **Direct contact extraction:** Automatically decodes obfuscated HN contact emails (`name [at] company [dot] com`, `mailto:` links) and full un-truncated `<a href>` application URLs ready for CRM or outbound enrichment.
- **Pre-filtered before billing:** Apply `keywords` and `remoteOnly` server-side so only relevant stacks and remote-friendly roles count toward your dataset events.
- **Low-overhead API pipeline:** Queries Hacker News Firebase JSON endpoints directly with concurrent batching—no headless browser overhead or proxy burn.

### Suggested B2B Pay-per-Event Economics

| Event | Trigger | Typical B2B Workflow |
| --- | --- | --- |
| Actor run start | Once per scheduled or on-demand run | Monthly/daily monitoring of HN hiring and freelancer threads |
| Dataset item delivered | Each opportunity matching `keywords`, `remoteOnly`, and `maxItems` | Syncing structured leads into HubSpot, Clay, Airtable, or Slack |

## Data Sources

1. **`Ask HN: Who is hiring?`** — Latest monthly hiring thread discovered via `user/whoishiring.json`, scanning top-level company postings.
2. **`Ask HN: Freelancer? Seeking freelancer?`** — Latest freelancer/contractor thread discovered via `user/whoishiring.json`, capturing both `SEEKING FREELANCER` clients and `SEEKING WORK` specialists.
3. **`jobstories`** — Active Y Combinator and HN job board stories via `jobstories.json`.

## Input Parameters

| Field | Type | Default | Description |
| --- | --- | --- | --- |
| `keywords` | `string[]` | `["python", "automation", "ai"]` | Keywords matched against opportunity titles, body text, and URLs. |
| `remoteOnly` | `boolean` | `false` | When `true`, returns only opportunities with explicit remote/distributed indicators. |
| `maxItems` | `integer` | `50` | Maximum number of structured opportunities returned (`1–500`). |

## Output Schema

Each dataset item contains:

- `id` (`string`): Unique item identifier (`hn:<item_id>`).
- `source` (`string`): Source feed (`hn_who_is_hiring`, `hn_freelancer`, or `hn_jobstories`).
- `title` (`string`): Story title or extracted header line.
- `author` (`string`): Hacker News author username.
- `email` (`string | null`): Extracted or de-obfuscated contact email, if present.
- `urls` (`string[]`): Deduplicated external links (including full `href` targets and story URL).
- `tech_stack` (`string[]`): Canonical technologies detected (e.g., `Python`, `TypeScript`, `Docker`, `AWS`, `AI`).
- `remote` (`boolean`): Whether the posting indicates remote availability.
- `text_snippet` (`string`): Cleaned plain-text summary (up to 240 characters).
- `hn_url` (`string`): Direct Hacker News item URL.
- `created_utc` (`string`): UTC timestamp (`YYYY-MM-DD HH:MM UTC`).

### Example Output Item

```json
{
  "id": "hn:50342723",
  "source": "hn_who_is_hiring",
  "title": "Acme Automation | Senior Python Engineer | REMOTE | Contract or Full-Time",
  "author": "acme_hiring",
  "email": "jobs@acme-automation.dev",
  "urls": [
    "https://acme-automation.dev/careers/python-ai"
  ],
  "tech_stack": [
    "Python",
    "FastAPI",
    "Docker",
    "AI"
  ],
  "remote": true,
  "text_snippet": "Acme Automation | Senior Python Engineer | REMOTE | Contract or Full-Time Building AI workflow automation pipelines in Python and FastAPI. Reach out at jobs [at] acme-automation [dot] dev.",
  "hn_url": "https://news.ycombinator.com/item?id=50342723",
  "created_utc": "2026-11-01 16:05 UTC"
}
```

## Running Locally (Standalone Mode)

When the `apify` package is not installed or CLI flags are provided, `src/main.py` runs locally, prints JSON to stdout, and writes `output/opportunities.json`:

```bash
python src/main.py --keywords python automation ai --max-items 10
```

Add `--remote-only` to restrict results to remote opportunities:

```bash
python src/main.py --keywords python automation ai --remote-only --max-items 10
```

## Running Tests

```bash
python -m unittest discover -s tests -v
```
