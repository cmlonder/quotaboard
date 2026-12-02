#!/usr/bin/env python3
"""quotaboard: a local page for LLM spending and quotas, with rule-based advice and confirmed actions.

  quotaboard.py [--port 9998] [--config PATH]   serve http://127.0.0.1:<port>
  quotaboard.py --once                          collect once, print the JSON the page reads, exit

Everything is optional and detected when the tool is installed; ~/.config/quotaboard/config.json
(see config.example.json) only adds what cannot be guessed: Multica, extra Antigravity accounts, stop files, rules.

Sources, each refreshed in its own background thread:
- ccusage (npm i -g ccusage): `blocks --json` (5-hour windows) and `daily --sections daily,weekly` (trend, cost per
  model). `ccusage session` is not used: it reports a session's lifetime total, not what it spent today.
- ~/.claude/projects/**/*.jsonl, read incrementally: tokens per session, hour and model. Cost = tokens weighted by
  Anthropic's price ratios (input 1, output 5, cache write 1.25, cache read 0.1) times each model's unit price,
  fitted from ccusage's own per-model cost, so the totals agree with ccusage.
- Antigravity CLI wrappers (`<cmd> -p /usage`); Codex app-server `account/rateLimits/read`; OpenRouter /api/v1/key
  with opencode's key; the Claude plan tier from ~/.claude.json. Claude's plan percentages are only shown in the
  Claude app; the page lets you type them in.
- Multica (optional): runtimes, agents and runs from its CLI. A Multica session's Claude transcript lives in
  ~/.claude/projects/*multica-workspaces*…-<issue>-<last 12 hex of the run id>-worktree, which ties it to its run.

Actions (POST with the page's token; the server only answers 127.0.0.1 / localhost):
- agent model / thinking level: `multica agent update`, or, when agents are kept as files, rewrite the file and run
  the configured push command;
- cancel a Multica run: `multica issue cancel-task <run id>`;
- toggle a stop file (e.g. a watchdog's STOP flag);
- store the Claude percentages typed in.
Nothing here deletes data or spends money.
"""
import glob
import json
import os
import re
import secrets
import select
import shlex
import shutil
import subprocess
import sys
import threading
import time
import tomllib
import urllib.request
import urllib.parse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.path.join(HERE, "quotaboard.html")
PROVIDER_CATALOG_FILE = os.path.join(HERE, "provider-catalog.json")
CONFIG_DIR = os.path.expanduser("~/.config/quotaboard")
WEIGHT = (1.0, 5.0, 1.25, 0.1)  # input, output, cache write, cache read — relative to the input price
CLAUDE_MODELS = ["claude-sonnet-5-5", "claude-opus-5-5", "claude-haiku-5-5", "claude-fable-5-1"]
THINKING = ["low", "medium", "high", "xhigh", "max"]
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
ACTIVE = ("queued", "dispatched", "running")


def load_provider_catalog():
    with open(PROVIDER_CATALOG_FILE, encoding="utf-8") as f:
        doc = json.load(f)
    providers = doc.get("providers") if isinstance(doc, dict) else None
    if not isinstance(doc, dict) or doc.get("schema_version") != 1 or not isinstance(providers, list):
        raise ValueError("Invalid provider catalog schema.")
    ids = set()
    for p in providers:
        if not isinstance(p, dict) or not p.get("id") or not p.get("name"):
            raise ValueError("Each provider needs an id and name.")
        if p["id"] in ids:
            raise ValueError(f"Duplicate provider id: {p['id']}")
        ids.add(p["id"])
        if p.get("mcp_url"):
            u = urllib.parse.urlsplit(p["mcp_url"])
            if u.scheme not in ("https", "http") or not u.hostname or u.username or u.password:
                raise ValueError(f"Invalid MCP URL for {p['id']}.")
            if u.scheme == "http" and u.hostname not in ("localhost", "127.0.0.1", "::1"):
                raise ValueError(f"Remote MCP endpoints must use HTTPS: {p['id']}.")
    return providers


PROVIDER_CATALOG = load_provider_catalog()
PROVIDERS_BY_ID = {p["id"]: p for p in PROVIDER_CATALOG}

LOCK = threading.Lock()
DATA = {"sources": {}}  # source name -> payload; "sources" -> source name -> {ok, at, error}
LOGIN_LOCK = threading.Lock()
LOGIN_PROCESSES = {}


def x(p):
    return os.path.expanduser(p) if isinstance(p, str) else p


def bootstrap_user_path():
    """Include the interactive user's CLI locations when launched by a GUI/launch agent."""
    shell = os.environ.get("SHELL") or ("/bin/zsh" if os.path.exists("/bin/zsh") else "/bin/sh")
    if not os.path.isfile(shell):
        return
    try:
        result = subprocess.run([shell, "-lc", "printf '\\n__QUOTABOARD_PATH__%s\\n' \"$PATH\""],
                                capture_output=True, text=True, timeout=6, stdin=subprocess.DEVNULL)
        marker = next((line[len("__QUOTABOARD_PATH__"):].strip() for line in result.stdout.splitlines()
                       if line.startswith("__QUOTABOARD_PATH__")), "")
    except Exception:
        marker = ""
    home = os.path.expanduser("~")
    extra = [os.path.join(home, p) for p in (".local/bin", ".cargo/bin", "go/bin", ".npm-global/bin", ".asdf/shims")]
    nvm = os.environ.get("NVM_DIR") or os.path.join(home, ".nvm")
    alias = os.path.join(nvm, "alias", "default")
    try:
        version = open(alias, encoding="utf-8").read().strip()
    except OSError:
        version = ""
    versions = os.path.join(nvm, "versions", "node")
    version_bin = os.path.join(versions, version, "bin") if version and not any(c in version for c in "*?[]") else ""
    if version_bin and os.path.isdir(version_bin):
        extra.append(version_bin)
    else:
        try:
            latest = max((os.path.join(versions, v) for v in os.listdir(versions)
                          if os.path.isdir(os.path.join(versions, v))), key=os.path.getmtime)
            extra.append(os.path.join(latest, "bin"))
        except (OSError, ValueError):
            pass
    merged = []
    for directory in (marker + os.pathsep + os.pathsep.join(extra) + os.pathsep + os.environ.get("PATH", "")).split(os.pathsep):
        directory = directory.strip()
        if directory and directory not in merged:
            merged.append(directory)
    if merged:
        os.environ["PATH"] = os.pathsep.join(merged)


def user_config_path():
    path = x(os.environ.get("QUOTABOARD_CONFIG") or os.path.join(CONFIG_DIR, "config.json"))
    if "--config" in sys.argv:
        path = x(sys.argv[sys.argv.index("--config") + 1])
    return path


def load_config():
    path = user_config_path()
    try:
        cfg = json.load(open(path, encoding="utf-8"))
    except FileNotFoundError:
        cfg = {}
    cfg.setdefault("claude_projects", "~/.claude/projects")
    rules = cfg.setdefault("rules", {})
    rules.setdefault("expensive_models", ["fable"])
    rules.setdefault("opus_allowed_agents", [])
    rules.setdefault("session_share", 0.3)
    rules.setdefault("context_warning", 400_000)
    rules.setdefault("long_run_minutes", 60)
    if "antigravity" not in cfg:  # one plain account when the CLI is installed and nothing is configured
        cfg["antigravity"] = [{"name": "agy", "command": "agy"}] if shutil.which("agy") else []
    m = cfg.get("multica")
    if m is None and shutil.which("multica"):
        cfg["multica"] = m = {}
    if m:
        m.setdefault("command", ["multica"])
        m.setdefault("days", 7)
    return cfg


def save_user_config(cfg):
    path = user_config_path()
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    os.chmod(path, 0o600)


bootstrap_user_path()
CFG = load_config()
PROJECTS = x(CFG["claude_projects"])
MANUAL = os.path.join(CONFIG_DIR, "claude-percentages.json")
SERVICE_CONFIG = os.path.join(CONFIG_DIR, "service-integrations.json")
HOME_DIR = os.path.expanduser("~").replace("/", "-").replace(".", "-")


def now():
    return datetime.now(timezone.utc)


def ts(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")) if s else None


def local(d):
    return d.astimezone() if d else None


def hhmm(d):
    return local(d).strftime("%H:%M") if d else ""


def sh(args, timeout=120, cwd=None, env=None):
    r = subprocess.run([x(a) for a in args], capture_output=True, text=True, timeout=timeout, stdin=subprocess.DEVNULL,
                       cwd=cwd, env=env)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or r.stdout).strip()[:300] or f"exit {r.returncode}")
    return r.stdout


def mx(args, timeout=120):
    return sh(CFG["multica"]["command"] + list(args), timeout=timeout)


def mxjson(args):
    out = mx(list(args) + ["--output", "json"])
    return json.loads(out) if out.strip() else None


def items(obj):
    if isinstance(obj, list):
        return obj
    if isinstance(obj, dict):
        for v in obj.values():
            if isinstance(v, list):
                return v
    return []


class History:
    """Quota readings over time (left %), so a lane can be drawn and a slope projected. One JSON line per reading in
    ~/.config/quotaboard/history.jsonl; kept for 14 days."""
    PATH = os.path.join(CONFIG_DIR, "history.jsonl")
    KEEP = timedelta(days=14)

    def __init__(self):
        self.rows, self.lock = [], threading.Lock()
        try:
            for line in open(self.PATH, encoding="utf-8"):
                try:
                    self.rows.append(json.loads(line))
                except ValueError:
                    pass
        except OSError:
            pass
        self.prune(rewrite=True)

    def prune(self, rewrite=False):
        cut = (now() - self.KEEP).isoformat()
        before = len(self.rows)
        self.rows = [r for r in self.rows if r.get("t", "") >= cut]
        if rewrite and len(self.rows) != before:
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(self.PATH, "w", encoding="utf-8") as f:
                f.writelines(json.dumps(r) + "\n" for r in self.rows)

    def record(self, readings):
        t = now().isoformat(timespec="seconds")
        new = [{"t": t, "k": k, "v": v} for k, v in readings if isinstance(v, (int, float))]
        if not new:
            return
        with self.lock:
            self.rows += new
            os.makedirs(CONFIG_DIR, exist_ok=True)
            with open(self.PATH, "a", encoding="utf-8") as f:
                f.writelines(json.dumps(r) + "\n" for r in new)
            if len(self.rows) > 50_000:
                self.prune(rewrite=True)

    def since(self, hours):
        cut = (now() - timedelta(hours=hours)).isoformat()
        out = defaultdict(list)
        with self.lock:
            for r in self.rows:
                if r["t"] >= cut:
                    out[r["k"]].append([r["t"], r["v"]])
        return out


def pct_value(s):
    try:
        return float(str(s).rstrip("%"))
    except ValueError:
        return None


def put(name, value=None, error=None):
    with LOCK:
        if error is None:
            DATA[name] = value
        DATA["sources"][name] = {"ok": error is None, "at": now().isoformat(), "error": error}


# ---------- sources ----------

def src_blocks():
    since = local(now() - timedelta(days=8)).strftime("%Y%m%d")
    return json.loads(sh(["ccusage", "blocks", "--json", "--since", since, "-O"]))["blocks"]


def src_daily():
    since = local(now() - timedelta(days=21)).strftime("%Y%m%d")
    d = json.loads(sh(["ccusage", "daily", "--json", "--since", since, "-O", "--sections", "daily,weekly"], timeout=240))
    return {"daily": d.get("daily", []), "weekly": d.get("weekly", [])}


def issue_key(t):
    """ABC-93 from the run's work dir (…/abc-93-6f3a2cc5d9b1/worktree); empty for runs without an issue."""
    m = re.search(r"/([a-z]+-\d+)-[0-9a-f]{12}/", "/" + (t.get("relative_work_dir") or ""))
    return m.group(1).upper() if m else ""


def src_multica():
    """Runtimes, agents and the last N days of runs, straight from the Multica CLI."""
    since = now() - timedelta(days=CFG["multica"]["days"])
    runtimes = {r["id"]: {"name": re.sub(r" \([^()]*\)$", "", r.get("name") or "?"),
                          "provider": r.get("provider") or r.get("kind") or ""}
                for r in items(mxjson(["runtime", "list"]))}
    agents = [a for a in items(mxjson(["agent", "list"])) if not a.get("archived_at")]

    def tasks(a):
        try:
            return a, items(mxjson(["agent", "tasks", a["id"], "--limit", "200"]))
        except Exception:
            return a, []
    runs = []
    with ThreadPoolExecutor(6) as pool:
        for a, tlist in pool.map(tasks, agents):
            for t in tlist:
                c = ts(t.get("created_at"))
                if not c or c < since:
                    continue
                u = (t.get("usage") or [{}])[0] if t.get("usage") else {}
                s, e = ts(t.get("started_at")), ts(t.get("completed_at"))
                runs.append({"agent": a["name"], "model": u.get("model") or a.get("model") or "", "status": t["status"],
                             "reason": t.get("failure_reason") or "", "created": t.get("created_at"),
                             "started": t.get("started_at"), "completed": t.get("completed_at"),
                             "minutes": round((e - s).total_seconds() / 60, 1) if s and e else "",
                             "cache_read": u.get("cache_read_tokens", 0), "cache_write": u.get("cache_write_tokens", 0),
                             "input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),
                             "task_id": t["id"], "issue_key": issue_key(t),
                             "session_id": (t.get("result") or {}).get("session_id", "")})
    return {"runtimes": runtimes, "agents": agents, "runs": runs}


def src_issues():
    out, off = {}, 0
    while True:
        d = mxjson(["issue", "list", "--limit", "100", "--offset", str(off)])
        page = items(d)
        for i in page:
            out[i["identifier"]] = {"title": i.get("title", ""), "status": i.get("status")}
        if not (isinstance(d, dict) and d.get("has_more")) or not page:
            return out
        off += len(page)


def agy_usage(cmd):
    out = sh([cmd, "-p", "/usage", "--print-timeout", "30s"], timeout=90)
    rows = []
    for line in out.splitlines():
        p = line.split("\t")
        if len(p) >= 3:
            rows.append({"group": p[0], "limit": p[1], "left": p[2], "reset": p[3].strip() if len(p) > 3 else ""})
    if not rows:
        raise RuntimeError("empty quota table (not signed in?)")
    return rows


def src_antigravity():
    out = {}
    for acc in CFG["antigravity"]:
        try:
            out[acc["name"]] = {"rows": agy_usage(acc["command"])}
        except Exception as e:  # one account failing must not hide the others
            out[acc["name"]] = {"error": str(e)[:200]}
        out[acc["name"]].update({"command": acc["command"], "note": acc.get("note", ""), "runtimes": acc.get("runtimes", [])})
        HIST.record([(f"agy|{acc['name']}|{r['group']}|{limit_name(r['limit'])}", pct_value(r["left"]))
                     for r in out[acc["name"]].get("rows", [])])
    return out


def codex_limits():
    """Codex limits from its own app-server: `account/rateLimits/read` asks the server, no model call."""
    p = subprocess.Popen(["codex", "app-server"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True)
    try:
        for i, (method, params) in enumerate([("initialize", {"clientInfo": {"name": "quotaboard", "version": "1"}}),
                                              ("initialized", None), ("account/read", {}), ("account/rateLimits/read", None)]):
            msg = {"jsonrpc": "2.0", "method": method}
            if method != "initialized":
                msg["id"] = i
            if params is not None:
                msg["params"] = params
            p.stdin.write(json.dumps(msg) + "\n")
        p.stdin.flush()
        got, end = {}, time.time() + 40
        while time.time() < end and len(got) < 2:
            if select.select([p.stdout], [], [], 1)[0]:
                line = p.stdout.readline()
                if not line:
                    break
                o = json.loads(line)
                if o.get("id") in (2, 3):
                    got[o["id"]] = o.get("result") or {}
    finally:
        p.kill()
    acc, lim = (got.get(2) or {}).get("account") or {}, (got.get(3) or {}).get("rateLimits") or {}
    if not lim:
        raise RuntimeError("could not read Codex limits (not signed in?)")
    rows = []
    for key in ("primary", "secondary"):
        w = lim.get(key)
        if w:
            mins = w.get("windowDurationMins") or 0
            name = "5h" if mins == 300 else "weekly" if mins == 10080 else "monthly" if mins >= 40000 else f"{mins}m"
            rows.append({"window": name, "left": 100 - (w.get("usedPercent") or 0),
                         "reset": datetime.fromtimestamp(w["resetsAt"], timezone.utc).isoformat() if w.get("resetsAt") else ""})
    return {"account": (acc.get("email") or "").split("@")[0], "plan": lim.get("planType") or acc.get("planType"),
            "rows": rows}


OPENCODE_AUTH = os.path.expanduser("~/.local/share/opencode/auth.json")


def openrouter_limits():
    """The OpenRouter key opencode signed in with, asked at openrouter.ai's own /key endpoint. The key is sent only
    there and never reaches the page."""
    key = json.load(open(OPENCODE_AUTH))["openrouter"]["key"]
    req = urllib.request.Request("https://openrouter.ai/api/v1/key", headers={"Authorization": f"Bearer {key}"})
    d = json.load(urllib.request.urlopen(req, timeout=20))["data"]
    free = d.get("free_model_daily_requests") or {}
    rows = []
    if free.get("limit"):
        rows.append({"kind": "free_requests", "left": round(100 * free.get("remaining", 0) / free["limit"]),
                     "remaining": free.get("remaining", 0), "limit": free["limit"], "reset": ""})
    lim = d.get("limit")
    rows.append({"kind": "credit", "left": None if not lim else round(100 * (d.get("limit_remaining") or 0) / lim),
                 "remaining": d.get("limit_remaining") or 0, "limit": lim, "reset": ""})
    return {"free_tier": bool(d.get("is_free_tier")), "rows": rows, "usage_month": d.get("usage_monthly", 0)}


def claude_plan():
    try:
        acc = json.load(open(os.path.expanduser("~/.claude.json"))).get("oauthAccount") or {}
    except (OSError, ValueError):
        acc = {}
    tier = acc.get("organizationRateLimitTier") or acc.get("userRateLimitTier") or ""
    try:
        manual = json.load(open(MANUAL, encoding="utf-8"))
    except (OSError, ValueError):
        manual = None
    return {"plan": {"default_claude_max_5x": "Max 5x", "default_claude_max_20x": "Max 20x"}.get(tier, tier or "?"),
            "manual": manual}


def src_quotas():
    out = {"claude": claude_plan()}
    jobs = []
    if shutil.which("codex") and CFG.get("codex", True):
        jobs.append(("codex", codex_limits))
    if os.path.exists(OPENCODE_AUTH) and CFG.get("openrouter", True):
        try:
            if "openrouter" in json.load(open(OPENCODE_AUTH)):
                jobs.append(("openrouter", openrouter_limits))
        except (OSError, ValueError):
            pass
    for name, fn in jobs:
        try:
            out[name] = fn()
        except Exception as e:  # one provider failing must not hide the others
            out[name] = {"error": f"{type(e).__name__}: {e}"[:200]}
    readings = [(f"codex|{r['window']}", r["left"]) for r in (out.get("codex") or {}).get("rows", [])]
    readings += [(f"openrouter|{r['kind']}", r["left"]) for r in (out.get("openrouter") or {}).get("rows", [])]
    HIST.record(readings)
    out["installed"] = {k: bool(shutil.which(k)) for k in ("claude", "codex", "opencode", "gemini", "agy", "ccusage", "multica")}
    return out


def service_config():
    try:
        d = json.load(open(SERVICE_CONFIG, encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_service_config(d):
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    tmp = SERVICE_CONFIG + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(d, f, ensure_ascii=False, indent=2)
        f.write("\n")
    os.replace(tmp, SERVICE_CONFIG)
    os.chmod(SERVICE_CONFIG, 0o600)


def service_key(name, env):
    return service_config().get("credentials", {}).get(name) or os.environ.get(env) or ""


def provider_login_pending(provider):
    with LOGIN_LOCK:
        process = LOGIN_PROCESSES.get(provider)
        return bool(process and process.poll() is None)


def start_provider_login(provider):
    definition = PROVIDERS_BY_ID.get(provider) or {}
    cli_config = definition.get("cli") or {}
    if not cli_config:
        local = next((c for c in service_config().get("local_clis", [])
                      if isinstance(c, dict) and c.get("id") == provider and c.get("enabled", True)), None)
        if local:
            cli_config = {"command": local.get("command"), "login_args": local.get("login_args") or []}
    command = cli_config.get("command")
    arguments = cli_config.get("login_args")
    if not command or not isinstance(arguments, list) or not arguments:
        raise RuntimeError(f"{provider} has no supported CLI sign-in flow.")
    executable = shutil.which(command) if command else None
    if not executable:
        raise RuntimeError(f"{provider} CLI is not installed or not on PATH.")
    with LOGIN_LOCK:
        process = LOGIN_PROCESSES.get(provider)
        if process and process.poll() is None:
            return {"message": "Sign-in is already waiting in your browser.", "pending": True}
        process = subprocess.Popen([executable, *arguments], cwd=os.path.expanduser("~"),
                                   stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                   start_new_session=True)
        LOGIN_PROCESSES[provider] = process
    time.sleep(0.15)
    if process.poll() is not None:
        raise RuntimeError(f"{provider} sign-in exited before opening its browser flow.")
    return {"message": "Sign-in opened in your browser. Approve access there to finish connecting.", "pending": True}


def service_item(name, label, status, **fields):
    return {"id": name, "name": label, "status": status, **fields}


def service_display_name(config, provider, default):
    value = str((config.get("display_names") or {}).get(provider) or "").strip()
    return value[:80] or default


def manual_service(name, label, unit, config):
    m = (config.get("manual") or {}).get(name) or {}
    definition = PROVIDERS_BY_ID.get(name, {})
    label = service_display_name(config, name, label)
    kind = definition.get("kind", "credits")
    if not m:
        return service_item(name, label, "manual", unit=unit, kind=kind, configured=False)
    return service_item(name, label, "manual", unit=m.get("unit") or unit, kind=kind, configured=True,
                        remaining=m.get("remaining"), limit=m.get("limit"), used=m.get("used"),
                        reset_at=m.get("reset_at"), renewal=m.get("renewal"), plan=m.get("plan"),
                        cost=m.get("cost"), currency=m.get("currency") or "USD", at=m.get("at"))


def src_local_clis():
    """Discover catalog and user-registered local CLIs without returning secrets."""
    out = []
    records = [(p["id"], p["name"], p.get("cli") or {}, False, True) for p in PROVIDER_CATALOG]
    records.extend((c["id"], c["name"], {"command": c["command"], "version_args": c.get("version_args") or [],
                                           "login_args": c.get("login_args") or []}, True, c.get("enabled", True))
                   for c in service_config().get("local_clis", [])
                   if isinstance(c, dict) and c.get("id") and c.get("name") and c.get("command"))
    for ident, name, cli, custom, enabled in records:
        command = cli.get("command")
        if not command:
            continue
        path = shutil.which(command) or (x(command) if os.path.isfile(x(command)) and os.access(x(command), os.X_OK) else None)
        row = {"provider": ident, "name": name, "command": command, "custom": custom, "enabled": enabled,
               "installed": bool(path), "path": path, "version": None, "version_error": None,
               "version_args": cli.get("version_args") or [], "login_args": cli.get("login_args") or [],
               "version_args_text": shlex.join(cli.get("version_args") or []),
               "login_args_text": shlex.join(cli.get("login_args") or []),
               "login_pending": provider_login_pending(ident)}
        if not enabled:
            row["version_error"] = "paused"
            out.append(row)
            continue
        if path:
            args = cli.get("version_args") or ["--version"]
            try:
                result = subprocess.run([path, *args], capture_output=True, text=True, timeout=5,
                                        stdin=subprocess.DEVNULL)
                version = (result.stdout or result.stderr).strip().splitlines()
                version_text = version[0] if version else None
                if version_text:
                    try:
                        envelope = json.loads(version_text)
                        payload = envelope.get("data") if isinstance(envelope, dict) and envelope.get("status") == "success" else None
                        if isinstance(payload, dict) and payload.get("usage"):
                            version_text = str(payload["usage"])
                    except (ValueError, AttributeError):
                        pass
                row["version"] = version_text[:120] if version_text else None
                if result.returncode:
                    row["version_error"] = f"version command exited {result.returncode}"
            except Exception as e:
                row["version_error"] = f"{type(e).__name__}: {e}"[:120]
        out.append(row)
    return out


def custom_manual_services(config):
    out = []
    for entry in config.get("custom_manual", []):
        if not isinstance(entry, dict) or not entry.get("id") or not entry.get("name"):
            continue
        configured = any(entry.get(k) not in (None, "") for k in ("remaining", "limit", "used", "reset_at", "renewal", "plan", "cost"))
        out.append(service_item(entry["id"], entry["name"], "manual", configured=configured,
                                kind=entry.get("kind", "credits"), unit=entry.get("unit", "credits"),
                                remaining=entry.get("remaining"), limit=entry.get("limit"), used=entry.get("used"),
                                reset_at=entry.get("reset_at"), renewal=entry.get("renewal"), plan=entry.get("plan"),
                                cost=entry.get("cost"), currency=entry.get("currency") or "USD", at=entry.get("at")))
    return out


def record_service_history(rows):
    """Keep local numeric service readings so the runway can show observed pace."""
    readings = []
    for row in rows:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        if row.get("status") != "connected" and not (row.get("status") == "manual" and row.get("configured")):
            continue
        ident = str(row.get("provider_account_id") or row["id"])
        remaining, limit = row.get("remaining"), row.get("limit")
        if isinstance(limit, (int, float)) and limit > 0:
            if not isinstance(remaining, (int, float)) and isinstance(row.get("used"), (int, float)):
                remaining = max(0, limit - row["used"])
            if isinstance(remaining, (int, float)):
                readings.append((f"service|{ident}|remaining_pct", max(0, min(100, remaining / limit * 100))))
        balance = row.get("balance")
        if balance is None and not (isinstance(limit, (int, float)) and limit > 0) and isinstance(remaining, (int, float)):
            balance = remaining
        if isinstance(balance, (int, float)) and balance >= 0:
            readings.append((f"service|{ident}|balance", balance))
    HIST.record(readings)


def json_path_value(data, path):
    """Read a dot path (data.balance) or JSON Pointer (/data/balance), without evaluation."""
    if not path:
        return None
    if path.startswith("/"):
        parts = [p.replace("~1", "/").replace("~0", "~") for p in path[1:].split("/")]
    else:
        parts = path.split(".")
    current = data
    for part in parts:
        try:
            current = current[int(part)] if isinstance(current, list) else current[part]
        except (KeyError, IndexError, TypeError, ValueError):
            return None
    return current


def custom_api_services(config):
    out = []
    for entry in config.get("api_connectors", []):
        if not isinstance(entry, dict) or not entry.get("id") or not entry.get("name"):
            continue
        ident, name = str(entry["id"]), str(entry["name"])
        if not entry.get("enabled", True):
            out.append(service_item(ident, name, "manual", configured=False, api_connector=True,
                                    disabled=True, kind=entry.get("kind", "credits"), unit=entry.get("unit", "credits")))
            continue
        fields = {"kind": entry.get("kind", "credits"), "unit": entry.get("unit", "credits"),
                  "currency": entry.get("currency") or "USD", "method": "api", "api_connector": True}
        try:
            url = str(entry.get("endpoint") or "")
            headers = {"Accept": "application/json", "User-Agent": "QuotaBoard/1.0"}
            key = str(entry.get("key") or "")
            if key:
                header_name = entry.get("header_name") or "Authorization"
                prefix = str(entry.get("header_prefix") or "").strip()
                headers[header_name] = f"{prefix} {key}".strip()
            request = urllib.request.Request(url, headers=headers, method="GET")
            class NoRedirect(urllib.request.HTTPRedirectHandler):
                def redirect_request(self, req, fp, code, msg, hdrs, newurl):
                    return None
            opener = urllib.request.build_opener(NoRedirect)
            with opener.open(request, timeout=15) as response:
                raw = response.read(1_000_001)
            if len(raw) > 1_000_000:
                raise ValueError("API response exceeds 1 MB.")
            data = json.loads(raw)
            mapping = entry.get("mapping") or {}
            for field in ("balance", "remaining", "limit", "used", "cost"):
                value = json_path_value(data, mapping.get(field, ""))
                if value is not None:
                    if isinstance(value, bool):
                        raise ValueError(f"Mapped {field} must be numeric.")
                    number = float(value)
                    if not (number >= 0 and number <= 1e15):
                        raise ValueError(f"Mapped {field} is outside the supported range.")
                    fields[field] = number
            for field in ("reset_at", "renewal", "plan"):
                value = json_path_value(data, mapping.get(field, ""))
                if value is not None:
                    if field == "plan":
                        fields[field] = str(value)[:120]
                    elif isinstance(value, (int, float)):
                        fields[field] = datetime.fromtimestamp(value / 1000 if value > 10_000_000_000 else value, timezone.utc).isoformat()
                    else:
                        fields[field] = str(value)[:120]
            if fields.get("remaining") is None and fields.get("limit") is not None and fields.get("used") is not None:
                fields["remaining"] = max(0, fields["limit"] - fields["used"])
            if not any(fields.get(k) is not None for k in ("balance", "remaining", "limit", "used", "cost", "reset_at", "renewal", "plan")):
                raise ValueError("None of the configured JSON paths returned a value.")
            fields.update(status="connected", at=now().isoformat(timespec="seconds"))
        except Exception as e:
            code = getattr(e, "code", None)
            fields.update(status="error", error=f"HTTP {code}" if code else f"{type(e).__name__}: {e}"[:180],
                          at=now().isoformat(timespec="seconds"))
        status = fields.pop("status")
        out.append(service_item(ident, name, status, **fields))
    return out


def src_api_connectors():
    rows = custom_api_services(service_config())
    record_service_history(rows)
    return rows


AGENT_MCP = {p["id"]: (p["name"], p["mcp_url"]) for p in PROVIDER_CATALOG if p.get("mcp_url")}


def same_mcp_endpoint(left, right):
    """Allow clients to append tracking query parameters to an otherwise official endpoint."""
    try:
        a, b = urllib.parse.urlsplit(left), urllib.parse.urlsplit(right)
        return (a.scheme.lower(), a.netloc.lower(), a.path.rstrip("/")) == \
               (b.scheme.lower(), b.netloc.lower(), b.path.rstrip("/"))
    except Exception:
        return False


def src_agent_mcp():
    """Report known MCP providers registered for Claude Code and Codex."""
    claude_cli = shutil.which("claude")
    claude_lines = []
    error = None
    if claude_cli:
        try:
            claude_lines = sh([claude_cli, "mcp", "list"], timeout=35).lower().splitlines()
        except Exception as e:
            error = f"{type(e).__name__}: {e}"[:160]
    codex_path = os.path.expanduser("~/.codex/config.toml")
    codex_servers = {}
    if os.path.isfile(codex_path):
        try:
            codex_servers = (tomllib.loads(open(codex_path, encoding="utf-8").read()).get("mcp_servers") or {})
        except Exception:
            error = error or "Codex MCP config could not be parsed."
    managed_codex = (service_config().get("agent_mcp") or {}).get("codex") or {}
    catalog = dict(AGENT_MCP)
    for entry in service_config().get("custom_mcp", []):
        if isinstance(entry, dict) and entry.get("id") and entry.get("name") and entry.get("url"):
            catalog[entry["id"]] = (entry["name"], entry["url"])
    providers = []
    for key, (name, url) in catalog.items():
        if key in PROVIDERS_BY_ID:
            name = service_display_name(service_config(), key, name)
        cl = next((line for line in claude_lines if key in line), "")
        cx = codex_servers.get(key) or {}
        providers.append({"id": key, "name": name, "url": url,
                          "hint": PROVIDERS_BY_ID.get(key, {}).get("mcp_hint"),
                          "clients": {
                              "claude": {"available": bool(claude_cli), "configured": bool(cl),
                                         "managed": bool(cl and cl.strip().startswith(key + ":")),
                                         "connected": bool(cl and "connected" in cl)},
                              "codex": {"available": bool(shutil.which("codex") or os.path.isfile(codex_path)),
                                        "configured": bool(cx), "managed": bool(managed_codex.get(key)),
                                        "connected": False, "url_matches": same_mcp_endpoint(cx.get("url") or "", url) if cx else False}}})
    return {"error": error, "providers": providers,
            "at": now().isoformat(timespec="seconds")}


def src_services():
    """Read-only balances and usage for supported local/provider sources; never returns credentials."""
    cfg, out = service_config(), []

    # TinyFish ships an official local CLI; its wallet command is read-only and uses its own auth store.
    if shutil.which("tinyfish"):
        try:
            d = json.loads(sh(["tinyfish", "wallet", "status"], timeout=25))
            since = (now() - timedelta(days=30)).isoformat(timespec="seconds")
            def usage_count(args):
                try:
                    page = json.loads(sh(args + ["--start-after", since, "--limit", "1000"], timeout=35))
                    return int(page.get("total", len(page.get("items") or [])))
                except Exception:
                    return None
            activity = {"searches": usage_count(["tinyfish", "search", "usage"]),
                        "fetches": usage_count(["tinyfish", "fetch", "usage"]), "since": since}
            out.append(service_item("tinyfish", service_display_name(cfg, "tinyfish", "TinyFish"), "connected", kind="credits", method="cli", balance=float(d.get("available_balance", 0)),
                                    currency=d.get("currency") or "USD", at=d.get("as_of"),
                                    auto_reload=(d.get("auto_reload") or {}).get("state"), rates=d.get("rates", {}).get("meters", []),
                                    activity=activity))
        except Exception as e:
            out.append(service_item("tinyfish", service_display_name(cfg, "tinyfish", "TinyFish"), "error", error=f"{type(e).__name__}: {e}"[:180]))
    else:
        out.append(service_item("tinyfish", service_display_name(cfg, "tinyfish", "TinyFish"), "unavailable", unit="USD"))

    # The official ElevenLabs CLI authenticates with ELEVENLABS_API_KEY. Pass the local
    # QuotaBoard credential only to this subprocess so CLI-first mode stays local.
    key = service_key("elevenlabs", "ELEVENLABS_API_KEY")
    login_pending = provider_login_pending("elevenlabs")
    api_key_saved = bool(key)
    pref = (cfg.get("preferences") or {}).get("elevenlabs", "auto")
    cli_available = bool(shutil.which("elevenlabs"))
    cli_logged = False
    cli_selected = pref != "api"
    try:
        if cli_selected and not cli_available:
            raise PermissionError("Install the ElevenLabs CLI or choose API fallback.")
        if cli_selected:
            if not key:
                raise PermissionError("Add an ElevenLabs API key for the local CLI.")
            cli_env = os.environ.copy()
            cli_env["ELEVENLABS_API_KEY"] = key
            try:
                raw = sh(["elevenlabs", "user", "subscription", "get", "--format", "json"], timeout=25, env=cli_env)
                d = json.loads(raw)
                method = "cli"
                cli_logged = True
            except Exception:
                if pref != "auto" or not key:
                    raise
                req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription",
                                             headers={"xi-api-key": key, "Accept": "application/json"})
                d = json.load(urllib.request.urlopen(req, timeout=20))
                method = "api"
        elif pref == "api":
            if not key:
                raise PermissionError("ElevenLabs API key is not configured.")
            req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription",
                                         headers={"xi-api-key": key, "Accept": "application/json"})
            d = json.load(urllib.request.urlopen(req, timeout=20))
            method = "api"
        else:
            out.append(service_item("elevenlabs", service_display_name(cfg, "elevenlabs", "ElevenLabs"), "needs_auth", unit="characters",
                                    cli_available=cli_available, cli_logged=cli_logged, login_pending=login_pending, preference=pref,
                                    api_key_saved=api_key_saved))
            d = None
            method = None
        if d is None:
            pass
        else:
            used, limit = d.get("character_count"), d.get("character_limit")
            out.append(service_item("elevenlabs", service_display_name(cfg, "elevenlabs", "ElevenLabs"), "connected", kind="usage", plan=d.get("tier"), used=used,
                                    limit=limit, remaining=max(0, limit - used) if isinstance(used, int) and isinstance(limit, int) else None,
                                    unit="characters", reset_at=datetime.fromtimestamp(d["next_character_count_reset_unix"], timezone.utc).isoformat()
                                    if d.get("next_character_count_reset_unix") else None,
                                    overage=(d.get("current_overage") or {}).get("amount"), method=method,
                                    cli_available=cli_available, cli_logged=method == "cli", preference=pref,
                                    login_pending=login_pending,
                                    api_key_saved=api_key_saved,
                                    at=now().isoformat()))
    except Exception as e:
        # Fern-generated CLI errors include a small JSON body on stdout; normalize
        # authentication failures without returning any request details to the UI.
        error_message = str(e)
        error_code = re.search(r'"code"\s*:\s*(\d{3})', error_message)
        if error_code:
            error_message = f"HTTP {error_code.group(1)}"
        try:
            payload = json.loads(error_message)
            code = ((payload.get("error") or {}).get("code"))
            if code:
                error_message = f"HTTP {code}"
        except (ValueError, AttributeError):
            pass
        code = getattr(e, "code", None)
        status = "needs_auth" if isinstance(e, PermissionError) else "error"
        out.append(service_item("elevenlabs", service_display_name(cfg, "elevenlabs", "ElevenLabs"), status,
                                error=f"HTTP {code}" if code else error_message[:180] if status == "error" else None,
                                cli_available=cli_available, cli_logged=False, preference=pref,
                                login_pending=login_pending,
                                api_key_saved=api_key_saved,
                                unit="characters"))

    # Prefer Higgsfield's local account CLI for personal balance; use the org report API as fallback.
    key = service_key("higgsfield", "HIGGSFIELD_ORG_KEY")
    login_pending = provider_login_pending("higgsfield")
    api_key_saved = bool((cfg.get("credentials") or {}).get("higgsfield"))
    pref = (cfg.get("preferences") or {}).get("higgsfield", "auto")
    cli_available, cli_error = bool(shutil.which("higgsfield")), None
    cli_selected = pref == "cli" or (pref == "auto" and cli_available)
    if cli_selected and cli_available:
        try:
            account = json.loads(sh(["higgsfield", "account", "status", "--json"], timeout=20))
            balance = account.get("credits")
            out.append(service_item("higgsfield", service_display_name(cfg, "higgsfield", "Higgsfield"), "connected", kind="credits", method="cli",
                                    balance=float(balance) if balance is not None else None,
                                    currency="credits", plan=account.get("subscription_plan_type"),
                                    cli_available=True, preference=pref, api_key_saved=api_key_saved,
                                    at=now().isoformat(timespec="seconds")))
            cli_selected = False
        except Exception as e:
            cli_error = str(e)
    if cli_selected and cli_error and pref == "cli":
        if key:
            cli_selected = False
        else:
            hint = ("Select a workspace: higgsfield workspace list, then higgsfield workspace set <id>."
                    if "workspace" in cli_error.lower() else "Sign in with `higgsfield auth login`.")
            out.append(service_item("higgsfield", service_display_name(cfg, "higgsfield", "Higgsfield"), "needs_auth", error=hint,
                                    cli_available=cli_available, login_pending=login_pending, preference=pref, api_key_saved=api_key_saved,
                                    unit="credits"))
            cli_selected = False
    if pref == "api" or (pref == "auto" and key and (not cli_available or cli_error)) or (pref == "cli" and key and cli_error):
        if not key:
            out.append(service_item("higgsfield", service_display_name(cfg, "higgsfield", "Higgsfield"), "needs_auth", unit="credits / 30 d",
                                    cli_available=cli_available, login_pending=login_pending, preference=pref, api_key_saved=api_key_saved))
        else:
            try:
                end = now()
                start = end - timedelta(days=30)
                rows, page, d = [], None, {}
                for _ in range(10):
                    params = {"starting_at": start.isoformat(timespec="seconds"),
                              "ending_at": end.isoformat(timespec="seconds"), "limit": 1000}
                    if page:
                        params["page"] = page
                    query = urllib.parse.urlencode(params)
                    req = urllib.request.Request("https://fnf-api-gw.higgsfield.ai/fnf/v1/organization/generation_usage_report?" + query,
                                                 headers={"x-api-key": key, "User-Agent": "QuotaBoard/1.0", "Accept": "application/json"})
                    d = json.load(urllib.request.urlopen(req, timeout=25))
                    rows.extend(d.get("data") or [])
                    page = d.get("next_page") if d.get("has_more") else None
                    if not page:
                        break
                gens = [r for r in rows if r.get("type") == "generation"]
                used = sum(float(r.get("credits") or 0) for r in gens)
                out.append(service_item("higgsfield", service_display_name(cfg, "higgsfield", "Higgsfield"), "connected", kind="usage", method="api", used=round(used, 2),
                                        count=len(gens), unit="credits / 30 d", period_start=d.get("starting_at"),
                                        has_more=bool(page), api_key_saved=api_key_saved, cli_available=cli_available,
                                        preference=pref, at=d.get("generated_at") or now().isoformat()))
            except Exception as e:
                code = getattr(e, "code", None)
                out.append(service_item("higgsfield", service_display_name(cfg, "higgsfield", "Higgsfield"), "error", error=f"HTTP {code}" if code else f"{type(e).__name__}: {e}"[:180],
                                        api_key_saved=api_key_saved, cli_available=cli_available, preference=pref,
                                        unit="credits / 30 d"))
    elif cli_selected and not cli_available:
        out.append(service_item("higgsfield", service_display_name(cfg, "higgsfield", "Higgsfield"), "unavailable", error="Install the Higgsfield CLI or choose API mode.",
                                preference=pref, unit="credits"))
    elif not any(s["id"] == "higgsfield" for s in out):
        hint = None
        if cli_available and cli_error:
            hint = ("Select a workspace: higgsfield workspace list, then higgsfield workspace set <id>."
                    if "workspace" in cli_error.lower() else "Sign in with `higgsfield auth login`.")
        out.append(service_item("higgsfield", service_display_name(cfg, "higgsfield", "Higgsfield"), "needs_auth", unit="credits",
                                error=hint, cli_available=cli_available, preference=pref,
                                api_key_saved=api_key_saved, login_pending=login_pending))

    # Community Suno CLI: read its account billing snapshot locally. QuotaBoard
    # only invokes the read-only credits command; it never generates or edits songs.
    suno_pref = (cfg.get("preferences") or {}).get("suno", "auto")
    suno_cli = shutil.which("suno")
    suno_login_pending = provider_login_pending("suno")
    if suno_pref == "manual":
        out.append(manual_service("suno", "Suno", "credits", cfg))
    elif not suno_cli:
        manual = manual_service("suno", "Suno", "credits", cfg)
        if suno_pref == "auto" and manual.get("configured"):
            out.append(manual)
        else:
            out.append(service_item("suno", service_display_name(cfg, "suno", "Suno"), "unavailable", kind="credits", unit="credits",
                                    preference=suno_pref, cli_available=False))
    else:
        try:
            envelope = json.loads(sh(["suno", "credits", "--json"], timeout=30))
            if envelope.get("status") != "success" or not isinstance(envelope.get("data"), dict):
                raise ValueError("Suno CLI returned an invalid credits response.")
            d = envelope["data"]
            limit, used = d.get("monthly_limit"), d.get("monthly_usage")
            total_left = d.get("total_credits_left", d.get("credits"))
            out.append(service_item("suno", service_display_name(cfg, "suno", "Suno"), "connected", kind="credits",
                                    balance=total_left, remaining=max(0, limit - used) if isinstance(limit, int) and isinstance(used, int) and limit > 0 else None,
                                    limit=limit if isinstance(limit, int) and limit > 0 else None,
                                    used=used if isinstance(limit, int) and isinstance(used, int) and limit > 0 else None,
                                    plan=(d.get("plan") or {}).get("name") if isinstance(d.get("plan"), dict) else d.get("plan"),
                                    reset_at=d.get("renews_on"), unit="credits", currency="credits", method="cli",
                                    cli_available=True, cli_logged=True, preference=suno_pref,
                                    login_pending=suno_login_pending, at=now().isoformat(timespec="seconds")))
        except Exception as e:
            error_message = str(e)
            try:
                payload = json.loads(error_message)
                err = payload.get("error") or {}
                error_message = str(err.get("message") or error_message)
                error_code = str(err.get("code") or "")
            except (ValueError, AttributeError):
                error_code = ""
            needs_auth = error_code.startswith("auth_") or any(x in error_message.lower() for x in ("authentication required", "sign in", "unauthorized", "401"))
            manual = manual_service("suno", "Suno", "credits", cfg)
            if suno_pref == "auto" and manual.get("configured"):
                out.append(manual)
            else:
                out.append(service_item("suno", service_display_name(cfg, "suno", "Suno"), "needs_auth" if needs_auth else "error",
                                        kind="credits", unit="credits", error=None if needs_auth else error_message[:180],
                                        preference=suno_pref, cli_available=True, cli_logged=not needs_auth,
                                        login_pending=suno_login_pending, at=now().isoformat(timespec="seconds")))

    out.extend(src_provider_accounts(cfg))

    # Providers without a verified read adapter can still be tracked manually from the catalog.
    out.extend(manual_service(p["id"], p["name"], p.get("unit", "credits"), cfg)
               for p in PROVIDER_CATALOG if p.get("manual_tracking") and p["id"] != "suno")
    out.extend(custom_manual_services(cfg))
    record_service_history(out)
    return out


def src_provider_accounts(config):
    """Read configured API account profiles without returning their credentials."""
    out = []
    accounts = [x for x in config.get("provider_accounts", []) if isinstance(x, dict) and x.get("enabled", True)]
    for account in accounts[:10]:
        provider, key = account.get("provider"), str(account.get("key") or "")
        if provider not in ("elevenlabs", "higgsfield") or not key:
            continue
        ident = str(account.get("id") or "")
        label = str(account.get("name") or provider)[:80]
        fields = {"provider": provider, "provider_account_id": ident, "method": "api", "api_key_saved": True}
        try:
            if provider == "elevenlabs":
                req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription",
                    headers={"xi-api-key": key, "Accept": "application/json"})
                data = json.load(urllib.request.urlopen(req, timeout=20))
                used, limit = data.get("character_count"), data.get("character_limit")
                fields.update(kind="usage", plan=data.get("tier"), used=used, limit=limit,
                    remaining=max(0, limit-used) if isinstance(used,int) and isinstance(limit,int) else None,
                    unit="characters", reset_at=datetime.fromtimestamp(data["next_character_count_reset_unix"], timezone.utc).isoformat()
                    if data.get("next_character_count_reset_unix") else None, overage=(data.get("current_overage") or {}).get("amount"))
            else:
                end=now(); start=end-timedelta(days=30); rows=[]; page=None; data={}
                for _ in range(10):
                    params={"starting_at":start.isoformat(timespec="seconds"),"ending_at":end.isoformat(timespec="seconds"),"limit":1000}
                    if page: params["page"]=page
                    req=urllib.request.Request("https://fnf-api-gw.higgsfield.ai/fnf/v1/organization/generation_usage_report?"+urllib.parse.urlencode(params),
                        headers={"x-api-key":key,"User-Agent":"QuotaBoard/1.0","Accept":"application/json"})
                    data=json.load(urllib.request.urlopen(req,timeout=25)); rows.extend(data.get("data") or [])
                    page=data.get("next_page") if data.get("has_more") else None
                    if not page: break
                generations=[r for r in rows if r.get("type")=="generation"]
                fields.update(kind="usage",used=round(sum(float(r.get("credits") or 0) for r in generations),2),
                    count=len(generations),unit="credits / 30 d",period_start=data.get("starting_at"),has_more=bool(page))
            fields.update(status="connected",at=now().isoformat(timespec="seconds"))
        except Exception as e:
            fields.update(status="error",error=f"HTTP {getattr(e,'code',None)}" if getattr(e,"code",None) else f"{type(e).__name__}: {e}"[:180])
            fields.setdefault("kind", "usage")
        out.append(service_item(f"account-{ident}", label, fields.pop("status"), **fields))
    return out


def act_agent_mcp(body):
    provider = str(body.get("provider") or "")
    client = str(body.get("client") or "claude")
    cfg = service_config()
    if provider == "custom:add":
        label = str(body.get("name") or "").strip()[:80]
        url = str(body.get("url") or "").strip()[:2048]
        parsed = urllib.parse.urlsplit(url)
        if not label or parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Enter a display name and an HTTPS MCP URL (or a local HTTP URL).")
        if parsed.scheme == "http" and parsed.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise ValueError("HTTP is allowed only for localhost MCP servers; use HTTPS for remote servers.")
        ident = "custom-" + secrets.token_hex(6)
        cfg.setdefault("custom_mcp", []).append({"id": ident, "name": label, "url": url})
        save_service_config(cfg)
        refresh("agent_mcp", src_agent_mcp)
        return {"id": ident, "message": "Custom MCP server added to the catalog. Choose Claude Code or Codex to register it."}
    custom = next((x for x in cfg.get("custom_mcp", []) if x.get("id") == provider), None) if provider.startswith("custom-") else None
    if provider in AGENT_MCP:
        name, url = provider, AGENT_MCP[provider][1]
    elif custom:
        name, url = provider, custom["url"]
    else:
        raise ValueError("unknown MCP provider")
    if custom and body.get("delete_catalog"):
        managed = cfg.get("agent_mcp") or {}
        if any((managed.get(client) or {}).get(name) for client in ("claude", "codex")):
            raise ValueError("Remove this MCP from its agent clients before deleting the catalog entry.")
        cfg["custom_mcp"] = [x for x in cfg.get("custom_mcp", []) if x.get("id") != provider]
        save_service_config(cfg)
        refresh("agent_mcp", src_agent_mcp)
        return {"message": "Custom MCP server removed from the catalog."}
    if client == "codex":
        path = os.path.expanduser("~/.codex/config.toml")
        text = open(path, encoding="utf-8").read() if os.path.isfile(path) else ""
        try:
            data = tomllib.loads(text)
        except Exception as e:
            raise RuntimeError(f"Cannot parse Codex config: {type(e).__name__}")
        servers = data.get("mcp_servers") or {}
        current = servers.get(name)
        cfg = service_config()
        managed = (cfg.get("agent_mcp") or {}).get("codex") or {}
        if body.get("remove"):
            if not managed.get(name) or not current or current.get("url") != url:
                raise RuntimeError("This MCP entry was not created by QuotaBoard or was edited; leaving it untouched.")
            marker = re.compile(rf"^\[mcp_servers\.{re.escape(name)}\]\s*$", re.M)
            match = marker.search(text)
            if not match:
                raise RuntimeError("Managed Codex MCP section was not found; leaving the file untouched.")
            next_section = re.search(r"^\[+[^\n]+\]\s*$", text[match.end():], re.M)
            end = match.end() + next_section.start() if next_section else len(text)
            text = (text[:match.start()].rstrip() + "\n" + text[end:].lstrip("\n"))
            managed.pop(name, None)
        else:
            if current:
                if current.get("url") == url:
                    return {"message": f"{provider} MCP is already configured in Codex."}
                raise RuntimeError("Codex already has this MCP name with a different URL; leaving it untouched.")
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            section = f"[mcp_servers.{name}]\nurl = {json.dumps(url)}\n"
            text = text.rstrip() + "\n\n" + section
            managed[name] = True
        tmp = path + ".quotaboard.tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
        os.chmod(path, 0o600)
        cfg.setdefault("agent_mcp", {})["codex"] = managed
        save_service_config(cfg)
        refresh("agent_mcp", src_agent_mcp)
        return {"message": f"{provider} MCP {'removed from' if body.get('remove') else 'added to'} Codex. Restart Codex to load changes."}
    if client != "claude":
        raise ValueError("unknown MCP client")
    cli = shutil.which("claude")
    if not cli:
        raise RuntimeError("Claude Code CLI is not installed")
    if body.get("remove"):
        result = subprocess.run([cli, "mcp", "remove", "--scope", "user", name],
                                capture_output=True, text=True, timeout=30, stdin=subprocess.DEVNULL)
    else:
        result = subprocess.run([cli, "mcp", "add", "--scope", "user", "--transport", "http", name, url],
                                capture_output=True, text=True, timeout=40, stdin=subprocess.DEVNULL)
    if result.returncode:
        message = (result.stderr or result.stdout).strip()[:300]
        raise RuntimeError(message or "Claude Code could not update MCP configuration")
    refresh("agent_mcp", src_agent_mcp)
    return {"message": f"{provider} MCP {'removed' if body.get('remove') else 'added'} for Claude Code."}


def act_service_integration(body):
    name = str(body.get("provider") or "")
    cfg = service_config()
    creds = cfg.setdefault("credentials", {})
    if name == "provider_account:add":
        provider = str(body.get("account_provider") or "")
        label = str(body.get("name") or "").strip()[:80]
        key = str(body.get("key") or "").strip()
        if not PROVIDERS_BY_ID.get(provider, {}).get("api_accounts") or not label or not key:
            raise ValueError("Choose a provider that supports API accounts and provide a name and API key.")
        accounts = cfg.setdefault("provider_accounts", [])
        if len(accounts) >= 10:
            raise ValueError("A maximum of 10 API accounts is supported.")
        if len(key) > 4096:
            raise ValueError("credential too long")
        ident = "acct-" + secrets.token_hex(6)
        accounts.append({"id": ident, "provider": provider, "name": label, "method": "api", "key": key, "enabled": True})
        save_service_config(cfg)
        refresh("services", src_services)
        return {"id": ident, "message": "Provider API account added."}
    if name.startswith("provider_account:"):
        ident = name.split(":", 1)[1]
        accounts = cfg.setdefault("provider_accounts", [])
        account = next((x for x in accounts if x.get("id") == ident), None)
        if not account:
            raise ValueError("Provider account not found.")
        if body.get("disconnect"):
            cfg["provider_accounts"] = [x for x in accounts if x.get("id") != ident]
        elif "name" in body:
            label = str(body.get("name") or "").strip()[:80]
            if not label: raise ValueError("Account name is required.")
            account["name"] = label
        elif "enabled" in body:
            account["enabled"] = bool(body.get("enabled"))
        save_service_config(cfg)
        refresh("services", src_services)
        return {"message": "Provider API account removed." if body.get("disconnect") else "Provider API account saved."}
    if name in PROVIDERS_BY_ID and not PROVIDERS_BY_ID[name].get("manual_tracking") and "display_name" in body:
        label = str(body.get("display_name") or "").strip()[:80]
        names = cfg.setdefault("display_names", {})
        if label:
            names[name] = label
        else:
            names.pop(name, None)
        save_service_config(cfg)
        refresh("services", src_services)
        return {"message": "Provider display name saved."}
    if name in PROVIDERS_BY_ID and PROVIDERS_BY_ID[name].get("cli_preference") and "preference" in body:
        definition = PROVIDERS_BY_ID[name]
        preference = str(body.get("preference") or "auto")
        allowed = {"auto", "cli"}
        if definition.get("api_key_label"):
            allowed.add("api")
        if definition.get("manual_tracking"):
            allowed.add("manual")
        if preference not in allowed:
            raise ValueError("Choose one of the available local connection methods.")
        cfg.setdefault("preferences", {})[name] = preference
        save_service_config(cfg)
        refresh("services", src_services)
        return {"message": "Provider source preference saved."}
    if name in PROVIDERS_BY_ID and body.get("login"):
        result = start_provider_login(name)
        refresh("services", src_services)
        return result
    if name == "custom:add":
        label = str(body.get("name") or "").strip()[:80]
        kind = str(body.get("kind") or "credits")
        if not label or kind not in ("credits", "usage", "subscription"):
            raise ValueError("Enter a name and a supported category.")
        entry = {"id": "custom-" + secrets.token_hex(6), "name": label, "kind": kind,
                 "unit": str(body.get("unit") or "credits").strip()[:40] or "credits"}
        cfg.setdefault("custom_manual", []).append(entry)
        save_service_config(cfg)
        refresh("services", src_services)
        return {"message": "Custom service added.", "id": entry["id"]}
    if name.startswith("custom-"):
        entries = cfg.setdefault("custom_manual", [])
        entry = next((x for x in entries if x.get("id") == name), None)
        if not entry:
            raise ValueError("Custom service not found.")
        if body.get("disconnect"):
            cfg["custom_manual"] = [x for x in entries if x.get("id") != name]
            save_service_config(cfg)
            refresh("services", src_services)
            return {"message": "Custom service removed."}
        for field in ("remaining", "limit", "used", "cost"):
            raw = body.get(field)
            if raw in (None, ""):
                entry.pop(field, None)
            else:
                value = float(raw)
                if value < 0 or value > 1e12:
                    raise ValueError(f"invalid {field}")
                entry[field] = value
        for field in ("name", "unit", "reset_at", "renewal", "plan", "currency"):
            if field in body:
                value = str(body.get(field) or "").strip()
                if field == "name" and not value:
                    raise ValueError("Name is required.")
                entry[field] = value[:80]
        entry["at"] = now().isoformat(timespec="seconds")
        save_service_config(cfg)
        refresh("services", src_services)
        return {"message": "Custom service saved."}
    if name in PROVIDERS_BY_ID and not PROVIDERS_BY_ID[name].get("manual_tracking"):
        definition = PROVIDERS_BY_ID[name]
        if "display_name" in body:
            label = str(body.get("display_name") or "").strip()[:80]
            names = cfg.setdefault("display_names", {})
            if label:
                names[name] = label
            else:
                names.pop(name, None)
            save_service_config(cfg)
            refresh("services", src_services)
            return {"message": "Provider display name saved."}
        if not definition.get("api_key_label"):
            raise ValueError("This provider does not support API credentials.")
        if body.get("disconnect"):
            creds.pop(name, None)
        elif "key" in body:
            key = str(body.get("key") or "").strip()
            if key:
                if len(key) > 4096:
                    raise ValueError("credential too long")
                creds[name] = key
        save_service_config(cfg)
        refresh("services", src_services)
        return {"message": "Integration saved." if not body.get("disconnect") else "Integration disconnected."}
    if name not in PROVIDERS_BY_ID or not PROVIDERS_BY_ID[name].get("manual_tracking"):
        raise ValueError("unknown integration")
    m = cfg.setdefault("manual", {}).setdefault(name, {})
    if "display_name" in body:
        label = str(body.get("display_name") or "").strip()[:80]
        names = cfg.setdefault("display_names", {})
        if label:
            names[name] = label
        else:
            names.pop(name, None)
    for field in ("remaining", "limit", "used", "cost"):
        raw = body.get(field)
        if raw in (None, ""):
            m.pop(field, None)
        else:
            value = float(raw)
            if value < 0 or value > 1e12:
                raise ValueError(f"invalid {field}")
            m[field] = value
    for field in ("unit", "reset_at", "renewal", "plan", "currency"):
        value = str(body.get(field) or "").strip()
        if value:
            m[field] = value[:100]
        else:
            m.pop(field, None)
    if any(k in m for k in ("remaining", "limit", "used", "unit", "reset_at", "renewal", "plan", "cost", "currency")):
        m["at"] = now().isoformat(timespec="seconds")
    else:
        cfg["manual"].pop(name, None)
    save_service_config(cfg)
    refresh("services", src_services)
    return {"message": "Integration saved."}


# ---------- reminders: unused quota close to its reset ----------

REMIND_FILE = os.path.join(CONFIG_DIR, "reminders.json")  # settings and what was already sent
REMIND_DEFAULT = {"on": True, "min_left": 25, "steps": [72, 24, 6, 1], "short_windows": False}
WINDOW_H = {"5h": 5, "daily": 24, "weekly": 168, "monthly": 720}
TR = (os.environ.get("LANG") or "").lower().startswith("tr")


def remind_state():
    try:
        st = json.load(open(REMIND_FILE, encoding="utf-8"))
    except (OSError, ValueError):
        st = {}
    st["settings"] = {**REMIND_DEFAULT, **(st.get("settings") or {})}
    st.setdefault("sent", {})
    st.setdefault("log", [])
    return st


def remind_save(st):
    os.makedirs(CONFIG_DIR, exist_ok=True)
    tmp = REMIND_FILE + ".tmp"
    json.dump(st, open(tmp, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    os.replace(tmp, REMIND_FILE)


def remind_quotas():
    """Every quota with a known reset: id, name, window, % left, reset time."""
    with LOCK:
        q, agy = DATA.get("quotas") or {}, DATA.get("antigravity") or {}
    out = []
    for r in (q.get("codex") or {}).get("rows", []):
        if r.get("reset") and r.get("left") is not None:
            out.append({"id": f"codex|{r['window']}", "name": "Codex", "window": r["window"], "left": r["left"], "reset": r["reset"]})
    for name, a in agy.items():
        for r in a.get("rows", []):
            left, w = pct_value(r["left"]), limit_name(r["limit"])
            group = r["group"].replace("Claude and GPT models", "Claude / GPT").replace("Gemini Models", "Gemini").replace("Gemini 4 Argon", "Argon")
            if r.get("reset") and left is not None:
                out.append({"id": f"agy|{name}|{r['group']}|{w}", "name": f"Antigravity {name} · {group}", "window": w, "left": left, "reset": r["reset"]})
    # Claude's weekly limit: only from the app's numbers typed in, and only while that reading belongs to this week
    m = (q.get("claude") or {}).get("manual") or {}
    if m.get("weekly") is not None and m.get("weekly_reset") and m.get("at"):
        base, at, wk = ts(m["weekly_reset"]), ts(m["at"]), timedelta(days=7)
        nxt = base + wk * max(0, -(-(now() - base) // wk))
        if nxt - wk <= at:  # typed in after the last reset
            out.append({"id": "claude|weekly", "name": "Claude", "window": "weekly", "left": 100 - m["weekly"], "reset": nxt.isoformat(), "typed": True})
    return out


def when_text(d):
    t = local(d)
    days_tr = ["Pzt", "Sal", "Çar", "Per", "Cum", "Cmt", "Paz"]
    return f"{days_tr[t.weekday()]} {t.strftime('%H:%M')}" if TR else t.strftime("%a %H:%M")


def left_text(h):
    if h >= 48:
        return f"{round(h / 24)} gün" if TR else f"{round(h / 24)} days"
    if h >= 1.5:
        return f"{round(h)} saat" if TR else f"{round(h)} hours"
    return f"{max(1, round(h * 60))} dakika" if TR else f"{max(1, round(h * 60))} minutes"


def remind_text(x, h):
    title = "Kullanılmayan kota" if TR else "Unused quota"
    body = (f"{x['name']}: %{round(x['left'])} kullanılmadı, {left_text(h)} sonra ({when_text(ts(x['reset']))}) yenileniyor."
            if TR else f"{x['name']}: {round(x['left'])}% unused, resets in {left_text(h)} ({when_text(ts(x['reset']))}).")
    if x.get("typed"):
        body += " (uygulamadan girdiğin değere göre)" if TR else " (from the numbers you typed in)"
    return title, body


def notify(title, body):
    """A macOS notification; quietly does nothing elsewhere."""
    if sys.platform != "darwin":
        return False
    esc_ = lambda v: v.replace("\\", "\\\\").replace('"', '\\"')
    script = f'display notification "{esc_(body)}" with title "quotaboard" subtitle "{esc_(title)}" sound name "Glass"'
    try:
        subprocess.run(["osascript", "-e", script], timeout=15, capture_output=True)
        return True
    except Exception:
        return False


def remind_due(st, quotas, t_now):
    """(quota, step, hours left) for every reminder that is due now and not sent yet. Only the nearest step fires:
    a server that was off for a day does not send the 3-day and 1-day reminders at once."""
    cfg, due = st["settings"], []
    steps = sorted({float(v) for v in cfg["steps"] if float(v) > 0}, reverse=True)
    for x in quotas:
        h = (ts(x["reset"]) - t_now).total_seconds() / 3600
        win = WINDOW_H.get(x["window"], 168)
        if h <= 0 or x["left"] < cfg["min_left"] or (win <= 24 and not cfg["short_windows"]):
            continue
        fit = [s for s in steps if s < win and h <= s]
        if not fit:
            continue
        step = min(fit)
        key = f"{x['id']}|{x['reset'][:16]}|{step:g}"
        if key not in st["sent"]:
            due.append((x, step, h, key))
    return due


def src_reminders():
    st = remind_state()
    quotas, t_now = remind_quotas(), now()
    if st["settings"]["on"]:
        for x, step, h, key in remind_due(st, quotas, t_now):
            title, body = remind_text(x, h)
            notify(title, body)
            st["sent"][key] = t_now.isoformat()
            st["log"] = (st["log"] + [{"at": t_now.isoformat(), "id": x["id"], "text": body}])[-30:]
    # forget keys of resets that are long past
    st["sent"] = {k: v for k, v in st["sent"].items() if (t_now - ts(v)).days < 40}
    remind_save(st)
    cfg = st["settings"]
    watch = []
    for x in quotas:
        h = (ts(x["reset"]) - t_now).total_seconds() / 3600
        if h > 0 and x["left"] >= cfg["min_left"] and (WINDOW_H.get(x["window"], 168) > 24 or cfg["short_windows"]):
            watch.append({**x, "hours": round(h, 2)})
    return {"settings": cfg, "log": st["log"][-10:], "watch": sorted(watch, key=lambda w: w["hours"])}


def act_reminders(body):
    st = remind_state()
    cfg = st["settings"]
    if "on" in body:
        cfg["on"] = bool(body["on"])
    if "short_windows" in body:
        cfg["short_windows"] = bool(body["short_windows"])
    if "min_left" in body:
        v = float(body["min_left"])
        if not 0 <= v <= 100:
            raise ValueError("min_left is between 0 and 100")
        cfg["min_left"] = v
    if "steps" in body:
        steps = sorted({float(v) for v in body["steps"]}, reverse=True)
        if not steps or any(v <= 0 or v > 24 * 31 for v in steps) or len(steps) > 6:
            raise ValueError("steps are 1 to 6 hour values between 0 and 744")
        cfg["steps"] = steps
    remind_save(st)
    put("reminders", src_reminders())
    return {"message": "Hatırlatma ayarları kaydedildi." if TR else "Reminder settings saved."}


def act_reminder_test(body):
    ok = notify("Deneme" if TR else "Test", "Bildirimler çalışıyor. Kullanılmayan kota yenilenmeye yaklaşınca böyle haber verilecek." if TR
                else "Notifications work. You will hear like this when unused quota nears its reset.")
    if not ok:
        raise RuntimeError("notifications work only on macOS")
    return {"message": "Deneme bildirimi gönderildi." if TR else "Test notification sent."}


LEVELS = ("low", "medium", "high", "xhigh", "max", "ultra")


def src_catalog():
    """Which models each runtime kind offers and which thinking levels each model takes.
    Claude: a separate thinking level. Antigravity: the level is the model name's suffix (`agy models`).
    Codex: levels per model from its local models cache. Opencode: model names only."""
    cat = {"claude": {"in_name": False, "models": {m: list(THINKING) for m in CLAUDE_MODELS}}}
    cmd = next((a["command"] for a in CFG["antigravity"]), "agy" if shutil.which("agy") else None)
    if cmd:
        try:
            models = {}
            for line in sh([cmd, "models"], timeout=90).splitlines():
                name = line.split("\t")[0].strip()
                if not re.fullmatch(r"[\w.:/-]+", name):
                    continue
                base, _, lvl = name.rpartition("-")
                if base and lvl in LEVELS:
                    models.setdefault(base, []).append(lvl)
                else:
                    models.setdefault(name, [])
            if models:
                cat["antigravity"] = {"in_name": True, "models": {b: sorted(l, key=LEVELS.index) for b, l in models.items()}}
        except Exception:
            pass
    try:
        d = json.load(open(os.path.expanduser("~/.codex/models_cache.json")))
        cat["codex"] = {"in_name": False, "models": {m["slug"]: [l["effort"] for l in m.get("supported_reasoning_levels") or []]
                                                     for m in d.get("models", []) if m.get("slug")}}
    except (OSError, ValueError, KeyError):
        pass
    if shutil.which("opencode"):
        try:
            names = [l.strip() for l in sh(["opencode", "models"], timeout=60).splitlines() if re.fullmatch(r"[\w.:/@+-]+", l.strip())]
            if names:
                cat["opencode"] = {"in_name": False, "models": {n: [] for n in names}}
        except Exception:
            pass
    return cat


def split_model(provider, model, cat):
    """(base, level) for a runtime whose level lives in the model name; (model, None) otherwise."""
    c = cat.get(provider) or {}
    if c.get("in_name"):
        base, _, lvl = model.rpartition("-")
        if base and lvl in (c["models"].get(base) or []):
            return base, lvl
    return model, None


class Scan:
    """Incremental reader of Claude Code transcripts: tokens per (session, UTC hour, model) and session facts."""

    def __init__(self):
        self.offsets, self.seen = {}, set()
        self.use = defaultdict(lambda: [0, 0, 0, 0])  # (sid, hour, model) -> input, output, cache write, cache read
        self.meta = {}

    def session(self, sid, path):
        m = self.meta.get(sid)
        if m is None:
            rel = os.path.relpath(path, PROJECTS).split(os.sep)
            m = self.meta[sid] = {"id": sid, "dir": rel[0], "first": None, "last": None, "title": None,
                                  "first_message": None, "context": 0, "model": None}
        return m

    def run(self):
        cutoff = time.time() - 9 * 86400
        for path in glob.glob(os.path.join(PROJECTS, "**", "*.jsonl"), recursive=True):
            try:
                st = os.stat(path)
            except OSError:
                continue
            if st.st_mtime < cutoff:
                continue
            off = self.offsets.get(path, 0)
            if st.st_size <= off:
                continue
            with open(path, "rb") as f:
                f.seek(off)
                chunk = f.read()
            end = chunk.rfind(b"\n") + 1
            self.offsets[path] = off + end
            fsid = os.path.basename(path)[:-6]
            for raw in chunk[:end].splitlines():
                try:
                    o = json.loads(raw)
                except ValueError:
                    continue
                self.line(o, o.get("sessionId") or fsid, path)

    def line(self, o, sid, path):
        typ = o.get("type")
        if typ == "custom-title":
            self.session(sid, path)["title"] = o.get("customTitle")
            return
        if typ not in ("user", "assistant"):
            return
        m = self.session(sid, path)
        t = o.get("timestamp")
        if t:
            m["first"] = min(m["first"] or t, t)
            m["last"] = max(m["last"] or t, t)
        msg = o.get("message") or {}
        if typ == "user" and m["first_message"] is None and not o.get("isMeta"):
            c = msg.get("content")
            text = c if isinstance(c, str) else " ".join(i.get("text", "") for i in c or [] if isinstance(i, dict))
            if text.strip():
                m["first_message"] = text[:600]
            return
        u, model = msg.get("usage"), msg.get("model")
        if typ != "assistant" or not u or not t or not model or model.startswith("<"):
            return
        key = f"{msg.get('id')}:{o.get('requestId')}"
        if key in self.seen:
            return
        self.seen.add(key)
        v = self.use[(sid, t[:13], model)]
        v[0] += u.get("input_tokens") or 0
        v[1] += u.get("output_tokens") or 0
        v[2] += u.get("cache_creation_input_tokens") or 0
        v[3] += u.get("cache_read_input_tokens") or 0
        if not o.get("isSidechain"):
            m["context"] = (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + \
                (u.get("cache_creation_input_tokens") or 0)
            m["model"] = model

    def snapshot(self):
        return {"use": {k: list(v) for k, v in self.use.items()}, "meta": {k: dict(v) for k, v in self.meta.items()}}


SCAN = Scan()
HIST = History()


def src_scan():
    SCAN.run()
    return SCAN.snapshot()


def read_agent_file(path):
    head = open(path, encoding="utf-8").read().split("---\n")[1]
    meta = {}
    for line in head.strip().splitlines():
        if ": " in line:
            k, v = line.split(": ", 1)
            try:
                meta[k] = json.loads(v)
            except ValueError:
                meta[k] = v.strip()
    return meta


def src_agents():
    """Agents for the model table: from files when Multica's agents are kept as files, else from Multica."""
    m = CFG.get("multica") or {}
    runtimes = (DATA.get("multica") or {}).get("runtimes", {})
    if m.get("agent_files"):
        raw = [{**read_agent_file(p), "file": os.path.basename(p)}
               for p in sorted(glob.glob(os.path.join(x(m["agent_files"]), "*.md")))]
    else:
        raw = (DATA.get("multica") or {}).get("agents") or []
    out = []
    for a in raw:
        rid = a.get("runtime_id") or ""
        rt = runtimes.get(rid, {})
        out.append({"id": a.get("id"), "file": a.get("file"), "fallback": a.get("fallback") if isinstance(a.get("fallback"), list) else None,
                    "name": a.get("name"), "model": a.get("model") or "",
                    "thinking": a.get("thinking_level") or "", "runtime_id": rid, "runtime": rt.get("name", rid[:8] or "?"),
                    "provider": rt.get("provider", "")})
    return out


def src_fallback():
    """Fallback state from the configured status command (contract in README: chains, held, closed, runtimes, events)."""
    fb = (CFG.get("multica") or {}).get("fallback") or {}
    d = json.loads(sh(fb["status_command"], timeout=120))
    events = []
    for line in d.get("events") or []:
        m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d) (.*)", line)
        if m:
            at = datetime.strptime(m.group(1), "%Y-%m-%d %H:%M").astimezone(timezone.utc).isoformat()
            events.append({"at": at, "text": m.group(2)})
    d["events"] = events
    return d


def src_stop_files():
    out = []
    for d in CFG.get("stop_files", []):
        path, log = x(d["path"]), x(d.get("log"))
        lines = []
        if log:
            try:
                lines = open(log, encoding="utf-8", errors="replace").read().splitlines()[-8:]
            except OSError:
                pass
        on = os.path.exists(path)
        out.append({"name": d["name"], "description": d.get("description", ""), "stopped": on, "log": lines,
                    "since": datetime.fromtimestamp(os.path.getmtime(path), timezone.utc).isoformat() if on else None})
    return out


SOURCES = [("blocks", src_blocks, 60), ("scan", src_scan, 60), ("daily", src_daily, 180), ("quotas", src_quotas, 300),
           ("services", src_services, 300), ("api_connectors", src_api_connectors, 900), ("local_clis", src_local_clis, 900),
           ("agent_mcp", src_agent_mcp, 300),
           ("catalog", src_catalog, 6 * 3600),
           ("stop_files", src_stop_files, 30), ("reminders", src_reminders, 300)]
if CFG["antigravity"]:
    SOURCES.append(("antigravity", src_antigravity, 300))
if CFG.get("multica"):
    SOURCES += [("multica", src_multica, 300), ("agents", src_agents, 30), ("issues", src_issues, 600)]
    if (CFG["multica"].get("fallback") or {}).get("status_command"):
        SOURCES.append(("fallback", src_fallback, 60))
NEXT = {}


def refresh(name, fn):
    try:
        put(name, fn())
    except Exception as e:
        put(name, error=f"{type(e).__name__}: {e}"[:400])


def collector(name, fn, every):
    """One thread per source, so a slow one (ccusage daily, ~30 s) does not hold up the others."""
    while True:
        if time.time() >= NEXT.get(name, 0):
            NEXT[name] = time.time() + every
            refresh(name, fn)
        time.sleep(2)


def collect_once():
    threads = [threading.Thread(target=refresh, args=(n, f)) for n, f, _ in SOURCES if n != "agents"]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    if CFG.get("multica"):
        refresh("agents", src_agents)


# ---------- the view ----------

def weight(v):
    return sum(a * b for a, b in zip(v, WEIGHT))


def unit_prices(daily):
    """USD per weighted token, per model, fitted from ccusage's per-model cost over the period."""
    cost, w = defaultdict(float), defaultdict(float)
    for d in daily:
        for b in d.get("modelBreakdowns", []):
            if b.get("cost"):
                cost[b["modelName"]] += b["cost"]
                w[b["modelName"]] += weight([b.get("inputTokens", 0), b.get("outputTokens", 0),
                                             b.get("cacheCreationTokens", 0), b.get("cacheReadTokens", 0)])
    return {m: cost[m] / w[m] for m in cost if w[m]}


def is_multica(d):
    return "multica-workspaces" in d or "multica_workspaces" in d


def kind_of(meta, runs_by_short, runs_by_session):
    """(class, label, run) for a session. Explainable: path, then first message, then age."""
    d, first = meta["dir"], meta.get("first_message") or ""
    if is_multica(d):
        m = re.search(r"-([0-9a-f]{12})-(?:worktree|workdir)$", d)
        run = runs_by_session.get(meta["id"]) or (runs_by_short.get(m.group(1)) if m else None)
        if run:
            return "multica", f"{run['agent']} · {run.get('issue_key') or 'no issue'}", run
        key = re.search(r"-([a-z]+-\d+)-[0-9a-f]{12}-", d)
        return "multica", f"Multica · {key.group(1).upper() if key else '?'} (run not matched)", None
    m = re.match(r'\s*<scheduled-task name="([^"]+)"', first)
    if m:
        return "scheduled", f"Scheduled: {m.group(1)}", None
    if "Task (from the session that started this one)" in first:
        return "side", "Side session (started by another session)", None
    a, b = ts(meta.get("first")), ts(meta.get("last"))
    if a and b and b - a > timedelta(hours=24):
        return "long", "Long-running session", None
    return "interactive", "Interactive session", None


def project_of(d):
    if is_multica(d):
        return "Multica"
    s = d[len(HOME_DIR):].lstrip("-") if d.startswith(HOME_DIR) else d.lstrip("-")
    if s.startswith(("private-tmp", "tmp")):
        return "temp folder"
    return s or "~"


def view():
    with LOCK:
        D = dict(DATA)
        sources = json.loads(json.dumps(DATA["sources"]))
    service_rows = (D.get("services") or []) + (D.get("api_connectors") or [])
    t_now = now()
    today = local(t_now).date().isoformat()
    daily = (D.get("daily") or {}).get("daily", [])
    weekly = (D.get("daily") or {}).get("weekly", [])
    price = unit_prices(daily)
    mu = D.get("multica") or {}
    runs, runtimes = mu.get("runs") or [], mu.get("runtimes") or {}
    issues = D.get("issues") or {}
    agents = [dict(a) for a in D.get("agents") or []]
    for a in agents:  # agents may have been read before the runtimes were
        rt = runtimes.get(a["runtime_id"])
        if rt and not a["provider"]:
            a["provider"], a["runtime"] = rt["provider"], rt["name"]
    scan = D.get("scan") or {"use": {}, "meta": {}}
    runs_by_short = {r["task_id"].replace("-", "")[-12:]: r for r in runs if r.get("task_id")}
    runs_by_session = {r["session_id"]: r for r in runs if r.get("session_id")}

    blocks = [b for b in D.get("blocks") or [] if not b.get("isGap")]
    active = next((b for b in blocks if b.get("isActive")), None)
    w_start = ts(active["startTime"]) if active else None
    sess = {}
    model_today = defaultdict(lambda: {"usd": 0.0, "tokens": 0})
    sess_hours = defaultdict(lambda: defaultdict(float))  # sid -> UTC hour -> usd, last 7 days
    types = {span: {"tokens": [0, 0, 0, 0], "usd": [0.0, 0.0, 0.0, 0.0]} for span in ("today", "week")}
    for (sid, hour, model), v in scan["use"].items():
        h = datetime.fromisoformat(hour + ":00:00+00:00")
        usd = weight(v) * price.get(model, 0)
        s = sess.setdefault(sid, {"today": 0.0, "window": 0.0, "week": 0.0})
        spans = []
        if t_now - h <= timedelta(days=7):
            s["week"] += usd
            sess_hours[sid][hour] += usd
            spans.append("week")
        if local(h).date().isoformat() == today:
            spans.append("today")
        for span in spans:  # what each token type costs: cache reads are most tokens but a tenth of the price
            for i in range(4):
                types[span]["tokens"][i] += v[i]
                types[span]["usd"][i] += v[i] * WEIGHT[i] * price.get(model, 0)
        if local(h).date().isoformat() == today:
            s["today"] += usd
            model_today[model]["usd"] += usd
            model_today[model]["tokens"] += sum(v)
        if w_start and h >= w_start:
            s["window"] += usd
    rows = []
    for sid, s in sess.items():
        meta = scan["meta"].get(sid) or {"id": sid, "dir": "?"}
        if s["week"] < 0.01:
            continue
        cls, label, run = kind_of(meta, runs_by_short, runs_by_session)
        issue = (run or {}).get("issue_key") or ""
        task = re.match(r'\s*<scheduled-task name="([^"]+)"', meta.get("first_message") or "")
        rows.append({"id": sid, "kind": cls, "label": label, "task": task.group(1) if task else None, "title": meta.get("title") or "",
                     "project": project_of(meta.get("dir", "")), "first_message": (meta.get("first_message") or "")[:160],
                     "last": meta.get("last"), "context": meta.get("context", 0), "model": meta.get("model"),
                     "today": round(s["today"], 2), "window": round(s["window"], 2), "week": round(s["week"], 2),
                     "agent": (run or {}).get("agent"), "issue": issue, "issue_title": issues.get(issue, {}).get("title", "")})
    rows.sort(key=lambda r: -r["today"])
    kind_of_sid = {r["id"]: r["kind"] for r in rows}
    hourly = defaultdict(lambda: defaultdict(float))
    for sid, hours in sess_hours.items():
        k = kind_of_sid.get(sid)
        if k:
            for hour, usd in hours.items():
                hourly[hour][k] += usd
    by_kind = defaultdict(lambda: {"today": 0.0, "window": 0.0, "week": 0.0, "sessions": 0})
    for r in rows:
        k = by_kind[r["kind"]]
        for f in ("today", "window", "week"):
            k[f] += r[f]
        k["sessions"] += 1

    run_rows = []
    for r in runs:
        run_rows.append({**{k: r.get(k) for k in ("agent", "model", "status", "reason", "created", "started", "completed",
                                                   "minutes", "task_id", "issue_key")},
                         "tokens": r["cache_read"] + r["cache_write"] + r["input"] + r["output"],
                         "issue_title": issues.get(r.get("issue_key") or "", {}).get("title", "")})
    run_rows.sort(key=lambda r: -r["tokens"])
    live = [r for r in run_rows if r["status"] in ACTIVE]
    for r in live:
        s = ts(r.get("started"))
        r["running_minutes"] = round((t_now - s).total_seconds() / 60) if s else None

    # A window that stopped well before its 5 hours after heavy spending most likely hit the limit
    window = None
    past = [b for b in blocks if not b.get("isActive") and ts(b["startTime"]) > t_now - timedelta(days=7)]
    full = sorted(b["costUSD"] for b in past if b["costUSD"] >= 40 and b.get("actualEndTime")
                  and ts(b["actualEndTime"]) - ts(b["startTime"]) < timedelta(hours=4, minutes=30))
    if CFG.get("window_cap_usd"):
        cap, cap_source = CFG["window_cap_usd"], "config file"
    elif full:
        cap, cap_source = full[len(full) // 2], f"median of {len(full)} windows that look like they hit the limit"
    else:
        cap, cap_source = max((b["costUSD"] for b in past), default=0) or None, "most expensive window of the last 7 days"
    if active:
        rate = (active.get("burnRate") or {}).get("costPerHour") or 0
        end = ts(active["endTime"])
        full_at = t_now + timedelta(hours=max((cap - active["costUSD"]) / rate, 0)) if cap and rate > 0 else None
        window = {"start": active["startTime"], "end": active["endTime"], "usd": round(active["costUSD"], 2),
                  "tokens": active["totalTokens"], "per_hour": round(rate, 2), "models": active.get("models", []),
                  "cap": round(cap, 2) if cap else None, "cap_source": cap_source,
                  "full_at": full_at.isoformat() if full_at else None, "full_before_end": bool(full_at and full_at < end)}
    recent = [{"start": b["startTime"], "end": b.get("actualEndTime"), "close": b["endTime"], "usd": round(b["costUSD"], 2),
               "active": bool(b.get("isActive"))} for b in blocks if ts(b["startTime"]) > t_now - timedelta(days=3)]

    # ccusage also reads Antigravity transcripts and prices some of its models; the Claude plan only cares about claude-*
    def period(d, key):
        bs = d.get("modelBreakdowns", [])
        cl = [b for b in bs if b["modelName"].startswith("claude")]
        toks = lambda b: b.get("inputTokens", 0) + b.get("outputTokens", 0) + b.get("cacheCreationTokens", 0) + b.get("cacheReadTokens", 0)
        return {key: d["period"], "usd": round(sum(b.get("cost", 0) for b in cl), 2), "tokens": sum(toks(b) for b in cl),
                "models": {b["modelName"]: round(b.get("cost", 0), 2) for b in cl},
                "other_tokens": sum(toks(b) for b in bs if not b["modelName"].startswith("claude"))}

    runtime_agents = defaultdict(list)
    for a in agents:
        runtime_agents[a["runtime"]].append(a["name"])
    out = {"now": t_now.isoformat(), "today": today, "window": window, "recent_windows": recent,
           "daily": [period(d, "day") for d in daily], "weekly": [period(w, "week") for w in weekly],
           "by_kind": {k: {f: round(v, 2) if isinstance(v, float) else v for f, v in d.items()} for k, d in by_kind.items()},
           "models_today": {m: {"usd": round(v["usd"], 2), "tokens": v["tokens"]} for m, v in model_today.items()},
           "sessions": rows, "runs": run_rows, "live": live, "antigravity": D.get("antigravity") or {},
           "quotas": D.get("quotas") or {}, "services": service_rows,
           "provider_catalog": PROVIDER_CATALOG, "local_clis": D.get("local_clis") or [],
           "provider_accounts": [{"id": a.get("id"), "provider": a.get("provider"), "name": a.get("name"),
                                  "method": a.get("method", "api"), "enabled": a.get("enabled", True), "credential_saved": bool(a.get("key"))}
                                 for a in service_config().get("provider_accounts", []) if isinstance(a, dict)],
           "custom_apis": [{"id": a.get("id"), "name": a.get("name"), "endpoint": a.get("endpoint"),
                            "kind": a.get("kind"), "unit": a.get("unit"), "currency": a.get("currency"),
                            "header_name": a.get("header_name"), "header_prefix": a.get("header_prefix"),
                            "mapping": a.get("mapping") or {}, "enabled": a.get("enabled", True),
                            "credential_saved": bool(a.get("key"))}
                           for a in service_config().get("api_connectors", []) if isinstance(a, dict)],
           "local_tools": local_tools_view(),
           "agent_mcp": D.get("agent_mcp") or {}, "agents": agents, "stop_files": D.get("stop_files") or [],
           "runtimes": {rt["name"]: {"provider": rt["provider"], "agents": runtime_agents.get(rt["name"], [])}
                        for rt in runtimes.values()},
           "multica": bool(CFG.get("multica")), "model_action": model_mode(), "sources": sources,
           "hourly": {h: {k: round(u, 3) for k, u in d.items()} for h, d in sorted(hourly.items())},
           "token_types": {span: {"tokens": d["tokens"], "usd": [round(u, 2) for u in d["usd"]]} for span, d in types.items()},
           "history": HIST.since(24 * 14),
           "options": {"catalog": catalog_for(agents, runs, D.get("catalog") or {})}}
    out["fallback"] = fallback_view(D.get("fallback"), agents, runtimes, live, t_now)
    out["reminders"] = D.get("reminders")
    out["today_ccusage"] = next((d["usd"] for d in out["daily"] if d["day"] == today), None)
    out["advice"] = advice(out, runs, issues, t_now)
    return out


def fallback_view(fb, agents, runtimes, live, t_now):
    """Who has a fallback chain, who is on one, and each entry's state, ready for the page."""
    conf = (CFG.get("multica") or {}).get("fallback") or {}
    if not conf.get("status_command"):
        return None
    fb = fb or {"chains": {}, "held": {}, "closed": {}, "runtimes": {}, "events": []}
    rts = {rid: {"name": r["name"], "provider": r["provider"], "online": True} for rid, r in runtimes.items()}
    for rid, r in (fb.get("runtimes") or {}).items():
        rts.setdefault(rid, {"name": r.get("name", rid[:8]), "provider": ""})["online"] = bool(r.get("online"))
    closed = {k: v for k, v in (fb.get("closed") or {}).items() if ts(v) and ts(v) > t_now}

    def entry(h):
        rt = rts.get(h.get("runtime_id") or "", {})
        return {"runtime_id": h.get("runtime_id") or "", "model": h.get("model") or "", "thinking": h.get("thinking_level") or "",
                "runtime": rt.get("name", (h.get("runtime_id") or "?")[:8]), "provider": rt.get("provider", ""),
                "online": rt.get("online", True), "closed_until": closed.get(f"{h.get('runtime_id')}|{h.get('model')}")}
    busy = {r["agent"] for r in live}
    rows = []
    for aid, c in (fb.get("chains") or {}).items():
        held = (fb.get("held") or {}).get(aid)
        rows.append({"id": aid, "name": c.get("name"), "own": entry(c.get("own") or {}), "chain": [entry(h) for h in c.get("fallback") or []],
                     "now": entry(c.get("now") or {}), "on": c.get("on"), "held": held, "busy": c.get("name") in busy})
    known = {(a["runtime_id"], a["model"]) for a in agents if a["runtime_id"] and a["model"]}
    for r in rows:
        known |= {(e["runtime_id"], e["model"]) for e in [r["own"]] + r["chain"] if e["runtime_id"] and e["model"]}
    models = defaultdict(set)
    for rid, m in known:
        models[rid].add(m)
    return {"rows": rows, "events": fb.get("events") or [], "editable": bool((CFG.get("multica") or {}).get("agent_files")),
            "runtimes": [{"id": rid, "name": r["name"], "provider": r["provider"], "online": r["online"], "models": sorted(models.get(rid, []))}
                         for rid, r in sorted(rts.items(), key=lambda x: x[1]["name"])],
            "agents_without": sorted(a["name"] for a in agents if not any(r["id"] == a["id"] for r in rows) and a.get("file"))}


def model_mode():
    m = CFG.get("multica") or {}
    return "file" if m.get("agent_files") and m.get("push_command") else "multica" if m else None


def local_tools_view():
    m = CFG.get("multica") or {}
    fb = m.get("fallback") or {}
    return {"multica": {"configured": bool(m), "command": shlex.join(m.get("command") or []),
                         "agent_files": x(m.get("agent_files") or ""), "days": m.get("days", 7),
                         "push_command": shlex.join(m.get("push_command") or []), "commit": m.get("commit", True)},
            "fallback": {"configured": bool(fb), "status_command": shlex.join(fb.get("status_command") or []),
                         "switch_command": shlex.join(fb.get("switch_command") or []),
                         "restore_command": shlex.join(fb.get("restore_command") or [])}}


def catalog_for(agents, runs, cat):
    """The catalog, plus whatever model an agent or run already uses, so a current value is always selectable."""
    out = {p: {"in_name": c["in_name"], "models": {m: list(l) for m, l in c["models"].items()}} for p, c in cat.items()}
    out.setdefault("claude", {"in_name": False, "models": {m: list(THINKING) for m in CLAUDE_MODELS}})
    for a in agents:
        p = a["provider"] or "other"
        c = out.setdefault(p, {"in_name": False, "models": {}})
        base, lvl = split_model(p, a["model"], out)
        if a["model"] and base not in c["models"]:
            c["models"][base] = [lvl] if lvl else ([a["thinking"]] if a["thinking"] else [])
    return out


def other_models(agents, runs):
    seen = {a["model"] for a in agents if a["model"] and a["provider"] != "claude"}
    return sorted(seen | {r["model"] for r in runs if r.get("model") and not r["model"].startswith("claude")})


# ---------- advice: each rule says what it saw and why it matters ----------

def advice(v, runs, issues, t_now):
    """Each entry is a rule id plus the numbers it saw; the page words it in the reader's language."""
    out, R = [], CFG["rules"]

    def add(level, rule, action=None, **p):
        out.append({"level": level, "rule": rule, "p": p, "action": action})

    w = v["window"]
    if w and w.get("full_at") and w["full_before_end"]:
        add("high", "window_fills", at=w["full_at"], end=w["end"], usd=w["usd"], per_hour=w["per_hour"], cap=w["cap"])
    elif w and w.get("cap") and w["usd"] >= 0.7 * w["cap"]:
        add("medium", "window_high", pct=round(100 * w["usd"] / w["cap"]), usd=w["usd"], cap=w["cap"])

    total = v["today_ccusage"] or sum(r["today"] for r in v["sessions"]) or 0
    for r in v["sessions"]:
        if r["kind"] == "multica" or total <= 0:
            continue
        name = r["title"] or r["first_message"][:60] or r["id"][:8]
        share = r["today"] / total
        if share >= R["session_share"] and r["today"] >= 10:
            add("high", "session_share", name=name, pct=round(100 * share), usd=r["today"], total=round(total, 2),
                context=r["context"])
        elif r["context"] >= R["context_warning"] and r["today"] >= 3:
            add("medium", "session_context", name=name, context=r["context"], usd=r["today"])

    expensive = [m.lower() for m in R["expensive_models"]]
    allowed = set(R["opus_allowed_agents"])
    for a in v["agents"]:
        claude = a["provider"] == "claude"
        fix = {"type": "model", "agent": a["name"], "model": "claude-sonnet-5-5" if claude else a["model"],
               "thinking": a["thinking"] or "medium"}
        if claude and any(m in a["model"] for m in expensive):
            add("high", "agent_expensive", fix, agent=a["name"], model=a["model"])
        elif claude and allowed and "opus" in a["model"] and a["name"] not in allowed:
            add("medium", "agent_opus", fix, agent=a["name"], allowed=sorted(allowed))
        elif claude and a["thinking"] in ("high", "xhigh", "max") and a["name"] not in allowed:
            add("low", "agent_thinking", {**fix, "model": a["model"]}, agent=a["name"], thinking=a["thinking"])
    used = defaultdict(int)
    for r in runs:
        if any(m in (r.get("model") or "") for m in expensive) and t_now - (ts(r.get("created")) or t_now) <= timedelta(hours=24):
            used[r["agent"]] += 1
    for name, n in used.items():
        if not any(a["name"] == name and any(m in a["model"] for m in expensive) for a in v["agents"]):
            add("low", "runs_expensive", agent=name, n=n)

    by_issue = defaultdict(list)
    for r in runs:
        if r.get("issue_key"):
            by_issue[r["issue_key"]].append(r)
    for key, rs in by_issue.items():
        rs.sort(key=lambda r: r["created"], reverse=True)
        streak = 0
        for r in rs:
            if r["status"] != "failed":
                break
            streak += 1
        last = ts(rs[0]["created"])
        if streak >= 3 and last and t_now - last <= timedelta(hours=24) and \
                issues.get(key, {}).get("status") not in ("done", "cancelled"):
            add("medium", "issue_failing", issue=key, n=streak, agent=rs[0]["agent"],
                reasons=sorted({(r.get("reason") or "?").split(".")[-1] for r in rs[:streak]}))

    for r in v["live"]:
        if (r.get("running_minutes") or 0) >= R["long_run_minutes"]:
            add("medium", "run_long", {"type": "cancel", "run": r["task_id"], "label": f"{r['agent']} · {r['issue_key']}"},
                agent=r["agent"], issue=r["issue_key"], minutes=r["running_minutes"])

    for name, acc in v["antigravity"].items():
        for row in acc.get("rows") or []:
            if row["left"] not in ("0%", "1%"):
                continue
            g = row["group"].lower()
            uses = (lambda m: "argon" in m) if "argon" in g else (lambda m: m.startswith("gemini") and "argon" not in m) \
                if g.startswith("gemini") else (lambda m: m.startswith("claude") or m.startswith("gpt"))
            hit = [a["name"] for a in v["agents"] if a["runtime"] in acc.get("runtimes", []) and uses(a["model"])]
            if hit or not v["multica"]:
                add("medium", "agy_empty", account=name, group=row["group"], window=limit_name(row["limit"]),
                    left=row["left"], reset=row["reset"], agents=hit)

    fb = v.get("fallback") or {}
    for r in fb.get("rows", []):
        if r["on"] is not None:
            held = r["held"] or {}
            add("medium", "on_fallback", {"type": "restore", "agent_id": r["id"], "agent": r["name"]}, agent=r["name"],
                target=f"{r['now']['runtime']} {r['now']['model']}", since=held.get("since"), back=held.get("back_at"),
                manual=held.get("manual", False))
        elif w and w["full_before_end"] and r["own"]["provider"] == "claude" and r["busy"]:
            n = next((k for k, e in enumerate(r["chain"]) if e["online"] and not e["closed_until"]), None)
            if n is not None:
                e = r["chain"][n]
                add("medium", "pre_switch", {"type": "switch", "agent_id": r["id"], "agent": r["name"], "n": n + 1,
                                             "target": f"{e['runtime']} {e['model']}"},
                    agent=r["name"], at=w["full_at"], target=f"{e['runtime']} {e['model']}")

    sch = v["by_kind"].get("scheduled", {})
    if sch.get("today", 0) >= 5:
        add("low", "scheduled_spend", usd=sch["today"])
    for i, d in enumerate(v["stop_files"]):
        if d["stopped"]:
            add("low", "switch_stopped", {"type": "stop_file", "i": i, "stop": False}, name=d["name"],
                description=d["description"])
    order = {"high": 0, "medium": 1, "low": 2}
    return sorted(out, key=lambda o: order[o["level"]])


def limit_name(s):
    s = s.lower()
    return "weekly" if "weekly" in s else "5h" if "five hour" in s else s


def fmt_reset(s):
    t = local(ts(s)) if s else None
    return t.strftime("%a %d %b %H:%M") if t else "unknown"


# ---------- actions ----------

def act_model(body):
    mode = model_mode()
    if not mode:
        raise ValueError("Multica is not configured")
    agents = {a["name"]: a for a in src_agents()}
    a = agents.get(body.get("agent", ""))
    if not a:
        raise ValueError("no such agent")
    model, thinking = body.get("model", ""), body.get("thinking", "") or ""
    cat = catalog_for(list(agents.values()), [], DATA.get("catalog") or {})
    c = cat.get(a["provider"] or "other") or {"in_name": False, "models": {}}
    if model not in c["models"]:
        raise ValueError(f"{model} is not offered on {a['runtime']}")
    levels = c["models"][model]
    if thinking and thinking not in levels:
        raise ValueError(f"{model} does not take thinking level {thinking}")
    if c["in_name"]:  # Antigravity: the level is part of the model name
        if levels and not thinking:
            raise ValueError(f"pick a thinking level for {model}")
        model, thinking = (f"{model}-{thinking}" if thinking else model), ""
    if (model, thinking) == (a["model"], a["thinking"]):
        return {"message": "Nothing to change."}
    old = a["model"] + (f" / {a['thinking']}" if a["thinking"] else "")
    new = model + (f" / {thinking}" if thinking else "")
    note = ""
    if mode == "multica":
        mx(["agent", "update", a["id"], "--model", model, "--thinking-level", thinking], timeout=60)
    else:
        m = CFG["multica"]
        path = os.path.join(x(m["agent_files"]), a["file"])
        text = open(path, encoding="utf-8").read()
        _, head, rest = text.split("---\n", 2)
        head = re.sub(r'^model: .*$', f"model: {json.dumps(model)}", head, count=1, flags=re.M)
        head = re.sub(r'^thinking_level: .*$', f"thinking_level: {json.dumps(thinking)}", head, count=1, flags=re.M)
        open(path, "w", encoding="utf-8").write(f"---\n{head}---\n{rest}")
        repo = os.path.dirname(path)
        try:
            sh(m["push_command"], timeout=300, cwd=repo)
        except Exception as e:
            open(path, "w", encoding="utf-8").write(text)  # push refused: keep the file and Multica equal
            raise RuntimeError(f"push failed, file restored: {e}")
        if m.get("commit", True):
            c = subprocess.run(["git", "commit", "--only", "-m", f"quotaboard: {a['name']} {old} → {new}", "--", path],
                               capture_output=True, text=True, cwd=repo)
            note = " File committed." if c.returncode == 0 else " Commit failed: " + (c.stderr or c.stdout).strip()[:200]
    NEXT["multica"] = 0
    return {"message": f"{a['name']}: {old} → {new}. Multica updated.{note} To undo, pick the old value and apply again."}


def act_cancel(body):
    rid = body.get("run", "")
    if not CFG.get("multica") or not UUID.match(rid):
        raise ValueError("invalid run id")
    out = mx(["issue", "cancel-task", rid], timeout=60)
    NEXT["multica"] = 0
    return {"message": "Run cancelled. The issue stays; it can be rerun in Multica.", "output": out[-600:]}


def act_stop_file(body):
    i, files = body.get("i"), CFG.get("stop_files", [])
    if not isinstance(i, int) or not 0 <= i < len(files):
        raise ValueError("no such stop file")
    d, path = files[i], x(files[i]["path"])
    if body.get("stop"):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(f"Stopped from quotaboard, {local(now()).isoformat(timespec='minutes')}\n")
        return {"message": f"{d['name']} stopped."}
    if os.path.exists(path):
        os.remove(path)  # only the stop flag itself
    return {"message": f"{d['name']} started."}


def act_claude_percentages(body):
    """The Claude app's percentages, typed in by hand; the page shows them with their age. Local file only."""
    vals = {}
    for k in ("five_hour", "weekly", "weekly_model"):
        val = body.get(k)
        if val not in (None, ""):
            val = float(val)
            if not 0 <= val <= 100:
                raise ValueError("a percentage is between 0 and 100")
            vals[k] = val
    # the weekly reset moment the app shows; the page repeats it every seven days. Kept across saves.
    wr = body.get("weekly_reset")
    if wr:
        vals["weekly_reset"] = datetime.fromisoformat(str(wr).replace("Z", "+00:00")).isoformat()
    elif wr is None:
        try:
            old = json.load(open(MANUAL, encoding="utf-8")).get("weekly_reset")
        except (OSError, ValueError):
            old = None
        if old:
            vals["weekly_reset"] = old
    os.makedirs(CONFIG_DIR, exist_ok=True)
    json.dump({**vals, "at": now().isoformat()}, open(MANUAL, "w", encoding="utf-8"), indent=1)
    with LOCK:
        DATA.setdefault("quotas", {})["claude"] = claude_plan()
    return {"message": "Saved. Type them in again when the app's numbers change; the page shows their age."}


def act_antigravity_accounts(body):
    raw = body.get("accounts")
    if not isinstance(raw, list) or len(raw) > 20:
        raise ValueError("Provide up to 20 Antigravity accounts.")
    accounts, names = [], set()
    for item in raw:
        if not isinstance(item, dict):
            raise ValueError("Invalid account entry.")
        name = str(item.get("name") or "").strip()[:60]
        command = str(item.get("command") or "").strip()[:500]
        if not name or not command or "\n" in command or "\r" in command:
            raise ValueError("Each account needs a name and one executable path.")
        if name.casefold() in names:
            raise ValueError("Account names must be unique.")
        names.add(name.casefold())
        accounts.append({"name": name, "command": command, "note": str(item.get("note") or "").strip()[:180],
                         "runtimes": [str(x)[:100] for x in item.get("runtimes", []) if str(x).strip()][:20]})
    CFG["antigravity"] = accounts
    save_user_config(CFG)
    if accounts:
        refresh("antigravity", src_antigravity)
    else:
        with LOCK:
            DATA["antigravity"] = {}
            DATA["sources"].pop("antigravity", None)
    return {"message": "Antigravity accounts saved."}


def parse_local_command(value, label, *, required=True):
    if not isinstance(value, str) or len(value) > 2000 or "\n" in value or "\r" in value:
        raise ValueError(f"{label} must be a single command line.")
    try:
        tokens = shlex.split(value)
    except ValueError as e:
        raise ValueError(f"{label}: {e}")
    if not tokens:
        if required:
            raise ValueError(f"{label} is required.")
        return []
    executable = x(tokens[0])
    if not shutil.which(executable):
        raise ValueError(f"Executable not found for {label}: {tokens[0]}")
    tokens[0] = executable
    return tokens


def parse_cli_executable(value):
    if not isinstance(value, str) or len(value) > 1000 or "\n" in value or "\r" in value:
        raise ValueError("CLI executable must be a single-line command or path.")
    try:
        tokens = shlex.split(value)
    except ValueError as e:
        raise ValueError(f"CLI executable: {e}")
    if len(tokens) != 1 or not tokens[0] or any(ord(c) < 32 for c in tokens[0]):
        raise ValueError("Enter one CLI executable or path.")
    return x(tokens[0])


def parse_cli_args(value, label, *, required=False):
    if not isinstance(value, str) or len(value) > 1200 or "\n" in value or "\r" in value:
        raise ValueError(f"{label} must be a single argument line.")
    try:
        args = shlex.split(value)
    except ValueError as e:
        raise ValueError(f"{label}: {e}")
    if required and not args:
        raise ValueError(f"{label} is required.")
    if any(any(ord(c) < 32 for c in arg) for arg in args):
        raise ValueError(f"{label} contains an invalid character.")
    return args


def act_local_cli(body):
    cfg = service_config()
    entries = cfg.setdefault("local_clis", [])
    ident = str(body.get("provider") or "")
    if ident == "custom:add":
        if len(entries) >= 20:
            raise ValueError("You can register up to 20 local CLI tools.")
        name = str(body.get("name") or "").strip()[:80]
        command = parse_cli_executable(body.get("command"))
        if not name:
            raise ValueError("A display name is required.")
        if any(str(c.get("name") or "").casefold() == name.casefold() for c in entries if isinstance(c, dict)):
            raise ValueError("A local CLI with that name already exists.")
        entry = {"id": "localcli-" + secrets.token_hex(6), "name": name, "command": command,
                 "version_args": parse_cli_args(body.get("version_args", "--version"), "Version arguments"),
                 "login_args": parse_cli_args(body.get("login_args", ""), "Sign-in arguments"), "enabled": True}
        entries.append(entry)
        save_service_config(cfg)
        refresh("local_clis", src_local_clis)
        return {"id": entry["id"], "message": "Local CLI registered. It will not read usage without a provider adapter."}
    entry = next((c for c in entries if isinstance(c, dict) and c.get("id") == ident), None)
    if not entry:
        raise ValueError("Local CLI entry not found.")
    if body.get("login"):
        result = start_provider_login(ident)
        refresh("local_clis", src_local_clis)
        return result
    if body.get("remove"):
        cfg["local_clis"] = [c for c in entries if c.get("id") != ident]
        save_service_config(cfg)
        refresh("local_clis", src_local_clis)
        return {"message": "Local CLI entry removed. The executable was left installed."}
    if "enabled" in body:
        entry["enabled"] = bool(body.get("enabled"))
    if "name" in body:
        name = str(body.get("name") or "").strip()[:80]
        if not name:
            raise ValueError("A display name is required.")
        entry["name"] = name
    if "command" in body:
        entry["command"] = parse_cli_executable(body.get("command"))
    if "version_args" in body:
        entry["version_args"] = parse_cli_args(body.get("version_args"), "Version arguments")
    if "login_args" in body:
        entry["login_args"] = parse_cli_args(body.get("login_args"), "Sign-in arguments")
    save_service_config(cfg)
    refresh("local_clis", src_local_clis)
    return {"message": "Local CLI settings saved."}


def validate_api_endpoint(value):
    url = str(value or "").strip()
    if not url or len(url) > 2048 or any(ord(c) < 32 for c in url):
        raise ValueError("Enter an API endpoint URL.")
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in ("https", "http") or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
        raise ValueError("Use an HTTPS URL (HTTP is allowed only for localhost); do not include credentials or fragments.")
    if parsed.scheme == "http" and parsed.hostname.lower() not in ("localhost", "127.0.0.1", "::1"):
        raise ValueError("HTTP is allowed only for localhost API endpoints.")
    sensitive = {"key", "api_key", "token", "access_token", "secret", "authorization", "auth"}
    if any(k.lower() in sensitive for k, _ in urllib.parse.parse_qsl(parsed.query, keep_blank_values=True)):
        raise ValueError("Put API credentials in the header field, not in the URL query.")
    return url


def api_connector_values(body, existing=None):
    existing = existing or {}
    name = str(body.get("name") or existing.get("name") or "").strip()[:80]
    if not name:
        raise ValueError("API connection name is required.")
    endpoint = validate_api_endpoint(body.get("endpoint", existing.get("endpoint")))
    kind = str(body.get("kind", existing.get("kind", "credits")))
    if kind not in ("credits", "usage", "subscription"):
        raise ValueError("Choose a supported data category.")
    unit = str(body.get("unit", existing.get("unit", "credits")) or "credits").strip()[:40]
    currency = str(body.get("currency", existing.get("currency", "USD")) or "USD").strip()[:8]
    header_name = str(body.get("header_name", existing.get("header_name", "Authorization")) or "").strip()[:80]
    if header_name and (not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", header_name) or
                        header_name.lower() in {"host", "content-length", "connection", "transfer-encoding"}):
        raise ValueError("Enter a valid non-hop-by-hop HTTP header name.")
    header_prefix = str(body.get("header_prefix", existing.get("header_prefix", "Bearer")) or "").strip()[:40]
    if any(ord(c) < 32 for c in header_prefix):
        raise ValueError("Header prefix contains an invalid character.")
    mapping = dict(existing.get("mapping") or {})
    if "mapping" in body and isinstance(body["mapping"], dict):
        mapping = body["mapping"]
    else:
        for field in ("balance", "remaining", "limit", "used", "cost", "reset_at", "renewal", "plan"):
            if field in body:
                mapping[field] = body[field]
    clean_mapping = {}
    for field in ("balance", "remaining", "limit", "used", "cost", "reset_at", "renewal", "plan"):
        path = str(mapping.get(field) or "").strip()[:250]
        if "\n" in path or "\r" in path or any(ord(c) < 32 for c in path):
            raise ValueError(f"Invalid JSON path for {field}.")
        clean_mapping[field] = path
    if not any(clean_mapping.get(f) for f in ("balance", "remaining", "limit", "used", "cost")):
        raise ValueError("Map at least one amount field: balance, remaining, limit, used, or cost.")
    key = str(body.get("key") or "").strip()
    if len(key) > 8192:
        raise ValueError("API credential is too long.")
    if any(ord(c) < 32 for c in key):
        raise ValueError("API credential contains an invalid character.")
    if body.get("clear_key"):
        key = ""
    elif not key:
        key = str(existing.get("key") or "")
    if key and not header_name:
        raise ValueError("Set an HTTP header name to send the API key securely.")
    return {"name": name, "endpoint": endpoint, "kind": kind, "unit": unit, "currency": currency,
            "header_name": header_name, "header_prefix": header_prefix, "mapping": clean_mapping, "key": key}


def act_custom_api(body):
    cfg = service_config()
    entries = cfg.setdefault("api_connectors", [])
    ident = str(body.get("id") or "")
    if body.get("remove"):
        if not any(isinstance(c, dict) and c.get("id") == ident for c in entries):
            raise ValueError("API connection not found.")
        cfg["api_connectors"] = [c for c in entries if c.get("id") != ident]
        save_service_config(cfg)
        refresh("api_connectors", src_api_connectors)
        return {"message": "API connection and saved credential removed."}
    existing = next((c for c in entries if isinstance(c, dict) and c.get("id") == ident), None) if ident else None
    if ident and not existing:
        raise ValueError("API connection not found.")
    if "enabled" in body and existing and len(body) == 2:
        existing["enabled"] = bool(body.get("enabled"))
        save_service_config(cfg)
        refresh("api_connectors", src_api_connectors)
        return {"message": "API connection state saved."}
    if len(entries) >= 30 and not existing:
        raise ValueError("You can add up to 30 generic API connections.")
    values = api_connector_values(body, existing)
    if existing:
        existing.update(values)
    else:
        values.update(id="api-" + secrets.token_hex(6), enabled=True)
        entries.append(values)
        ident = values["id"]
    save_service_config(cfg)
    refresh("api_connectors", src_api_connectors)
    return {"id": ident, "message": "Read-only API connection saved and checked."}


SOURCE_LOCK = threading.Lock()


def ensure_collector(name, fn, every):
    with SOURCE_LOCK:
        if any(current == name for current, _, _ in SOURCES):
            return
        SOURCES.append((name, fn, every))
        threading.Thread(target=collector, args=(name, fn, every), daemon=True, name=f"source-{name}").start()


def act_local_tools(body):
    m = CFG.get("multica")
    if not isinstance(m, dict):
        m = CFG["multica"] = {}
    command = parse_local_command(body.get("multica_command"), "Multica command")
    try:
        days = int(body.get("days", 7))
    except (TypeError, ValueError):
        raise ValueError("Days must be a number from 1 to 90.")
    if not 1 <= days <= 90:
        raise ValueError("Days must be a number from 1 to 90.")
    agent_files = str(body.get("agent_files") or "").strip()[:1000]
    if "\n" in agent_files or "\r" in agent_files:
        raise ValueError("Agent files path must be a single line.")
    push_command = parse_local_command(body.get("push_command", ""), "Push command", required=bool(agent_files))
    fb = m.get("fallback")
    fallback_commands = None
    if fb:
        status = parse_local_command(body.get("fallback_status"), "Fallback status command")
        switch = parse_local_command(body.get("fallback_switch"), "Fallback switch command")
        restore = parse_local_command(body.get("fallback_restore"), "Fallback restore command")
        if "{agent_id}" not in switch or "{n}" not in switch or "{agent_id}" not in restore:
            raise ValueError("Fallback switch needs {agent_id} and {n}; restore needs {agent_id}.")
        fallback_commands = (status, switch, restore)
    m.update(command=command, days=days, agent_files=agent_files or None, push_command=push_command,
             commit=bool(body.get("commit")))
    if fb and fallback_commands:
        fb.update(status_command=fallback_commands[0], switch_command=fallback_commands[1],
                  restore_command=fallback_commands[2])
    save_user_config(CFG)
    for name, fn, every in (("multica", src_multica, 300), ("agents", src_agents, 30), ("issues", src_issues, 600),
                            ("local_clis", src_local_clis, 900)):
        ensure_collector(name, fn, every)
    NEXT["multica"] = 0
    refresh("multica", src_multica)
    refresh("agents", src_agents)
    refresh("issues", src_issues)
    if fb:
        ensure_collector("fallback", src_fallback, 60)
        NEXT["fallback"] = 0
        refresh("fallback", src_fallback)
    return {"message": "Local tool settings saved. Commands run only when their related actions are used."}


def fb_conf():
    fb = (CFG.get("multica") or {}).get("fallback") or {}
    if not fb.get("status_command"):
        raise ValueError("fallback is not configured")
    return fb


def fb_agent(body):
    aid = body.get("agent_id", "")
    rows = {r["id"]: r for r in (fallback_view(DATA.get("fallback"), DATA.get("agents") or [],
                                                (DATA.get("multica") or {}).get("runtimes") or {}, [], now()) or {}).get("rows", [])}
    if aid not in rows:
        raise ValueError("this agent has no fallback chain")
    return rows[aid]


def fill(cmd, **kw):
    return [str(c).replace("{agent_id}", kw.get("agent_id", "")).replace("{n}", str(kw.get("n", ""))) for c in cmd]


def act_fallback_switch(body):
    fb, r = fb_conf(), fb_agent(body)
    n = body.get("n")
    if not isinstance(n, int) or not 1 <= n <= len(r["chain"]):
        raise ValueError("no such fallback")
    out = sh(fill(fb["switch_command"], agent_id=r["id"], n=n), timeout=120)
    refresh("fallback", src_fallback)
    return {"message": f"{r['name']} moved to fallback {n}. It stays there until you return it or its own quota reopens.",
            "output": out.strip()[-400:]}


def act_fallback_restore(body):
    fb, r = fb_conf(), fb_agent(body)
    out = sh(fill(fb["restore_command"], agent_id=r["id"]), timeout=120)
    refresh("fallback", src_fallback)
    return {"message": f"{r['name']} is back on its own model.", "output": out.strip()[-400:]}


def act_fallback_chain(body):
    """Write an agent's `fallback` front-matter line (agent files only). It is the watchdog's list; nothing is pushed."""
    fb_conf()
    m = CFG["multica"]
    if not m.get("agent_files"):
        raise ValueError("chains can only be edited when agents are kept as files")
    agents = {a["id"]: a for a in src_agents()}
    a = agents.get(body.get("agent_id", ""))
    if not a or not a.get("file"):
        raise ValueError("no such agent file")
    known = (DATA.get("multica") or {}).get("runtimes") or {}
    chain = []
    for e in body.get("chain") or []:
        rid, model, th = str(e.get("runtime_id", "")), str(e.get("model", "")).strip(), str(e.get("thinking", "") or "")
        if rid not in known or not re.fullmatch(r"[\w.:/@+-]{1,120}", model) or th not in ("",) + tuple(THINKING):
            raise ValueError(f"invalid fallback entry: {rid[:8]} {model}")
        chain.append({"runtime_id": rid, "model": model, **({"thinking_level": th} if th else {})})
    path = os.path.join(x(m["agent_files"]), a["file"])
    text = open(path, encoding="utf-8").read()
    _, head, rest = text.split("---\n", 2)
    head = re.sub(r"^fallback: .*\n?", "", head, flags=re.M)
    if chain:
        head = head.rstrip("\n") + "\nfallback: " + json.dumps(chain, ensure_ascii=False) + "\n"
    new = f"---\n{head}---\n{rest}"
    if new == text:
        return {"message": "Nothing to change."}
    open(path, "w", encoding="utf-8").write(new)
    note = ""
    if m.get("commit", True):
        c = subprocess.run(["git", "commit", "--only", "-m", f"quotaboard: {a['name']} fallback chain ({len(chain)})", "--", path],
                           capture_output=True, text=True, cwd=os.path.dirname(path))
        note = " File committed." if c.returncode == 0 else " Commit failed: " + (c.stderr or c.stdout).strip()[:200]
    refresh("agents", src_agents)
    refresh("fallback", src_fallback)
    return {"message": f"{a['name']}: fallback chain saved ({len(chain)}).{note} The watchdog reads it on its next turn."}


ACTIONS = {"/api/fallback/switch": act_fallback_switch, "/api/fallback/restore": act_fallback_restore,
           "/api/fallback/chain": act_fallback_chain, "/api/claude": act_claude_percentages, "/api/model": act_model, "/api/cancel": act_cancel,
           "/api/stop-file": act_stop_file, "/api/reminders": act_reminders, "/api/reminders/test": act_reminder_test,
           "/api/integration": act_service_integration, "/api/integration/mcp": act_agent_mcp,
           "/api/antigravity/accounts": act_antigravity_accounts, "/api/local-tools": act_local_tools,
           "/api/local-cli": act_local_cli, "/api/custom-api": act_custom_api}


class Handler(BaseHTTPRequestHandler):
    token = ""
    port = 9998

    def log_message(self, *a):
        pass

    def host_ok(self):
        return self.headers.get("Host", "") in (f"127.0.0.1:{self.port}", f"localhost:{self.port}")

    def send(self, code, body, ctype="application/json; charset=utf-8"):
        data = body if isinstance(body, bytes) else json.dumps(body, ensure_ascii=False, default=list).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not self.host_ok():
            return self.send(403, {"error": "local only"})
        if self.path in ("/", "/index.html"):
            html = open(PAGE, encoding="utf-8").read().replace("__TOKEN__", self.token)
            return self.send(200, html.encode(), "text/html; charset=utf-8")
        if self.path == "/api/data":
            return self.send(200, view())
        self.send(404, {"error": "not found"})

    def do_POST(self):
        if not self.host_ok() or self.headers.get("X-Quotaboard") != self.token:
            return self.send(403, {"error": "forbidden"})
        fn = ACTIONS.get(self.path)
        if not fn:
            return self.send(404, {"error": "not found"})
        try:
            body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
            res = fn(body)
            refresh("stop_files", src_stop_files)
            if CFG.get("multica") and self.path == "/api/model":
                refresh("multica", src_multica)
                refresh("agents", src_agents)
            return self.send(200, res)
        except Exception as e:
            return self.send(400, {"error": str(e)[:600]})


def main():
    if "--once" in sys.argv:
        collect_once()
        print(json.dumps(view(), ensure_ascii=False, indent=1, default=list))
        return
    port = int(sys.argv[sys.argv.index("--port") + 1]) if "--port" in sys.argv else int(CFG.get("port", 9998))
    if not shutil.which("ccusage"):
        print("Warning: ccusage not found (npm i -g ccusage); the Claude window and trend stay empty.", file=sys.stderr)
    Handler.token, Handler.port = secrets.token_urlsafe(24), port
    srv = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    for src in SOURCES:
        threading.Thread(target=collector, args=src, daemon=True).start()
    print(f"quotaboard: http://127.0.0.1:{port}  (Ctrl-C to stop)", flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
