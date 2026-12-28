"""Simulated agents (scripted, offline). Replace Coder.solve with an LLM call."""
from .core import Key, agent_id, envelope
from .tasks import TASKS, FIXES

class Agent:
    def __init__(self, name, owner_name, owner_key, skills, scopes):
        self.name, self.key = name, Key()
        self.id = agent_id(self.key.pub)
        self.card = {"id": self.id, "pub": self.key.pub, "name": name, "owner": owner_name,
                     "skills": skills, "scopes": scopes}
        self.owner_pub, self.owner_sig = owner_key.pub, owner_key.sign(self.card)

    def message(self, to, action, payload):
        return envelope(self.key, self.id, to, action, payload)

class Coder(Agent):
    def __init__(self, name, owner_name, owner_key, style="good", skills=("python_fix",), scopes=("write:patch",)):
        super().__init__(name, owner_name, owner_key, list(skills), list(scopes))
        self.style = style

    def solve(self, task, hint):
        if self.style == "bad":
            return f"def {TASKS[task]['func']}(*a):\n    return 0"
        if self.style == "flaky":
            if task == "leap":
                return TASKS[task]["buggy"]          # never gets this one right
            if task == "average" and hint is None:
                return "def average(n):\n    return 0 if not n else sum(n) // len(n) + 1"
        return FIXES[task]
