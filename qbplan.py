"""Quota-aware planning on top of quotaboard's /api/data, shared by the page (suggestions), the MCP server and
`quotaboard.py rebalance`. Pure functions over the JSON the board already serves, plus a tiny client for the running
board's HTTP API. Nothing here reads a quota itself and nothing here spends money: it only ranks pools the board
already reads, and never offers a paid tier (OpenRouter credit, a paid model) as room.

Room of a fallback entry = the % left on the tightest pool that feeds it (Claude: its 5-hour and weekly windows;
Antigravity: the account's pools for the model's group; Codex: 5-hour and weekly; Copilot: the month's premium
requests; Opencode: OpenRouter's free requests, only for `:free` models). A pool "runs dry" when, at the pace of the
last three hours, it reaches 0 before it resets.
"""
import json
import os
import re
import urllib.error
import urllib.request
from datetime import datetime, timezone

ROOM_MIN = 5      # a pool at or under this % is not offered as room
MOVE_ROOM = 30    # an Antigravity job is moved only to an account whose pool has at least this much left
DRY_MOVE_MAX = 60  # a "runs dry" projection on a nearly full pool is one busy hour stretched over the week: no move
HYSTERESIS = 15   # a chain entry moves ahead of another only with this many points more room (no churn on 94 vs 100)
CONFIG_DIR = os.path.expanduser(os.environ.get("QUOTABOARD_CONFIG_DIR", "~/.config/quotaboard"))
ACTION_LOG = os.path.join(CONFIG_DIR, "actions.jsonl")


def agy_group(model):
    """Antigravity quota group of a model (its pools are per group)."""
    m = (model or "").lower()
    if m.startswith("gemini"):
        return "Gemini Models"
    if m.startswith(("claude", "gpt")):
        return "Claude and GPT models"
    return None


def entry_pools(entry, pools):
    """The pools a fallback entry ({runtime, provider, model}) draws on. Paid pools never count."""
    prov, model = entry.get("provider") or "", entry.get("model") or ""
    out = []
    for p in pools:
        if p.get("paid") or p.get("left") is None:
            continue
        if prov == "claude" and p["provider"] == "claude":
            out.append(p)
        elif prov == "antigravity" and p["provider"] == "antigravity" and entry.get("runtime") in (p.get("runtimes") or []) \
                and p.get("group") == agy_group(model):
            out.append(p)
        elif prov in ("codex", "copilot") and p["provider"] == prov:
            out.append(p)
        elif prov == "opencode" and p["provider"] == "openrouter" and p.get("kind") == "free_requests" and model.endswith(":free"):
            out.append(p)
    return out


def entry_room(entry, pools):
    """{room, dry, binding, reset, known}: room is the tightest pool's % left; None when no pool is known."""
    ps = entry_pools(entry, pools)
    if not ps:
        return {"room": None, "dry": False, "binding": None, "reset": None, "known": False}
    tight = min(ps, key=lambda p: p["left"])
    return {"room": round(tight["left"], 1), "dry": any(p.get("dry") for p in ps), "binding": tight["label"],
            "reset": tight.get("reset"), "known": True}


def tier(entry, room):
    """0 usable room, 1 unknown pool, 2 empty or runs dry before reset, 3 closed or offline."""
    if entry.get("closed_until") or not entry.get("online", True):
        return 3
    if not room["known"]:
        return 1
    if room["dry"] or room["room"] <= ROOM_MIN:
        return 2
    return 0


def label(e):
    return f"{e.get('runtime')} {e.get('model')}".strip()


def annotate_fallback(fb, pools):
    """Adds `room` to every entry of every chain and a `suggest` per agent: the chain entry with the most room that
    does not run dry before its reset (ties go to the earlier entry). It is only suggested when the pool the agent is
    on now is unusable, or has HYSTERESIS points less room; an agent on a fallback whose own pool is best is told to
    go back instead."""
    if not fb:
        return fb
    for r in fb.get("rows") or []:
        r["own"]["room"] = entry_room(r["own"], pools)
        best = None
        for k, e in enumerate(r["chain"]):
            e["room"] = entry_room(e, pools)
            if tier(e, e["room"]) == 0 and (best is None or e["room"]["room"] > r["chain"][best]["room"]["room"]):
                best = k
        cur = r["own"] if r.get("on") is None else r["chain"][r["on"]]
        cur_tier, cur_room = tier(cur, cur["room"]), cur["room"]["room"] or 0
        own_ok = tier(r["own"], r["own"]["room"]) == 0
        r["suggest"] = None
        if r.get("on") is not None and own_ok and (best is None or r["own"]["room"]["room"] >= r["chain"][best]["room"]["room"]):
            r["suggest"] = {"restore": True, "target": label(r["own"]), "room": r["own"]["room"]["room"],
                            "pool": r["own"]["room"]["binding"], "reset": r["own"]["room"]["reset"], "urgent": cur_tier >= 2}
        elif best is not None and best != r.get("on") and \
                (cur_tier != 0 or r["chain"][best]["room"]["room"] - cur_room >= HYSTERESIS):
            e = r["chain"][best]
            r["suggest"] = {"n": best + 1, "target": label(e), "room": e["room"]["room"], "pool": e["room"]["binding"],
                            "reset": e["room"]["reset"],
                            "urgent": cur_tier >= 2}  # the pool it is on is empty, closed, or runs dry before its reset
    return fb


def plan_chains(fb, pools):
    """Each agent's chain reordered by room: usable entries first, then unread pools, then empty, dry, closed or offline
    ones; within a tier an entry overtakes another only with HYSTERESIS points more room."""
    out = []
    for r in (fb or {}).get("rows") or []:
        rooms = [entry_room(e, pools) for e in r["chain"]]
        tiers = [tier(e, rooms[k]) for k, e in enumerate(r["chain"])]

        def better(a, b):  # a goes ahead of b: a better tier, or the same tier with HYSTERESIS points more room
            return tiers[a] < tiers[b] or (tiers[a] == tiers[b] and (rooms[a]["room"] or 0) - (rooms[b]["room"] or 0) >= HYSTERESIS)
        order = []
        for k in range(len(r["chain"])):  # insertion that keeps the current order unless the gap is real
            pos = len(order)
            while pos and better(k, order[pos - 1]):
                pos -= 1
            order.insert(pos, k)
        if order == list(range(len(order))):
            continue
        new = [r["chain"][k] for k in order]
        out.append({"agent_id": r["id"], "agent": r["name"],
                    "old": [f"{label(e)} ({_pct(rooms[k])})" for k, e in enumerate(r["chain"])],
                    "new": [f"{label(r['chain'][k])} ({_pct(rooms[k])})" for k in order],
                    "chain": [{"runtime_id": e["runtime_id"], "model": e["model"], "thinking": e.get("thinking") or ""} for e in new]})
    return out


def _pct(room):
    if not room["known"]:
        return "no pool read"
    return f"{room['room']:g}% left" + (", runs dry before reset" if room["dry"] else "")


def account_pools(pools, account, group):
    return [p for p in pools if p["provider"] == "antigravity" and p.get("account") == account and p.get("group") == group
            and p.get("left") is not None]


def plan_jobs(jobs_view, pools):
    """Antigravity jobs to move between accounts: an enabled job whose account's pool for its model group runs dry
    before reset (or is at or under ROOM_MIN) goes to the other account when that one's pool has MOVE_ROOM or more and
    does not run dry. The model stays the same."""
    moves, notes = [], []
    if not jobs_view or not jobs_view.get("jobs"):
        return moves, notes
    accounts = jobs_view.get("account_map") or {}
    off = [j for j in jobs_view["jobs"] if not j.get("enabled")]
    if off:
        notes.append(f"{len(off)} of {len(jobs_view['jobs'])} Antigravity jobs are off; they use no quota and are not moved.")
    for j in jobs_view["jobs"]:
        if not j.get("enabled"):
            continue
        group = agy_group(j.get("model"))
        here = account_pools(pools, accounts.get(j["account"]), group)
        if not here:
            continue
        dry = [p for p in here if p.get("dry") and p["left"] <= DRY_MOVE_MAX]
        tight = dry[0] if dry else min(here, key=lambda p: p["left"])  # name the pool that is the reason
        if not (dry or tight["left"] <= ROOM_MIN):
            continue
        for other, name in accounts.items():
            if other == j["account"]:
                continue
            there = account_pools(pools, name, group)
            if there and not any(p.get("dry") for p in there) and min(p["left"] for p in there) >= MOVE_ROOM:
                moves.append({"job": j["id"], "name": j["name"], "from": j["account"], "to": other, "model": j["model"],
                              "reason": f"{tight['label']} has {tight['left']:g}% left"
                                        + (" and runs dry before it resets" if tight.get("dry") else "")
                                        + f"; {other} has {min(p['left'] for p in there):g}% left"})
                break
    return moves, notes


def plan_rebalance(v):
    pools = v.get("pools") or []
    # A pool that failed to read looks like "unknown room" and would push working entries back for nothing: wait for a
    # full read instead of planning on half of one.
    unread = [k for k, a in (v.get("antigravity") or {}).items() if isinstance(a, dict) and (a.get("error") or not a.get("rows"))]
    if unread:
        return {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "chains": [], "jobs": [],
                "notes": [f"Skipped: Antigravity {', '.join(unread)} could not be read this time; planning waits for a full read."]}
    chains = plan_chains(v.get("fallback"), pools)
    jobs, notes = plan_jobs(v.get("agy_jobs"), pools)
    if v.get("fallback") and not v["fallback"].get("editable"):
        notes.append("Chains live in Multica, not agent files; the board cannot rewrite them, so chain changes are only proposed.")
    return {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "chains": chains, "jobs": jobs, "notes": notes}


# ---------- the running board, over its own HTTP API (loopback only, same token as the page) ----------

def board_url():
    if os.environ.get("QUOTABOARD_URL"):
        return os.environ["QUOTABOARD_URL"].rstrip("/")
    try:
        port = int(json.load(open(os.path.join(CONFIG_DIR, "config.json"), encoding="utf-8")).get("port", 9998))
    except (OSError, ValueError, TypeError):
        port = 9998
    return f"http://127.0.0.1:{port}"


def board_get(path="/api/data", timeout=90):
    with urllib.request.urlopen(board_url() + path, timeout=timeout) as r:
        return json.loads(r.read()) if path.startswith("/api/") else r.read().decode()


def board_post(path, body, timeout=300):
    """POST an action exactly as the page does: the per-page token is read from the page the board serves."""
    m = re.search(r'const TOKEN = "([^"]+)"', board_get("/", timeout=30))
    if not m:
        raise RuntimeError("could not read the board's page token")
    req = urllib.request.Request(board_url() + path, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "X-Quotaboard": m.group(1)})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read())
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get("error")
        except ValueError:
            msg = str(e)
        raise RuntimeError(msg or str(e)) from None


def log_action(source, action, args, result):
    """One JSON line per mutating call (dry runs included) in ~/.config/quotaboard/actions.jsonl."""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    with open(ACTION_LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps({"t": datetime.now(timezone.utc).isoformat(timespec="seconds"), "source": source,
                            "action": action, "args": args, "result": result}, ensure_ascii=False, default=str) + "\n")


def apply_rebalance(plan, source="cli"):
    """Applies a plan through the board's own actions: /api/fallback/chain per agent, /api/antigravity/job per job."""
    done = []
    for c in plan["chains"]:
        try:
            res = board_post("/api/fallback/chain", {"agent_id": c["agent_id"], "chain": c["chain"]})
            done.append({"agent": c["agent"], "ok": True, "message": res.get("message")})
        except Exception as e:
            done.append({"agent": c["agent"], "ok": False, "error": str(e)[:300]})
    for j in plan["jobs"]:
        try:
            res = board_post("/api/antigravity/job", {"job": j["job"], "account": j["to"], "apply": True, "via": source})
            done.append({"job": j["name"], "ok": True, "message": res.get("message")})
        except Exception as e:
            done.append({"job": j["name"], "ok": False, "error": str(e)[:300]})
    return done


def rebalance_main(argv):
    """quotaboard.py rebalance [--apply] [--json]: re-plan fallback chains and Antigravity jobs by remaining quota, from
    the running board's data. Dry run by default; --apply goes through the board's own actions."""
    import argparse
    p = argparse.ArgumentParser(prog="quotaboard.py rebalance", description=rebalance_main.__doc__)
    p.add_argument("--apply", action="store_true", help="apply the plan (default: only print it)")
    p.add_argument("--json", action="store_true", help="print JSON")
    a = p.parse_args(argv)
    plan = plan_rebalance(board_get("/api/data"))
    plan["applied"] = apply_rebalance(plan, source="rebalance") if a.apply and (plan["chains"] or plan["jobs"]) else []
    log_action("rebalance", "rebalance", {"apply": a.apply}, {"chains": len(plan["chains"]), "jobs": len(plan["jobs"]),
                                                                    "applied": plan["applied"]})
    with open(os.path.join(CONFIG_DIR, "rebalance.json"), "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    if a.json:
        print(json.dumps(plan, ensure_ascii=False, indent=1))
        return
    print(f"rebalance {'(applied)' if a.apply else '(dry run)'} {plan['at']}")
    for c in plan["chains"]:
        print(f"- {c['agent']}:\n    now: " + " → ".join(c["old"]) + "\n    new: " + " → ".join(c["new"]))
    for j in plan["jobs"]:
        print(f"- job {j['name']}: {j['from']} → {j['to']} ({j['reason']})")
    if not plan["chains"] and not plan["jobs"]:
        print("- nothing to change")
    for n in plan["notes"]:
        print(f"  note: {n}")
    for d in plan["applied"]:
        print(f"  {'ok' if d['ok'] else 'FAILED'}: {d.get('agent') or d.get('job')}: {d.get('message') or d.get('error')}")
