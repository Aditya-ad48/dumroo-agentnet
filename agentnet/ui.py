"""Zero-dependency local browser dashboard with live animated agent flow: python -m agentnet ui"""
import json, os, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from . import attacks, lab, trust
from .core import Ledger
from .llm import LLMError, MODELS, solver
from .network import Halted
from .tasks import TASKS
from .world import build

DB, STOP = "agentnet.db", "STOP"

STATE = {
    "running": False,
    "mode": "Idle",
    "output": [],
    "agents": [],
    "head": None,
    "chain_ok": True,
    "active_edge": None,   # e.g. "Planner->Coder-Alpha"
    "active_tone": "indigo",
}
LOCK = threading.Lock()


def snapshot_agents(net):
    rows = []
    for aid, a in net.agents.items():
        skill = "testing" if "testing" in a.card["skills"] else "python_fix"
        has_skill = skill in a.card["skills"]
        rows.append({
            "name": a.name,
            "owner": a.card["owner"],
            "skills": a.card["skills"],
            "scopes": a.card["scopes"],
            "status": "QUARANTINED" if aid in net.quarantined else "ACTIVE",
            "score": round(trust.score(net, aid, skill), 2) if has_skill else None,
        })
    return rows


def read_log():
    if not os.path.exists(DB):
        return [], True
    ledger = Ledger(DB, reset=False)
    try:
        rows = [e for e, _, _ in ledger.rows()]
        ok = ledger.verify_chain(STATE["head"])
        return rows, ok
    finally:
        ledger.db.close()


def infer_active_edge(log_rows):
    """Find the most recent message hop from the real audit log to animate the SVG graph."""
    for e in reversed(log_rows):
        ev, who, why = e.get("event", ""), e.get("who", ""), e.get("why", "")
        if ev in ("DISPATCH", "PATCH", "VERDICT") and why.startswith("to "):
            target = why[3:].strip()
            tone = "sage" if ev == "VERDICT" else ("saffron" if ev == "PATCH" else "indigo")
            return f"{who}->{target}", tone
        if ev in ("QUARANTINED", "HALTED_BY_HUMAN"):
            return None, "crimson"
    return None, "indigo"


def init_state():
    net, _ = build(db=DB, stop_file=STOP, say=lambda *_: None)
    with LOCK:
        STATE["agents"] = snapshot_agents(net)
        STATE["head"] = net.log.head
        STATE["output"] = ["Ready. Click 'Run Demo' or 'Slow Demo' to watch live agent handoffs and failover."]


def run_demo_job(delay: float):
    with LOCK:
        if STATE["running"]:
            return
        STATE["running"] = True
        STATE["mode"] = "Slow Demo" if delay > 0 else "Teamwork Demo"
        STATE["output"] = []

    def say(line=""):
        with LOCK:
            STATE["output"].append(str(line))

    def worker():
        net, c = build(db=DB, stop_file=STOP, say=say)
        net.delay = 0.35 if delay > 0 else 0.0
        if delay > 0:
            orig_add = net.log.add
            def paced_add(event, who, why):
                orig_add(event, who, why)
                if event in ("DISPATCH", "PATCH", "VERDICT", "QUARANTINED"):
                    with LOCK:
                        STATE["agents"] = snapshot_agents(net)
                    time.sleep(0.75)
            net.log.add = paced_add
        with LOCK:
            STATE["agents"] = snapshot_agents(net)
            STATE["head"] = None
        try:
            for task in ("average", "leap", "append"):
                net.solve(c["Planner"], task)
                with LOCK:
                    STATE["agents"] = snapshot_agents(net)
            say(f"\nlog head: {net.log.head}")
        except Halted as e:
            say(f"\nHALTED by human: {e}")
        finally:
            with LOCK:
                STATE["agents"] = snapshot_agents(net)
                STATE["head"] = net.log.head
                STATE["running"] = False

    threading.Thread(target=worker, daemon=True).start()


def run_lab_job():
    with LOCK:
        if STATE["running"]:
            return
        STATE["running"] = True
        STATE["mode"] = "Ablation Lab"
        STATE["output"] = []

    def say(line=""):
        with LOCK:
            STATE["output"].append(str(line))

    def worker():
        try:
            lab.run_all(say=say)
        finally:
            with LOCK:
                STATE["running"] = False

    threading.Thread(target=worker, daemon=True).start()


def run_attack_job(name: str):
    with LOCK:
        if STATE["running"]:
            return
        STATE["running"] = True
        STATE["mode"] = f"Attack · {name.replace('_', ' ').title()}"
        STATE["output"] = []

    def say(line=""):
        with LOCK:
            STATE["output"].append(str(line))

    def worker():
        try:
            targets = ("impersonation", "fake_reviews", "bad_work") if name == "all" else (name,)
            for t in targets:
                getattr(attacks, t)(say=say)
        finally:
            with LOCK:
                STATE["running"] = False

    threading.Thread(target=worker, daemon=True).start()


def run_custom_llm_job(func: str, spec: str, buggy: str, cases_raw: str, api_key: str):
    key = (api_key or os.environ.get("GROQ_API_KEY") or "").strip()
    try:
        cases = json.loads(cases_raw)
        if not isinstance(cases, list) or not cases or not all(isinstance(c, list) and len(c) == 2 and isinstance(c[0], list) for c in cases):
            raise ValueError("cases must be a JSON list of [[args...], expected] pairs")
        parsed = [(c[0], c[1]) for c in cases]
    except Exception as e:
        with LOCK:
            STATE["mode"] = "Custom LLM · Error"
            STATE["output"] = [f"Invalid test cases JSON: {e}"]
        return
    if not func.strip() or not spec.strip() or not buggy.strip():
        with LOCK:
            STATE["mode"] = "Custom LLM · Error"
            STATE["output"] = ["Please fill in function name, spec, and buggy code."]
        return
    if not key:
        with LOCK:
            STATE["mode"] = "Custom LLM · API Key Needed"
            STATE["output"] = ["Set GROQ_API_KEY in your terminal or paste a key in the Live LLM box above (never saved to disk)."]
        return

    with LOCK:
        if STATE["running"]:
            return
        STATE["running"] = True
        STATE["mode"] = f"Live LLM · {func.strip()}()"
        STATE["output"] = [f"Starting live Groq run for {func.strip()}()..."]

    def say(line=""):
        with LOCK:
            STATE["output"].append(str(line))

    def worker():
        TASKS["custom"] = {"func": func.strip(), "spec": spec.strip(), "buggy": buggy, "cases": parsed}
        net, team = build(db=DB, stop_file=STOP, say=say)
        with LOCK:
            STATE["agents"] = snapshot_agents(net)
            STATE["head"] = None
        try:
            for name, model in MODELS.items():
                base_solve = solver(model, key)
                def make_logged(agent_name, model_name, fn):
                    def wrapped(task, hint):
                        code = fn(task, hint)
                        say(f"\n--- {agent_name} ({model_name}) patch ---\n{code}\n")
                        return code
                    return wrapped
                team[name].solve = make_logged(name, model, base_solve)
                net.log.add("MODEL", name, model)
                say(f"  {name} -> {model}")
            net.solve(team["Planner"], "custom")
            say(f"\nlog head: {net.log.head}")
        except Halted as e:
            say(f"\nHALTED by human: {e}")
        except LLMError as e:
            say(f"\nLLM call failed (no reputation penalty): {e}")
        finally:
            TASKS.pop("custom", None)
            with LOCK:
                STATE["agents"] = snapshot_agents(net)
                STATE["head"] = net.log.head
                STATE["running"] = False

    threading.Thread(target=worker, daemon=True).start()


HTML = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width,initial-scale=1" />
<title>agentnet — Live Trust &amp; Discovery Workspace</title>
<style>
  :root {
    --bg: #F7F8FC;
    --surface: #FFFFFF;
    --surface-soft: #F1F4FA;
    --ink: #141824;
    --muted: #5F687B;
    --line: #E3E7F0;
    --line-strong: #CDD4E3;
    --indigo: #4F46E5;
    --indigo-soft: #EEF2FF;
    --saffron: #EA580C;
    --saffron-soft: #FFF4ED;
    --sage: #0F766E;
    --sage-soft: #ECFEFF;
    --emerald: #15803D;
    --emerald-soft: #ECFDF5;
    --crimson: #DC2626;
    --crimson-soft: #FEF2F2;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", sans-serif;
    -webkit-font-smoothing: antialiased;
  }
  .accent-bar {
    height: 4px;
    background: linear-gradient(90deg, #4F46E5 0%, #7C3AED 45%, #F59E0B 85%, #EA580C 100%);
  }
  .wrap { max-width: 1200px; margin: 0 auto; padding: 20px 22px 34px; }

  header {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 14px; margin-bottom: 18px;
  }
  .brand { display: flex; align-items: center; gap: 12px; }
  .logo {
    width: 38px; height: 38px; border-radius: 11px;
    background: linear-gradient(135deg, #4F46E5 0%, #7C3AED 100%);
    color: #fff; display: grid; place-items: center;
    box-shadow: 0 4px 12px rgba(79, 70, 229, 0.25);
  }
  h1 { margin: 0; font-size: 21px; font-weight: 700; letter-spacing: -0.02em; }
  .sub { color: var(--muted); font-size: 13px; margin-top: 2px; }

  .toolbar {
    display: flex; flex-wrap: wrap; align-items: center; justify-content: space-between;
    gap: 10px; padding: 12px 14px; background: var(--surface); border: 1px solid var(--line);
    border-radius: 14px; margin-bottom: 16px; box-shadow: 0 1px 3px rgba(20, 24, 36, 0.04);
  }
  .group { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
  .group-label {
    font-size: 11px; font-weight: 700; text-transform: uppercase; letter-spacing: 0.07em;
    color: var(--muted); margin-right: 4px;
  }

  button {
    appearance: none; border: 1px solid var(--line-strong); background: var(--surface);
    color: var(--ink); padding: 8px 14px; border-radius: 10px; font-size: 13px; font-weight: 600;
    cursor: pointer; transition: all 0.16s ease;
  }
  button:hover { background: var(--surface-soft); border-color: #9BA7C2; transform: translateY(-1px); }
  button:active { transform: translateY(0); }
  button.primary {
    background: var(--indigo); border-color: var(--indigo); color: #fff;
    box-shadow: 0 2px 6px rgba(79, 70, 229, 0.22);
  }
  button.primary:hover { background: #4338CA; border-color: #4338CA; }
  button.warm {
    background: var(--saffron-soft); border-color: #FDBA74; color: #C2410C;
  }
  button.warm:hover { background: #FFEDD5; }
  button.stop {
    background: var(--crimson); border-color: var(--crimson); color: #fff;
    box-shadow: 0 2px 8px rgba(220, 38, 38, 0.28);
  }
  button.stop:hover { background: #B91C1C; }
  button.resume {
    background: var(--emerald); border-color: var(--emerald); color: #fff;
  }
  button.resume:hover { background: #166534; }

  .pill {
    display: inline-flex; align-items: center; gap: 6px; padding: 4px 10px;
    border-radius: 999px; font-size: 11.5px; font-weight: 600;
  }
  .pill .dot { width: 7px; height: 7px; border-radius: 50%; background: currentColor; }
  .pill.pulse .dot { animation: pulseDot 1.2s ease-in-out infinite; }
  .pill.emerald { background: var(--emerald-soft); color: var(--emerald); }
  .pill.crimson { background: var(--crimson-soft); color: var(--crimson); }
  .pill.saffron { background: var(--saffron-soft); color: var(--saffron); }
  .pill.indigo { background: var(--indigo-soft); color: var(--indigo); }
  .pill.neutral { background: var(--surface-soft); color: var(--muted); }

  @keyframes pulseDot {
    0%, 100% { transform: scale(1); opacity: 1; }
    50% { transform: scale(1.65); opacity: 0.45; }
  }
  @keyframes dashFlow {
    to { stroke-dashoffset: -28; }
  }
  @keyframes nodeShake {
    0%, 100% { transform: translateX(0); }
    20% { transform: translateX(-4px); }
    40% { transform: translateX(4px); }
    60% { transform: translateX(-3px); }
    80% { transform: translateX(3px); }
  }
  @keyframes slideIn {
    from { opacity: 0; transform: translateY(-6px); }
    to { opacity: 1; transform: translateY(0); }
  }

  .card {
    background: var(--surface); border: 1px solid var(--line); border-radius: 14px;
    padding: 16px 18px; box-shadow: 0 1px 3px rgba(20, 24, 36, 0.04);
  }
  .card-head {
    display: flex; align-items: center; justify-content: space-between; gap: 10px;
    margin-bottom: 12px;
  }
  .card h2 { margin: 0; font-size: 15px; font-weight: 700; letter-spacing: -0.01em; }
  .card-tag { font-size: 12px; color: var(--muted); }

  /* Animated SVG Flow Strip */
  .flow-card { margin-bottom: 16px; }
  .flow-svg { width: 100%; height: 148px; display: block; }
  .edge {
    fill: none; stroke: #CBD5E1; stroke-width: 2; stroke-dasharray: 5 5;
    transition: stroke 0.3s ease, stroke-width 0.3s ease, opacity 0.3s ease;
  }
  .edge.active-indigo { stroke: var(--indigo); stroke-width: 3; stroke-dasharray: 8 6; animation: dashFlow 0.7s linear infinite; }
  .edge.active-saffron { stroke: var(--saffron); stroke-width: 3; stroke-dasharray: 8 6; animation: dashFlow 0.7s linear infinite; }
  .edge.active-sage { stroke: var(--emerald); stroke-width: 3; stroke-dasharray: 8 6; animation: dashFlow 0.7s linear infinite; }
  .edge.dead { stroke: #FCA5A5; opacity: 0.45; }

  .node-box {
    fill: #FFFFFF; stroke: #CBD5E1; stroke-width: 1.5; rx: 12;
    transition: fill 0.3s ease, stroke 0.3s ease, filter 0.3s ease;
  }
  .node-box.active { stroke: var(--indigo); stroke-width: 2.2; fill: #F5F7FF; }
  .node-box.quarantined { stroke: var(--crimson); stroke-width: 2.2; fill: #FEF2F2; }
  .node-box.muted { fill: #F8FAFC; stroke: #E2E8F0; stroke-dasharray: 4 3; }
  .node-group.shake { animation: nodeShake 0.45s ease; }
  .node-title { font-size: 13px; font-weight: 700; fill: #141824; }
  .node-sub { font-size: 11px; fill: #5F687B; }
  .node-score { font-size: 11px; font-weight: 700; fill: #4F46E5; }
  .node-score.bad { fill: #DC2626; }
  .node-score.good { fill: #15803D; }

  .grid { display: grid; grid-template-columns: 1.18fr 1fr; gap: 16px; }
  @media (max-width: 920px) { .grid { grid-template-columns: 1fr; } }

  table { width: 100%; border-collapse: collapse; font-size: 13px; }
  th {
    text-align: left; padding: 8px 8px 9px; font-size: 11px; font-weight: 700;
    text-transform: uppercase; letter-spacing: 0.06em; color: var(--muted);
    border-bottom: 1px solid var(--line);
  }
  td { padding: 9px 8px; border-bottom: 1px solid #F1F4FA; vertical-align: middle; }
  tr:last-child td { border-bottom: none; }
  .log-row { animation: slideIn 0.25s ease; }
  .chip {
    display: inline-block; padding: 2px 7px; border-radius: 6px; font-size: 11.5px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    background: var(--surface-soft); color: #334155; border: 1px solid var(--line);
  }
  .chip.none { color: var(--muted); background: transparent; border-style: dashed; }

  .score-cell { display: flex; align-items: center; gap: 8px; }
  .bar-track {
    width: 54px; height: 6px; border-radius: 99px; background: var(--surface-soft); overflow: hidden;
  }
  .bar-fill {
    height: 100%; border-radius: 99px; background: var(--indigo);
    transition: width 0.55s cubic-bezier(0.22, 1, 0.36, 1), background-color 0.35s ease;
  }
  .bar-fill.low { background: var(--crimson); }
  .bar-fill.high { background: var(--emerald); }

  pre {
    margin: 0; background: #F8FAFC; border: 1px solid var(--line); border-radius: 10px;
    padding: 12px 14px; height: 310px; overflow: auto; color: #1E293B;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px;
    line-height: 1.5; white-space: pre-wrap;
  }
  .form-grid { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
  @media (max-width: 920px) { .form-grid { grid-template-columns: 1fr; } }
  label.field { display: block; font-size: 11.5px; font-weight: 700; color: var(--muted); text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 5px; }
  input[type=text], input[type=password], textarea {
    width: 100%; border: 1px solid var(--line-strong); border-radius: 9px; padding: 8px 10px;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; color: var(--ink); background: #FAFBFD;
  }
  input:focus, textarea:focus { outline: none; border-color: var(--indigo); background: #fff; }
  textarea { resize: vertical; min-height: 82px; line-height: 1.45; }
  .logbox { max-height: 230px; overflow: auto; margin-top: 6px; }
  .hash-code {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11.5px;
    background: var(--surface-soft); padding: 3px 8px; border-radius: 6px;
    border: 1px solid var(--line); color: #334155; word-break: break-all;
  }
</style>
</head>
<body>
<div class="accent-bar"></div>
<div class="wrap">
  <header>
    <div class="brand">
      <div class="logo" aria-hidden="true">
        <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
          <path d="M12 2L2 7l10 5 10-5-10-5z" />
          <path d="M2 17l10 5 10-5" />
          <path d="M2 12l10 5 10-5" />
        </svg>
      </div>
      <div>
        <h1>agentnet</h1>
        <div class="sub">Trusted multi-agent workspace · Signed discovery, live failover &amp; human stop switch</div>
      </div>
    </div>
    <div class="group">
      <span id="runPill" class="pill neutral"><span class="dot"></span>Idle</span>
      <span id="stopPill" class="pill emerald"><span class="dot"></span>Stop Switch: Off</span>
      <button id="stopBtn" class="stop" onclick="toggleStop()">Stop All</button>
    </div>
  </header>

  <div class="toolbar">
    <div class="group">
      <span class="group-label">Workflow</span>
      <button class="primary" onclick="post('/api/demo?delay=0')">Run Demo</button>
      <button class="warm" onclick="post('/api/demo?delay=1.5')">Slow Demo (Live Animation &amp; Stop)</button>
    </div>
    <div class="group">
      <span class="group-label">Security Attacks</span>
      <button onclick="post('/api/attack?name=impersonation')">1 · Impersonation</button>
      <button onclick="post('/api/attack?name=fake_reviews')">2 · Fake Reviews</button>
      <button onclick="post('/api/attack?name=bad_work')">3 · Bad Work</button>
      <button class="primary" onclick="post('/api/attack?name=all')">Run All Attacks</button>
      <button class="warm" onclick="post('/api/lab')">Ablation Lab</button>
    </div>
  </div>

  <div class="card flow-card">
    <div class="card-head">
      <h2>Live Agent Handoff Graph</h2>
      <span id="flowStatus" class="pill indigo">Waiting for task</span>
    </div>
    <svg class="flow-svg" viewBox="0 0 960 148" preserveAspectRatio="xMidYMid meet">
      <!-- Edges -->
      <path id="e-Planner-Coder-Alpha" class="edge" d="M 190 74 C 250 74, 265 36, 330 36" />
      <path id="e-Planner-Coder-Beta"  class="edge" d="M 190 74 C 250 74, 265 112, 330 112" />
      <path id="e-Coder-Alpha-Verifier" class="edge" d="M 520 36 C 585 36, 600 74, 660 74" />
      <path id="e-Coder-Beta-Verifier"  class="edge" d="M 520 112 C 585 112, 600 74, 660 74" />
      <path id="e-Verifier-Planner"     class="edge" d="M 755 104 C 755 142, 105 142, 105 104" />

      <!-- Planner -->
      <g id="n-Planner" class="node-group">
        <rect id="b-Planner" class="node-box" x="20" y="44" width="170" height="60" />
        <text class="node-title" x="36" y="69">Planner</text>
        <text class="node-sub" x="36" y="88">alice · plan</text>
      </g>

      <!-- Coder-Alpha -->
      <g id="n-Coder-Alpha" class="node-group">
        <rect id="b-Coder-Alpha" class="node-box" x="330" y="6" width="190" height="60" />
        <text class="node-title" x="346" y="30">Coder-Alpha</text>
        <text class="node-sub" x="346" y="49">alice · python_fix</text>
        <text id="s-Coder-Alpha" class="node-score" x="470" y="30">0.50</text>
      </g>

      <!-- Coder-Beta -->
      <g id="n-Coder-Beta" class="node-group">
        <rect id="b-Coder-Beta" class="node-box" x="330" y="82" width="190" height="60" />
        <text class="node-title" x="346" y="106">Coder-Beta</text>
        <text class="node-sub" x="346" y="125">bob · python_fix</text>
        <text id="s-Coder-Beta" class="node-score" x="470" y="106">0.50</text>
      </g>

      <!-- Verifier -->
      <g id="n-Verifier" class="node-group">
        <rect id="b-Verifier" class="node-box" x="660" y="44" width="175" height="60" />
        <text class="node-title" x="676" y="69">Verifier</text>
        <text class="node-sub" x="676" y="88">bob · verify</text>
        <text id="s-Verifier" class="node-score" x="788" y="69">0.50</text>
      </g>

      <!-- Filtered-out candidates -->
      <g>
        <rect class="node-box muted" x="855" y="16" width="96" height="48" />
        <text class="node-title" style="font-size:11px" x="866" y="36">DocWriter</text>
        <text class="node-sub" style="font-size:10px" x="866" y="51">no skill</text>
      </g>
      <g>
        <rect class="node-box muted" x="855" y="82" width="96" height="48" />
        <text class="node-title" style="font-size:11px" x="866" y="102">Unscoped</text>
        <text class="node-sub" style="font-size:10px" x="866" y="117">no scope</text>
      </g>
    </svg>
  </div>

  <div class="grid">
    <div class="card">
      <div class="card-head">
        <h2>Registered Agents &amp; Permissions</h2>
        <span class="card-tag">Ed25519 + owner-signed</span>
      </div>
      <table>
        <thead>
          <tr><th>Agent</th><th>Owner</th><th>Skill</th><th>Allowed</th><th>Reputation</th><th>Status</th></tr>
        </thead>
        <tbody id="agentsBody"></tbody>
      </table>
    </div>

    <div class="card">
      <div class="card-head">
        <h2>Execution Trace</h2>
        <span id="modeLabel" class="pill indigo">Idle</span>
      </div>
      <pre id="outBox"></pre>
    </div>
  </div>

  <div class="card" style="margin-top: 16px;">
    <div class="card-head">
      <h2>Try a Custom Bug (Live Groq LLM)</h2>
      <span id="keyBadge" class="pill neutral">GROQ_API_KEY not in env</span>
    </div>
    <div class="form-grid">
      <div>
        <label class="field" for="cFunc">Function Name</label>
        <input id="cFunc" type="text" value="second_largest" />
      </div>
      <div>
        <label class="field" for="cSpec">Task Spec</label>
        <input id="cSpec" type="text" value="Return the second largest distinct number in a list, or None if fewer than 2 distinct numbers exist." />
      </div>
      <div>
        <label class="field" for="cBuggy">Buggy Python Function</label>
        <textarea id="cBuggy">def second_largest(nums):
    return sorted(nums)[-2]</textarea>
      </div>
      <div>
        <label class="field" for="cCases">Hidden Test Cases — JSON [[args...], expected]</label>
        <textarea id="cCases">[[[[1, 3, 2]], 2], [[[5, 5, 3]], 3], [[[4]], null], [[[]], null]]</textarea>
      </div>
    </div>
    <div style="display:flex;flex-wrap:wrap;gap:10px;align-items:center;margin-top:12px;">
      <input id="cKey" type="password" style="flex:1;min-width:240px;" placeholder="Groq API key (optional if GROQ_API_KEY is exported in terminal; never saved)" />
      <button class="primary" onclick="runCustom()">Run Live LLM Fix</button>
    </div>
  </div>

  <div class="card" style="margin-top: 16px;">
    <div class="card-head">
      <h2>Hash-Chained Audit Log</h2>
      <div class="group">
        <span id="chainPill" class="pill emerald"><span class="dot"></span>Chain Valid</span>
        <span class="hash-code" id="headHash">-</span>
      </div>
    </div>
    <div class="logbox">
      <table>
        <thead><tr><th>Event</th><th>Actor</th><th>Details</th></tr></thead>
        <tbody id="logBody"></tbody>
      </table>
    </div>
  </div>
</div>
<script>
let stopped = false;
let prevQuarantined = new Set();
let lastOutText = null;
let lastAgentsJson = null;
let lastLogSig = null;

async function post(url) {
  await fetch(url, {method: 'POST'});
  await refresh();
}
async function toggleStop() {
  await post(stopped ? '/api/resume' : '/api/stop');
}
async function runCustom() {
  const body = {
    func: document.getElementById('cFunc').value,
    spec: document.getElementById('cSpec').value,
    buggy: document.getElementById('cBuggy').value,
    cases: document.getElementById('cCases').value,
    api_key: document.getElementById('cKey').value,
  };
  await fetch('/api/custom', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)});
  await refresh();
}
function esc(s) {
  return String(s).replace(/[&<>]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;'}[c]));
}
function eventTone(ev) {
  if (ev === 'QUARANTINED' || ev === 'REJECTED' || ev === 'HALTED_BY_HUMAN') return 'crimson';
  if (ev === 'PICKED' || ev === 'VERDICT') return 'emerald';
  if (ev === 'REGISTERED') return 'indigo';
  return 'neutral';
}

function updateGraph(d) {
  const byName = Object.fromEntries(d.agents.map(a => [a.name, a]));
  const edges = [
    'Planner->Coder-Alpha', 'Planner->Coder-Beta',
    'Coder-Alpha->Verifier', 'Coder-Beta->Verifier',
    'Verifier->Planner'
  ];
  edges.forEach(k => {
    const el = document.getElementById('e-' + k.replace('->', '-'));
    if (!el) return;
    el.setAttribute('class', 'edge');
    el.style.animation = '';
    if (d.active_edge === k) {
      el.setAttribute('class', 'edge active-' + (d.active_tone || 'indigo'));
      if (!d.running) el.style.animation = 'none';
    } else if (k.includes('Coder-Alpha') && byName['Coder-Alpha']?.status === 'QUARANTINED') {
      el.setAttribute('class', 'edge dead');
    }
  });

  ['Planner', 'Coder-Alpha', 'Coder-Beta', 'Verifier'].forEach(name => {
    const box = document.getElementById('b-' + name);
    const grp = document.getElementById('n-' + name);
    const scEl = document.getElementById('s-' + name);
    const a = byName[name];
    if (!box || !a) return;
    const isQ = a.status === 'QUARANTINED';
    const isActive = d.active_edge && d.active_edge.includes(name);
    box.setAttribute('class', 'node-box ' + (isQ ? 'quarantined' : (isActive ? 'active' : '')));
    if (isQ && !prevQuarantined.has(name)) {
      grp.classList.remove('shake');
      void grp.offsetWidth;
      grp.classList.add('shake');
    }
    if (scEl && a.score !== null) {
      scEl.textContent = a.score.toFixed(2);
      scEl.setAttribute('class', 'node-score ' + (isQ ? 'bad' : (a.score >= 0.65 ? 'good' : '')));
    }
  });
  prevQuarantined = new Set(d.agents.filter(a => a.status === 'QUARANTINED').map(a => a.name));

  const fs = document.getElementById('flowStatus');
  if (d.stopped) {
    fs.textContent = 'Halted by human stop switch';
    fs.className = 'pill crimson pulse';
  } else if (d.active_edge) {
    fs.textContent = (d.running ? 'Live hop: ' : 'Last hop: ') + d.active_edge.replace('->', ' → ');
    fs.className = 'pill ' + (d.running ? 'indigo pulse' : 'neutral');
  } else {
    fs.textContent = 'Ready';
    fs.className = 'pill neutral';
  }
}

async function refresh() {
  const res = await fetch('/api/state');
  const d = await res.json();
  stopped = d.stopped;

  const runPill = document.getElementById('runPill');
  runPill.innerHTML = '<span class="dot"></span>' + (d.running ? 'Running' : 'Idle');
  runPill.className = 'pill ' + (d.running ? 'saffron pulse' : 'neutral');

  const stopPill = document.getElementById('stopPill');
  stopPill.innerHTML = '<span class="dot"></span>' + (stopped ? 'Stop Switch: Active' : 'Stop Switch: Off');
  stopPill.className = 'pill ' + (stopped ? 'crimson pulse' : 'emerald');

  const stopBtn = document.getElementById('stopBtn');
  stopBtn.textContent = stopped ? 'Resume Agents' : 'Stop All';
  stopBtn.className = stopped ? 'resume' : 'stop';

  const kb = document.getElementById('keyBadge');
  kb.textContent = d.env_has_key ? 'GROQ_API_KEY detected in env' : 'Paste Groq key below or set GROQ_API_KEY';
  kb.className = 'pill ' + (d.env_has_key ? 'emerald' : 'neutral');

  document.getElementById('modeLabel').textContent = d.mode;
  const out = document.getElementById('outBox');
  const nextOut = d.output.join('\\n');
  if (nextOut !== lastOutText) {
    const nearBottom = (out.scrollHeight - out.scrollTop - out.clientHeight) < 40;
    out.textContent = nextOut;
    if (nearBottom || lastOutText === null) out.scrollTop = out.scrollHeight;
    lastOutText = nextOut;
  }

  updateGraph(d);

  const agentsJson = JSON.stringify(d.agents);
  if (agentsJson !== lastAgentsJson) {
    lastAgentsJson = agentsJson;
    document.getElementById('agentsBody').innerHTML = d.agents.map(a => {
      const sc = a.score;
      const fillCls = sc === null ? '' : (sc < 0.4 ? 'low' : (sc >= 0.65 ? 'high' : ''));
      const scoreHtml = sc === null
        ? '<span style="color:var(--muted)">—</span>'
        : `<div class="score-cell"><span>${sc.toFixed(2)}</span><div class="bar-track"><div class="bar-fill ${fillCls}" style="width:${Math.round(sc*100)}%"></div></div></div>`;
      const scopeHtml = a.scopes.length
        ? a.scopes.map(s => `<span class="chip">${esc(s)}</span>`).join(' ')
        : '<span class="chip none">none</span>';
      return `
        <tr>
          <td><strong>${esc(a.name)}</strong></td>
          <td style="color:var(--muted)">${esc(a.owner)}</td>
          <td><span class="chip">${esc(a.skills.join(', ') || '—')}</span></td>
          <td>${scopeHtml}</td>
          <td>${scoreHtml}</td>
          <td><span class="pill ${a.status === 'ACTIVE' ? 'emerald' : 'crimson'}"><span class="dot"></span>${a.status === 'ACTIVE' ? 'Active' : 'Quarantined'}</span></td>
        </tr>`;
    }).join('');
  }

  const chainPill = document.getElementById('chainPill');
  chainPill.innerHTML = '<span class="dot"></span>' + (d.chain_ok ? 'Chain Valid' : 'Log Tampered');
  chainPill.className = 'pill ' + (d.chain_ok ? 'emerald' : 'crimson');
  document.getElementById('headHash').textContent = d.head ? 'SHA-256 · ' + d.head : '-';

  const logSig = d.log.length + ':' + (d.head || '') + ':' + (d.log.length ? d.log[d.log.length - 1].time : '');
  if (logSig !== lastLogSig) {
    lastLogSig = logSig;
    document.getElementById('logBody').innerHTML = d.log.slice(-40).reverse().map(e => `
      <tr class="log-row">
        <td><span class="pill ${eventTone(e.event)}">${esc(e.event)}</span></td>
        <td style="font-weight:600">${esc(e.who)}</td>
        <td><span class="chip">${esc(e.why)}</span></td>
      </tr>`).join('');
  }
}
refresh();
setInterval(refresh, 500);
</script>
</body>
</html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def _send(self, code, content_type, body: bytes):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            self._send(200, "text/html; charset=utf-8", HTML.encode())
        elif self.path == "/api/state":
            log_rows, ok = read_log()
            edge, tone = infer_active_edge(log_rows)
            with LOCK:
                payload = {
                    "running": STATE["running"],
                    "mode": STATE["mode"],
                    "output": list(STATE["output"]),
                    "agents": list(STATE["agents"]),
                    "head": STATE["head"],
                    "chain_ok": ok,
                    "stopped": os.path.exists(STOP),
                    "log": log_rows,
                    "active_edge": edge,
                    "active_tone": tone,
                    "env_has_key": bool(os.environ.get("GROQ_API_KEY")),
                }
            self._send(200, "application/json", json.dumps(payload).encode())
        else:
            self._send(404, "text/plain", b"Not found")

    def do_POST(self):
        if self.path.startswith("/api/demo"):
            delay = 1.5 if "delay=1.5" in self.path else 0.0
            run_demo_job(delay)
        elif self.path.startswith("/api/attack"):
            name = self.path.split("name=")[-1] if "name=" in self.path else "all"
            if name in ("all", "impersonation", "fake_reviews", "bad_work"):
                run_attack_job(name)
        elif self.path == "/api/custom":
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                data = {}
            run_custom_llm_job(
                data.get("func", ""),
                data.get("spec", ""),
                data.get("buggy", ""),
                data.get("cases", "[]"),
                data.get("api_key", ""),
            )
        elif self.path == "/api/lab":
            run_lab_job()
        elif self.path == "/api/stop":
            with open(STOP, "w") as f:
                f.write("ALL\n")
        elif self.path == "/api/resume":
            if os.path.exists(STOP):
                os.remove(STOP)
        self._send(200, "application/json", b'{"ok":true}')


def serve(port: int = 8000):
    init_state()
    print(f"agentnet dashboard running on localhost:{port}  (Ctrl+C to quit)")
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped dashboard.")
    finally:
        server.server_close()
