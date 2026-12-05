# Provider quota and entitlement coverage

QuotaBoard reads account data from local CLIs first. This matrix distinguishes live measurements from plan rights and from information that the current provider interface does not expose.

| Provider | Local/API source | Readable quota and usage | Plan rights and limits | Gaps / display rule |
| --- | --- | --- | --- | --- |
| Claude | Claude Code/ccusage plus values entered from Claude's `/usage` screen | 5-hour usage estimate; app-entered 5-hour, weekly, and model-weekly percentages | Plan tier from local account metadata | Claude Code does not expose account quota percentages to this collector; app values remain manually attributed and dated. |
| Codex | Signed-in Codex CLI app-server | Provider-reported primary and secondary windows with reset timestamps | Plan/account tier when returned | No API key is needed. Windows from the same subscription are shown together. |
| Antigravity | Each configured `agy -p /usage` local account | Every reported model-group window, including 5-hour and weekly resets | Per-account/model access where returned by the CLI | Claude/GPT and Gemini groups remain separate when the CLI reports separate pools. |
| GitHub Copilot | Local `gh` sign-in and Copilot user quota snapshot | Monthly premium interactions, remaining count, reset | Chat and code completions are shown as unlimited when the account snapshot says so | Do not infer message counts for unlimited categories. |
| NotebookLM | Active local `notebooklm usage --json` profile | Live 5-hour and weekly percentages/resets; per-action availability and estimated share of quota per run | The CLI's returned action list | Source-count and plan-tier ceilings are not supplied by this command and are not guessed. It is a separate lane from Antigravity's Gemini model pool. |
| OpenRouter | OpenCode's local sign-in and OpenRouter key endpoint | Daily free requests and key credit balance | Free-tier state | Balance and requests remain distinct units. |
| Suno | Local `suno credits --json` | Monthly song credits; monthly downloads; purchased extra downloads; current balance | Account feature flags and accessible model names from the CLI. The user's Premier plan description supplements flags for Studio workflows, three stem types, 30-minute uploads, priority queue of up to 10 songs, early access, and own-voice creation. | On annual billing, the CLI returns annual renewal while credits/downloads refill monthly. QuotaBoard derives the next monthly anniversary and labels it estimated; the actual annual renewal is shown separately. Plan-description items are tagged as such, not as live counters. |
| ElevenLabs | Official local CLI first; provider subscription endpoint as its fallback / for added API accounts | Character count/limit/reset, voice slots, professional voice slots, and voice add/edit allowance when returned | Instant/professional cloning and limit-extension flags when returned | Only fields in the current subscription response are shown. API fallback remains optional after the local CLI path. |
| Higgsfield | Local account CLI; organization usage API fallback | Personal credit balance and plan from CLI; generation credits/count over the last 30 days from API | No hard quota cap is returned by these current sources | A rolling 30-day usage report is not presented as a subscription quota. |
| TinyFish | Local CLI | Wallet balance, auto-reload state, rates, and last 30 days of Search/Fetch request counts | Meter rates | Request counts are activity, not an assumed quota. |
| Astro ASO | Manual reading; local MCP is for agent tools | User-entered plan, renewal, and optional cost | User-entered | MCP workspace access does not provide a verified subscription quota reader. |
| CapCut | Manual reading | User-entered balance/usage | User-entered | No verified local quota interface is currently used. |

## Current scope

- Every reading retains its source and unit. Separate counters keep their own windows and reset dates.
- A plan description can confirm product rights without providing live usage. The dashboard labels these descriptions separately from CLI-confirmed account flags.
- When neither CLI nor API can report a value, QuotaBoard leaves that value unavailable instead of substituting a generic plan limit.

Provider references: [Suno downloads and monthly reset rules](https://help.suno.com/en/articles/13926209), [Suno paid plans](https://help.suno.com/en/articles/14617153), [ElevenLabs subscription response fields](https://elevenlabs.io/docs/api-reference/user/subscription/get), and [GitHub Copilot usage limits](https://docs.github.com/en/copilot/concepts/billing-and-usage/individuals/usage-limits).
