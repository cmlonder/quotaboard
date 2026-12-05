# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users
A developer who runs several AI coding agents and creative tools on one or more local provider accounts. They check QuotaBoard throughout the day to see what is connected, which account or tool is nearing a limit, when capacity returns, and whether a local CLI or agent connection needs attention. The initial product is for individual developers; it should be structured so other AI-heavy developers can use it without inheriting this machine's assumptions.

## Product Purpose
One local control center for connected AI accounts, plan quotas, usage credits, subscriptions, local CLI installations, and agent tool access. It shows what is approaching a limit, which source the reading came from, and what the user can do next. Success: the user can connect and manage the tools they actually use, understand capacity across unlike services without misleading totals, and act without opening several apps.

## Positioning
QuotaBoard is local-first and CLI-first. It discovers existing CLIs and agent configurations, can guide the user through supported local setup, and prefers the local CLI/session for provider subscriptions and usage. API/OAuth or manual readings are secondary options when the CLI is unavailable or does not expose the needed data. MCP is a separate agent-tool connection. Providers are not shown as connected merely because their adapter exists. Provider installation, a provider account, an agent's MCP tool access, and a quota/usage connection are separate states. No QuotaBoard account or cloud service is required.

## Operating Context
Runs from a terminal command, served on 127.0.0.1, viewed in a desktop browser next to the agents it watches. Refreshes on its own every 30 seconds; sources refresh every 1–5 minutes.

## Capabilities and Constraints
- Python standard library server plus one static HTML page; no build step, no external CDN or assets.
- Local only; actions need a page token and an explicit confirmation; there is no automatic brake by design.
- Provider capabilities and connection instances should be data-driven. One provider may have multiple user-named accounts/workspaces and multiple independent methods (CLI, API/OAuth, MCP, manual).
- Dashboard groups plan quotas, usage/production credits, subscriptions, and agent tool access; their units and sources remain distinct. Only user-enabled connections appear as active dashboard items.
- CLI setup must identify its official source and exact local effect before installation or update; credentials stay in the provider's own sign-in flow or local secure store.
- Claude Code's documented statusline provides native 5-hour and 7-day quota percentages and reset times locally. The page keeps manual readings as a labeled fallback, and estimates the 5-hour window from ccusage spend only until a native reading is available.
- English and Turkish UI; default follows the browser language, with a switch that is remembered.

## Evidence on Hand
Live data on the user's machine only. No screenshots, testimonials or usage numbers to publish.

## Product Principles
- Answer "will I run out, and where is there room" first; analysis second.
- Every number says where it comes from; every estimate is labelled as one.
- Never confuse a provider being supported or installed with a connected account or readable quota.
- Keep unlike units and separate agent-tool access from usage monitoring.
- Make account/workspace identity and the user's display name explicit and editable.
- Prefer the provider's local CLI and its signed-in consumer/workspace subscription; do not require a separate API key when a CLI can provide the needed reading.
- If API/OAuth is offered as a fallback, explain why it is needed and keep it optional; do not choose a different default path per provider just because one adapter was implemented first.
- Advice is a plain rule with its reason, never a black box.
- Local setup and account changes are visible, reversible where possible, and confirmed.
