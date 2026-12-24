"""Plans how new versions reach many places without breaking anything on the way.

Services depend on each other. The shop in version 4 may need the payments in version 3 or 4, and the
payments in version 4 may need a shop that is not older than 3. Nobody can change everything in the
same moment, so there has to be an order in which every step in between works too. `plan` finds the
shortest one, or proves that there is none. `why_not` then says which rules are to blame.

`rollout` takes the plans to many places, in rings: a few places first, and the next ring only when
the new versions have run well there for a while.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping, Sequence
from itertools import combinations, pairwise, product
from typing import NamedTuple

State = tuple[int, ...]


class Rule(NamedTuple):
    """`service` in version `version` needs `other` in a version from `low` to `high`."""

    service: str
    version: int
    other: str
    low: int
    high: int

    def __str__(self) -> str:
        return f"{self.service} {self.version} needs {self.other} {self.low} to {self.high}"


class Change(NamedTuple):
    service: str
    old: int
    new: int

    def __str__(self) -> str:
        return f"{self.service} {self.old} -> {self.new}"


Step = tuple[Change, ...]  # what happens in one moment, usually one change


class Catalog:
    """Which versions exist (counted from 1) and what they need. Services in `one_by_one`, such as
    databases, cannot skip a version. Nobody may go to a version in `recalled` any more."""

    def __init__(self, versions: Mapping[str, int], rules: Iterable[Rule] = (), one_by_one: Iterable[str] = (), recalled: Iterable[tuple[str, int]] = ()) -> None:  # fmt: skip
        self.versions, self.rules = dict(versions), tuple(rules)
        self.one_by_one, self.recalled = frozenset(one_by_one), frozenset(recalled)
        self.names = tuple(versions)
        place = {name: i for i, name in enumerate(self.names)}
        self._needs: dict[tuple[int, int], list[tuple[int, int, int, Rule]]] = {}
        for rule in self.rules:
            key = place[rule.service], rule.version
            self._needs.setdefault(key, []).append((place[rule.other], rule.low, rule.high, rule))

    def broken(self, state: Mapping[str, int]) -> list[Rule]:
        return list(self._broken(tuple(state[name] for name in self.names)))

    def _broken(self, state: State) -> Iterator[Rule]:
        for key in enumerate(state):
            for other, low, high, rule in self._needs.get(key, ()):
                if not low <= state[other] <= high:
                    yield rule

    def _choices(self, i: int, version: int, back: bool) -> list[int]:
        name = self.names[i]
        if back and (name, version) in self.recalled:
            return []  # nobody can have come here
        if name in self.one_by_one:
            near = [v for v in (version - 1, version + 1) if 1 <= v <= self.versions[name]]
        else:
            near = [v for v in range(1, self.versions[name] + 1) if v != version]
        return near if back else [v for v in near if (name, v) not in self.recalled]

    def _next(self, state: State, group: Sequence[int], at_once: int, back: bool) -> Iterator[State]:  # fmt: skip
        """All states that are one step away. With `back`, all states from which this is one step."""
        for count in range(1, at_once + 1):
            for places in combinations(group, count):
                for versions in product(*(self._choices(i, state[i], back) for i in places)):
                    new = list(state)
                    for i, version in zip(places, versions):
                        new[i] = version
                    if next(self._broken(tuple(new)), None) is None:
                        yield tuple(new)

    def _groups(self) -> list[list[int]]:
        """Services that are connected by rules. Groups do not affect each other."""
        group = list(range(len(self.names)))
        for (i, _), needs in self._needs.items():
            for other, *_ in needs:
                a, b = group[i], group[other]
                group = [a if g == b else g for g in group]
        return [[i for i, g in enumerate(group) if g == name] for name in dict.fromkeys(group)]


def plan(catalog: Catalog, now: Mapping[str, int], goal: Mapping[str, int], at_once: int = 1, count: list | None = None) -> list[Step] | None:  # fmt: skip
    """The shortest way from `now` to `goal` on which no rule is ever broken, or None if there is
    none. With `at_once`, so many services may change in the same moment. The states that were
    visited are added to `count`."""
    start, end = (tuple(state[name] for name in catalog.names) for state in (now, goal))
    if next(catalog._broken(end), None):
        raise ValueError(f"the goal breaks a rule: {next(catalog._broken(end))}")
    path = []
    for group in catalog._groups():
        # Only this group moves. The others do not matter to it.
        target = tuple(end[i] if i in group else v for i, v in enumerate(start))
        states = _search(catalog, start, target, group, at_once, count)
        if states is None:
            return None
        path += states[1:] if path else states
        start = target
    changed = [[(n, a, b) for n, a, b in zip(catalog.names, x, y) if a != b] for x, y in pairwise(path)]  # fmt: skip
    return [tuple(Change(*c) for c in step) for step in changed]


def _search(catalog: Catalog, start: State, end: State, group: list[int], at_once: int, count: list | None) -> list[State] | None:  # fmt: skip
    """Searches from both ends at once, layer by layer. If one side runs out of states, there is no
    way, and often that takes only a few steps."""
    came: tuple[dict, dict] = {start: None}, {end: None}
    edge, met = [[start], [end]], start if start == end else None
    while met is None and edge[0] and edge[1]:
        side = int(len(edge[1]) < len(edge[0]))
        layer = []
        for state in edge[side]:
            for new in catalog._next(state, group, at_once, back=side == 1):
                if new not in came[side]:
                    came[side][new] = state
                    layer.append(new)
        edge[side] = layer
        met = next((state for state in layer if state in came[1 - side]), None)
    if count is not None:
        count.append(len(came[0]) + len(came[1]))
    if met is None:
        return None
    path, at = [], met
    while at is not None:
        path.append(at)
        at = came[0][at]
    path.reverse()
    at = came[1][met]
    while at is not None:
        path.append(at)
        at = came[1][at]
    return path


def why_not(catalog: Catalog, now: Mapping[str, int], goal: Mapping[str, int], at_once: int = 1) -> list[Rule]:  # fmt: skip
    """A smallest set of rules that is enough to make it impossible: without any single one of them
    there would be a way."""

    def possible(rules: list[Rule]) -> bool:
        smaller = Catalog(catalog.versions, rules, catalog.one_by_one, catalog.recalled)
        return plan(smaller, now, goal, at_once) is not None

    guilty = list(catalog.rules)
    if possible(guilty):
        raise ValueError("there is a way")
    for rule in catalog.rules:
        rest = [r for r in guilty if r is not rule]
        if not possible(rest):
            guilty = rest
    return guilty


class Place(NamedTuple):
    name: str
    now: Mapping[str, int]
    goal: Mapping[str, int]
    ring: int = 0
    opens: int = 0  # the hour of the day at which work may begin
    hours: int = 24  # and for how long


class Event(NamedTuple):
    hour: int
    place: str
    step: Step


class Rollout(NamedTuple):
    events: list[Event]
    end: dict[str, dict[str, int]]  # what runs in every place at the end
    hit: set[str]  # places that ran a bad version
    recalled: set[tuple[str, int]]
    hours: int


def rollout(catalog: Catalog, places: Sequence[Place], soak: int = 24, notice: int = 4, bad: Iterable[tuple[str, int]] = ()) -> Rollout:  # fmt: skip
    """Goes through the hours. A place does one step per hour while its window is open. A ring starts
    when all places before it have been finished for `soak` hours. A `bad` version is noticed after
    it has run somewhere for `notice` hours. Then nobody may install it any more, and all places
    that were to get it go back to what they had."""
    bad = frozenset(bad)
    state = {p.name: dict(p.now) for p in places}
    goals = {p.name: dict(p.goal) for p in places}
    plans = {p.name: plan(catalog, p.now, p.goal) for p in places}
    stuck = [name for name, steps in plans.items() if steps is None]
    if stuck:
        raise ValueError(f"no way for {', '.join(stuck)}")
    since: dict[tuple[str, tuple[str, int]], int] = {}  # when a bad version came to a place
    events, hit, finished, hour = [], set(), dict.fromkeys(plans, 0), 0
    # The last place may still find out that what it got is bad.
    while any(plans.values()) or any(version not in catalog.recalled for _, version in since):
        noticed = {version for (_, version), begin in since.items() if hour - begin >= notice}
        if noticed - catalog.recalled:
            catalog = Catalog(catalog.versions, catalog.rules, catalog.one_by_one, catalog.recalled | noticed)  # fmt: skip
            for p in places:
                if any(goals[p.name][s] == v or state[p.name][s] == v for s, v in noticed):
                    goals[p.name] = dict(p.now)
                plans[p.name] = plan(catalog, state[p.name], goals[p.name])
                if plans[p.name] is None:
                    raise ValueError(f"{p.name} cannot leave a recalled version")
        for p in places:
            steps, before = plans[p.name], [q.name for q in places if q.ring < p.ring]
            ready = all(not plans[q] and hour - finished[q] >= soak for q in before)
            # Going back is always allowed, new things have to wait for the rings before.
            if not steps or (hour - p.opens) % 24 >= p.hours or not (ready or goals[p.name] == dict(p.now)):  # fmt: skip
                continue
            step = steps.pop(0)
            events.append(Event(hour, p.name, step))
            finished[p.name] = hour
            for service, old, new in step:
                state[p.name][service] = new
                since.pop((p.name, (service, old)), None)
                if (service, new) in bad:
                    since[p.name, (service, new)] = hour
                    hit.add(p.name)
        hour += 1
        if hour > 100_000:
            raise RuntimeError("this never ends")
    return Rollout(events, state, hit, set(catalog.recalled), hour)
