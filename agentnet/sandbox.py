"""Runs untrusted patches in a separate process. Expected answers never enter it.
This limits accidents and simple abuse. It is NOT a full security sandbox."""
import ast, json, subprocess, sys, tempfile

BANNED = {"open", "eval", "exec", "compile", "input", "getattr", "setattr", "globals", "vars", "breakpoint"}
RUNNER = """
import json, sys
job = json.load(sys.stdin); ns = {}; out = []
exec(job["code"], ns)
for args in job["inputs"]:
    try: out.append({"ok": ns[job["func"]](*args)})
    except Exception as e: out.append({"error": type(e).__name__})
print("\\n" + json.dumps(out))
"""

def unsafe(code: str):
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return "syntax error"
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            return "import not allowed"
        name = getattr(node, "id", getattr(node, "attr", ""))
        if name in BANNED or name.startswith("__"):
            return f"banned name {name}"
    return None

def run_tests(code: str, func: str, cases, timeout=3):
    """Returns (passed, hint, fatal). Fatal failures get no retry."""
    reason = unsafe(code)
    if reason:
        return False, reason, True
    job = json.dumps({"code": code, "func": func, "inputs": [c[0] for c in cases]})
    with tempfile.TemporaryDirectory() as tmp:
        try:
            done = subprocess.run([sys.executable, "-I", "-c", RUNNER], input=job, cwd=tmp, env={} if sys.platform != "win32" else None,
                                  capture_output=True, text=True, timeout=timeout)
            results = json.loads(done.stdout.strip().splitlines()[-1])
        except subprocess.TimeoutExpired:
            return False, "timeout", True
        except (IndexError, json.JSONDecodeError):
            return False, "patch crashed", False
    bad = [r for r, c in zip(results, cases) if r != {"ok": c[1]}]
    if len(results) != len(cases) or bad:
        kind = bad[0].get("error", "wrong answer") if bad else "missing results"
        return False, f"{len(bad)} hidden case(s) failed: {kind}", False
    return True, "all hidden cases passed", False
