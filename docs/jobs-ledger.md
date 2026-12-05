# QuotaBoard jobs ledger

QuotaBoard keeps this ledger locally at `~/.config/quotaboard/jobs.json` (mode `0600`). A `run_id` is the immutable identity for one attempt. Events carry that same ID, so CLI, MCP, browser, and Multica adapters can write/import into one job. The server's browser mutations use the existing per-page token and loopback host check; the local CLI writes the same file with an OS file lock and atomic replacement.

## Add a run

```sh
python3 quotaboard.py jobs start \
  --job-id EP002 \
  --project early-learning \
  --workflow children-short-video \
  --name 'First motion test'
```

The command prints JSON with a UUID `run_id`. Pass that ID to the local process that performs the work and include it on each event. The CLI does not launch providers or perform paid work.

## Import events

```sh
python3 quotaboard.py jobs import examples/ep001-workflow.jsonl
python3 quotaboard.py jobs import examples/ep001-workflow.jsonl  # safe to repeat
```

To add an event to a run already in the ledger, put one or more `{"type":"event", ...}` rows in a JSONL file and run:

```sh
python3 quotaboard.py jobs event ./events.jsonl
```

The row's `run_id` must refer to an existing run. Event IDs are stable idempotency keys. Existing events are skipped on import and never silently overwritten. The browser lets you add/edit manual events, import a file, export the ledger, and remove the EP001 sample without deleting other rows.

## Record shape

JSONL files start with `{"type":"manifest","schema_version":1}` and can contain workflow, run, and event rows. See [`examples/ep001-workflow.jsonl`](../examples/ep001-workflow.jsonl) for a complete import example.

An event includes:

- `event_id`, `run_id`, `stage`, `at`, `provider`, `account`, `model`, `channel`, and optional `external_job_id`;
- `kind`: `usage`, `charge`, `quote`, `estimate`, `free`, `refund`, or `unknown`;
- `amount`, `unit`, optional `currency`, plus `billing_status`;
- `origin`, `evidence`, optional `source_ref`, and a short `notes` field.

Leave `amount` null when it is unknown. Never convert between currencies or add provider credits to tokens. Quotes are excluded from measured use and spend. A `charge` only enters confirmed extra payment when `billing_status` is `confirmed`; unverified amounts are shown separately. A refund should reference the original event ID and keep its own event ID. Do not store prompts, credentials, audio, or media in the ledger; use a safe local result path or an HTTPS URL only when needed.

## Matching existing sources

If an adapter has a QuotaBoard `run_id` or an exact provider transaction/job ID, include it and mark the origin `automatic` (or `cli`). Those events appear against that attempt. Use stable event IDs if the same record may also arrive through another adapter. The UI can attach an exact Multica task; then it reads that run's input/output/cache token counters and, where a ccusage model rate exists, displays a separate model-rate USD estimate. It prevents one Multica task from being linked to two attempts and skips its generated snapshot if an imported Multica event already has the same external ID. Multica/session rows that only look close by date, project, or issue are suggestions; the dashboard does not attribute whole-session lifetime usage automatically. Claude/Codex data without run-scoped tokens stays unknown until a bounded usage event is available. Account balance deltas are not job charges because parallel work, top-ups, resets, and refunds can make the difference ambiguous.

Example event:

```json
{"type":"event","event_id":"ep002-el-voice-001","run_id":"PASTE-RUN-UUID-HERE","stage":"voice","at":"2026-12-02T14:00:00+03:00","provider":"ElevenLabs","account":"Studio","model":"eleven_v4","channel":"cli","external_job_id":"provider-job-id","kind":"usage","amount":320,"unit":"credits","origin":"cli","evidence":"provider CLI receipt","source_ref":"local receipt path","billing_status":"not_applicable","label":"Dialogue take","notes":"Credits reported by the signed-in CLI."}
```

The local JSON file is user data. Back it up with the rest of `~/.config/quotaboard`; exports remain portable JSONL.
