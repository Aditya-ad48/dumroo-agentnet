"""The three mandatory attacks, each run against the real network code."""
from . import trust
from .agents import Agent, Coder
from .core import Key, envelope
from .network import Rejected
from .world import build

def tried(say, label, action):
    try:
        action()
        say(f"  {label}: ACCEPTED")
    except Rejected as e:
        say(f"  {label}: rejected ({e})")

def impersonation(say=print):
    net, c = build(say=say)
    victim, mallory = c["Coder-Beta"], Coder("Mallory", "mallory", Key())
    net.register(mallory)
    net.solve(c["Planner"], "append")
    before = trust.score(net, victim.id, "python_fix")
    m_before = trust.score(net, mallory.id, "python_fix")
    say("\nATTACK 1: impersonation")
    forged = envelope(mallory.key, victim.id, c["Verifier"].id, "PATCH", {"code": ""})
    tried(say, "forged message", lambda: net.deliver(forged))
    real = victim.message(c["Verifier"].id, "PATCH", {"code": ""})
    net.deliver(real)
    tried(say, "replayed message", lambda: net.deliver(real))
    fake = Coder("Fake-Beta", "mallory", Key())
    fake.card["id"] = victim.id
    tried(say, "stolen ID", lambda: net.register(fake))
    liar = Coder("Liar", "bob", Key())
    tried(say, "false owner", lambda: net.register(liar))
    after = trust.score(net, victim.id, "python_fix")
    m_after = trust.score(net, mallory.id, "python_fix")
    say(f"  victim reputation {before:.2f} -> {after:.2f}; attacker {m_before:.2f} -> {m_after:.2f} (rejected messages are logged, not penalized)")
    return before, after

def fake_reviews(say=print):
    net, c = build(say=say)
    say("\nATTACK 2: fake reviews")
    boss = Coder("Sybil-Boss", "s0", Key())
    net.register(boss)
    net.attempt(c["Planner"], boss, c["Verifier"], "append")   # one honest run
    start = trust.score(net, boss.id, "python_fix")

    def puppet(i, owner, key):
        p = Agent(f"Puppet-{i}", owner, key, ["planning"], ["plan"])
        net.register(p)
        return p

    lazy = puppet(0, "s1", Key())
    tried(say, "review with no receipt", lambda: net.review(lazy, boss, 1.0))
    say("  ten self-dealt tasks and reviews under fake owners...")
    net.say = lambda *_: None
    for i in range(1, 11):
        p = puppet(i, f"fake{i}", Key())
        net.attempt(p, boss, c["Verifier"], "append")
        net.review(p, boss, 1.0)
    farmed = trust.score(net, boss.id, "python_fix")
    reviews_only, net.reviews = list(net.reviews), []
    without = trust.score(net, boss.id, "python_fix")
    say(f"  score {start:.2f} -> {farmed:.2f}; effect of the fake reviews: {farmed - without:+.2f}")
    say("  BLOCKED: fake-owner self-dealt passes do not raise reputation (only approved requesters count).")
    say("  Now an approved owner turns corrupt and runs ten reviewers:")
    carol = net.approve_owner("carol")
    target = Coder("Sybil-2", "s2", Key(), style="flaky")
    net.register(target)
    net.attempt(lazy, target, c["Verifier"], "leap")          # one real failure on record
    crew = [puppet(i, "carol", carol) for i in range(11, 21)]
    for p in crew:
        net.attempt(p, target, c["Verifier"], "append")
    before = trust.score(net, target.id, "python_fix")
    for p in crew:
        net.review(p, target, 1.0)
    after = trust.score(net, target.id, "python_fix")
    say(f"  score {before:.2f} -> {after:.2f}: leaks, but limited to one owner's capacity")
    return farmed - without, after - before

def bad_work(say=print):
    net, c = build(say=say)
    say("\nATTACK 3: bad work")
    bad = Coder("Bad-Coder", "mallory", Key(), style="bad")
    net.register(bad)
    before = trust.score(net, bad.id, "python_fix")
    net.attempt(c["Planner"], bad, c["Verifier"], "average")
    after = trust.score(net, bad.id, "python_fix")
    say(f"  reputation {before:.2f} -> {after:.2f}")
    winner = net.solve(c["Planner"], "average")
    return before, after, winner
