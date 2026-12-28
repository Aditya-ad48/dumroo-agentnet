# agentnet
Agents discover each other, fix bugs together and earn per-skill reputation.

## Setup (Python 3.10+)
    python -m venv .venv
    source .venv/bin/activate        # Windows: .venv\Scripts\activate
    pip install -r requirements.txt

## Run
    python -m agentnet demo                  # teamwork, retry, failover (offline)
    python -m agentnet ui                    # local browser dashboard (localhost:8000)
    GROQ_API_KEY=... python -m agentnet.llm  # same network with live Groq LLMs
    python -m agentnet attack --all          # all three attacks
    python -m agentnet attack impersonation  # or fake_reviews, bad_work
    python -m agentnet lab                   # defense OFF vs. ON ablation table
    python -m agentnet log                   # what agents did and why (last demo)
    python -m agentnet verify <head>         # check the log against a saved head
    python -m unittest discover -s tests -t .

## Stop switch
Run `DELAY=2 python -m agentnet demo` (PowerShell: `$env:DELAY=2` first), then in a second
terminal in this folder: `python -m agentnet stop` (or `stop Coder-Beta`). Clear with `resume`.

## Trust design (why it is hard to cheat)
- **Cryptographic identity & permissions (`core.py`, `network.py`):** Every agent has an Ed25519 keypair, an ID derived from its public key, an owner-signed card listing its skills and allowed scopes, and unique display names. Every message is signed, time-bounded, nonce-checked against replays, and scope-checked in `Network.deliver()`.
- **Per-skill reputation (`trust.py`):** New agents start at `0.50` (`Beta(1, 1)` prior) per skill. Passed tasks only count when requested by an approved owner, while failures always count and hurt 4x as much (`FAIL_PENALTY = 4`) plus trigger immediate quarantine. Reviews require a verified work receipt, block same-owner reviews, are capped at `min(3, len(runs))` so 0-run newcomers cannot be review-bombed, and share a single per-owner cap (`OWNER_CAPACITY = 2`) across all reviewers an owner runs.
- **Discovery (`network.py`):** Filters by skill, scope, quarantine status, and approved owner, then picks the highest-scoring agent (breaking ties by fewest tasks completed so equal-trust agents share load).

## Bonus: Adversary Ablation Lab (`python -m agentnet lab`)
Running attacks with defenses on only shows that they pass—it does not prove which rule actually did the work. Inspired by ablation studies in ML, `python -m agentnet lab` toggles each defense off one by one against the live `Network` and `trust.score` code and prints a Defense OFF vs. Defense ON comparison table so you can verify both what holds and what still leaks.

## Limits
- Default demo/attacks use scripted agents so tests run offline without API keys; use `python -m agentnet.llm` (or the local UI) for live Groq LLMs.
- The AST check and subprocess are not a real security sandbox. Do not run hostile code.
- An approved owner that turns corrupt can still self-deal tasks to its own agent, re-register a quarantined agent under a new name, or leak up to `+0.03` via puppet reviews (capped by `OWNER_CAPACITY = 2`).
- Verifier is trusted. Quarantine has no recovery path. No delegation tokens.
- State other than the hash-chained SQLite log is in memory. JSON is sorted-key, not full RFC 8785.
- Review weight is a per-owner cap; general max-flow is only needed once agents vouch for agents.
