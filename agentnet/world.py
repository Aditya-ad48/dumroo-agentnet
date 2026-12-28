"""The default set of owners and agents."""
from .agents import Agent, Coder
from .network import Network

def build(**kw):
    net = Network(**kw)
    alice, bob = net.approve_owner("alice"), net.approve_owner("bob")
    team = [Agent("Planner", "alice", alice, ["planning"], ["plan"]),
            Coder("Coder-Alpha", "alice", alice, style="flaky"),
            Coder("Coder-Beta", "bob", bob),
            Agent("Verifier", "bob", bob, ["testing"], ["verify"]),
            Coder("DocWriter", "bob", bob, skills=("docs",)),
            Coder("Unscoped", "bob", bob, scopes=())]
    for agent in team:
        net.register(agent)
    return net, {a.name: a for a in team}
