#!/usr/bin/env python3
"""Antigravity scheduled jobs, read and moved through a sync tool that keeps them in Multica (for the holding:
~/Dev/holding/tools/antigravity_esitle.py). Every rule comes from that tool; this file only calls its functions.

  agyjobs.py <sync tool> list                                     jobs, their account, model, schedule and sync state
  agyjobs.py <sync tool> plan <job> [--account A] [--model M]     dry run: what would change and the tool's plan
  agyjobs.py <sync tool> set  <job> [--account A] [--model M]     writes the job's settings block in Multica, then
                                                                  runs `<sync tool> --kontrol` (never --uygula)
<job> is the job's id (kimlik), its Multica autopilot id or its name. Prints one JSON object.
"""
import argparse
import importlib.util
import json
import os
import subprocess
import sys

sys.dont_write_bytecode = True  # never leave a __pycache__ next to the sync tool


def load(tool):
    tool = os.path.abspath(os.path.expanduser(tool))
    sys.path.insert(0, os.path.dirname(tool))
    spec = importlib.util.spec_from_file_location("agy_sync_tool", tool)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod, tool


def models(E):
    cands = [f"gemini-4-{f}-{lvl}" for f in ("carbon", "neon", "hydrogen", "argon") for lvl in ("low", "medium", "high")]
    cands += [f"claude-{f}-5-5-{lvl}" for f in ("opus", "sonnet") for lvl in ("low", "medium", "high")]
    return [m for m in cands if E.MODEL.match(m)]


def state(E):
    mx, warn = E.multica_isleri()
    ag = E.antigravity_isleri()
    durum = E.oku_json(E.DURUM, {})
    return mx, warn, ag, durum, durum.get("son_uygulanan", {})


def find(mx, job):
    key = (job or "").strip()
    for sid, j in mx.items():
        if key in (sid, j["ap_id"]) or key.casefold() == j["ad"].casefold():
            return sid, j
    raise SystemExit(f"no such Antigravity job: {job}")


def job_row(sid, j, ag, pending, warnings):
    a = ag.get(sid)
    return {"id": sid, "autopilot_id": j["ap_id"], "name": j["ad"], "account": j["hesap"], "model": j["model"],
            "schedule": j["zaman"], "enabled": j["acik"],
            "sync": "pending" if pending.get(sid) else "in_sync" if a else "missing",
            "pending": pending.get(sid, []), "warnings": [w for w in warnings if f"'{sid}'" in w],
            "in_app": {"account": a["hesap"], "model": a["model"], "enabled": a["acik"]} if a else None}


def pending_steps(E, mx, ag, son, warn):
    steps, warn2 = E.plan_kur(mx, ag, son, False, silme_guvenli=not warn)
    by_job = {}
    for s in steps:
        by_job.setdefault(s[1]["kimlik"], []).append(E.adim_metni(s))
    return steps, warn2, by_job


def cmd_list(E):
    mx, warn, ag, durum, son = state(E)
    steps, warn2, by_job = pending_steps(E, mx, ag, son, warn)
    warnings = warn + warn2
    jobs = [job_row(sid, j, ag, by_job, warnings) for sid, j in sorted(mx.items(), key=lambda kv: (kv[1]["hesap"], kv[1]["ad"]))]
    return {"jobs": jobs, "pending": [E.adim_metni(s) for s in steps], "warnings": warnings, "accounts": list(E.HESAP),
            "models": models(E), "last_check": durum.get("son_kontrol"), "last_apply": durum.get("son_uygulama")}


def change(E, args):
    mx, warn, ag, durum, son = state(E)
    sid, j = find(mx, args.job)
    acc = (args.account or j["hesap"]).upper()
    model = args.model or j["model"]
    if acc not in E.HESAP:
        raise SystemExit(f"unknown account {acc}; one of {', '.join(E.HESAP)}")
    if not E.MODEL.match(model):
        raise SystemExit(f"model {model} is not one the sync tool accepts: {', '.join(models(E))}")
    new = dict(j, hesap=acc, model=model)
    mx2 = dict(mx, **{sid: new})
    steps, warn2, by_job = pending_steps(E, mx2, ag, son, warn)
    out = {"job": sid, "name": j["ad"], "autopilot_id": j["ap_id"],
           "from": {"account": j["hesap"], "model": j["model"]}, "to": {"account": acc, "model": model},
           "changed": (acc, model) != (j["hesap"], j["model"]),
           "title": f"[Antigravity {acc}] {j['ad']}",
           "block": f"hesap: {acc}\nkimlik: {sid}\nzaman: {j['zaman']}\nmodel: {model}\naçık: {'evet' if j['acik'] else 'hayır'}",
           "plan": by_job.get(sid, []), "other_pending": [E.adim_metni(s) for s in steps if s[1]["kimlik"] != sid],
           "warnings": warn + warn2}
    return out, new


def cmd_plan(E, args):
    return change(E, args)[0]


def cmd_set(E, tool, args):
    out, new = change(E, args)
    if not out["changed"]:
        return dict(out, applied=False, message="Nothing to change.")
    E.mxlib.run(["autopilot", "update", new["ap_id"], "--title", out["title"], "--description", E.aciklama_yaz(new),
                 "--output", "json"])
    r = subprocess.run([sys.executable, tool, "--kontrol"], capture_output=True, text=True, timeout=300,
                       cwd=os.path.dirname(tool))
    return dict(out, applied=True, kontrol=(r.stdout + r.stderr).strip()[-2000:],
                message=f"{out['name']}: Multica now says {out['to']['account']} · {out['to']['model']}. "
                        "The sync tool's nightly run applies it in Antigravity.")


def main():
    p = argparse.ArgumentParser(prog="agyjobs.py")
    p.add_argument("tool")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for name in ("plan", "set"):
        s = sub.add_parser(name)
        s.add_argument("job")
        s.add_argument("--account")
        s.add_argument("--model")
    args = p.parse_args()
    try:
        E, tool = load(args.tool)
        res = cmd_list(E) if args.cmd == "list" else cmd_plan(E, args) if args.cmd == "plan" else cmd_set(E, tool, args)
    except SystemExit as e:  # the sync tool's multica wrapper exits on a failed call
        print(json.dumps({"error": str(e.code) if not isinstance(e.code, int) else f"multica call failed (exit {e.code})"},
                         ensure_ascii=False))
        sys.exit(1)
    print(json.dumps(res, ensure_ascii=False))


if __name__ == "__main__":
    main()
