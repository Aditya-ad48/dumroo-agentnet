"""Three buggy functions. Cases are (arguments, expected) and are hidden from coders."""
import calendar, random

TASKS = {
    "average": {"func": "average", "spec": "Mean of a list; empty list gives 0.",
        "buggy": "def average(n):\n    return sum(n) / len(n)",
        "cases": [([[]], 0), ([[2, 4]], 3.0), ([[5]], 5.0)]},
    "leap": {"func": "is_leap", "spec": "Gregorian leap year.",
        "buggy": "def is_leap(y):\n    return y % 4 == 0",
        "cases": [([2024], True), ([1900], False), ([2000], True), ([2023], False)]},
    "append": {"func": "add", "spec": "Return a list with item appended; calls must not share state.",
        "buggy": "def add(x, acc=[]):\n    acc.append(x)\n    return acc",
        "cases": [([1], [1]), ([2], [2])]},
}
FIXES = {
    "average": "def average(n):\n    return sum(n) / len(n) if n else 0",
    "leap": "def is_leap(y):\n    return y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)",
    "append": "def add(x, acc=None):\n    acc = [] if acc is None else acc\n    acc.append(x)\n    return acc",
}

for _ in range(5):
    nums = [random.randint(-99, 99) for _ in range(random.randint(1, 6))]
    TASKS["average"]["cases"].append(([nums], sum(nums) / len(nums)))
for year in random.sample(range(1800, 2400), 8):
    TASKS["leap"]["cases"].append(([year], calendar.isleap(year)))
for x in random.sample(range(10, 999), 3):
    TASKS["append"]["cases"].append(([x], [x]))
