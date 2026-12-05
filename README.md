# quotaboard

A local page that shows quota, usage, credits and subscription rights across your AI coding and creative tools, alongside Claude Code, Antigravity, Codex and OpenRouter. It breaks LLM spending down by session, agent and model, flags waste with plain rules, and lets you act from the page. Every action asks for confirmation first.

It runs on your own computer, listens only on `127.0.0.1`, and needs no account or API key of its own. It reads the files and CLIs you already have.

## What you get

A menu on the left (a tab bar at the bottom on a phone) has five sections. Keys `1`–`5` jump between them and `R` refreshes. Each one has its own link (`#overview`, `#fallbacks`, `#spend`, `#spend/sessions`, `#agents`, `#agents/runs`, `#settings`); old `#details/<tab>` links still land in the right place. Badges on the menu show what needs a look: urgent notes, agents on a fallback, and sources that could not be read.

**Overview** opens with the answer to "what runs out, and when does it refill":

- **One sentence and a countdown**: how many quotas are used up or will run out before they reset, the first one with its times, who is on a fallback, and a live countdown to the next thing that happens (a quota running out or one resetting).
- **Fuel strips**: one row for every window of every provider: Claude's 5-hour window (and its weekly limit once typed in), Codex, every Antigravity limit on every account (5-hour and weekly), OpenRouter's daily requests. All rows share one time axis (48 hours or 7 days). Each row shows:
  - what was used in the last hours;
  - where it is heading at the current pace;
  - the stretch it sits empty;
  - the moment it refills.

  The pace comes from the readings since the last refill. Rows are sorted so that what runs out first comes first. Clicking a row opens its numbers: what is left, the pace, when it runs out at that pace, the reset, how long it sits empty, and which agents use it.
- **Fallbacks, spending (with the last 14 days) and reminders** side by side, then the calendar and the notes.
- **Calendar**: yesterday, today and the next five days (or the whole month), with every reset on it: Claude's 5-hour window and the time it fills at this pace, Claude Code's reported weekly reset (or the manual fallback), Codex's monthly reset, each Antigravity account's 5-hour and weekly resets, OpenRouter's daily reset, and when agents come back from a fallback or a closed limit reopens. Past days are shaded by that day's Claude spend. Click a day, or move with the arrow keys, to list everything on it. Short labels above the grid say whether the Claude window lasts, what is running low or used up, and who is on a fallback. Urgent notes with an action sit right under the calendar.
- **Quotas**: one row per quota on a shared 0–100% scale: Claude's 5-hour window (an estimate), Codex, each Antigravity account (its tightest limit, with all of its limits one click away) and OpenRouter's free requests. Each row has the provider's icon, what is left, a status badge, and when it reopens. A tick on each bar marks how much of the window's time is left; a bar that ends left of its tick runs out before it reopens. A List / Timeline switch shows the same quotas on one time axis.
- **Fallbacks**: who is on a fallback and since when, with a button to return them; limits that are closed and until when; whether the watchdog is running.
- **Spent today**: Claude today against the 7-day average, the open window, this week.
- **Notes**: the rest of the notes, under the urgent ones.

The other sections go one level deeper:

- **Fallbacks**: every agent's chain, where it runs now, a "Move to fallback" menu and a return button, the chain editor, and recent moves.
- **Spending**: Summary (the charts below) and Sessions.
- **Jobs**: project and attempt level usage, costs, estimates and unknowns in one local ledger. Import or export JSONL, add measured CLI events, and attach exact Multica runs. See [the jobs ledger guide](docs/jobs-ledger.md) and [the EP001 import example](examples/ep001-workflow.jsonl).
- **Agents**: Models (change model and thinking level) and Multica runs.
- **Settings**: theme and language, Claude Code's local quota statusline (with manual readings as a fallback), stop switches, the state of every data source, and the keyboard keys.

Settings also manage provider API accounts, Claude Code/Codex MCP registrations, local provider CLIs, custom CLI commands, and manually tracked services. A generic read-only API connector can poll a JSON endpoint using a configured header and field paths; it checks on save and every 15 minutes. Provider-specific quota readers remain the most accurate option when available.

**Reminders for unused quota.** When a quota still has room left and its reset is near, a macOS notification appears, even with the page closed.
- By default it fires 3 days, 1 day, 6 hours and 1 hour before the reset, when at least 25% is unused.
- It covers weekly and monthly windows: Codex, Antigravity, and Claude's native weekly limit (with manual fallback). 5-hour and daily windows are off by default.
- Each step fires once per reset, and only the nearest step fires, so a server that was off does not send a burst.
- Settings → Reminders changes the times and the threshold, and can send a test notification.
- Settings and what was sent are kept in `~/.config/quotaboard/reminders.json`.

Every action asks for confirmation. While it runs, the button and a message in the corner say so; when it finishes, the message turns into the result or the error. If the server cannot be reached, a banner says so and the page keeps the last reading.

What each part shows:

- **Timeline** (Overview → Quotas → Timeline): every quota on one shared time axis (the last 18 hours and the next 6), one lane each, with what is left and when it resets.
  - **Claude**: Claude Code's local statusline reports its native 5-hour and 7-day usage percentages and reset times after a response. Until a reading arrives, the 5-hour window is estimated from ccusage spend against an estimated cap. Manual app readings remain available as a fallback.
  - **Antigravity**: every limit `agy -p /usage` reports (Gemini, which includes Carbon and Argon, and Claude/GPT; 5-hour and weekly), for as many accounts as you configure. Readings are stored, so each lane builds a trace over time. When a quota falls steadily, the page projects when it runs out.
  - **Codex**: limits from `codex app-server` (no model call).
  - **NotebookLM**: its local CLI's live 5-hour and weekly usage windows, reset times, and per-action availability and estimated cost share.
  - **GitHub Copilot**: the month's premium-interaction credits (left, total, reset date) plus plan-reported unlimited chat and code completions, from `gh api /copilot_internal/user`; the gh CLI keeps the token, the board never reads it.
  - **OpenRouter**: free requests and credit for the key opencode signed in with.

  Hover anywhere on the timeline to read every lane at that moment.
- **Notes** (on Overview): plain rules, each with the reason it fired, and an action button where one applies. For example:
  - "this session is 45% of today's spend, start a new one";
  - "this session carries a 600k-token context";
  - "agent X uses an expensive model";
  - "issue ABC-12 has failed 3 runs in a row";
  - "at this pace the window fills at 18:40";
  - "agent X is running on its fallback";
  - "the window fills at 20:40 and agent X is working; move it to its fallback now?".
- **Spending, Sessions, Multica runs, Agents and fallbacks**, filterable by time (today, this window, 7 days), by kind (Multica, long-running, interactive, scheduled, side session) and by text:
  - **who spent it**, with the top sessions;
  - **when it burns**: an hour-by-day heatmap of the last 7 days;
  - **by day and kind**, and **models by day** (21 days);
  - **what the tokens cost**: input, output, cache write and cache read, as share of tokens and as share of cost. Cache reads are usually almost all of the tokens and much of the cost;
  - **5-hour windows** against the cap;
  - **projects**, and Multica **agents** and **issues**;
  - **sessions**: a sortable table with each session's context size;
  - **Multica runs**: outcome per agent, failure reasons, and the run list with cancel buttons;
  - **agents and fallbacks**: change any agent's model and thinking level, picked from what its runtime offers (Claude: a separate thinking level; Antigravity: the level is part of the model name, read from `agy models`; Codex: the levels its local model cache lists; Opencode: model names); see each agent's fallback chain and where it runs now; move it to a fallback or back; edit the chain; read recent moves; pause or resume a watchdog that honours a stop file.
- **English and Turkish**: the page follows the browser's language. The choice in Settings is remembered.
- **Light and dark**: the page follows the system setting; the button in the top bar, or Settings, can pin light or dark.
- **Old agent names**: names from before the 7 November rename (Kalfa, Ürün Sahibi, Denetçi, …) in run history and watchdog logs are shown under their new names.

Nothing on the page deletes data or spends money.

## Requirements

- Python 3.9+ (standard library only)
- [ccusage](https://github.com/ryoppippi/ccusage) for Claude spending: `npm i -g ccusage`

Optional: `claude`, `agy` (Antigravity CLI), `codex`, `opencode`, `multica`. Each one that is installed adds its section.

## Install

```bash
git clone https://github.com/cmlonder/quotaboard.git ~/Dev/quotaboard
~/Dev/quotaboard/install.sh
```

`install.sh` links `quotaboard` into `~/.local/bin` and lists which optional tools it found.

## Use

```bash
quotaboard
```

The local jobs ledger can also be managed from the CLI without opening the page:

```bash
quotaboard jobs import examples/ep001-workflow.jsonl
quotaboard jobs start --job-id EP002 --project early-learning --workflow children-short-video --name 'First motion test'
```

See [docs/jobs-ledger.md](docs/jobs-ledger.md) for run event imports, exact source matching, and the JSONL record format.

This opens `http://127.0.0.1:9998` in your browser. Press Ctrl-C in the terminal to stop it. The first collection takes about half a minute, and after that each source refreshes every 1–5 minutes.

- `quotaboard --no-open` starts it without opening a browser.
- `quotaboard --port 9000` uses another port.
- `python3 quotaboard.py --once` collects once and prints the JSON the page reads, which is handy for checks.

## Configure

The config is optional. Without it, quotaboard detects what is installed and uses defaults. To change something:

```bash
mkdir -p ~/.config/quotaboard
cp config.example.json ~/.config/quotaboard/config.json
```

| Key | What it does |
|---|---|
| `port` | Port to listen on (default 9998). |
| `window_cap_usd` | Your Claude 5-hour cap in ccusage dollars. Without it, the cap is the median of recent windows that ended early after heavy use, i.e. windows that most likely hit the limit. |
| `antigravity` | One entry per account: `name`, `command` (an `agy` wrapper signed in to that account), `note`, and `runtimes` (Multica runtime names that use it). Default: plain `agy`. |
| `codex`, `openrouter` | Set to `false` to skip them. |
| `multica.command` | How to call the CLI, e.g. `["multica", "--profile", "…", "--workspace-id", "…"]`. Default: `["multica"]` when it is installed. |
| `multica.days` | How many days of runs to load (default 7). |
| `multica.agent_files` + `multica.push_command` | Set these if you keep agents as files with a front matter (`name`, `model`, `thinking_level`, `runtime_id`, `id`) and push them to Multica with your own script. A model change then rewrites the file, runs the push command and commits the file (`commit: false` to skip the commit). Without them, the page uses `multica agent update`. |
| `multica.fallback` | Fallback switching done by your own watchdog; see below. |
| `stop_files` | Switches: `name`, `path` of the stop file, optional `log` to tail, and `description`. |
| `rules.expensive_models` | Model name parts to flag (default `["fable"]`). |
| `rules.opus_allowed_agents` | If set, any other Claude agent on Opus is flagged. |
| `rules.session_share`, `rules.context_warning`, `rules.long_run_minutes` | Advice thresholds (defaults 0.3, 400000, 60). |

### Other service connections

QuotaBoard uses local CLIs for its own dashboard data where available, then a configured provider API as fallback. MCP connections for Claude Code and Codex are managed separately from Settings → Service integrations. Adding an MCP server registers it in the agent client; complete OAuth there. Restart Codex after changing its MCP list. Some MCP tools can create paid content or consume credits.

- **TinyFish:** the installed CLI reads wallet balance, rates and the last 30 days of Search/Fetch request counts. The request text and URLs are not sent to the page. Its MCP can also be registered for Claude Code agents.
- **ElevenLabs:** the official CLI authenticates with an API key through `ELEVENLABS_API_KEY`; QuotaBoard passes its locally stored key only to the CLI process in automatic/CLI mode. API mode remains an optional direct fallback. Character usage, voice-slot allowances, cloning rights and refresh details are shown when the subscription response reports them. The key is stored at `~/.config/quotaboard/service-integrations.json`. Its hosted MCP can be registered for Claude Code or Codex agents.
- **Higgsfield:** the official CLI reads personal credits and plan from its selected billing workspace; Settings can use CLI first or the organization usage API with a `read:usage` key. If needed, run `higgsfield auth login`, then `higgsfield workspace list` and `higgsfield workspace set <id>`. Its hosted MCP can be registered for agents, but every generation through MCP spends workspace credits.
- **Astro ASO:** enable its built-in localhost MCP server in Astro Settings, then register it for Claude Code or Codex agents here. Plan and renewal details remain manual because its MCP exposes ASO workspace tools rather than subscription billing.
- **Suno:** the local `suno credits --json` command reads monthly song credits, monthly downloads, purchased downloads, accessible plan features and models. If the account is billed annually and the CLI only reports the annual renewal date, QuotaBoard estimates the next monthly credit/download reset from that billing anniversary and labels it as estimated; annual renewal remains separate. Its hosted MCP can be registered for Claude Code or Codex agents; OAuth is completed in the agent.
- **CapCut:** free-use credit/plan readings are manual. No supported local CLI/MCP quota interface was found.

The official `@elevenlabs/cli` and `@higgsfield/cli` are installed globally; TinyFish was already installed. QuotaBoard's credential file is outside the repository and has owner-only permissions. Never paste API keys into `config.json`, commit them, or include them in a screenshot.

For the current field-by-field coverage, data sources, and known gaps, see [provider quota and entitlement coverage](docs/provider-quota-coverage.md).

### Fallbacks

quotaboard does not switch agents on its own. The page has to be open for anything to happen, and every action is confirmed. Automatic switching belongs to a watchdog that keeps running, for example from cron or launchd. quotaboard shows that watchdog's state and lets you act through its commands:

```json
"multica": {
  "fallback": {
    "status_command":  ["python3", "~/watchdog.py", "status"],
    "switch_command":  ["python3", "~/watchdog.py", "switch", "{agent_id}", "{n}"],
    "restore_command": ["python3", "~/watchdog.py", "restore", "{agent_id}"]
  }
}
```

`status_command` prints one JSON object:

```json
{
  "chains":   {"<agent id>": {"name": "Builder",
                              "own": {"runtime_id": "…", "model": "claude-opus-5-5", "thinking_level": "medium"},
                              "fallback": [{"runtime_id": "…", "model": "gpt-6-luna", "thinking_level": ""}],
                              "now": {"runtime_id": "…", "model": "…", "thinking_level": "…"},
                              "on": null}},
  "held":     {"<agent id>": {"issue": "ABC-12", "since": "<ISO time>", "back_at": "<ISO time or null>", "manual": false}},
  "closed":   {"<runtime id>|<model>": "<ISO time the limit reopens>"},
  "runtimes": {"<runtime id>": {"name": "Codex", "online": true}},
  "events":   ["2026-11-01 17:23 Builder: moved to Codex gpt-6-luna"]
}
```

- `on` is the index of the fallback the agent is on now, or `null` when it runs its own model.
- `switch_command` moves the agent to fallback `{n}`, counted from 1. `restore_command` moves it back to its own model.
- Optional `hasat` (quota harvest): the watchdog's view of pools that reset soon with much left. `havuzlar` lists each pool (`ad`, `kalan` %, `reset`, `hasatta`, `tahmini`), `bekleyen` why it did nothing, `hareketler` what it started or moved, `ayar` its thresholds, `kapali` when it is switched off. The Fallbacks view shows one line from it; a `stop_files` entry can switch it off.

When `agent_files` is set, the chain is the agent file's `fallback:` front-matter line (a JSON list of `runtime_id`, `model` and optional `thinking_level`), and the page can edit it. The line is the watchdog's: nothing is pushed to Multica.

The config lives in `~/.config/quotaboard/` (or wherever `QUOTABOARD_CONFIG` points), outside the repo. So do the Claude percentages you type in (`claude-percentages.json`) and the quota readings (`history.jsonl`, kept for 14 days).

## Control plane: MCP and rebalance

The board can also steer work, not only show it.

- **MCP server.** `quotaboard_mcp.py` is a stdio MCP server over the running board. Register it with
  `claude mcp add quotaboard -- python3 /path/to/quotaboard_mcp.py`. Read tools: `quotas`, `agents`, `antigravity_jobs`,
  `alerts`. Action tools: `switch_agent`, `restore_agent`, `move_antigravity_job`, `rebalance`. Every action tool is a dry
  run unless called with `apply=true`, and goes through the same endpoint as the matching button on the page. Each
  applied action is logged to `~/.config/quotaboard/actions.jsonl`.
- **Rebalance.** `quotaboard.py rebalance [--apply] [--json]` re-plans by remaining quota: it reorders each agent's
  fallback chain so the entry with the most room until its reset comes first (a 15-point margin keeps it from
  flip-flopping), and moves an enabled Antigravity job to the other account when its own pool runs dry before reset.
  It never adds a paid tier. Without `--apply` it only prints the plan.
- **Scheduled rebalance.** `launchd/com.cemalonder.quotaboard-rebalance.plist` runs `rebalance --apply` every 6 hours.
  It ships disabled; the comment at the top of the file shows how to turn it on and off. Output goes to
  `~/.config/quotaboard/rebalance.log`.

## How the numbers are made

- **Claude cost per session**: ccusage reports a session's lifetime total, not what it spent today. So quotaboard reads `~/.claude/projects/**/*.jsonl` itself, incrementally, and sums tokens per session, hour and model.
  - Each token type gets Anthropic's price ratio: input 1, output 5, cache write 1.25, cache read 0.1.
  - The weighted total is multiplied by a per-model unit price fitted from ccusage's own daily cost. The totals therefore agree with ccusage.
- **Claude window**: QuotaBoard prefers Claude Code's statusline quota percentage and reset time. If no native reading is available yet, it estimates the 5-hour window from `ccusage blocks` spend divided by the cap above; manual readings remain a fallback.
- **Daily and weekly charts**: show Claude models only. ccusage also prices some Antigravity models, but those do not count against the Claude plan.
- **Multica sessions**: a run's Claude transcript sits in a folder like `…multica-workspaces…-abc-12-<last 12 hex of the run id>-worktree`. That ties the session to its agent and issue.

## Security

- The server binds to `127.0.0.1` and answers only requests whose `Host` is `127.0.0.1` or `localhost`. This blocks DNS rebinding.
- Actions need a token that is generated at start and embedded in the page. Other sites cannot trigger them.
- The OpenRouter key is read from opencode's auth file and sent only to `openrouter.ai`. It never reaches the page.

## Files

```
quotaboard.py         server, collectors, advice rules, actions
quotaboard.html       the page (no build step, no external assets; EN and TR strings inside)
provider-catalog.json provider methods, MCP endpoints, CLI probes/sign-in args, and manual tracking metadata
PRODUCT.md            what the product is for, used by design tooling
bin/quotaboard        launcher
install.sh            puts the launcher on PATH
config.example.json   every config key with an example
```

## License

MIT. See [LICENSE](LICENSE).
