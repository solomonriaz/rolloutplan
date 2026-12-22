# rolloutplan

[![tests](https://github.com/solomonriaz/rolloutplan/actions/workflows/tests.yml/badge.svg)](https://github.com/solomonriaz/rolloutplan/actions/workflows/tests.yml)

Services depend on each other. Version 3 of the payments may need version 2 or 3 of the shop, and nobody can change everything in the same moment. `rolloutplan` finds the shortest order of updates in which every step in between works, or proves that there is none and names the rules that are to blame. In 1,000 random sets of six services, simply updating one after the other worked 60 times, even in the best order. A plan existed 563 times.

```python
from rolloutplan import Catalog, Place, Rule, plan, rollout, why_not

rules = [
    Rule("shop", 1, "payments", 1, 2),
    Rule("shop", 2, "payments", 2, 3),
    Rule("shop", 3, "payments", 3, 3),
    Rule("payments", 3, "shop", 2, 3),
]
catalog = Catalog({"shop": 3, "payments": 3}, rules)
now, goal = {"shop": 1, "payments": 1}, {"shop": 3, "payments": 3}
for step in plan(catalog, now, goal):
    print(*step)

places = [Place("test shop", now, goal), Place("Berlin", now, goal, ring=1, opens=22, hours=4)]
result = rollout(catalog, places, soak=24, bad=[("payments", 3)])
print(result.hit, result.end["Berlin"])

strict = Catalog({"shop": 3, "payments": 3}, [*rules, Rule("payments", 2, "shop", 2, 3)])
print(*why_not(strict, now, goal), sep="\n")
```

```
payments 1 -> 2
shop 1 -> 2
payments 2 -> 3
shop 2 -> 3
{'test shop'} {'shop': 1, 'payments': 1}
shop 2 needs payments 2 to 3
shop 3 needs payments 3 to 3
payments 3 needs shop 2 to 3
payments 2 needs shop 2 to 3
```

## Inspired by Palantir

[Apollo](https://www.palantir.com/docs/apollo/core/introduction/) brings software to many different places. Developers declare what a release needs, for example which versions of other services it works with. The people who run a place say when changes are welcome there. Apollo checks these conditions by itself. I liked that nobody has to write a list of steps, and wanted to find out what it takes to compute the steps from the conditions.

This is an independent project. It is not affiliated with Palantir.

## How it works

**The plan.** A state says which version of every service is running. From each state, one service can move to another version if no rule is broken afterwards. The search starts from both ends at the same time and always continues on the smaller side. If one side runs out of states, there is no way, and that is a proof. Services that are not connected by any rule are planned separately. Databases can be marked as `one_by_one`, so they never skip a version.

**The rules to blame.** `why_not` removes one rule after the other. If the goal is still out of reach without a rule, the rule stays away. What is left is a set in which every single rule matters.

**Many places.** Every place has a time window for changes, and belongs to a ring. A ring starts when all places before it have been finished for a while. If a version turns out to be bad, nobody may install it any more, and every place that has it or was about to get it goes back, again step by step and without breaking a rule.

## Results

From `results.json`, written by `python benchmark.py`. Six services with five versions each. Every version works with the versions of other services that are at most two away, or fewer.

| Way | Works for how many of the 1,000 catalogs |
| --- | --- |
| Update one service after the other, in the order of the alphabet | 5 |
| The same, in the best of all 720 orders | 60 |
| `plan`, one service at a time, detours allowed | 563 |
| `plan`, two services in the same moment | 858 |
| `plan`, three services in the same moment | 959 |

For the 437 sets without a plan, `why_not` needed 3.19 of 31 rules on average to explain why.

Then 60 rollouts to 60 places in which the last new version was bad, and this was noticed after six hours:

|  | Places that ran the bad version | Most in one rollout | Days until a good version is everywhere |
| --- | --- | --- | --- |
| Rings of 3, 12 and 45 places | 1.32 | 3 | 15.26 |
| All 60 at once | 8.15 | 18 | 4.93 |

The tests compare the length of 200 plans with a plain search, replay every plan, and check every rollout against the time windows, the rings and all rules.

## Where it fails

The number of states grows quickly with the number of services that depend on each other:

| Services with 5 versions each | Possible states | Visited on average | Time on average | Slowest |
| --- | --- | --- | --- | --- |
| 6 | 15,625 | 462 | 7 ms | 23 ms |
| 8 | 390,625 | 2,687 | 73 ms | 245 ms |
| 10 | 9,765,625 | 28,768 | 1,114 ms | 5,216 ms |

The times were taken while all cores were busy. With 12 services, single plans took more than ten seconds. The rings have a price as well. A good version needs 15 days instead of 5 to reach everybody. And if the way back leads through the bad version itself, there is no way back, and `rollout` stops with an error.

## Run it

```
git clone https://github.com/solomonriaz/rolloutplan
cd rolloutplan
pip install -e ".[dev]"
pytest
python benchmark.py
```

## Limitations

- It plans and simulates. It does not install anything.
- A rule is about two services. "A or B must be there" cannot be written down.
- It trusts the rules. If a rule is missing, the plan can break things.

## License

MIT, for the code in this repository.
