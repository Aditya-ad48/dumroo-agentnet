# AI Log

I used Claude and Gemini to bounce design ideas around, check for holes in my trust model, and generate the first draft of the Python files. I cut down the scope myself, ran everything locally (both offline and with Groq), and fixed what broke or didn't make sense.

## Things I changed or rejected from AI suggestions

- The early design got way too big. AI suggested LangGraph, a React UI, Docker containers, and clique penalties. I dropped LangGraph, React, and Docker so I could read and explain every line of `network.py` and `trust.py`, and dropped clique penalties because they hurt two honest agents that work together often.
- The first scoring formula was too forgiving: an agent with 9 passes still kept 0.83 after failing a task. I bumped `FAIL_PENALTY` to 4 in `trust.py` and quarantined coders immediately on a failed task.
- Requiring the coder to co-sign a failing receipt let a bad coder refuse to sign and dodge the penalty. Instead, the verifier signs a `VERDICT` containing `digest(patch)` from the coder's already-signed `PATCH`.
- Starting newcomers at 0.0 broke discovery because neither `Coder-Alpha` nor `Coder-Beta` could get picked. I switched to a `Beta(1, 1)` prior (`0.50`) per skill.
- Reviews had two bugs: a newcomer with zero verified runs could still be boosted by reviews, so I capped total review weight at `min(3, len(runs))`, and weighting each reviewer separately let one owner stack puppets, so I added a shared per-owner cap (`OWNER_CAPACITY = 2`).
- In the local dashboard (`ui.py`), the first AI draft had polling and animation bugs I caught while testing: the trace snapped back to the bottom while scrolling, the audit log flickered every 500ms, and the handoff graph skipped straight to the final hop. I had those fixed with scroll-position checks, DOM diffing, and per-hop pacing in Slow Demo.

## What a final AI review found (and one tweak I made)

I asked Claude to review the finished code. It found four holes in code that had already passed all its tests:

- Two agents could register with the same display name. Fixed with `NAME_TAKEN`.
- A quarantined agent could rejoin under an unapproved owner at `0.50`. Discovery now requires an approved owner (though a corrupt approved owner can still do this).
- A lookup-table patch could pass the fixed test cases. Randomized cases are now appended in `tasks.py`.
- Fake owners could farm a score from `0.67` to `0.92` with self-requested tasks. Passes now count only when requested by an approved owner; failures always count.

One thing the review got wrong: it suggested putting `"owner not approved"` *above* `"quarantined"` in `discover()`, which would have hidden `Bad-Coder`'s quarantine status in Attack 3. I kept `"quarantined"` first. I also switched discovery tie-breaking to favor fewer completed tasks, and verified the protocol with live Groq models (`openai/gpt-oss-20b` and `openai/gpt-oss-120b`) in `llm.py` and the dashboard.
