"""The trusted kernel: registration, message checks, discovery, teamwork, stop switch."""
import os, time
from . import sandbox, trust
from .core import Ledger, Key, agent_id, verify, digest
from .tasks import TASKS

SCOPE_FOR = {"DISPATCH": "plan", "PATCH": "write:patch", "VERDICT": "verify"}

class Rejected(Exception):
    pass

class Halted(Exception):
    pass

class Network:
    def __init__(self, db=":memory:", stop_file=None, say=print):
        self.log, self.say, self.stop_file = Ledger(db), say, stop_file
        self.owners, self.agents, self.receipts, self.reviews = {}, {}, [], []
        self.nonces, self.quarantined, self.delay = set(), set(), 0

    def reject(self, why, who):
        self.log.add("REJECTED", who, why)
        raise Rejected(why)

    def approve_owner(self, name) -> Key:
        key = Key()
        self.owners[name] = key.pub
        return key

    def register(self, agent):
        card = agent.card
        if card["id"] != agent_id(card["pub"]):
            self.reject("ID_DOES_NOT_MATCH_KEY", card["name"])
        if not verify(agent.owner_pub, card, agent.owner_sig):
            self.reject("BAD_OWNER_SIGNATURE", card["name"])
        if card["owner"] in self.owners and self.owners[card["owner"]] != agent.owner_pub:
            self.reject("OWNER_KEY_MISMATCH", card["name"])
        if any(a.name == agent.name and i != card["id"] for i, a in self.agents.items()):
            self.reject("NAME_TAKEN", card["name"])
        self.agents[card["id"]] = agent
        self.log.add("REGISTERED", card["name"], f"owner={card['owner']} skills={card['skills']} allowed={card['scopes']}")

    def approved_owner(self, aid):
        agent = self.agents[aid]
        return agent.card["owner"] if self.owners.get(agent.card["owner"]) == agent.owner_pub else None

    def check_stop(self, *names):
        """Human control: `python -m agentnet stop [agent-name]` works from another terminal."""
        if self.stop_file and os.path.exists(self.stop_file):
            with open(self.stop_file) as f:
                stopped = f.read().split()
            hit = "ALL" if "ALL" in stopped else next((n for n in names if n in stopped), None)
            if hit:
                self.log.add("HALTED_BY_HUMAN", hit, "stop switch")
                raise Halted(hit)

    def deliver(self, msg):
        body = {k: v for k, v in msg.items() if k != "sig"}
        sender = self.agents.get(body["from"])
        if not sender:
            self.reject("UNKNOWN_SENDER", body["from"])
        name = sender.name
        if not verify(sender.card["pub"], body, msg["sig"]):
            self.reject("BAD_SIGNATURE", f"claimed {name}")
        if body["expires"] < time.time():
            self.reject("EXPIRED", name)
        if body["nonce"] in self.nonces:
            self.reject("REPLAY", f"claimed {name}")
        if SCOPE_FOR[body["action"]] not in sender.card["scopes"]:
            self.reject("MISSING_PERMISSION", name)
        recipient = self.agents.get(body["to"])
        if not recipient:
            self.reject("UNKNOWN_RECIPIENT", name)
        self.check_stop(name)
        self.nonces.add(body["nonce"])
        self.log.add(body["action"], name, f"to {recipient.name}")
        return body["payload"]

    def discover(self, skill, scope, exclude=()):
        rows, eligible = [], []
        for aid, a in self.agents.items():
            why = ("no skill" if skill not in a.card["skills"] else
                   "no permission" if scope not in a.card["scopes"] else
                   "quarantined" if aid in self.quarantined else
                   "owner not approved" if not self.approved_owner(aid) else
                   "already failed" if aid in exclude else None)
            value = None if why else trust.score(self, aid, skill)
            rows.append(f"    {a.name:<14} {why or f'eligible, score {value:.2f}'}")
            if not why:
                tasks_done = sum(1 for r in self.receipts if r["coder"] == aid)
                eligible.append((-value, tasks_done, a.name, a))
        self.say(f"  Discovery for '{skill}':\n" + "\n".join(rows))
        if not eligible:
            return None
        best = min(eligible, key=lambda e: e[:3])[3]
        self.say(f"  -> picked {best.name}")
        self.log.add("PICKED", best.name, f"highest {skill} score among eligible agents")
        return best

    def attempt(self, planner, coder, verifier, task, tries=2):
        """Dispatch, patch, verify, with one retry. Records exactly one receipt."""
        spec, hint, passed = TASKS[task], None, False
        for n in range(1, tries + 1):
            self.check_stop(planner.name, coder.name, verifier.name)
            time.sleep(self.delay)
            self.deliver(planner.message(coder.id, "DISPATCH", {"task": task, "spec": spec["spec"], "hint": hint}))
            patch = coder.message(verifier.id, "PATCH", {"task": task, "code": coder.solve(task, hint)})
            code = self.deliver(patch)["code"]
            passed, hint, fatal = sandbox.run_tests(code, spec["func"], spec["cases"])
            verdict = verifier.message(planner.id, "VERDICT", {"patch": digest(patch), "passed": passed, "hint": hint})
            self.deliver(verdict)
            self.say(f"  attempt {n} by {coder.name}: {'PASS' if passed else 'FAIL'} ({hint})")
            if passed or fatal:
                break
        self.receipts.append({"coder": coder.id, "requester": planner.id, "skill": "python_fix", "passed": passed})
        if not passed:
            self.quarantined.add(coder.id)
            self.log.add("QUARANTINED", coder.name, hint)
            self.say(f"  {coder.name} quarantined")
        return passed

    def solve(self, planner, task):
        self.say(f"\nTASK {task}: {TASKS[task]['spec']}")
        tried = set()
        verifier = self.discover("testing", "verify")
        while verifier:
            coder = self.discover("python_fix", "write:patch", tried)
            if not coder:
                break
            tried.add(coder.id)
            if self.attempt(planner, coder, verifier, task):
                return coder
        self.say("  no agent could solve this task")
        return None

    def review(self, reviewer, target, rating, skill="python_fix"):
        worked = any(r["requester"] == reviewer.id and r["coder"] == target.id and r["skill"] == skill
                     for r in self.receipts)
        if not worked:
            self.reject("NO_RECEIPT", reviewer.name)
        if reviewer.card["owner"] == target.card["owner"]:
            self.reject("SAME_OWNER_REVIEW", reviewer.name)
        self.reviews.append((reviewer.id, target.id, skill, max(0.0, min(1.0, rating))))
