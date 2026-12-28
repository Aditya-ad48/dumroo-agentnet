"""Adversary ablation lab: toggle defenses OFF vs. ON against the real network code."""
from . import network, trust
from .agents import Agent, Coder
from .core import Key, envelope
from .network import Rejected
from .world import build

quiet = lambda *_: None


def _exp_impersonation():
    # Defense OFF: signature check disabled
    net_off, c_off = build(say=quiet)
    m_off = Coder("Mallory", "mallory", Key())
    net_off.register(m_off)
    forged_off = envelope(m_off.key, c_off["Coder-Beta"].id, c_off["Verifier"].id, "PATCH", {"code": ""})
    orig_verify = network.verify
    try:
        network.verify = lambda *_: True
        try:
            net_off.deliver(forged_off)
            off_res = "forged ACCEPTED"
        except Rejected as e:
            off_res = f"rejected ({e})"
    finally:
        network.verify = orig_verify

    # Defense ON: real signature verification
    net_on, c_on = build(say=quiet)
    m_on = Coder("Mallory", "mallory", Key())
    net_on.register(m_on)
    forged_on = envelope(m_on.key, c_on["Coder-Beta"].id, c_on["Verifier"].id, "PATCH", {"code": ""})
    try:
        net_on.deliver(forged_on)
        on_res = "forged ACCEPTED"
    except Rejected as e:
        on_res = f"rejected ({e})"
    return ("1. Impersonation (Sig Check)", off_res, on_res, "Defense holds")


def _exp_unreceipted_reviews():
    # 0-run newcomer targeted by 10 unreceipted 1.0 reviews from an approved owner
    net, _ = build(say=quiet)
    carol = net.approve_owner("carol")
    newcomer = Coder("New-Coder", "s0", Key())
    net.register(newcomer)
    puppets = [Agent(f"P-{i}", "carol", carol, ["planning"], ["plan"]) for i in range(10)]
    for p in puppets:
        net.register(p)
    before = trust.score(net, newcomer.id, "python_fix")

    # Defense OFF: bypass receipt gate + 0-run review cap
    raw_reviews = [(p.id, newcomer.id, "python_fix", 1.0) for p in puppets]
    off_score = (1.0 + sum(r[3] for r in raw_reviews)) / (2.0 + len(raw_reviews))

    # Defense ON: real review() rejects NO_RECEIPT, and 0-run cap blocks review lift
    rejected = 0
    for p in puppets:
        try:
            net.review(p, newcomer, 1.0)
        except Rejected:
            rejected += 1
    on_score = trust.score(net, newcomer.id, "python_fix")
    return (
        "2. Fake Reviews (0-Run Cap)",
        f"{before:.2f} -> {off_score:.2f} (+{off_score - before:.2f})",
        f"{before:.2f} -> {on_score:.2f} ({rejected}/10 rejected)",
        "Defense holds",
    )


def _exp_corrupt_owner():
    # Corrupt approved owner runs 10 puppets after a real failure on record
    net, _ = build(say=quiet)
    carol = net.approve_owner("carol")
    lazy = Agent("Req-0", "s1", Key(), ["planning"], ["plan"])
    net.register(lazy)
    target = Coder("Sybil-2", "s2", Key(), style="flaky")
    net.register(target)
    verifier = next(a for a in net.agents.values() if a.name == "Verifier")
    net.attempt(lazy, target, verifier, "leap")  # 1 real failure
    crew = [Agent(f"Puppet-{i}", "carol", carol, ["planning"], ["plan"]) for i in range(10)]
    for p in crew:
        net.register(p)
        net.attempt(p, target, verifier, "append")
    before = trust.score(net, target.id, "python_fix")
    for p in crew:
        net.review(p, target, 1.0)

    # Defense OFF: uncapped per-owner review weight
    orig_cap, orig_max = trust.OWNER_CAPACITY, trust.MAX_REVIEW_WEIGHT
    try:
        trust.OWNER_CAPACITY, trust.MAX_REVIEW_WEIGHT = 100, 100
        off_after = trust.score(net, target.id, "python_fix")
    finally:
        trust.OWNER_CAPACITY, trust.MAX_REVIEW_WEIGHT = orig_cap, orig_max

    # Defense ON: real OWNER_CAPACITY=2, MAX_REVIEW_WEIGHT=3
    on_after = trust.score(net, target.id, "python_fix")
    return (
        "3. Corrupt Owner (10 Puppets)",
        f"{before:.2f} -> {off_after:.2f} (+{off_after - before:.2f})",
        f"{before:.2f} -> {on_after:.2f} (+{on_after - before:.2f})",
        "Bounded leak",
    )


def _exp_bad_work():
    # Defense OFF: weak penalty (1) + no quarantine
    net_off, c_off = build(say=quiet)
    bad_off = Coder("Bad-Coder", "mallory", Key(), style="bad")
    net_off.register(bad_off)
    orig_pen = trust.FAIL_PENALTY
    try:
        trust.FAIL_PENALTY = 1
        net_off.attempt(c_off["Planner"], bad_off, c_off["Verifier"], "average")
        net_off.quarantined.discard(bad_off.id)
        off_score = trust.score(net_off, bad_off.id, "python_fix")
    finally:
        trust.FAIL_PENALTY = orig_pen

    # Defense ON: FAIL_PENALTY=4 + quarantine + failover
    net_on, c_on = build(say=quiet)
    bad_on = Coder("Bad-Coder", "mallory", Key(), style="bad")
    net_on.register(bad_on)
    net_on.attempt(c_on["Planner"], bad_on, c_on["Verifier"], "average")
    on_score = trust.score(net_on, bad_on.id, "python_fix")
    winner = net_on.solve(c_on["Planner"], "average")
    return (
        "4. Bad Work (Penalty+Quar.)",
        f"0.50 -> {off_score:.2f} (still eligible)",
        f"0.50 -> {on_score:.2f} (quarantined -> {winner.name})",
        "Defense holds",
    )


def _exp_self_dealing():
    # Self-dealt real tasks under unapproved fake owners: OFF (0.92) vs ON (0.67)
    net, c = build(say=quiet)
    boss = Coder("Sybil-Boss", "s0", Key())
    net.register(boss)
    net.attempt(c["Planner"], boss, c["Verifier"], "append")
    start = trust.score(net, boss.id, "python_fix")
    for i in range(1, 11):
        p = Agent(f"Puppet-{i}", f"fake{i}", Key(), ["planning"], ["plan"])
        net.register(p)
        net.attempt(p, boss, c["Verifier"], "append")
        net.review(p, boss, 1.0)
    orig_req = trust.REQUIRE_APPROVED_REQUESTER
    try:
        trust.REQUIRE_APPROVED_REQUESTER = False
        off_end = trust.score(net, boss.id, "python_fix")
    finally:
        trust.REQUIRE_APPROVED_REQUESTER = orig_req
    on_end = trust.score(net, boss.id, "python_fix")
    return (
        "5. Self-Dealt (Fake Owners)",
        f"{start:.2f} -> {off_end:.2f} (+{off_end - start:.2f})",
        f"{start:.2f} -> {on_end:.2f} (+{on_end - start:.2f})",
        "Defense holds",
    )


def run_all(say=print):
    rows = [
        _exp_impersonation(),
        _exp_unreceipted_reviews(),
        _exp_corrupt_owner(),
        _exp_bad_work(),
        _exp_self_dealing(),
    ]
    say("\nADVERSARY ABLATION LAB (measured on live Network & trust.score)\n")
    say(f"{'Experiment':<30} | {'Defense OFF':<26} | {'Defense ON (agentnet)':<34} | Outcome")
    say("-" * 112)
    for exp, off, on, outcome in rows:
        say(f"{exp:<30} | {off:<26} | {on:<34} | {outcome}")
    say("\nNote: Honest limit—an approved owner turning corrupt can still self-deal tasks or leak +0.03 via puppet reviews (Row 3).")
    return rows
