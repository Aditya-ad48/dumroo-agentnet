"""Reputation per skill, computed from verified receipts and capped reviews."""
FAIL_PENALTY, OWNER_CAPACITY, MAX_REVIEW_WEIGHT = 4, 2, 3
REQUIRE_APPROVED_REQUESTER = True

def score(net, aid, skill) -> float:
    runs = [r for r in net.receipts if r["coder"] == aid and r["skill"] == skill]
    if REQUIRE_APPROVED_REQUESTER:
        # A pass counts only if an approved owner asked for it. Failures always count.
        runs = [r for r in runs if not r["passed"] or net.approved_owner(r["requester"])]
    passed = sum(r["passed"] for r in runs)
    alpha, beta = 1 + passed, 1 + FAIL_PENALTY * (len(runs) - passed)
    # Each approved owner can supply at most OWNER_CAPACITY review weight in total,
    # however many reviewer accounts it runs. Unapproved owners supply none.
    by_owner = {}
    for reviewer, target, sk, rating in net.reviews:
        if target == aid and sk == skill:
            owner = net.approved_owner(reviewer)
            if owner:
                by_owner.setdefault(owner, {})[reviewer] = rating
    weight = total = 0.0
    for ratings in by_owner.values():
        w = min(OWNER_CAPACITY, len(ratings))
        weight += w
        total += w * sum(ratings.values()) / len(ratings)
    cap = min(MAX_REVIEW_WEIGHT, len(runs))   # no verified runs, no review effect
    if weight > cap:
        total, weight = total * cap / weight, cap
    return (alpha + total) / (alpha + beta + weight)
