---
name: quotaboard-cli-first
description: Apply QuotaBoard's local-first, CLI-first product rules when implementing provider integrations, account connections, LLM quota collection, or quota and reset UX.
---

# QuotaBoard CLI-first integrations

QuotaBoard is a local control center for the subscriptions, usage limits, and credits available to the user's real local accounts. Treat the signed-in local CLI as the default source whenever it can provide the needed data.

## Choose and explain the connection path

- Prefer the provider's official local CLI and its existing user/session login. This should reflect the consumer or workspace subscription the user actually uses; do not require an API key merely because an API endpoint exists. Codex/ChatGPT subscription usage is an example where local account access matters and a separate API key may not exist.
- Use API/OAuth credentials as an optional fallback when there is no usable CLI or the CLI does not expose a required metric. Keep the rule consistent across providers; do not choose API for one provider and CLI for another only because of implementation convenience.
- Let users choose CLI-first/automatic, CLI-only, or API where both methods are supported. State which source is active and why a fallback is in use.
- Keep MCP separate: it grants tools to agents and may perform actions or spend credits. It is not a quota-reading source unless the provider explicitly exposes the relevant usage data through MCP.
- Manual readings are a labeled fallback when no supported automated source can provide the value.

## Make settings easy to scan

- Lead each provider's settings with its status, account/workspace, and the primary local CLI action: install if missing, sign in if needed, or manage/reconnect if present.
- Keep API/token setup under an optional fallback path and explain when it is useful. Never imply that a CLI is connected just because it is installed or has a stored credential.
- Distinguish installed, authenticated, and successfully reading subscription/usage. A successful `auth status` alone is not proof that quota retrieval works.
- Check for documented CLI statusline or hook payloads before treating subscription quota as unavailable. For Claude Code, its local statusline exposes native 5-hour and 7-day usage percentages and reset times; prefer that over API keys or manual entry.
- Show the active method, last successful reading, and actionable errors without exposing credentials. Keep account labels user-editable and avoid machine-specific hardcoded accounts.
- Group provider connections by what they measure (plan quotas, credits/usage, subscriptions, agent tools), not by credential mechanism. Preserve the source and unit on each reading.

## Group quota windows by the actual pool

- For every LLM provider, identify the quota-pool identity before building rows: provider account, subscription/plan, and model family where relevant. Do not create one top-level lane per reset window by default.
- When short rolling and weekly limits constrain the same pool, show them together in one provider/account/model-group lane and on the same time graph. Give each window a clear label, its own remaining reading, and its own reset time. Preserve whether each reading is estimated, CLI-reported, API-reported, or manually entered.
- Keep pools separate when they represent independent entitlements or model families. For example, Antigravity Gemini and Claude/GPT limits stay separate; two windows within the same Claude/GPT model group may share one lane. Never merge solely because two rows have the same provider name.
- Mark each upcoming reset with a vertical timeline marker and a readable local reset time. If two windows reset together, combine their marker labels rather than stacking duplicate labels.
- Default quota ordering should prioritize urgency. When useful, offer explicit sorts such as soonest reset, soonest predicted depletion, and most remaining. State clearly when a sort uses remaining percentage; percentages across different providers or pools are not absolute quota amounts.

## Report provider-specific allowances accurately

- Inspect the provider's local CLI output first, then its official API only for fields the CLI does not expose. Map every independent counter the source returns (for example credits, downloads, characters, voice slots, and action availability); keep each unit and period visible.
- Keep measured usage, plan entitlements, catalog/plan-description claims, estimates, and unavailable data distinct. Label each source in the UI. An entitlement flag is not a usage counter, and a provider being supported is not evidence that an account has it.
- Treat billing renewal and quota reset as separate dates. Never use an annual subscription renewal as an annual quota reset when the quota refills monthly. If the provider omits the reset and QuotaBoard derives it from a stable billing anchor, mark it as estimated.
- Show separate feature or action limits only when the provider reports them or a clearly identified plan description supplies them. For anything the CLI/API cannot read, say that it is unavailable; do not fill in a likely plan limit.

## Keep local credentials local

Use the provider's supported local authentication flow or an OS-secure credential store. Never put API keys in chat, logs, screenshots, or the repository. Do not ask for or store an API key when CLI access already supplies the requested information.
