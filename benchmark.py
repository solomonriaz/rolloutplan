"""Random sets of services: how often is there a way, how long is it, and what goes wrong without a
plan? Then a bad version on its way to 60 places. Writes results.json."""

import json
import random
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import permutations

from rolloutplan import Place, plan, rollout, why_not
from test_rolloutplan import random_catalog, simple_search


def survives(catalog, now, goal, order):
    """Every service goes straight to its new version, in this order."""
    state = dict(now)
    for name in order:
        state[name] = goal[name]
        if catalog.broken(state):
            return False
    return True


def one(seed):
    services, versions = 6, 5
    catalog, now, goal = random_catalog(seed, services, versions, slack=2)
    count = []
    begin = time.perf_counter()
    steps = plan(catalog, now, goal, count=count)
    row = {"possible": steps is not None, "seconds": time.perf_counter() - begin, "visited": sum(count)}  # fmt: skip
    if steps is None:
        guilty = why_not(catalog, now, goal)
        row["guilty"], row["rules"] = len(guilty), len(catalog.rules)
        row["together"] = next((n for n in (2, 3) if plan(catalog, now, goal, at_once=n) is not None), 9)  # fmt: skip
        return row
    row["steps"] = len(steps)
    row["alphabet"] = survives(catalog, now, goal, catalog.names)
    row["any order"] = any(survives(catalog, now, goal, order) for order in permutations(catalog.names))  # fmt: skip
    return row


def spread(job):
    """60 places. The last step of the plan installs a version that is bad."""
    seed, rings = job
    catalog, now, goal = random_catalog(seed, 6, 5, slack=2)
    steps = plan(catalog, now, goal)
    if steps is None:
        return None
    rng = random.Random(seed)
    sizes = [0] * 3 + [1] * 12 + [2] * 45 if rings else [0] * 60
    places = [Place(f"p{i}", now, goal, ring, rng.randrange(24), rng.randint(3, 8)) for i, ring in enumerate(sizes)]  # fmt: skip
    good = rollout(catalog, places, soak=24)
    try:
        bad = rollout(catalog, places, soak=24, notice=6, bad=[(steps[-1][0].service, steps[-1][0].new)])  # fmt: skip
    except ValueError:
        return None  # there is no way back without the bad version
    return len(bad.hit), good.hours, bad.hours


def grow(job):
    services, seed = job
    catalog, now, goal = random_catalog(seed, services, 5, slack=2)
    begin, count = time.perf_counter(), []
    plan(catalog, now, goal, count=count)
    return time.perf_counter() - begin, sum(count)


def mean(values):
    return round(sum(values) / len(values), 2)


if __name__ == "__main__":
    with ProcessPoolExecutor() as pool:
        rows = list(pool.map(one, range(10_000, 11_000), chunksize=10))
        found, lost = [r for r in rows if r["possible"]], [r for r in rows if not r["possible"]]
        results = {
            "catalogs": len(rows), "possible": len(found),
            "steps": Counter(r["steps"] for r in found),
            "straight, in the order of the alphabet": sum(r["alphabet"] for r in found),
            "straight, in the best order": sum(r["any order"] for r in found),
            "ms": mean([1000 * r["seconds"] for r in rows]), "states": 5**6, "visited": mean([r["visited"] for r in rows]),
            "guilty rules": mean([r["guilty"] for r in lost]), "of rules": mean([r["rules"] for r in lost]),
            "possible with 2 at once": sum(r["together"] == 2 for r in lost), "with 3 at once": sum(r["together"] == 3 for r in lost), "impossible": len(lost),
        }  # fmt: skip
        for rings in (True, False):
            runs = [r for r in pool.map(spread, [(seed, rings) for seed in range(20_000, 20_100)]) if r]  # fmt: skip
            results["rings" if rings else "all at once"] = {"rollouts": len(runs), "places_hit": mean([r[0] for r in runs]), "most_hit": max(r[0] for r in runs), "days": mean([r[1] / 24 for r in runs])}  # fmt: skip
        results["growth"] = []
        for services in (6, 8, 10):
            runs = list(pool.map(grow, [(services, seed) for seed in range(30_000, 30_030)]))
            results["growth"].append({"services": services, "states": 5**services, "visited": mean([r[1] for r in runs]), "ms": mean([1000 * r[0] for r in runs]), "slowest ms": round(1000 * max(r[0] for r in runs))})  # fmt: skip
    sample = [random_catalog(s, 6, 5, slack=2) for s in range(10_000, 10_010)]  # fmt: skip
    for catalog, now, goal in sample:
        assert (simple_search(catalog, now, goal) is None) == (plan(catalog, now, goal) is None)
    print(json.dumps(results, indent=1))
    with open("results.json", "w") as file:
        json.dump(results, file, indent=2)
