import os, sys
from . import attacks
from .core import Ledger
from .network import Halted
from .world import build

DB, STOP = "agentnet.db", "STOP"

def demo():
    net, c = build(db=DB, stop_file=STOP)
    net.delay = float(os.environ.get("DELAY", "0"))
    try:
        for task in ("average", "leap", "append"):
            net.solve(c["Planner"], task)
        print("\nlog head (keep a copy):", net.log.head)
    except Halted as e:
        print(f"\nHALTED by human: {e}. Run `python -m agentnet resume` to clear.")

def main(argv):
    cmd, arg = (argv + ["", ""])[:2]
    if cmd == "demo":
        demo()
    elif cmd == "attack":
        for name in ("impersonation", "fake_reviews", "bad_work"):
            if arg in ("--all", "", name):
                getattr(attacks, name)()
    elif cmd == "stop":
        with open(STOP, "a") as f:
            f.write((arg or "ALL") + "\n")
        print("stop set for", arg or "ALL")
    elif cmd == "resume":
        if os.path.exists(STOP):
            os.remove(STOP)
    elif cmd == "log":
        for e, _, _ in Ledger(DB, reset=False).rows():
            print(f"{e['event']:<16} {e['who']:<20} {e['why']}")
    elif cmd == "verify":
        ok = Ledger(DB, reset=False).verify_chain(arg or None)
        print("log OK" if ok else "LOG TAMPERED")
    elif cmd == "ui":
        from .ui import serve
        serve(int(arg) if arg.isdigit() else 8000)
    elif cmd == "lab":
        from . import lab
        lab.run_all()
    else:
        print("usage: python -m agentnet demo | attack [--all|name] | lab | stop [agent] | resume | log | verify [head] | ui [port]")

main(sys.argv[1:])
