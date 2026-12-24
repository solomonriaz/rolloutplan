import random
from collections import deque

import pytest

from rolloutplan import Catalog, Place, Rule, plan, rollout, why_not


def random_catalog(seed, services=4, versions=4, slack=1):
    """Every version gets along with the same version of the others, and with some around it."""
    rng = random.Random(seed)
    names = [f"s{i}" for i in range(services)]
    rules = []
    for name in names:
        for version in range(1, versions + 1):
            for other in rng.sample([n for n in names if n != name], rng.randint(0, 2)):
                low, high = version - rng.randint(0, slack), version + rng.randint(0, slack)
                rules.append(Rule(name, version, other, max(low, 1), min(high, versions)))
    steps = [n for n in names if rng.random() < 0.3]
    now, goal = dict.fromkeys(names, 1), dict.fromkeys(names, versions)
    return Catalog(dict.fromkeys(names, versions), rules, steps), now, goal


def simple_search(catalog, now, goal):
    """All ways from one end, without any cleverness."""
    start, end = tuple(now.values()), tuple(goal.values())
    far, queue = {start: 0}, deque([start])
    while queue:
        state = queue.popleft()
        if state == end:
            return far[state]
        for i, name in enumerate(catalog.names):
            for version in range(1, catalog.versions[name] + 1):
                if version == state[i] or (
                    name in catalog.one_by_one and abs(version - state[i]) > 1
                ):
                    continue
                new = (*state[:i], version, *state[i + 1 :])
                if new not in far and not catalog.broken(dict(zip(catalog.names, new))):
                    far[new] = far[state] + 1
                    queue.append(new)
    return None


def replay(catalog, state, steps):
    state = dict(state)
    for step in steps:
        for service, old, new in step:
            assert state[service] == old
            assert service not in catalog.one_by_one or abs(new - old) == 1
            state[service] = new
        assert not catalog.broken(state)
    return state


@pytest.mark.parametrize("part", range(4))
def test_the_plan_is_the_shortest(part):
    found = 0
    for seed in range(part * 50, part * 50 + 50):
        catalog, now, goal = random_catalog(seed)
        steps, length = plan(catalog, now, goal), simple_search(catalog, now, goal)
        if steps is None:
            assert length is None
            continue
        found += 1
        assert len(steps) == length
        assert replay(catalog, now, steps) == goal
    assert 10 < found < 50, "both kinds should occur"


def test_the_guilty_rules():
    seen = 0
    for seed in range(120):
        catalog, now, goal = random_catalog(seed)
        if plan(catalog, now, goal) is not None:
            continue
        seen += 1
        guilty = why_not(catalog, now, goal)
        few = Catalog(catalog.versions, guilty, catalog.one_by_one)
        assert plan(few, now, goal) is None, "these rules alone are enough"
        for rule in guilty:
            rest = [r for r in guilty if r is not rule]
            assert plan(Catalog(catalog.versions, rest, catalog.one_by_one), now, goal) is not None
    assert seen > 20


def test_two_that_wait_for_each_other():
    rules = [
        Rule("shop", 2, "payments", 2, 2),
        Rule("payments", 2, "shop", 2, 2),
        Rule("mail", 2, "shop", 1, 2),
    ]
    catalog = Catalog({"shop": 2, "payments": 2, "mail": 2}, rules)
    now, goal = {"shop": 1, "payments": 1, "mail": 1}, {"shop": 2, "payments": 2, "mail": 2}
    assert plan(catalog, now, goal) is None
    assert why_not(catalog, now, goal) == rules[:2]
    steps = plan(catalog, now, goal, at_once=2)
    assert sorted(len(step) for step in steps) in ([1, 2], [2])
    assert replay(catalog, now, steps) == goal


def test_a_detour():
    """shop 1 and 3 both work without payments 2, but the way leads through it."""
    rules = [
        Rule("shop", 1, "payments", 1, 2),
        Rule("shop", 2, "payments", 2, 3),
        Rule("shop", 3, "payments", 3, 3),
        Rule("payments", 3, "shop", 2, 3),
    ]
    catalog = Catalog({"shop": 3, "payments": 3}, rules)
    steps = plan(catalog, {"shop": 1, "payments": 1}, {"shop": 3, "payments": 3})
    assert [str(c) for step in steps for c in step] == [
        "payments 1 -> 2",
        "shop 1 -> 2",
        "payments 2 -> 3",
        "shop 2 -> 3",
    ]


def test_an_impossible_goal():
    catalog = Catalog({"a": 2, "b": 2}, [Rule("a", 2, "b", 2, 2)])
    with pytest.raises(ValueError, match="a 2 needs b 2 to 2"):
        plan(catalog, {"a": 1, "b": 1}, {"a": 2, "b": 1})
    with pytest.raises(ValueError, match="there is a way"):
        why_not(catalog, {"a": 1, "b": 1}, {"a": 2, "b": 2})


def some_places(rng, catalog, now, goal):
    return [
        Place(f"p{i}", now, goal, ring, rng.randrange(24), rng.randint(2, 8))
        for i, ring in enumerate([0, 0, 1, 1, 1, 2, 2, 2, 2, 2])
    ]


def check(catalog, places, result, soak):
    """Plays everything again and looks at each rule."""
    state, last = {p.name: dict(p.now) for p in places}, {p.name: 0 for p in places}
    by_name = {p.name: p for p in places}
    for hour, name, step in result.events:
        place = by_name[name]
        assert (hour - place.opens) % 24 < place.hours
        state[name] = replay(catalog, state[name], [step])
        last[name] = hour
    assert state == result.end
    if not result.recalled:
        for ring in (1, 2):
            first = min(e.hour for e in result.events if by_name[e.place].ring == ring)
            assert first >= soak + max(
                e.hour for e in result.events if by_name[e.place].ring < ring
            )


def test_rollouts_keep_all_rules():
    done = 0
    for seed in range(100):
        rng = random.Random(seed)
        catalog, now, goal = random_catalog(seed)
        if plan(catalog, now, goal) is None:
            continue
        done += 1
        places = some_places(rng, catalog, now, goal)
        result = rollout(catalog, places, soak=20)
        check(catalog, places, result, 20)
        assert all(state == goal for state in result.end.values())
        assert not result.hit
    assert done > 15


def test_a_bad_version_does_not_get_far():
    done = 0
    for seed in range(80):
        catalog, now, goal = random_catalog(seed)
        steps = plan(catalog, now, goal)
        if steps is None:
            continue
        bad = steps[-1][0].service, steps[-1][0].new
        places = some_places(random.Random(seed), catalog, now, goal)
        try:
            result = rollout(catalog, places, soak=20, notice=3, bad=[bad])
        except ValueError as problem:
            assert "cannot leave" in str(problem)
            continue
        done += 1
        check(catalog, places, result, 20)
        assert result.recalled == {bad}
        assert result.hit <= {"p0", "p1"}, "only the first ring"
        assert all(state[bad[0]] != bad[1] for state in result.end.values())
    assert done > 10


def test_the_ring_before_has_to_be_quiet():
    catalog, now, goal = Catalog({"a": 2}), {"a": 1}, {"a": 2}
    result = rollout(catalog, [Place("x", now, goal), Place("y", now, goal, ring=1)], soak=10)
    assert [(e.hour, e.place) for e in result.events] == [(0, "x"), (10, "y")]


def test_a_bad_version_is_noticed_in_the_last_place_too():
    catalog = Catalog({"shop": 2})
    result = rollout(catalog, [Place("x", {"shop": 1}, {"shop": 2})], notice=3, bad=[("shop", 2)])
    assert result.end == {"x": {"shop": 1}}
    assert result.recalled == {("shop", 2)}
    assert [e.hour for e in result.events] == [0, 3]
