---
name: quotaboard-cli-first
description: Apply QuotaBoard's local-first, CLI-first product rules when implementing provider integrations, account connections, authentication, or integration settings UX.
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
- Show the active method, last successful reading, and actionable errors without exposing credentials. Keep account labels user-editable and avoid machine-specific hardcoded accounts.
- Group provider connections by what they measure (plan quotas, credits/usage, subscriptions, agent tools), not by credential mechanism. Preserve the source and unit on each reading.

## Keep local credentials local

Use the provider's supported local authentication flow or an OS-secure credential store. Never put API keys in chat, logs, screenshots, or the repository. Do not ask for or store an API key when CLI access already supplies the requested information.
