#!/usr/bin/env python3
"""MCP server (stdio, JSON-RPC 2.0, no dependencies) for a running quotaboard.

Every tool is a thin wrapper over the board's own HTTP API on 127.0.0.1 (GET /api/data and the same POST actions the
page's buttons use), so quotas are read in one place only. Mutating tools are dry runs unless called with
apply=true, and every call to them is logged to ~/.config/quotaboard/actions.jsonl.

  claude mcp add --scope user quotaboard -- python3 /path/to/quotaboard_mcp.py

QUOTABOARD_URL overrides the board's address (default: http://127.0.0.1:<port from config, 9998>).
"""
import json
import os
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import qbplan  # noqa: E402

VERSION = "1.0.0"
APPLY = {"type": "boolean", "default": False, "description": "false (default) = dry run: say what would happen, change nothing"}


def data():
    return qbplan.board_get("/api/data")


def find_agent(rows, who):
    key = (who or "").strip()
    for r in rows:
        if key == r["id"] or key.casefold() == (r["name"] or "").casefold():
            return r
    hits = [r for r in rows if key.casefold() in (r["name"] or "").casefold()]
    if len(hits) == 1:
        return hits[0]
    raise ValueError(f"no single agent with a fallback chain matches {who!r}; agents: {', '.join(r['name'] for r in rows)}")


def entry(e):
    room = e.get("room") or {}
    return {"runtime": e.get("runtime"), "provider": e.get("provider"), "model": e.get("model"), "thinking": e.get("thinking") or None,
            "online": e.get("online"), "closed_until": e.get("closed_until"), "room_left_pct": room.get("room"),
            "runs_dry_before_reset": room.get("dry"), "binding_pool": room.get("binding")}


# ---------- read tools ----------

def t_quotas(provider=None):
    v = data()
    pools = [p for p in v.get("pools") or [] if not provider or p["provider"] == provider.lower()]
    errors = {k: s["error"] for k, s in (v.get("sources") or {}).items() if not s.get("ok") and k in ("quotas", "antigravity", "blocks")}
    return {"now": v.get("now"), "pools": [{
        "id": p["id"], "provider": p["provider"], "pool": p["label"], "window": p["window"], "left_pct": p["left"],
        "resets_at": p["reset"], "runs_out_at_current_pace": p["empty_at"], "runs_dry_before_reset": p["dry"],
        "estimate": p["estimate"], "paid": p["paid"], **({"account": p["account"], "group": p["group"]} if p.get("account") else {})}
        for p in pools], "read_errors": errors,
        "note": "Claude's 5-hour pool is estimated from ccusage spend against the board's estimated cap unless Claude Code's statusline reports it."}


def t_agents():
    v = data()
    fb = v.get("fallback") or {}
    rows = []
    for r in fb.get("rows") or []:
        rows.append({"id": r["id"], "name": r["name"], "own": entry(r["own"]), "now": entry(r["now"]),
                     "on_fallback": r["on"] is not None, "fallback_index": None if r["on"] is None else r["on"] + 1,
                     "held": r.get("held"), "busy": r.get("busy"), "chain": [dict(entry(e), n=k + 1) for k, e in enumerate(r["chain"])],
                     "suggestion": r.get("suggest")})
    with_chain = {r["id"] for r in rows}
    others = [{"id": a["id"], "name": a["name"], "runtime": a["runtime"], "provider": a["provider"], "model": a["model"],
               "thinking": a["thinking"] or None, "fallback_chain": None} for a in v.get("agents") or [] if a["id"] not in with_chain]
    return {"agents": rows, "agents_without_chain": others, "watchdog_harvest": fb.get("harvest")}


def t_antigravity_jobs(refresh=False):
    if refresh:
        qbplan.board_post("/api/antigravity/job", {"action": "refresh"})
    v = data()
    j = v.get("agy_jobs")
    src = (v.get("sources") or {}).get("agy_jobs")
    if not j:
        return {"jobs": [], "error": (src or {}).get("error") or "antigravity_jobs is not configured on the board"}
    return {"jobs": [{"id": x["id"], "name": x["name"], "account": x["account"], "model": x["model"], "schedule_cron_istanbul": x["schedule"],
                      "enabled": x["enabled"], "sync": x["sync"], "pending": x["pending"], "warnings": x["warnings"],
                      "in_app": x["in_app"], "room_by_account": x.get("room")} for x in j["jobs"]],
            "accounts": j.get("account_map"), "models": j.get("models"), "pending": j.get("pending"),
            "warnings": j.get("warnings"), "last_check": j.get("last_check"), "last_apply": j.get("last_apply"),
            "read_at": (src or {}).get("at")}


def t_alerts():
    v = data()
    notes = [{"level": a["level"], "rule": a["rule"], "details": a["p"], "action": a.get("action"),
              "text": a["rule"].replace("_", " ") + ": " + ", ".join(f"{k}={val}" for k, val in a["p"].items())}
             for a in v.get("advice") or []]
    failing = [{"feed": f.get("name"), "name": i.get("name"), "group": i.get("group"), "detail": i.get("detail"), "schedule": i.get("schedule")}
               for f in v.get("local_jobs") or [] for i in f.get("items") or [] if i.get("state") == "error"]
    feed_errors = [{"feed": f.get("name"), "error": f["error"]} for f in v.get("local_jobs") or [] if f.get("error")]
    sources = {k: s["error"] for k, s in (v.get("sources") or {}).items() if not s.get("ok")}
    dry = [p["label"] for p in v.get("pools") or [] if p["dry"] and not p["paid"]]
    return {"notes": notes, "local_jobs_in_error": failing + feed_errors, "pools_running_dry": dry, "source_errors": sources}


# ---------- mutating tools (dry run unless apply=true) ----------

def t_switch_agent(agent, runtime_or_model, apply=False):
    v = data()
    r = find_agent((v.get("fallback") or {}).get("rows") or [], agent)
    key = str(runtime_or_model).strip().lstrip("#")
    if key.isdigit():
        n = int(key)
    else:
        k = key.casefold()
        hits = [i for i, e in enumerate(r["chain"]) if k in (e["runtime"] or "").casefold() or k in (e["model"] or "").casefold()
                or k == f"{e['runtime']} {e['model']}".casefold()]
        if len(hits) != 1:
            raise ValueError(f"{'no' if not hits else 'more than one'} entry of {r['name']}'s chain matches {runtime_or_model!r}; chain: "
                             + "; ".join(f"#{i + 1} {qbplan.label(e)}" for i, e in enumerate(r["chain"])))
        n = hits[0] + 1
    if not 1 <= n <= len(r["chain"]):
        raise ValueError(f"{r['name']} has fallbacks 1–{len(r['chain'])}")
    e = r["chain"][n - 1]
    plan = {"agent": r["name"], "from": qbplan.label(r["now"]), "to": qbplan.label(e), "n": n, "target": entry(e)}
    if e.get("closed_until") or not e.get("online", True):
        plan["warning"] = "this entry is closed or its runtime is offline"
    if not apply:
        res = dict(plan, applied=False, would_run=(v.get("local_tools") or {}).get("fallback", {}).get("switch_command", "")
                   .replace("{agent_id}", r["id"]).replace("{n}", str(n)))
    else:
        res = dict(plan, applied=True, **qbplan.board_post("/api/fallback/switch", {"agent_id": r["id"], "n": n}))
    qbplan.log_action("mcp", "switch_agent", {"agent": agent, "runtime_or_model": runtime_or_model, "apply": apply}, res)
    return res


def t_restore_agent(agent, apply=False):
    v = data()
    r = find_agent((v.get("fallback") or {}).get("rows") or [], agent)
    plan = {"agent": r["name"], "from": qbplan.label(r["now"]), "to": qbplan.label(r["own"]), "on_fallback": r["on"] is not None}
    if not apply:
        res = dict(plan, applied=False, would_run=(v.get("local_tools") or {}).get("fallback", {}).get("restore_command", "")
                   .replace("{agent_id}", r["id"]))
    else:
        res = dict(plan, applied=True, **qbplan.board_post("/api/fallback/restore", {"agent_id": r["id"]}))
    qbplan.log_action("mcp", "restore_agent", {"agent": agent, "apply": apply}, res)
    return res


def t_move_antigravity_job(job, account=None, model=None, apply=False):
    if not account and not model:
        raise ValueError("give account (e.g. C1 or C55) and/or model")
    # the board logs this action itself (source "mcp"), dry runs included
    return qbplan.board_post("/api/antigravity/job", {"job": job, "account": account, "model": model, "apply": bool(apply), "via": "mcp"})


def t_rebalance(apply=False):
    plan = qbplan.plan_rebalance(data())
    plan["applied"] = qbplan.apply_rebalance(plan, source="mcp") if apply else []
    plan["dry_run"] = not apply
    qbplan.log_action("mcp", "rebalance", {"apply": apply}, {"chains": len(plan["chains"]), "jobs": len(plan["jobs"]), "applied": plan["applied"]})
    return plan


TOOLS = {
    "quotas": (t_quotas, "Every quota pool the board reads (Claude, Codex, Copilot, OpenRouter, NotebookLM, each Antigravity "
                         "account and model group): % left, reset time, when it runs out at the current pace, and whether that "
                         "is before the reset.",
               {"provider": {"type": "string", "description": "only this provider: claude, codex, copilot, openrouter, notebooklm, antigravity"}}),
    "agents": (t_agents, "Each Multica agent: its own runtime/model, where it runs now, its fallback chain with the room each "
                         "entry's pool has, whether it is on a fallback, and the board's suggested move.", {}),
    "antigravity_jobs": (t_antigravity_jobs, "The scheduled jobs that run inside the Antigravity app (source of truth: their "
                                             "Multica autopilots): account (C1/C55), model, schedule, on/off, sync state with the "
                                             "app, and the room their model's pool has on each account.",
                         {"refresh": {"type": "boolean", "default": False, "description": "re-read from Multica first (about 25 s)"}}),
    "alerts": (t_alerts, "What needs a look: the board's notes and advice, local jobs in error, pools that run dry before they "
                         "reset, and data sources that could not be read.", {}),
    "switch_agent": (t_switch_agent, "Move an agent to one of its fallback entries, through the same command as the board's "
                                     "'Move to fallback' button. Dry run unless apply=true.",
                     {"agent": {"type": "string", "description": "agent name or id"},
                      "runtime_or_model": {"type": "string", "description": "chain position (e.g. 2 or #2), or text matching the entry's runtime or model"},
                      "apply": APPLY}, ["agent", "runtime_or_model"]),
    "restore_agent": (t_restore_agent, "Return an agent to its own model (the board's 'Return' button). Dry run unless apply=true.",
                      {"agent": {"type": "string", "description": "agent name or id"}, "apply": APPLY}, ["agent"]),
    "move_antigravity_job": (t_move_antigravity_job, "Move an Antigravity job to another account and/or model. Dry run: the new "
                                                     "settings block and the sync tool's plan. apply=true writes the block to the "
                                                     "job's Multica autopilot and runs the sync tool's --kontrol; the app itself "
                                                     "changes on the sync tool's nightly run.",
                             {"job": {"type": "string", "description": "job id (kimlik), Multica autopilot id or name"},
                              "account": {"type": "string", "description": "C1 or C55"},
                              "model": {"type": "string", "description": "one of the models antigravity_jobs lists"},
                              "apply": APPLY}, ["job"]),
    "rebalance": (t_rebalance, "Re-plan by remaining quota: reorder each agent's fallback chain by room until reset, and move "
                               "enabled Antigravity jobs to the other account when theirs runs dry before reset. Never adds a "
                               "paid tier. Dry run unless apply=true.", {"apply": APPLY}),
}


def tool_list():
    out = []
    for name, spec in TOOLS.items():
        fn, desc, props = spec[:3]
        req = spec[3] if len(spec) > 3 else []
        ro = name in ("quotas", "agents", "antigravity_jobs", "alerts")
        out.append({"name": name, "description": desc,
                    "inputSchema": {"type": "object", "properties": props, "required": req, "additionalProperties": False},
                    "annotations": {"readOnlyHint": ro, "destructiveHint": False, "idempotentHint": ro, "openWorldHint": False}})
    return out


def handle(msg):
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params.get("protocolVersion") or "2025-06-18", "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "quotaboard", "version": VERSION},
                "instructions": "Read quotas, agents, Antigravity jobs and alerts from the local quotaboard; move work between "
                                "pools. Mutating tools are dry runs unless apply=true; show the dry run to the user before applying."}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": tool_list()}
    if method == "tools/call":
        name, args = params.get("name"), params.get("arguments") or {}
        if name not in TOOLS:
            raise LookupError(f"unknown tool {name}")
        try:
            res = TOOLS[name][0](**args)
            return {"content": [{"type": "text", "text": json.dumps(res, ensure_ascii=False, indent=1, default=str)}]}
        except Exception as e:  # a tool failure is a result the model can read, not a protocol error
            return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    if mid is None:
        return None  # notifications (initialized, cancelled) need no answer
    raise LookupError(f"method not found: {method}")


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            try:
                res = handle(msg)
                if msg.get("id") is None:
                    continue
                reply = {"jsonrpc": "2.0", "id": msg["id"], "result": res}
            except LookupError as e:
                reply = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32601, "message": str(e)}}
            except Exception as e:
                reply = {"jsonrpc": "2.0", "id": msg.get("id"), "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
        sys.stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    main()
