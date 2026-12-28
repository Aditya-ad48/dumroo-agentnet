# agentnet
Agents discover each other, fix bugs together, and earn per-skill reputation.

Everything runs **offline out of the box** (no API key required). Optional live LLM mode uses Groq (`openai/gpt-oss-20b` and `openai/gpt-oss-120b`).

## Setup (Python 3.10+)
```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## Run
```bash
python -m agentnet demo                  # teamwork, retry, failover (offline)
python -m agentnet ui                    # local browser dashboard (localhost:8000)
python -m agentnet lab                   # bonus: defense OFF vs. ON ablation table
python -m agentnet log                   # what agents did and why (last demo)
python -m agentnet verify <head>         # verify the hash-chained log against a saved head
python -m unittest discover -s tests -t .
```

## Run each attack
```bash
python -m agentnet attack --all          # run all three attacks together
python -m agentnet attack impersonation  # Attack 1: forged, replayed, stolen ID, false owner
python -m agentnet attack fake_reviews   # Attack 2: unreceipted, fake-owner self-dealing, corrupt owner
python -m agentnet attack bad_work       # Attack 3: bad patches, 4x penalty, quarantine & failover
```

## Optional: Live Groq LLM mode (no key included)
Set your own free Groq API key as an environment variable—never commit it to the repo:
```bash
# macOS / Linux
GROQ_API_KEY=your_groq_key python -m agentnet.llm

# Windows PowerShell
$env:GROQ_API_KEY="your_groq_key"; python -m agentnet.llm
```
In the local dashboard (`python -m agentnet ui`), the **Try a Custom Bug** panel automatically picks up `GROQ_API_KEY` from your environment, or you can paste a key into the masked input field (used only for that request, never saved to disk).

## Human stop switch
Run `DELAY=2 python -m agentnet demo` (PowerShell: `$env:DELAY=2; python -m agentnet demo`), then in a second terminal in this folder:
```bash
python -m agentnet stop                  # stop all agents
python -m agentnet stop Coder-Beta       # or stop one named agent
python -m agentnet resume                # clear the stop file
```
You can also trigger **Stop All / Resume Agents** live from the dashboard (`python -m agentnet ui`).

## Trust design (why it is hard to cheat)
- **Cryptographic identity & permissions (`core.py`, `network.py`):** Every agent has an Ed25519 keypair, an ID derived from its public key, an owner-signed card listing its skills and allowed scopes, and a unique display name. Every message is signed, time-bounded, nonce-checked against replays, and scope-checked in `Network.deliver()`.
- **Per-skill reputation (`trust.py`):** New agents start at `0.50` (`Beta(1, 1)` prior) per skill. Passed tasks only count when requested by an approved owner, while failures always count and hurt 4x as much (`FAIL_PENALTY = 4`) plus trigger immediate quarantine. Some hidden test cases in `tasks.py` are randomized on each run so a lookup-table patch fails. Reviews require a verified work receipt, block same-owner reviews, are capped at `min(3, len(runs))` so 0-run newcomers cannot be review-bombed, and share a single per-owner cap (`OWNER_CAPACITY = 2`) across all reviewers an owner runs.
- **Discovery (`network.py`):** Filters by skill, scope, quarantine status, and approved owner, then picks the highest-scoring agent (breaking ties by fewest tasks completed so equal-trust agents share load).

## Bonus: Adversary Ablation Lab (`python -m agentnet lab`)
Running attacks with defenses on only shows that they pass—it does not prove which rule actually did the work. Inspired by ablation studies in ML, `python -m agentnet lab` compares scores and outcomes with key defenses toggled off vs. on against the live `Network` and `trust.score` code (the Row 2 unreceipted-review OFF baseline is computed directly from the Beta formula since `review()` blocks unreceipted reviews at the gate).

## Project layout
- `agentnet/core.py` — Ed25519 keys, signed envelopes, SHA-256 hash-chained SQLite ledger
- `agentnet/network.py` — registration, `deliver()` security choke point, discovery, teamwork, stop switch
- `agentnet/trust.py` — per-skill Beta reputation, approved-requester gate, per-owner review cap
- `agentnet/sandbox.py` — AST check + isolated `python -I` subprocess runner with timeout
- `agentnet/attacks.py` & `agentnet/lab.py` — the 3 required attacks and the 5-row ablation lab
- `agentnet/llm.py` & `agentnet/ui.py` — optional Groq LLM runner and zero-dependency local dashboard
- `tests/test_all.py` & `AI_LOG.md` — 8 unit tests and full AI usage log

## Limits
- Default demo/attacks use scripted agents so tests run offline without API keys; use `python -m agentnet.llm` (or the local UI) for live Groq LLMs.
- The AST check and subprocess are not a real security sandbox. Do not run hostile code.
- An approved owner that turns corrupt can still self-deal tasks to its own agent, re-register a quarantined agent under a new name, or leak score through puppet reviews (`+0.03` in our Attack 2 scenario; more for agents with short or poor history, capped by `OWNER_CAPACITY = 2`).
- Verifier is trusted. Quarantine has no recovery path. No delegation tokens.
- State other than the hash-chained SQLite log is in memory. JSON is sorted-key, not full RFC 8785.
- Review weight is a per-owner cap; general max-flow is only needed once agents vouch for agents.
