# What the tests do

Measurements of 2026-12-24 to 2026-12-26 for rails49/rails49#2250, which asks what testing is for and how the gate can take 60 s or less. The note has three parts:

- [Measurements of 2026-12-24](#measurements-of-2026-12-24): where the gate's time goes, what CI adds, how the tests changed in ten days and what they did. `main` at d2151139b.
- [Which tests notice a fault](#which-tests-notice-a-fault): faults put into control's source on purpose, from 2026-12-24 to 2026-12-26. `main` at 0677aff47, where control's Python suite has 5,793 tests.
- [What a finer selection would have run](#what-a-finer-selection-would-have-run): rules for choosing control's tests, applied to the commits from 2026-12-14 to 0677aff47.

What ran on a development machine ran on one: an Apple M2 Max with 12 cores and 64 GB of memory, under macOS 26.7. No test suite and no gate ran beside the fault run. The CI figures of the first part are from GitHub's runners, with 4 cores.

[What the numbers do not show](#what-the-numbers-do-not-show) lists the limits. [What the results say](#what-the-results-say) applies each row of #2250's "How the results are used" to the numbers. The note decides nothing.

The results of the fault run are in [`what-the-tests-do.json`](what-the-tests-do.json). Its `fields` entry says what each field holds. The scripts that made the run, the tables and the selection are in comments of #2250. What other projects do is in [test-time-in-other-projects.md](test-time-in-other-projects.md).

The note holds more than #2250 asks for in these places, and each says so where it stands:

- Table 6 has a fourth set, the fewest set by test folder, and the misses of the fast ones over every fault.
- Table 8 has the answer "with a second failure", how sure each reading is, and for the eleven faults what changes and why only slow tests noticed.
- The third part has a fourth rule, the cases #2250's rules leave open, and the section "Where the seconds come from".

## Measurements of 2026-12-24

`main` at d2151139b. The development machine has 12 cores and 64 GB of memory. "Since" means since 2026-12-14, the day after the folders became one repository.

### Where the gate's time goes

Each gate run alone, packages installed:

| Gate | Seconds | Largest parts |
| :-- | --: | :-- |
| root checks | 19 | pytest over `scripts` 14 |
| bus | 33 | pytest 28, on one worker |
| control | 108 | pytest 77, vitest 17, pyright 6 |
| dccex | 29 | pytest 16, vitest 5 |
| occupancy | 87 | service pytest 36, vitest 21, `bin/` checks 13, lint and types 8 |

- The root gate for the usual changes: occupancy 106 s, control alone 127 s, bus with control and dccex 189 s.
- Control's pytest has 5,787 tests and 1,054 summed test seconds. 222 tests of 1 s or more, 3.8 %, take 83 % of that. The slowest 50 take 49 %.
- By kind: `tests/system` 27 %, the apps' `test_main.py` files, which start an app as a process, 17 %, the other 5,235 tests 56 %.
- By file: `dispatcher/test_search.py` 23 %, `system/test_reload.py` 10 %, `layout/test_main.py` 7 %, `store/test_backup.py` 7 %, `bench/test_sweep.py` 6 %, `system/test_properties.py` 5 %. `tests/lib` has 1,278 tests and takes 6 s.
- The search imports 21 source files, directly or through others. 149 of the 647 commits that touched control since touch one of them or the test file: 23 %.
- Occupancy's service has 1,524 tests and 219 summed seconds. 38 tests of 1 s or more take 25 %: its time is spread.

### What CI adds

159 completed runs and 93 pull requests since:

- Push to green took a median of 218 s on 14 December and 293 s on 23 December.
- A control change waits 269 s. 74 s of that pass before a test runs: 41 s around the folder's job (`select` with the root checks, the hand-overs, `gate`) and 33 s inside it (the browser's system packages 11, pnpm and node 8, uv 4, the job's start and end 8).
- dccex's steps that only CI runs: the image built and served 65 s, the translator against a broker 46 s.
- Median job seconds on 14 and on 23 December: control 189 and 224, control-part-2 91 and 167, occupancy 140 and 176, dccex 172 and 168, bus 32 and 34.
- What a pull request selected: control alone 31 %, occupancy with its image job 22 %, bus with control and dccex 17 %, occupancy with classifier or detector 7 %, the root checks only 6 %, every folder 3 %, other sets 14 %.
- 6 of 175 runs failed. Four were one pull request whose image did not build, one was a pull request the bump app opened, one was a workflow with no jobs. No run failed on a test for a change that had passed the gate on the development machine.
- In 60 s the development machine has 720 core-seconds. A CI runner has about 150 after its fixed time. Control's pytest takes about 1,000 core-seconds in CI.

### How the tests changed since

Test functions by name:

| Suite | 14 December | 24 December | Removed | Added |
| :-- | --: | --: | --: | --: |
| control pytest | 3,718 | 3,888 | 523 | 693 |
| control vitest | 2,649 | 2,816 | 223 | 390 |
| occupancy service | 808 | 830 | 26 | 48 |
| occupancy vitest | 1,527 | 1,740 | 104 | 317 |
| dccex | 994 | 996 | | |
| bus | 119 | 125 | | |
| root `scripts` | 47 | 80 | 0 | 33 |

Tests went with the code they tested (#2216, #2181, #2184, #2118), and on purpose in #2229, #2232 and #2234.

### How far the tests overlap, by lines run

3,776 of control's tests that run in process, measured with coverage's test contexts. They are the fast ones: 102 of the 1,054 summed seconds. The slow tests and the tests that start a process were not measured.

- 93 % run no line that another test does not also run.
- 48 % run the same lines as another test. With one kept of each group, 1,361 could go and every line would still be run.
- 569 tests, 15 %, run every line the 3,776 run.
- 1,077 of the 3,172 that existed on 14 December run only lines that tests added since also run.

The same lines are not the same check: two cases of one table run the same lines and check different answers.

### What the tests did since

From the output of gate and test runs in the agents' session logs on the development machine.

- 606 folder gate runs in 207 branches took 14.6 hours. 117 were red: 84 on a test, 29 on format, lint or types alone, 3 because the browser could not start, 1 on a test and a static check.
- Control's gate ran 334 times and was red 87 times. A pass took a median of 92 s and 156 s at the 90th percentile, with other gates running beside it.
- Each of control's tests ran about 440 times: in the 334 gate runs and in about 110 CI runs.

A failing test showed in 192 branches. The last two rows overlap:

| What failed | Branches |
| :-- | --: |
| Only the branch's own new tests | 73 |
| An older test, which the branch then changed or removed | 74 |
| An older test that landed unchanged | 73 |

The 73 of the last row, read from the agents' own words:

| Why the older test failed | Branches |
| :-- | --: |
| Its helper, fixture, pinned file or doc followed an intended change | 28 |
| Load, the sandbox or the network; it passed on a rerun | 27 |
| The work was part done | 6 |
| The agent had made a mistake and fixed its code | 3 |
| Not clear from the log | 9 |

- 13 of the 27 are the doc link test that reads GitHub, which the gate leaves out.
- Of the branches that changed the failing test, 24 were read: 16 were intended changes, 2 were work part done, 1 was load, 5 were not clear, and none was a mistake found.
- The three mistakes: a new field with the name of an existing method (#1780, 593 tests failed), a wrong edit to layout's momentum (#1846, 184 tests failed), a new invariant rule that was wrong for a join (#2231, one test failed in a gate run). The first two showed when the agent ran the tests of the app it was changing.
- In 79 of the 192 branches an older test or its helper had to follow the change.
- 15 issues labelled `bug` were filed since: 8 on occupancy's behaviour, 2 on the detector's, 3 on a test or CI failing with no fault in the code, 1 on a doc, 1 on the dispatcher (#1956). No commit of the 872 on `main` was reverted.

Limits: ten days, while the dispatcher was being rewritten. The logs hold what agents printed. A fault that no test notices does not show here. Part 1 measures that.

### Found on the way

Not part of this issue:

- `control/ui/test/titles.test.ts` reads every entry of `ui/src/ui/` as a file and fails where one is a directory.
- Nine tests in occupancy's `test_l1.py` and `test_server.py` assert a measured delay within 50 ms and fail under load. The root `AGENTS.md` rules that out.
- 38 tests of occupancy's `test_compose.py` fail where `docker` is not on the path.
- bus's pytest runs on one worker.
- Agents ran control's pytest without the gate's `-m "not github and not by_hand"` and so met the doc link test that reads GitHub, in 21 branches.

## Which tests notice a fault

Faults were put into `control/src/tc49` on purpose, one at a time. For each, pyright and control's whole Python suite ran as the gate runs them, and every failing test was recorded. A fault that no test fails on is one the tests do not notice.

A fault in this note is such a change, as #2250 uses the word. It is not what the glossary calls a failure. A hard error is #2250's word as well: the note reads it as the glossary's accident, with a train told over a transit that is not set.

### How it was run

- The script is `fault_run.py`, in a comment of #2250. It worked in one detached worktree at 0677aff47. The first fault ran alone on 2026-12-24, before the rest. The other 1,499 ran from 13:56 that day to 08:04 on 2026-12-26, in one go. Nothing was fixed in the script, and the list of faults did not change.
- A fault is one change in one place, of eleven kinds: `and` for `or` (and-or), a comparison turned (compare), a call dropped (drop-call), a `raise` dropped (drop-raise), a store to an attribute or an item dropped (drop-store), a condition negated (negate), a `not` taken away (not), a number raised by one (number), plus for minus (plus-minus), `return None` for a return (return-none), and `True` for `False` (true-false).
- The faults were drawn from the changes the script can make: a number for each part of the source and, within a part, the same number of each kind as far as the part has that many. The order they ran in is random.
- With no fault in, the suite ran three times before the first fault and once after every hundredth: 5,793 tests, in 77 to 78 s before and in 67 to 77 s after.
- Where ten tests or fewer failed on a fault, those ran a second time, on one worker, with the fault still in.
- One test had 150 s and one run of the suite 10 minutes. A suite ended at its 10 minutes has the exit -9.

### How a result counts

- A test that failed in any run with no fault in is left out of every table.
- Where a fault's failing tests ran a second time, the tests that count as failing are those that failed both times.
- A test file that could not be imported with the fault in counts as every one of its tests failing.
- A fault on which the suite did not finish counts as noticed by a test. The tests named for it are those that had failed by then.
- pyright reported a fault when it counted one error or more with the fault in. It counts none without.
- The kinds of test, from the cheapest: a test that calls code in process; a test that starts an app, which is a test file outside `tests/system` that uses `tests/apps.py`; a system test, under `tests/system`; the search, `tests/dispatcher/test_search.py`. Six files start an app. `camera/test_main.py` and `lib/test_startup.py` start a process. The `test_main.py` of dispatcher, layout, scheduler and simulator run the app's loop on a thread, against a real broker and a real store.
- Seconds are a test's seconds in the first run with no fault in.

The sets of table 6:

- The fewest: take the test that notices the most faults not yet noticed, the faster one on a tie, until none is left.
- Within 150 s: take the test that notices the most faults not yet noticed for each of its seconds, until the set's seconds reach 150. 1,920 tests took 0.000 s. A test counts as 0.001 s at least, and on a tie the faster test is taken, then the first by name.
- The fast ones: every test that took under 1 s with no fault in.
- Within 150 s, in rounds: #2250 does not ask for this set, nor for the fewest set by test folder or the fast ones' misses over every fault. It is "within 150 s" carried on. When a test of the set notices every fault, the rule starts again and counts a fault as not yet noticed until one more test of the set notices it. A test that would take the set past 150 s is left out.

A miss of a set is a fault that some test noticed, that pyright did not report, and that no test of the set noticed. The fewest and the two sets within 150 s are chosen from the faults with an even number, and their misses are counted on the faults with an odd number: a set misses none of the faults it was chosen from. The search's fewest cases in table 5 are chosen and counted the same way.

### The run

- 1,500 of the 1,500 planned faults ran. The suite has 5,793 tests and 618 summed seconds with no fault in.
- With a fault in, the suite took a median of 71 s. On 128 faults it took more than 150 s, and on 5 it did not finish.
- On 490 faults the failing tests ran a second time.
- On 34 faults a test file could not be imported.
- On 2 faults the suite left processes behind, and the script ended them.

### What the faults are drawn from

| Part | Files | Lines | Changes the script can make | Drawn | Share |
| :-- | --: | --: | --: | --: | --: |
| the rules | 1 | 1,474 | 550 | 375 | 68 % |
| the rest of the dispatcher | 6 | 3,499 | 1,011 | 225 | 22 % |
| layout | 7 | 4,019 | 1,445 | 250 | 17 % |
| lib | 26 | 10,489 | 2,901 | 275 | 9 % |
| store | 9 | 5,214 | 1,462 | 150 | 10 % |
| scheduler | 5 | 2,586 | 635 | 100 | 16 % |
| other | 34 | 7,258 | 2,044 | 125 | 6 % |
| all | 88 | 34,539 | 10,048 | 1,500 | 15 % |

| Kind of change | the rules | the rest of the dispatcher | layout | lib | store | scheduler | other |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| and-or | 54 of 54 | 23 of 86 | 25 of 146 | 25 of 301 | 14 of 91 | 10 of 58 | 12 of 99 |
| compare | 55 of 127 | 23 of 276 | 25 of 432 | 25 of 747 | 14 of 254 | 9 of 203 | 12 of 358 |
| drop-call | 24 of 24 | 23 of 233 | 25 of 307 | 25 of 179 | 14 of 207 | 9 of 94 | 12 of 468 |
| drop-raise | 8 of 8 |  |  | 25 of 154 | 14 of 49 | 9 of 9 | 12 of 27 |
| drop-store | 7 of 7 | 23 of 63 | 25 of 135 | 25 of 136 | 14 of 67 | 9 of 64 | 11 of 194 |
| negate | 27 of 27 | 23 of 35 | 25 of 44 | 25 of 64 | 14 of 81 | 9 of 13 | 11 of 50 |
| not | 34 of 34 | 23 of 48 | 25 of 71 | 25 of 322 | 14 of 95 | 9 of 32 | 11 of 65 |
| number | 55 of 91 | 22 of 101 | 25 of 100 | 25 of 346 | 13 of 198 | 9 of 36 | 11 of 405 |
| plus-minus | 37 of 37 | 22 of 37 | 25 of 39 | 25 of 88 | 13 of 26 | 9 of 20 | 11 of 148 |
| return-none | 54 of 121 | 22 of 111 | 25 of 124 | 25 of 492 | 13 of 347 | 9 of 88 | 11 of 198 |
| true-false | 20 of 20 | 21 of 21 | 25 of 47 | 25 of 72 | 13 of 47 | 9 of 18 | 11 of 32 |

### 1. By part of the source and by kind of change

| Part | Faults | pyright reported | A test noticed | of those, the suite did not finish | Neither | Share neither | Weighted by kind |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| the rules | 375 | 93 | 347 | 1 | 17 | 5 % | 4 % |
| the rest of the dispatcher | 225 | 62 | 201 | 1 | 15 | 7 % | 7 % |
| layout | 250 | 68 | 221 | 0 | 27 | 11 % | 10 % |
| lib | 275 | 73 | 242 | 0 | 28 | 10 % | 8 % |
| store | 150 | 40 | 139 | 2 | 8 | 5 % | 4 % |
| scheduler | 100 | 28 | 94 | 0 | 6 | 6 % | 3 % |
| other | 125 | 44 | 101 | 1 | 19 | 15 % | 15 % |
| all | 1500 | 408 | 1345 | 5 | 120 | 8 % | 8 % |

| Kind of change | Faults | pyright reported | A test noticed | of those, the suite did not finish | Neither | Share neither |
| :-- | --: | --: | --: | --: | --: | --: |
| and-or | 163 | 61 | 148 | 0 | 5 | 3 % |
| compare | 163 | 54 | 156 | 1 | 6 | 4 % |
| drop-call | 132 | 17 | 116 | 1 | 14 | 11 % |
| drop-raise | 68 | 15 | 50 | 0 | 12 | 18 % |
| drop-store | 114 | 51 | 106 | 1 | 5 | 4 % |
| negate | 134 | 11 | 129 | 1 | 4 | 3 % |
| not | 141 | 6 | 140 | 0 | 1 | 1 % |
| number | 160 | 12 | 127 | 1 | 32 | 20 % |
| plus-minus | 142 | 38 | 131 | 0 | 10 | 7 % |
| return-none | 159 | 141 | 147 | 0 | 2 | 1 % |
| true-false | 124 | 2 | 95 | 0 | 29 | 23 % |

The suite did not finish, by exit: exit -9: 5.

- f0071 `dispatcher/rules.py:648` compare: `in` → `not in`. 20 tests had failed, pyright counted 0.
- f0352 `dispatcher/dispatch.py:1912` negate: `new` → `not (new)`. 406 tests had failed, pyright counted 0.
- f0731 `simulator/sim.py:715` number: `0` → `1`. 56 tests had failed, pyright counted 0.
- f1226 `store/store.py:258` drop-store: `self._root = root` → `pass`. 1650 tests had failed, pyright counted 91.
- f1457 `store/server.py:1160` drop-call: `self._send(status, *reply)` → `pass`. 199 tests had failed, pyright counted 4.

### 2. How many tests failed

| Part | Faults with a failing test | 1 | 2 to 10 | 11 to 100 | more |
| :-- | --: | --: | --: | --: | --: |
| the rules | 347 | 8 | 59 | 123 | 157 |
| the rest of the dispatcher | 201 | 16 | 53 | 61 | 71 |
| layout | 221 | 15 | 38 | 91 | 77 |
| lib | 242 | 27 | 84 | 64 | 67 |
| store | 139 | 27 | 64 | 30 | 18 |
| scheduler | 94 | 6 | 33 | 39 | 16 |
| other | 101 | 24 | 36 | 38 | 3 |
| all | 1345 | 123 | 367 | 446 | 409 |

Faults on which the suite did not finish and no test had failed: 0.

### 3. The cheapest kind of test that noticed

| Part | Faults with a failing test | In process | Starts an app | System test | Only the search | Only tests of 1 s or more |
| :-- | --: | --: | --: | --: | --: | --: |
| the rules | 347 | 341 | 0 | 1 | 5 | 0 |
| the rest of the dispatcher | 201 | 192 | 4 | 5 | 0 | 3 |
| layout | 221 | 215 | 6 | 0 | 0 | 1 |
| lib | 242 | 234 | 4 | 4 | 0 | 1 |
| store | 139 | 139 | 0 | 0 | 0 | 0 |
| scheduler | 94 | 89 | 4 | 1 | 0 | 2 |
| other | 101 | 99 | 2 | 0 | 0 | 4 |
| all | 1345 | 1309 | 20 | 11 | 5 | 11 |

Tests by kind: in process 5199 tests and 183 summed seconds, starts an app 95 tests and 136 summed seconds, system 450 tests and 189 summed seconds, the search 49 tests and 110 summed seconds. Tests of 1 s or more: 166, 493 summed seconds.
Of the 11 faults only tests of 1 s or more noticed, pyright reported 5.

### 4. `dispatcher/rules.py`

| Group of tests | Tests | Summed seconds | Faults noticed | Noticed alone |
| :-- | --: | --: | --: | --: |
| `tests/dispatcher/test_rules.py` | 117 | 0.1 | 331 | 12 |
| the search | 49 | 110 | 250 | 5 |
| the other tests of `tests/dispatcher` | 648 | 28 | 317 | 1 |
| `tests/system` | 450 | 189 | 270 | 0 |
| the rest | 4529 | 292 | 208 | 0 |

Of 375 faults in the rules, a test failed on 347 and pyright reported 93.

### 5. The search

- The search has 49 cases and 110 summed seconds. A case of it failed on 254 faults, 250 of them in `dispatcher/rules.py`: 124 with an even number, 130 with an odd one.
- The fewest cases that notice every one of the even-numbered faults: 7, with 28 summed seconds.
- Of the 96 odd-numbered faults that a case noticed and pyright did not report, these cases miss 4: the rules 4. Another test noticed 3 of those.

The cases, in the order they were taken:

- `test_no_step_of_a_switch_breaks_a_property[one train longer than one block-a restart-65313]` 7.7 s
- `test_no_step_of_a_switch_breaks_a_property[a join, two short trains-a join-107873]` 19.3 s
- `test_property_7_finds_a_signal_still_showing_as_its_track_opens` 0.0 s
- `test_no_step_of_a_switch_breaks_a_property[a split, a long train-a split-4680]` 0.4 s
- `test_no_step_of_a_switch_breaks_a_property[one train longer than one block-a removal-34251]` 0.0 s
- `test_a_rule_deleted_fails_the_property_rules_md_names[rule 8 on a join]` 0.0 s
- `test_no_reading_order_breaks_a_property[a train longer than the loop-235]` 0.0 s

The misses:

- f0211 `dispatcher/rules.py:868` drop-store: `chains[train] = kept` → `pass`. 1 case, 0 other tests.
- f0267 `dispatcher/rules.py:220` and-or: `and` → `or`. 7 cases, 108 other tests.
- f0633 `dispatcher/rules.py:744` and-or: `and` → `or`. 7 cases, 68 other tests.
- f0889 `dispatcher/rules.py:745` and-or: `and` → `or`. 2 cases, 15 other tests.

Only the search noticed 5 faults:

- f0211 `dispatcher/rules.py:868` drop-store: `chains[train] = kept` → `pass`. 1 case.
- f0259 `dispatcher/rules.py:246` drop-call: `object.__setattr__(self, "readings", frozen_map(self.readings))` → `pass`. 45 cases.
- f0470 `dispatcher/rules.py:247` drop-call: `object.__setattr__(self, "split", frozen_map(self.split))` → `pass`. 45 cases.
- f0640 `dispatcher/rules.py:245` drop-call: `object.__setattr__(self, "chains", frozen_map(self.chains))` → `pass`. 45 cases.
- f1327 `dispatcher/rules.py:98` negate: `isinstance(items, FrozenDict)` → `not (isinstance(items, FrozenDict))`. 45 cases, pyright reported it.

### 6. Smaller sets of tests

Faults that a test noticed and pyright did not report: 471 with an even number, 501 with an odd one.

| Set | Tests | Summed seconds | Misses, odd faults | By part |
| :-- | --: | --: | --: | --: |
| The fewest | 136 | 34 of 618 | 160 of 501 | the rules 13, the rest of the dispatcher 20, layout 30, lib 29, store 42, scheduler 12, other 14 |
| Within 150 s | 198 | 9 of 618 | 169 of 501 | the rules 11, the rest of the dispatcher 21, layout 33, lib 36, store 39, scheduler 15, other 14 |
| The fast ones | 5627 | 125 of 618 | 4 of 501 | the rest of the dispatcher 1, lib 1, scheduler 1, other 1 |
| Within 150 s, in rounds | 1570 | 150 of 618 | 80 of 501 | the rules 3, the rest of the dispatcher 7, layout 17, lib 15, store 25, scheduler 3, other 10 |

Within 150 s ends at 9 s: by then a test of the set notices every even-numbered fault, and no test adds one. Its seconds do not pass 50.
A test counts as 0.001 s at least there. With 0.000001 to 0.1 s in its place the set has 149 to 218 tests and misses 166 to 171.

- Within 150 s, in rounds, as its seconds pass 50: 419 tests, 129 misses: the rules 7, the rest of the dispatcher 12, layout 24, lib 29, store 34, scheduler 12, other 11.
- Within 150 s, in rounds, as its seconds pass 100: 496 tests, 124 misses: the rules 5, the rest of the dispatcher 12, layout 24, lib 29, store 32, scheduler 11, other 11.

The fast ones on every fault a test noticed and pyright did not report: 6 misses of 972: the rest of the dispatcher 2, lib 1, scheduler 1, other 2.

- f0002 `dispatcher/__main__.py:174` drop-call: `loaded.follow(bus)` → `pass`. 10 tests, the fastest 2.2 s.
- f0014 `curves/__main__.py:113` not: `not stop.is_set()` → `(stop.is_set())`. 8 tests, the fastest 1.1 s.
- f0393 `scheduler/__main__.py:140` and-or: `and` → `or`. 15 tests, the fastest 1.1 s.
- f0673 `camera/stream.py:274` drop-store: `stream.readers -= 1` → `pass`. 1 test, the fastest 2.2 s.
- f1231 `lib/invariants.py:1389` true-false: `False` → `True`. 1 test, the fastest 6.1 s.
- f1269 `dispatcher/__main__.py:181` not: `not loaded.moved` → `(loaded.moved)`. 9 tests, the fastest 2.5 s.

The fewest, the misses that the search or `test_properties.py` noticed: 2.

- f0211 `dispatcher/rules.py:868` drop-store: `chains[train] = kept` → `pass`. Noticed by the search, 1 test in all.
- f0709 `dispatcher/rules.py:746` not: `not chain.void` → `(chain.void)`. Noticed by the search, 32 tests in all.

Within 150 s, the misses that the search or `test_properties.py` noticed: 3.

- f0059 `lib/invariants.py:1879` and-or: `or` → `and`. Noticed by `test_properties.py`, 7 tests in all.
- f0211 `dispatcher/rules.py:868` drop-store: `chains[train] = kept` → `pass`. Noticed by the search, 1 test in all.
- f0709 `dispatcher/rules.py:746` not: `not chain.void` → `(chain.void)`. Noticed by the search, 32 tests in all.

The fast ones, the misses that the search or `test_properties.py` noticed: 0.

Within 150 s, in rounds, the misses that the search or `test_properties.py` noticed: 1.

- f0211 `dispatcher/rules.py:868` drop-store: `chains[train] = kept` → `pass`. Noticed by the search, 1 test in all.

The fewest, by test folder: dispatcher 27, lib 25, store 25, layout 17, scheduler 14, bench 9, system 9, stop_test 3, recorder 3, curves 2, camera 1, simulator 1.

### 7. The tests that noticed no fault

| Test folder | Tests | Summed seconds | Noticed no fault | Their summed seconds |
| :-- | --: | --: | --: | --: |
| (directly under tests) | 14 | 0 | 8 | 0 |
| `tests/bench` | 137 | 68 | 32 | 0 |
| `tests/camera` | 33 | 11 | 1 | 0 |
| `tests/curves` | 375 | 16 | 8 | 0 |
| `tests/dispatcher` | 814 | 137 | 1 | 0 |
| `tests/layout` | 1359 | 65 | 55 | 1 |
| `tests/lib` | 1277 | 4 | 350 | 1 |
| `tests/recorder` | 10 | 1 | 2 | 0 |
| `tests/scheduler` | 412 | 34 | 1 | 0 |
| `tests/simulator` | 128 | 37 | 7 | 0 |
| `tests/stop_test` | 42 | 6 | 4 | 1 |
| `tests/store` | 740 | 49 | 64 | 0 |
| `tests/system` | 390 | 182 | 101 | 6 |
| tests that import no module of `tc49` or `bus` | 62 | 7 | 62 | 7 |
| all | 5793 | 618 | 696 | 16 |

The test files that import no module of `tc49` or `bus`:

- `tests/system/test_deploy_builds_the_commit.py`: 6 tests, 0.4 s, 0 noticed a fault
- `tests/system/test_deploy_reads_control_env.py`: 2 tests, 0.0 s, 0 noticed a fault
- `tests/system/test_deploy_runs.py`: 1 tests, 1.2 s, 0 noticed a fault
- `tests/system/test_doc_links_resolve.py`: 5 tests, 0.2 s, 0 noticed a fault
- `tests/system/test_docs_vocabulary.py`: 3 tests, 0.1 s, 0 noticed a fault
- `tests/system/test_gate_is_locked.py`: 1 tests, 0.0 s, 0 noticed a fault
- `tests/system/test_images.py`: 4 tests, 0.0 s, 0 noticed a fault
- `tests/system/test_images_workflow.py`: 9 tests, 0.1 s, 0 noticed a fault
- `tests/system/test_index_is_not_cached.py`: 2 tests, 0.0 s, 0 noticed a fault
- `tests/system/test_land_waits_for_ci.py`: 5 tests, 4.7 s, 0 noticed a fault
- `tests/system/test_store_is_the_persons.py`: 15 tests, 0.4 s, 0 noticed a fault
- `tests/system/test_store_routes_are_proxied.py`: 5 tests, 0.0 s, 0 noticed a fault
- `tests/system/test_tla_sha256.py`: 2 tests, 0.0 s, 0 noticed a fault
- `tests/test_part.py`: 2 tests, 0.0 s, 0 noticed a fault

Of the tests that noticed no fault, 5 take 1 s or more, 6 summed seconds. The slowest:

- `tests.system.test_land_waits_for_ci::test_an_open_pr_is_given_up_on_after_five_minutes` 1.3 s
- `tests.system.test_land_waits_for_ci::test_it_waits_past_thirty_reads_for_the_merge` 1.2 s
- `tests.system.test_deploy_runs::test_the_box_builds_control_from_one_checkout_at_the_commit_it_pulled` 1.2 s
- `tests.system.test_land_waits_for_ci::test_it_waits_while_no_check_is_reported` 1.1 s
- `tests.layout.test_main::test_the_allocation_a_dispatcher_left_is_held_before_the_build` 1.0 s

### 8. The faults neither pyright nor a test noticed

120 faults:

- f0001 `lib/invariants.py:1137` drop-call: `self.withdrawn.pop(train, None)` → `pass`
- f0011 `scheduler/release.py:353` number: `2` → `3`
- f0015 `lib/makes.py:338` number: `1` → `2`
- f0020 `stop_test/cli.py:129` not: `not isinstance(railroad, str)` → `(isinstance(railroad, str))`
- f0021 `lib/documents.py:67` number: `8.0` → `9.0`
- f0030 `store/drawing.py:552` number: `0` → `1`
- f0042 `dispatcher/rules.py:425` drop-call: `lines.add( f"{one} of {owners[one][0]} conflicts with {other} of {own…` → `pass`
- f0047 `camera/stream.py:280` drop-store: `wait.daemon = True` → `pass`
- f0057 `dispatcher/__main__.py:85` number: `2` → `3`
- f0068 `bench/speed_figure.py:102` true-false: `False` → `True`
- f0094 `layout/momentum.py:230` number: `6` → `7`
- f0104 `bench/speed_figure.py:401` number: `0` → `1`
- f0130 `recorder/journal.py:23` number: `20` → `21`
- f0134 `dispatcher/dispatch.py:1218` number: `1` → `2`
- f0136 `lib/stock.py:265` drop-raise: `raise ValueError(f"{where}: priority must be an integer, got {priorit…` → `pass`
- f0138 `dispatcher/rules.py:104` and-or: `and` → `or`
- f0140 `lib/invariants.py:1233` drop-call: `self.starting.discard(WANTED_TRACK)` → `pass`
- f0151 `lib/invariants.py:1215` drop-store: `self.cut = self.cuts(payload) or (self.cut and power(payload) == OFF)` → `pass`
- f0158 `store/backup.py:909` plus-minus: `-` → `+`
- f0167 `dispatcher/dispatch.py:2221` true-false: `False` → `True`
- f0169 `lib/invariants.py:1105` number: `1` → `2`
- f0204 `lib/clock_row.py:83` negate: `isinstance(kept, KeptInstallation)` → `not (isinstance(kept, KeptInstallation))`
- f0231 `camera/stream.py:230` true-false: `False` → `True`
- f0233 `simulator/sim.py:697` plus-minus: `-` → `+`
- f0234 `dispatcher/dispatch.py:1632` number: `0` → `1`
- f0235 `layout/momentum.py:858` true-false: `True` → `False`
- f0251 `lib/clock_row.py:86` negate: `isinstance(kept, KeptClock)` → `not (isinstance(kept, KeptClock))`
- f0256 `layout/momentum.py:907` compare: `<=` → `<`
- f0263 `lib/invariants.py:1146` drop-store: `self.submitted[rid] = train` → `pass`
- f0318 `lib/invariants.py:1177` drop-store: `self.withdrawn[train] = (withdrawn.transit, withdrawn.into)` → `pass`
- f0325 `store/backup.py:793` true-false: `False` → `True`
- f0327 `dispatcher/rules.py:1079` drop-raise: `raise ValueError(f"{route.blocks[0]} is not where {train} stands")` → `pass`
- f0338 `simulator/sim.py:709` plus-minus: `-` → `+`
- f0341 `store/drawing.py:237` drop-raise: `raise TypeError(f"drawing '{name}': wires must be a list")` → `pass`
- f0368 `dispatcher/dispatch.py:1778` drop-call: `self._ending(req, None)` → `pass`
- f0371 `dispatcher/rules.py:808` true-false: `False` → `True`
- f0376 `bench/speed_figure.py:148` number: `0` → `1`
- f0377 `layout/momentum.py:219` true-false: `False` → `True`
- f0398 `lib/invariants.py:1274` and-or: `and` → `or`
- f0417 `lib/documents.py:153` true-false: `False` → `True`
- f0436 `store/drawing.py:224` drop-call: `check_name(name, "drawing")` → `pass`
- f0450 `lib/documents.py:141` true-false: `False` → `True`
- f0451 `layout/interface.py:194` true-false: `True` → `False`
- f0466 `lib/speed_curve.py:153` compare: `<=` → `<`
- f0474 `scheduler/scheduler.py:312` number: `4` → `5`
- f0481 `dispatcher/dispatch.py:2186` number: `0` → `1`
- f0494 `layout/interface.py:202` true-false: `False` → `True`
- f0495 `dispatcher/rules.py:186` number: `0` → `1`
- f0501 `dispatcher/rules.py:926` number: `1` → `2`
- f0505 `stop_test/cli.py:46` and-or: `and` → `or`
- f0508 `bench/speed_figure.py:65` true-false: `False` → `True`
- f0510 `dispatcher/rules.py:1204` drop-raise: `raise ValueError(f"the request of {train} has not arrived")` → `pass`
- f0520 `lib/documents.py:169` drop-raise: `raise TypeError(f"{self._base}/decoders: no decoders in the reply")` → `pass`
- f0524 `layout/__main__.py:161` number: `1.0` → `2.0`
- f0526 `layout/momentum.py:712` compare: `>` → `>=`
- f0581 `layout/points.py:135` drop-store: `wanted[addr] = position` → `pass`
- f0594 `dispatcher/rules.py:329` number: `6` → `7`
- f0615 `layout/interface.py:1326` true-false: `False` → `True`
- f0621 `lib/settings.py:336` drop-raise: `raise TypeError( "the installation's settings are a document of 'thro…` → `pass`
- f0639 `scheduler/release.py:928` drop-raise: `raise TypeError("the row is no mapping")` → `pass`
- f0676 `store/backup.py:1136` true-false: `False` → `True`
- f0678 `layout/momentum.py:534` number: `1` → `2`
- f0713 `dispatcher/rules.py:198` number: `0` → `1`
- f0753 `camera/__main__.py:30` number: `8767` → `8768`
- f0776 `lib/speed_curve.py:96` and-or: `or` → `and`
- f0781 `dispatcher/strategy.py:326` plus-minus: `+` → `-`
- f0782 `dispatcher/rules.py:90` drop-call: `object.__setattr__(self, "kept", frozen_list(self.kept))` → `pass`
- f0814 `layout/momentum.py:534` plus-minus: `+` → `-`
- f0844 `layout/interface.py:2004` plus-minus: `+` → `-`
- f0848 `scheduler/release.py:985` drop-raise: `raise TypeError("stop is no mapping")` → `pass`
- f0854 `layout/interface.py:190` true-false: `False` → `True`
- f0914 `recorder/journal.py:63` plus-minus: `-` → `+`
- f0924 `dispatcher/dispatch.py:2145` drop-call: `waiting.add(req.train)` → `pass`
- f0958 `dispatcher/dispatch.py:723` drop-call: `self._take( set_listed(self._state.table, set_transits(stated) or fro…` → `pass`
- f0960 `recorder/trip.py:125` negate: `topic.startswith(TRACTION)` → `not (topic.startswith(TRACTION))`
- f0967 `lib/invariants.py:1375` drop-call: `self.routes.pop(rid, None)` → `pass`
- f0980 `stop_test/program.py:102` return-none: `return f"railroad '{plan.railroad}' has no block '{block}'"` → `return None`
- f0993 `dispatcher/strategy.py:115` number: `0` → `1`
- f1017 `dispatcher/rules.py:426` number: `0` → `1`
- f1056 `layout/interface.py:678` compare: `in` → `not in`
- f1071 `lib/scenario.py:129` plus-minus: `+` → `-`
- f1079 `dispatcher/strategy.py:413` plus-minus: `+` → `-`
- f1100 `dispatcher/dispatch.py:2361` true-false: `False` → `True`
- f1122 `lib/layout.py:330` drop-raise: `raise ValueError( f"{where}: transit '{transit}' lists no point — a t…` → `pass`
- f1134 `dispatcher/rules.py:1355` number: `1` → `2`
- f1135 `lib/invariants.py:1359` drop-call: `self.crossing.pop(train, None)` → `pass`
- f1141 `layout/momentum.py:969` number: `0.0` → `1.0`
- f1156 `lib/startup.py:158` true-false: `False` → `True`
- f1162 `lib/layout.py:145` drop-raise: `raise ValueError( f"{where}: transit '{transit}' must join two distin…` → `pass`
- f1176 `layout/interface.py:679` true-false: `True` → `False`
- f1186 `lib/invariants.py:1726` compare: `==` → `!=`
- f1188 `store/yamlfile.py:76` true-false: `True` → `False`
- f1196 `dispatcher/dispatch.py:1425` true-false: `True` → `False`
- f1197 `layout/interface.py:2103` drop-call: `self._came_in(crossing.train)` → `pass`
- f1209 `dispatcher/rules.py:1102` number: `0` → `1`
- f1217 `scheduler/scheduler.py:761` drop-call: `self._publish_facing()` → `pass`
- f1218 `layout/interface.py:1346` true-false: `False` → `True`
- f1219 `layout/interface.py:691` compare: `==` → `!=`
- f1245 `dispatcher/dispatch.py:712` and-or: `and` → `or`
- f1250 `layout/momentum.py:361` number: `0.0` → `1.0`
- f1254 `dispatcher/rules.py:1077` drop-raise: `raise ValueError(f"{train} has a request under way")` → `pass`
- f1263 `layout/interface.py:196` true-false: `True` → `False`
- f1270 `dispatcher/rules.py:423` number: `1` → `2`
- f1283 `layout/interface.py:1140` true-false: `True` → `False`
- f1287 `lib/documents.py:117` true-false: `False` → `True`
- f1326 `dispatcher/dispatch.py:2347` number: `0` → `1`
- f1347 `bench/speed_figure.py:594` plus-minus: `+=` → `-=`
- f1348 `dispatcher/rules.py:107` return-none: `return items` → `return None`
- f1359 `camera/stream.py:226` true-false: `False` → `True`
- f1360 `store/yamlfile.py:149` negate: `eol.strip()` → `not (eol.strip())`
- f1363 `layout/momentum.py:928` number: `0.0` → `1.0`
- f1372 `scheduler/release.py:945` drop-raise: `raise TypeError(f"the entry {one!r} is no mapping")` → `pass`
- f1398 `lib/invariants.py:1414` drop-call: `self.resting.clear()` → `pass`
- f1403 `bench/speed_figure.py:421` number: `1` → `2`
- f1432 `layout/interface.py:970` true-false: `False` → `True`
- f1438 `camera/stream.py:176` true-false: `True` → `False`
- f1454 `dispatcher/rules.py:1283` drop-call: `results.append(Opened(standing, rest))` → `pass`
- f1472 `layout/momentum.py:464` number: `6` → `7`
- f1475 `lib/startup.py:203` true-false: `False` → `True`
- f1476 `layout/interface.py:230` true-false: `False` → `True`

40 of them, picked at random, were read: f0001, f0011, f0104, f0130, f0140, f0151, f0158, f0167, f0231, f0233, f0251, f0338, f0368, f0371, f0398, f0417, f0450, f0451, f0481, f0501, f0505, f0508, f0520, f0526, f0615, f0621, f0676, f0782, f0814, f0924, f0960, f1017, f1176, f1217, f1218, f1219, f1254, f1283, f1287, f1476.

Only tests of 1 s or more noticed 11 faults. All were read: f0002, f0014, f0125, f0189, f0303, f0351, f0393, f0673, f0703, f1231, f1269.

#### How the faults were read

Each fault was read once against the source at 0677aff47: the function it is in, its callers and where the module runs. No fault was put in again and no test was written to confirm a reading. A hard error is read by #2250's proposal: an accident as [`control/docs/GOALS.md`](../../control/docs/GOALS.md) states it, or a train told over a transit that is not set. The answers are:

- yes: the changed code can lead to one by itself, on a railroad whose sensors and points work.
- with a second failure: it needs a sensor or a store that fails, a lost message, a restart, another fault in the code, or input a person gets wrong.
- no: a delay, a wrong display or figure, a refused request, an app that stops, or a weaker check in a test.

#2250 asks whether a fault could cause a hard error. The answer "with a second failure" is added here, and so is how sure a reading is: where it is not sure, it says what is not settled. For the eleven that only slow tests noticed #2250 asks that question alone. What changes and why only slow tests noticed are added.

#### The 40 that neither pyright nor a test noticed

| Reading | Faults | Could cause a hard error | With a second failure |
| :-- | --: | --: | --: |
| The change alters nothing | 9 | 0 | 0 |
| It alters a check that only tests use, in `lib/invariants.py` | 4 | 0 | 0 |
| It alters a tool a person runs, the recorder or the simulator's clock | 7 | 0 | 0 |
| In an app: only a log line, an error's wording or kind, a figure on the trace, or when a row goes out | 7 | 0 | 0 |
| In an app: what the app does | 13 | 0 | 2 |
| all | 40 | 0 | 2 |

- f0001 `lib/invariants.py:1137` drop-call: `self.withdrawn.pop(train, None)` → `pass`. Runs: test-only check; `tc49.lib.invariants` is imported only by tests (its docstring: "Nothing here runs on the railroad").
  - Alters: yes. At `train_removed` the `Record` keeps the train's `withdrawn` entry. `_placed` still pops it, so it matters only where a `move` for that train name, with the same transit and block, comes after the removal and before any placement: `_commanded` then takes it as the dropped move and returns early, so `resting` is not cleared and `granted` keeps the train's entry.
  - A test would check: Feed a `Record` a `move_granted`, a matching `withdraw_wanted` and `move_withdrawn`, a `train_removed`, then the `move`, and expect `adr_0025_move_follows_its_grant` to report a second `move` over that transit as having no grant.
  - Hard error: no. The code runs only as a check in tests and drives nothing on the railroad.
  - How sure: medium. Not settled whether any real message order puts a `move` after a `train_removed` with no placement between. That would take reading the dispatcher's removal path against the record's one-message-per-delivery order.
- f0011 `scheduler/release.py:353` number: `2` → `3`. Runs: scheduler app, `clocked`, on each `tc49/layout/state/clock` row.
  - Alters: yes. The line has one number, the `2` in `2 * speed_up`. While a drag records an entry and the timetable has none, a clock row that reads more than two and at most three beats after the clock is no longer taken as a clock set. `start` stays where it was and the clock is set to the row's time without `% DAY_S`. The same happens where one or two clock rows were lost.
  - A test would check: Call `clocked` on a recording state (`_records` true, no entries) with `time = clock + 2.5 * speed_up`, and expect `timetable.start` moved to `start_of(time)`.
  - Hard error: no. The scheduler only sets a recording's start and the clock; whatever it later requests still goes through the dispatcher's rules.
- f0104 `bench/speed_figure.py:401` number: `0` → `1`. Runs: bench tool, `tc49 speed-profiles`, which draws the figure of the speed profiles.
  - Alters: yes. Only the figure. A rising stretch whose slope is above 0.5 and below 1 km/h/s gets its rate label placed at the offsets meant for a falling stretch. Nothing else changes.
  - A test would check: Call `_rates` on a run with a steady rise of about 0.8 km/h/s over more than 12 km/h, and check the label's offset is `(6, -11)` or another rising-stretch place.
  - Hard error: no. The code draws a figure and drives nothing.
  - How sure: medium. The shipped scenarios' steady rates are 5, 20, 30, 35 and 45 km/h/s, so the figure they draw may be the same. Settling it needs running `tc49 speed-profiles` before and after and comparing the figures.
- f0130 `recorder/journal.py:23` number: `20` → `21`. Runs: recorder, `python -m tc49.recorder`, which writes every bus message to a journal file.
  - Alters: yes. The only `20` on the line is the exponent, so `KEEP` becomes 80 MiB, more than `LIMIT` (50 MiB). In `_trim`, `len(data) - self._keep - 1` is negative, and `bytes.index` counts a negative start from the end, so the cut lands near `2 * len(data) - KEEP`. The trimmed journal holds about the newest 30 MiB instead of 40 MiB. It is still whole lines.
  - A test would check: Build a `Journal` with the default `limit` and `keep`, write past 50 MiB, and expect the file after the trim to be a little under 40 MiB.
  - Hard error: no. The recorder only watches the bus and writes a file.
- f0140 `lib/invariants.py:1233` drop-call: `self.starting.discard(WANTED_TRACK)` → `pass`. Runs: test-only check; `tc49.lib.invariants` is imported only by tests.
  - Alters: yes. After a new `state/railroad`, `WANTED_TRACK` stays in `starting` until the next one. `adr_0074_comes_up_off` then reports every later `wanted/track` that is not `off` as "layout came up with ... on". `adr_0062_drain_ends_at_a_stand` excuses every later `wanted/track: off` written while `moving` reads true.
  - A test would check: Feed a `Record` a changed `state/railroad`, a `wanted/track: off`, then `wanted/track: on`, and expect `adr_0074_comes_up_off` to report nothing for the second.
  - Hard error: no. The code runs only as a check in tests.
- f0151 `lib/invariants.py:1215` drop-store: `self.cut = self.cuts(payload) or (self.cut and power(payload) == OFF)` → `pass`. Runs: test-only check; `tc49.lib.invariants` is imported only by tests.
  - Alters: yes. `Record.cut` is never set true, so the second half of `adr_0078_cut_leaves_the_railroad_at_rest` never reports. A nonzero speed or a `wanted/track: on` written after the supply cut and before `power_wanted: on` goes unreported. The check at the cut message itself still runs, since it calls `cuts` directly.
  - A test would check: Feed `power_wanted: off`, `state/power: off`, then a nonzero traction write, and expect "car ... written ... with the supply cut".
  - Hard error: no. The code runs only as a check in tests.
- f0158 `store/backup.py:909` plus-minus: `-` → `+`. Runs: store app, `Backup.due`, on each tick of the backup watch.
  - Alters: yes. `now + self._looked_at >= self._push_s` holds on nearly every tick, because `now` is `time.monotonic` and the push period is 300 s. With automation on and no save waiting, each tick runs `git status` and commits files that moved without a save, instead of doing that once a push period. Pushing is unchanged.
  - A test would check: With a fake `now` starting at 1000, change a file without `saved()`, tick at 1001, and expect no commit until 1300.
  - Hard error: no. The store's backups do not drive the railroad.
- f0167 `dispatcher/dispatch.py:2221` true-false: `False` → `True`. Runs: dispatcher app, `_granted`, after a launch or a next move.
  - Alters: yes. Only `_launch` uses the return value. Where `rules.launching` refuses (a turn that rule 14 or rule 5 refuses, or `_along`), `_launch` carries on. It publishes `route_chosen` for a route that was not taken. Then `reaching` or `granting` raises `ValueError` ("has no request under way"), because the chain has no active request. A join's route of one block publishes `route_chosen` and stops there.
  - A test would check: Have the strategy return a `Launched` whose first move needs a turn while a sensor on the train's kept track is `unknown`, and expect only `grant_refused`, with no `route_chosen` and no exception.
  - Hard error: no. The table was not changed by the refused launch, so nothing was told, and every later keeping and telling still goes through rules 1, 4 and 5 in `rules.py`. The result is a wrong `route_chosen` and an exception in the handler.
  - How sure: medium. Not settled how often `strategy.launch` returns a route that `launching` then refuses. That needs reading `_launchable` in `strategy.py`.
- f0231 `camera/stream.py:230` true-false: `False` → `True`. Runs: camera app, which reads a camera car's MJPEG stream for pages.
  - Alters: yes. A header line cut off by `MAX_LINE`, or the end of the connection inside the headers, counts as a 200 answer whose headers are done. A camera with a header line over 1024 bytes is streamed instead of dropped. A connection that ends inside its headers goes on to `frames`, which finds nothing and ends.
  - A test would check: Give `_answered_ok` a "HTTP/1.0 200 OK" line followed by a header line of 2000 bytes, and expect `False`.
  - Hard error: no. The camera app shows video and drives nothing.
- f0233 `simulator/sim.py:697` plus-minus: `-` → `+`. Runs: simulator app, `run_live`, in the deployed process (the suite passes no `monotonic`).
  - Alters: yes. Only a timing. On the first `run_live` of a build the run clock is 0, so nothing changes. `run_live` runs again on the same simulator after a person picks a drawing that is not valid (`lib/loading.py`, the inner `while picked is None`). Then the catch-up `monotonic() - began` is the real time since the restart less the clock's earlier reading, so the run clock advances by the waits alone and falls behind real time by the loop's overhead.
  - A test would check: Run `run_live` twice on one simulator with a fake `monotonic` that runs ahead of the sleeps, and expect the clock after the second call's first wait to equal the first call's end plus the real seconds since.
  - Hard error: no. The simulator stands in for the railroad; a slower run clock delays its events and changes no telling.
- f0251 `lib/clock_row.py:86` negate: `isinstance(kept, KeptClock)` → `not (isinstance(kept, KeptClock))`. Runs: the writer thread that keeps the clock and settings in the store, in layout and in the simulator.
  - Alters: yes. Only a log line. When keeping fails, a clock is logged as "the settings were not kept" and settings as "the clock was not kept".
  - A test would check: Make `put_clock` raise `OSError` and expect the log line "'<railroad>': the clock was not kept: ...".
  - Hard error: no. Only the wording of a log message changes.
- f0338 `simulator/sim.py:709` plus-minus: `-` → `+`. Runs: simulator app, `run_live`, in the deployed process (the suite passes no `monotonic`).
  - Alters: yes. Timing. `monotonic() + began` is about twice the box's monotonic reading, so at the first wait the run clock jumps forward by about that much. After that it advances at real speed. Trace stamps jump, every event due before the new time fires at once, and `_say_clock` steps `_beat` forward one `CLOCK_S` at a time until it passes the new time.
  - A test would check: Call `run_live` with a fake `monotonic` starting at 10000 and a stop after one wait, and expect the clock to read about `period_s`.
  - Hard error: no. Only the simulator's clock and event times change. The order of its events stays the same and no telling changes.
  - How sure: medium. Not settled whether the fast clock rows jump as well. That needs reading how `FastClockRow` uses the run clock while power is off and when it first comes on.
- f0368 `dispatcher/dispatch.py:1778` drop-call: `self._ending(req, None)` → `pass`. Runs: dispatcher app, `_cancel`, when a placement, a removal or "joined" ends a train's requests.
  - Alters: yes. The train's waiting requests are cancelled but not entered in `_finished`. Their followers are of the same train (`_follows_own`) and were already taken out of the list, so no follower is affected. A request submitted later with `after` naming one of those ids is rejected `malformed` by `_follows_own`, instead of being admitted and then cancelled `revoked`.
  - A test would check: Give a train a waiting request, place the train, then submit a request with `after` set to the cancelled id, and expect `request_admitted` followed by `request_cancelled` with reason `revoked`.
  - Hard error: no. The change only decides whether a late request is refused one way or another. Nothing is kept or told.
- f0371 `dispatcher/rules.py:808` true-false: `False` → `True`. Runs: dispatcher app, `rules._sensed`, on every sensor reading and unknown-sensor list.
  - Alters: yes. For a chain that has not ended and whose last told piece is a transit, `_move_ended` now gives true. That is a restored crossing from `rule_19_restart`, which is a join's last move at the restart. A join's last move without a restart already has `ended` true. At the next reading anywhere, such a train gets `ended=True` and a `MoveEnded`. After that `crossing()` no longer lists it, so its new requests are admitted instead of rejected `crossing`. `moving()` stops counting it, and rule 14 lets it be turned.
  - A test would check: Restore a picture with a train told onto a block and the join's transit, send a reading on an unrelated sensor, and expect no `MoveEnded`, the train still in `crossing(table)`, and a request for it rejected `crossing`.
  - Hard error: no. The train keeps its block and transit, and a new move or turn for it still has to pass rules 1, 4, 5 and 14 in `keeping`, `_next_kept`, `telling` and `turning`. The held block is kept for the standing train, so a move onward is refused. What remains is a wrong request admission and a power cut that is not held off, and neither is an accident.
  - How sure: medium. Not settled what `layout` does when it is told a turn for a train that a person is still driving into the held block. That needs reading how `layout/interface.py` handles a `move` for a train a throttle holds.
- f0398 `lib/invariants.py:1274` and-or: `and` → `or`. Runs: test-only check; `tc49.lib.invariants` is imported only by tests.
  - Alters: yes. `_left_stop` also records ends that stay at `stop` and ends that stay better than `stop`, at the stamp of the first `aspects` row since the last quiet. Every signalled end is in each row (`rules.aspects`). `adr_0093_points_had_their_gap` can then report a breach for an end that was at `stop` when a point past it moved and left `stop` a full gap later. The check is stricter and never weaker.
  - A test would check: With a `point_gap` above 0, feed an `aspects` row with an end at `stop`, a `wanted/point` that moves a point of the transit past it, an `aspects` row one gap later showing it `caution`, then `QUIET`, and expect no breach.
  - Hard error: no. The code runs only as a check in tests.
- f0417 `lib/documents.py:153` true-false: `False` → `True`. Runs: `Documents` client of the store, used by layout, the simulator and the scheduler.
  - Alters: no. The default of `once` in `Documents.catalogue` changes, but its only caller outside the tests, `Documents.roster`, passes `once` itself. `store/store.py`'s `catalogue()` is the store's own method, not this one.
  - Hard error: no. No caller in the program uses the default.
- f0450 `lib/documents.py:141` true-false: `False` → `True`. Runs: `Documents` client of the store; `join` is called from the `join` callback in `lib/documents.py`.
  - Alters: no. The default of `once` in `Documents.join` changes, but its only caller (`documents.py:408`) passes `once=True`.
  - Hard error: no. No caller in the program uses the default.
- f0451 `layout/interface.py:194` true-false: `True` → `False`. Runs: layout app, the `_Crossing` record of a move.
  - Alters: no. The default of `_Crossing.head_first` changes, but the one place that builds a `_Crossing` (`interface.py:699`) passes `head_first=bool(head_first)`, and the other place uses `replace` with `head_first=onward.head_first`.
  - Hard error: no. The default is never used.
- f0481 `dispatcher/dispatch.py:2186` number: `0` → `1`. Runs: dispatcher app, the launch pass, for a join whose train already stands in the block before.
  - Alters: yes. Only a figure on the trace. The one number on the line is `k_tried`, so `route_chosen` for such a join says `"k_tried": 1` instead of 0. `lib/payload.py` says nothing reads `k_tried` but the benchmark count.
  - A test would check: Submit a join for a train standing in the block before the held block, and expect `route_chosen` with `k_tried` 0.
  - Hard error: no. `k_tried` is published and not read by any app.
- f0501 `dispatcher/rules.py:926` number: `1` → `2`. Runs: dispatcher app, `rules.telling`, called only from `granting`.
  - Alters: no. The slice takes one more piece, `chain.pieces[at + 1]`. `upto` is always the block `into`, and kept pieces alternate block and transit (`keeping` joins a piece at the head's sensor, and a block's sensors are its own). So the extra piece is a transit or past the end, and `filter(is_block, ...)` drops it.
  - Hard error: no. The same blocks are checked by rule 4 as before.
- f0505 `stop_test/cli.py:46` and-or: `and` → `or`. Runs: the stop test, a tool a person runs (`python -m tc49.stop_test`).
  - Alters: yes. `sensor_name` returns the drawing's `sensors` value whenever it is a string or truthy, so an empty string `""` or a non-string value such as the number `12` comes back in place of `end`. The store's drawing check accepts both (`store/drawing.py` `_sensors` takes any value through `str(...)`), and the stop test then asks occupancy-service for the row past `""` or `12` instead of past `<block>.<end>`.
  - A test would check: `sensor_name` on a drawing whose `sensors` gives `{"B": ""}` (or `{"B": 12}`) returns `"east.B"`.
  - Hard error: no. The name only picks the row the stop test asks occupancy-service for; a wrong one makes `_measure` fail the run, and nothing the dispatcher tells changes.
- f0508 `bench/speed_figure.py:65` true-false: `False` → `True`. Runs: a bench figure a person draws (`tc49.bench`).
  - Alters: yes. The top, right and left spines of every panel `_styled` styles are drawn instead of hidden. Only the figure changes.
  - A test would check: After `_styled(axes, ...)`, `axes.spines["left"].get_visible()` (and top, right) is False.
  - Hard error: no. Only a drawn figure changes.
- f0520 `lib/documents.py:169` drop-raise: `raise TypeError(f"{self._base}/decoders: no decoders in the reply")` → `pass`. Runs: `Documents.decoders`, called only by the curves app (`curves/__main__.py` `_documents`).
  - Alters: yes. A store reply without a `decoders` mapping now raises `AttributeError` from `.items()` (or, for `None`, the same) instead of `TypeError`. `lib/loading.py` `taken` and `standing` catch `OSError`, `ValueError` and `TypeError`, so the curves app crashes where it used to stay on the railroad it runs. The store's own server always answers `{"decoders": {...}}`, so this needs a reply this store never sends.
  - A test would check: `Documents.decoders()` against a store answering `{}` raises `TypeError` naming `/decoders`.
  - Hard error: no. The curves app only fits speed curves; a crash of it is a delay, and it needs a malformed reply.
- f0526 `layout/momentum.py:712` compare: `>` → `>=`. Runs: the layout app (momentum of each train).
  - Alters: no. The branch differs only when `speed == 0.0`. The else branch is taken with `speed == 0.0` only when `held.brake` is set, and then `floor` is 0 and `reached = max(0 - down*..., 0.0)` is 0 (deceleration is above 0, `lib/stock.py` `_rate`). The result is `0.0` instead of `-0.0`; `-0.0 == 0.0`, the entry is deleted, and the sign of zero is not stored, written or published.
  - Hard error: no. Nothing changes.
- f0615 `layout/interface.py:1326` true-false: `False` → `True`. Runs: the layout app (`_unhold`, called from `_release` when a throttle lets go of a train).
  - Alters: yes. `_function_known(addr, number, True)` finds `_lit` already True and does nothing, so `_lit` stays True and `tc49/layout/state/functions` is not republished at the release. The app's own `wanted/function` write of `False` comes back on the bus (both `InProcessBus` and MQTT hand it back) and `_on_function_row` then sets `_lit` False and publishes the row. Only the timing of the functions row changes; if that echo is lost the row keeps showing the function on.
  - A test would check: In the handler that releases a train with a momentary function on, the functions row naming it off is published right after `taken`, before the echoed `wanted/function` row is drained.
  - Hard error: no. Only the displayed function state lags; no move, point or telling depends on it.
- f0621 `lib/settings.py:336` drop-raise: `raise TypeError( "the installation's settings are a document of 'throttle_silence'," " 's…` → `pass`. Runs: the store (`AssetStore.installation` and `put_installation`); `Documents.installation` also calls it but `_fetch` already refuses a reply that is not a mapping.
  - Alters: yes. A non-mapping document now falls through to the next check. `None` or a number still raises `TypeError` (from `map(str, ...)` or `set(...)`), but `[]` and `""` raise `ValueError` with the other message, and a list of valid names such as `["scale"]` raises `AttributeError` at `fields.get`. The server's PUT checks for a mapping first, so only a hand-edited installation file reaches this, and GET `/installation` answers 500 in both cases with a different error text.
  - A test would check: `kept_installation([])` raises `TypeError` with the "are a document of" message.
  - Hard error: no. Only the error and its wording change for a broken settings file; the reply is 500 either way.
- f0676 `store/backup.py:1136` true-false: `False` → `True`. Runs: the store (`Backup.adopt` → `_move`, POST `/backup/repository`).
  - Alters: yes. When the store's repository has no branch checked out (`symbolic-ref` fails), moving the backup to a new address answers `ok: true` with the words "still backing up to ...". Nothing is moved; only the `ok` flag in the reply is wrong.
  - A test would check: `adopt(url)` on a store repository with a detached HEAD and an empty remote returns `Said(ok=False, ...)`.
  - Hard error: no. The backup reply does not reach trains, points or the dispatcher.
- f0782 `dispatcher/rules.py:90` drop-call: `object.__setattr__(self, "kept", frozen_list(self.kept))` → `pass`. Runs: the dispatcher (`Move`, returned by `strategy.grant`).
  - Alters: no. `Move.kept` stays the list `_asked` built instead of a `FrozenList`. The only caller, `dispatch.py` `_granting`, checks the result with `isinstance(result, Refused)` and drops it; nothing in `src/tc49` reads `Move.kept`, hashes a `Move` or compares one.
  - Hard error: no. Nothing changes.
- f0814 `layout/momentum.py:534` plus-minus: `+` → `-`. Runs: the layout app (`Momentum.supply_off`, called by `_publish_power` when power goes off).
  - Alters: yes. A supply off now lowers each address's `changes` count by one instead of raising it. The count is read only by `_entered` and `_timed`, which publish `pass_timed` only where it is equal at the entry and far sensors. A supply off followed by one counted speed write and no more between the two sensors now leaves the count equal, so a pass that included a stand with the power off is published as a steady pass.
  - A test would check: Entry sensor reports, power goes off, one new speed is written, the far sensor reports, and no `pass_timed` is published.
  - Hard error: no. A wrong pass gives the curves app a wrong figure for the speed curve; it changes speeds, not what any train is told.
  - How sure: medium. Did not trace whether a supply off and a power on can leave one counted write and no more in a run, only that the count can return to its entry value.
- f0924 `dispatcher/dispatch.py:2145` drop-call: `waiting.add(req.train)` → `pass`. Runs: the dispatcher (the launch loop in `_granting`).
  - Alters: no. A train a join names is no longer added to `waiting`, but the request still hits `continue`. `state.named_by_join` is set once before the loop and does not change in it, so every later request of that train hits the same check and `continue`s too. `waiting` is local to the loop.
  - Hard error: no. Nothing changes.
- f0960 `recorder/trip.py:125` negate: `topic.startswith(TRACTION)` → `not (topic.startswith(TRACTION))`. Runs: `python -m tc49.recorder.trip`, a tool a person runs over a recording.
  - Alters: yes. `State.take` no longer stores `wanted/traction` speeds and stores every other unmatched topic under a sliced key instead. In `report`, every traction message in the window is listed under its decoder, changed or not, and its start reads "speed None at the start".
  - A test would check: `report` over a recording with a traction row before the window and the same speed inside it lists no `wanted/traction` line for that decoder.
  - Hard error: no. It only changes a text report a person reads.
- f1017 `dispatcher/rules.py:426` number: `0` → `1`. Runs: the dispatcher (`broken`, called by `_check` at the end of each event and before each grant pass).
  - Alters: yes. Either reading (`owners[one][1]` or `owners[other][1]`) is reached only when two kept transits conflict, which rule 1 forbids. Where that transit is kept for one train, `[1]` raises `IndexError` out of `_check`, which takes the dispatcher off the bus instead of publishing `state/broken` and draining. Where it is kept for two trains, the line names the second train.
  - A test would check: `broken` on a table where two trains each keep one of two conflicting transits returns the line "<a> of <t1> conflicts with <b> of <t2>" without raising.
  - Hard error: with a second failure. It needs another fault that keeps two conflicting transits; then the dispatcher stops instead of asking for a drain, and what the layout does with trains already told is not settled here.
  - How sure: medium. Not settled what layout does with running trains when the dispatcher leaves the bus (read layout's handling of a silent dispatcher).
- f1176 `layout/interface.py:679` true-false: `True` → `False`. Runs: the layout app (`_cross`, a join's last move commanded for a train a throttle holds).
  - Alters: yes. The train is taken out of shunting instead of put in it. The throttle's next frame calls `shunt(train, turned.shunting or train in self._joining)` and puts it back, so until that frame `state/speeds` says `shunting: false` and the train runs at its own rates instead of shunting's; a speed already asked stands.
  - A test would check: After a join's last move is commanded for a standing train a throttle holds, `state/speeds` names the train with `shunting: true`.
  - Hard error: no. Only rates and the shown shunting flag change until the next throttle frame, and the person's lever still drives the train; a join's last move into the other train is by design.
  - How sure: medium. Not settled how long a throttle can go without a frame while it holds a train.
- f1217 `scheduler/scheduler.py:761` drop-call: `self._publish_facing()` → `pass`. Runs: the scheduler (a request to start blocks completed, then `_turn_to_recorded_leading`).
  - Alters: yes. The facing row with the run's facing is not published before the turn; `_turn` publishes only the row after the flip. Where `_take_up` moved a kept facing at completion, the facing move and the leading flip go out in one row, which #1518 says never happens; where the flipped row equals the last published one, no row goes out. The final row is the same, and layout and dispatcher read only the latest row (layout's `_on_facing` sees the same leading change either way).
  - A test would check: A request to start blocks completing with a kept facing not yet taken up and a leading end other than its start block records publishes two facing rows, the first with the old leading end.
  - Hard error: no. Consumers end on the same facing and leading; only the row sequence on the bus differs.
  - How sure: medium. Did not trace how often `_kept` still holds the train at completion.
- f1218 `layout/interface.py:1346` true-false: `False` → `True`. Runs: the layout app (`_keep_off` at start).
  - Alters: yes. Each `off` function written off at start is recorded on in `_lit`. `_reaches` never returns an `off` function, so `_functions` and `_unhold` never read these entries. When the app's own write comes back, `_on_function_row` sets the entry False and publishes `tc49/layout/state/functions` once more with the same content.
  - A test would check: Starting the interface with a car that has an `off` function publishes no functions row beyond the startup `{}` and those other rows cause.
  - Hard error: no. Only an extra functions row with unchanged content.
- f1219 `layout/interface.py:691` compare: `==` → `!=`. Runs: the layout app (`_cross`, a move acted on).
  - Alters: yes. For the same train, `left` is now read from the exit sensor's current level instead of from the crossing that brought it in (`far_said`); for a crossing of another train in that block with `far == near`, `left` takes that other train's `far_said`. They differ where the far sensor reported out of order, reads clear under a train that passed it, or another train's crossing still stands in the block. `left` is read only by `_short_of`, so the speed limit and the far-signal check in `_on_aspects` change until the next block's entry sensor reports.
  - A test would check: A train that stopped past its far sensor with that sensor now clear, given a move out by it, has `_short_of` None and the passing speed limit on `state/speeds`.
  - Hard error: no. Only the speed limit while leaving the block changes; the move was already granted and its transit set.
  - How sure: medium. Not settled whether every reading of `left` through `_short_of` is a speed matter only (read `_on_aspects` and `_limit` callers in full).
- f1254 `dispatcher/rules.py:1077` drop-raise: `raise ValueError(f"{train} has a request under way")` → `pass`. Runs: the dispatcher (`launching`, called only from `dispatch.py` `_launch`).
  - Alters: no. `_launch` is reached only from the launch loop in `_granting`, which starts `waiting` with every active train (`_actives`) and adds each train it launches. A train with `chain.active` set never reaches `launching`, so the raise is never reached.
  - Hard error: no. Nothing changes.
- f1283 `layout/interface.py:1140` true-false: `True` → `False`. Runs: the layout app (a throttle takes a train whose join move was commanded).
  - Alters: yes. At the take the train is not put in shunting. The throttle's first lever frame puts it in shunting before any speed is asked, so until then only `state/speeds` (`shunting: false`, own rates) and the rates of a train still moving change.
  - A test would check: After a throttle takes a train in `_joining`, `state/speeds` names the train with `shunting: true`.
  - Hard error: no. Only rates and the shown flag change until the first throttle frame; the person drives the join.
  - How sure: medium. Not settled whether a train can be moving at the take.
- f1287 `lib/documents.py:117` true-false: `False` → `True`. Runs: `Documents.roster`, called without `once` by the layout app, the dispatcher, the curves app, the camera face and the stop test.
  - Alters: yes. Those calls now try the store once, for the roster and the catalogue, and raise `ConnectionError` where it does not answer instead of retrying with backoff. `lib/loading.py` `taken` and `standing` catch it as `OSError`: at a load the app stays on the railroad it ran, or stands at a cold start.
  - A test would check: `Documents.roster(name)` against a store that fails the first request and answers the second returns the roster.
  - Hard error: with a second failure. With a store that fails to answer at a reload, the dispatcher can keep the old layout while the layout app builds the edited drawing under the same name, and then compute conflicts on the old drawing.
  - How sure: low. Not settled whether another guard stops a dispatcher that kept the old build from routing (read `lib/loading.py` `taken` callers and how the dispatcher compares its build with layout's `state/railroad`).
- f1476 `layout/interface.py:230` true-false: `False` → `True`. Runs: the layout app (`_Crossing` default).
  - Alters: no. The one place that builds a `_Crossing` (`_cross`, line 699) passes `centered` explicitly, and `replace` keeps the value it had. The default is never used.
  - Hard error: no. Nothing changes.

#### The 11 that only tests of 1 s or more noticed

Could cause a hard error: 2. With a second failure: 1. No: 8. pyright reported 5 of the 11: f0125, f0189, f0303, f0351, f0703.

- f0002 `dispatcher/__main__.py:174` drop-call: `loaded.follow(bus)` → `pass`. Runs: the dispatcher app, the one process that grants moves on the railroad.
  - What changes: The dispatcher never subscribes to `tc49/layout/state/railroad`, so `loaded.moved` stays false. When a person loads a railroad or the same railroad is built again, the layout and the other apps rebuild on the new drawing and the dispatcher keeps granting moves over the drawing it started on.
  - Hard error: yes. After a load or a rebuild under the same name whose drawing keeps block and transit names but changes points, ends or sensors, the dispatcher sends an `align` with the old drawing's point positions, the layout lists the transit as set from that `align`, and the dispatcher tells a train over points the real track needs set otherwise, or ignores readings from a sensor the new drawing names (sensor names follow the drawing, ADR-0063).
  - Why only slow tests: The failing tests start the dispatcher as a process on a real broker and then move the railroad row; the fast dispatcher tests build `Dispatcher` directly or run `serve` without ever moving the row.
  - How sure: medium. With the fixtures' two railroads, which share no block name, the layout drops every move, so the accident needs drawings that share names, and not every check in `LayoutInterface._cross` was traced against such a pair.
- f0014 `curves/__main__.py:113` not: `not stop.is_set()` → `(stop.is_set())`. Runs: the curves app (speed curves and decoder setup), its main loop.
  - What changes: The inner loop runs only while `stop` is set, which the deployment never sets, so `serve` returns right after building and the process exits. With `restart: unless-stopped` the container comes up and exits again in a loop.
  - Hard error: no. The curves app grants no move and drives no train; with it down no curve row is updated and no decoder action runs.
  - Why only slow tests: The failing tests start `serve` on a real broker and wait for it to act on messages; the fast curves tests build `Curves` with a test bus and call its methods directly.
- f0125 `layout/__main__.py:416` return-none: `return self._period_s` → `return None`. Runs: the layout app, the loop that paces `LayoutInterface` on the railroad.
  - What changes: With nothing due, `_timeout` returns None and `bus.wait(None)` blocks until a message arrives. Until then the layout says no `alive_confirmed`, does not write the next queued point after its point gap, and does not act on the sensor silence, the throttle silence or the arrival allowance, which `due()` leaves to the period.
  - Hard error: with a second failure. The late actions are the guards against a sensor that stops reporting, a throttle that goes silent and a train that does not reach its far sensor in time, so a train runs on past a dead far sensor or with a lost throttle until some message happens to wake the loop; with sensors and messages working, the only effects are late point writes, a late `state/set` and a late alive row, which are delays.
  - Why only slow tests: The failing tests run the layout's loop on a real broker and wait for timed rows or a stop within a period; the fast layout tests drive `LayoutInterface` with a test clock and call `settle()` themselves. Pyright also reports one error on this fault, so a fast check catches it.
  - How sure: medium. How often a message reaches the layout on a quiet railroad, and so how late the guards act, is settled only by running the layout on a quiet railroad.
- f0189 `dispatcher/strategy.py:559` return-none: `return (remaining[-1], "" if holder == train else holder)` → `return None`. Runs: the dispatcher's `Incremental` strategy, at an unsafe refusal whose obstacle falls to the last line; also in `bench`.
  - What changes: `_unsafe_obstacle` returns None in its last case, and `*_unsafe_obstacle(...)` in `launch` or `grant` raises `TypeError`. The exception leaves the bus handler and the dispatcher process ends.
  - Hard error: no. The raise comes before any `Move` is returned and before the pass's tellings go out, so nothing is told; the container restarts, adopts the last published picture as after any restart, and may crash again on the same state, which stops grants (a delay).
  - Why only slow tests: Only the hypothesis property test over generated workloads on the whole assembly reaches an unsafe verdict whose obstacle is in none of the first three cases; no fast test builds that state. Pyright also reports one error on this fault, so a fast check catches it.
  - How sure: medium. Not checked whether an earlier grant in the same pass publishes an `align` before the crash, which would only move points on track no train is on.
- f0303 `bench/sweep.py:292` drop-call: `out.write(json.dumps(row(workload, k, locking, trace)) + "\n")` → `pass`. Runs: `tc49 sweep`, a research tool a person runs.
  - What changes: The sweep runs every cell of the grid and writes no row to `sweep.jsonl`, while still counting the rows.
  - Hard error: no. The tool runs scenarios in memory and touches no railroad.
  - Why only slow tests: The one failing test runs a whole sweep, which takes 4 s. Pyright also reports three errors on this fault, so a fast check catches it.
- f0351 `curves/actions.py:100` and-or: `or` → `and`. Runs: the curves app, `Actions.tick` on every turn of its loop.
  - What changes: With no action running, `running.waiting` is read on None and raises `AttributeError`; with an action running but not waiting, `waiting.at` raises. The curves loop dies on its first turn.
  - Hard error: no. The curves app grants no move and drives no train; with it down, no decoder action or curve update happens.
  - Why only slow tests: The failing tests run the curves loop, which calls `tick` with no action running; the fast tests call `tick` only while an action is waiting for an answer. Pyright also reports five errors on this fault, so a fast check catches it.
- f0393 `scheduler/__main__.py:140` and-or: `and` → `or`. Runs: the scheduler app, its main loop.
  - What changes: The loop runs while `stop` is not set or the railroad has not moved; the deployment never sets `stop`, so the scheduler never leaves the loop. It never rebuilds on a load or a rebuild under the same name, keeps the old drawing and timetable, and never clears its rows.
  - Hard error: yes. The scheduler keeps moving each train's facing off grants with the old drawing's `transit_ends` and `terminal_blocks`, and where the new drawing keeps a transit's name but changes its ends or which blocks are terminal, the facing row comes out wrong and the layout runs the train the wrong way (`_traction`), off its kept track.
  - Why only slow tests: The failing tests start the scheduler as a process on a real broker and move the railroad row or set `stop`; no fast test runs the scheduler's loop.
  - How sure: low. With drawings that share no transit name the scheduler drops the grants, the facing does not move and the layout holds the move (a delay), and no pair of drawings was traced to the wrong facing.
- f0673 `camera/stream.py:274` drop-store: `stream.readers -= 1` → `pass`. Runs: the camera app, the MJPEG connection to a camera car for pages.
  - What changes: `leave` never lowers `stream.readers`, so the count never drops to 0 and a camera connection stays open after its last reader leaves.
  - Hard error: no. The camera app only shows pictures to pages; a connection held open is extra load on the camera.
  - Why only slow tests: The failing test waits out the linger time after the last reader leaves; no fast test checks that a connection closes.
- f0703 `scheduler/__main__.py:172` drop-call: `serve(bus, Documents(args.store), NO_RAILROAD, threading.Event())` → `pass`. Runs: the scheduler process entry, `python -m tc49.scheduler`.
  - What changes: `main` never calls `serve`, so the scheduler connects, closes and exits, and the container restarts it in a loop. No timetable runs and the facing row no longer follows the trains.
  - Hard error: no. An app that does not start; the layout holds an automatic move until the facing names the train's block (`_unfaced`), so trains stand after their first move. One path is not ruled out, the same as in any scheduler outage: a person drives a train by throttle round a reversing loop back into the block its stale facing names, and the next automatic move reads that facing.
  - Why only slow tests: The failing tests start the scheduler as a process; the fast scheduler tests call `serve` or build `Scheduler` directly and never run `main`. Pyright also reports one error on this fault, so a fast check catches it.
  - How sure: medium. Whether the reversing-loop path is real needs a read of how the layout and the dispatcher treat a train handed back from a throttle.
- f1231 `lib/invariants.py:1389` true-false: `False` → `True`. Runs: only checks attached to tests; `lib/invariants.py` is imported by tests alone, and its docstring says nothing in it runs on the railroad.
  - What changes: `Record.cuts` counts `off` as a supply cut also when the supply was already off or `on` was the last word pressed. `adr_0078_cut_leaves_the_railroad_at_rest` then reports breaches where the hardware read the supply off.
  - Hard error: no. The change is to a test check, which now reports false breaches; no app imports it.
  - Why only slow tests: Only the stateful hypothesis test over the layout reaches `state/power` going `off` after `on` was pressed or while it already read `off`; the fast invariant tests do not cover those cases of `cuts`.
- f1269 `dispatcher/__main__.py:181` not: `not loaded.moved` → `(loaded.moved)`. Runs: the dispatcher app, its main loop.
  - What changes: When the railroad row moves, `serve` returns instead of rebuilding, and the process exits without clearing its rows. The container restarts it, it stands, builds on the railroad the row names and adopts the retained `tc49/dispatch/state/allocation`, also after a load under another name, where the picture should have been dropped.
  - Hard error: no. An app that stops and restarts; adopting the old picture on another railroad places trains only in blocks with the same name that no other train holds, which keeps track for trains that may not be there (a delay), and a restart is the designed case.
  - Why only slow tests: The failing tests start the dispatcher as a process and move the railroad row; no fast test moves the row under a running dispatcher.
  - How sure: medium. Not traced whether the layout hears the adopted trains as placed, which bears on whether a stale picture can do more than keep track.

### 9. Tests that failed by themselves

With no fault in, the suite ran 17 times: 3 before the first fault, in 77 to 78 s, and once after every hundredth, 14 times, in 67 to 77 s. Runs in which a test failed: 0.

Failed in a run with no fault in: 0 tests.

Failed on a fault and passed the second time: 1 test, on 1 fault.

- `tests.system.test_gestures_and_readings.TestGesturesAndReadings::runTest`, 1 time: f1013 `dispatcher/rules.py:874` and-or: `or` → `and`

## What a finer selection would have run

For each commit on `main` from 2026-12-14 to 0677aff47 that touches `control`, `bus` or `testing`, the tests of control that a rule would have run. Control's Python tests import `bus` and `testing`, so a change there runs control's gate today.

There are 711 such commits, by commit date from 2026-12-14 00:00 CET. 108 touch only Markdown. 131 touch only `control/ui`, with or without Markdown. 25 touch `bus` or `testing` and not control. 447 are the rest: 286 of them touch `control/src`, 120 touch `src/tc49/lib`, and 115 touch tests and no source. A commit is classed by its files in the three folders, and a rename counts as both paths. #2250 counts 107, 133 and 27 for the first three.

The rules are applied to the tree at 0677aff47: its 215 test files, its imports, and each test's seconds from the fault run's first run with no fault in. The 5,793 tests sum to 618 s there, and the suite takes 78 s on 12 workers. The estimate of a set's seconds on 12 workers is its summed seconds times 78 over 618, and no less than its slowest test. The 1,054 summed seconds of the first part are from another run, at d2151139b. This note does not explain the difference.

### The rules

- As today: every test of control.
- By app folder: the tests under `tests/<app>` for each `src/tc49/<app>` or `tests/<app>` the commit touches, with `tests/system` for any change under `src`. Every test for a change to `src/tc49/lib`, to a file directly under `tests` or `src/tc49`, to `uv.lock`, `pyproject.toml` or `scripts`, and to any file of `bus` or `testing`.
- By import: a test file runs when the commit touches it or a file it imports, directly or through other modules, in `control`, `bus` or `testing`.
  - An import counts wherever it stands in the file, under `TYPE_CHECKING` too.
  - A `conftest.py` counts as imported by every test file of its folder and the folders below, and a module it names in `pytest_plugins` as imported by it.
  - A string in a test file that names a module of `tc49` counts as an import of it: that is how a test starts `python -m tc49.<app>`.
  - A test file that uses `tests/apps.py` counts as importing the package of each app it names, and of every app in `APPS` where it uses `APPS`, `App` or `Store`.
  - A test under `tests/system` counts as importing every app.
  - A change to `uv.lock`, `pyproject.toml` or `scripts`, in any of the three folders, runs every test. Any other file of `bus` or `testing` that is not Python source runs none.
- By import, a plugin counted by its fixtures: as by import, but a module named in `pytest_plugins` counts only for the test files that import it or ask for one of its fixtures by name. #2250 does not ask for this rule. It is here because `tests/conftest.py` names `tests/harness.py` as a plugin, and the harness imports 42 of the 88 source files, directly or through others.

#2250's rules leave these cases open, and the list above settles them: a module named in `pytest_plugins`, a string that names a module, a file that is not Python in a source or test folder or in `bus` or `testing`, and a file directly under `src/tc49`. The first decides the import rule's numbers: through it every test file reaches the harness.

Under the three finer rules a change to any other file of control runs the test files that import no module of `tc49` or `bus`. Those are 14 files with 62 tests and 7 summed seconds: 13 under `tests/system`, and `tests/test_part.py`. A file that is gone at 0677aff47 counts as every file of its folder. A file under a source or test folder that is not Python counts as every Python file of its folder.

### What each rule would have run

Every commit, 711 commits:

| Rule | Summed seconds, median | 90th percentile | On 12 workers, median | 90th percentile | 10 s or less | 30 s or less | 60 s or less |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| As today | 618 | 618 | 78 | 78 | 0 % | 0 % | 0 % |
| By app folder | 189 | 618 | 24 | 78 | 40 % | 54 % | 75 % |
| By import | 7 | 618 | 1 | 78 | 54 % | 66 % | 75 % |
| By import, a plugin counted by its fixtures | 7 | 578 | 1 | 73 | 54 % | 66 % | 76 % |

Only Markdown, 108 commits:

| Rule | Summed seconds, median | 90th percentile | On 12 workers, median | 90th percentile | 10 s or less | 30 s or less | 60 s or less |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| As today | 618 | 618 | 78 | 78 | 0 % | 0 % | 0 % |
| By app folder | 7 | 618 | 1 | 78 | 87 % | 87 % | 87 % |
| By import | 7 | 7 | 1 | 1 | 100 % | 100 % | 100 % |
| By import, a plugin counted by its fixtures | 7 | 7 | 1 | 1 | 100 % | 100 % | 100 % |

Only `ui`, with or without Markdown, 131 commits:

| Rule | Summed seconds, median | 90th percentile | On 12 workers, median | 90th percentile | 10 s or less | 30 s or less | 60 s or less |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| As today | 618 | 618 | 78 | 78 | 0 % | 0 % | 0 % |
| By app folder | 7 | 7 | 1 | 1 | 100 % | 100 % | 100 % |
| By import | 7 | 7 | 1 | 1 | 100 % | 100 % | 100 % |
| By import, a plugin counted by its fixtures | 7 | 7 | 1 | 1 | 100 % | 100 % | 100 % |

The other commits that touch control, 447 commits:

| Rule | Summed seconds, median | 90th percentile | On 12 workers, median | 90th percentile | 10 s or less | 30 s or less | 60 s or less |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| As today | 618 | 618 | 78 | 78 | 0 % | 0 % | 0 % |
| By app folder | 327 | 618 | 41 | 78 | 13 % | 35 % | 68 % |
| By import | 373 | 618 | 47 | 78 | 30 % | 48 % | 63 % |
| By import, a plugin counted by its fixtures | 373 | 612 | 47 | 77 | 30 % | 48 % | 65 % |

`bus` or `testing` and not control, 25 commits:

| Rule | Summed seconds, median | 90th percentile | On 12 workers, median | 90th percentile | 10 s or less | 30 s or less | 60 s or less |
| :-- | --: | --: | --: | --: | --: | --: | --: |
| As today | 618 | 618 | 78 | 78 | 0 % | 0 % | 0 % |
| By app folder | 618 | 618 | 78 | 78 | 0 % | 0 % | 0 % |
| By import | 0 | 618 | 0 | 78 | 52 % | 52 % | 52 % |
| By import, a plugin counted by its fixtures | 0 | 612 | 0 | 77 | 52 % | 52 % | 52 % |

### Where the seconds come from

#2250 does not ask for this section.

- A commit that touches only Markdown or only `ui` runs the 14 file-reading test files under each finer rule: 1 s. The exception is 14 Markdown commits that touch `bus/docs/BUS.md` as well. The folder rule runs every test for any file of `bus`.
- `tests/system` has 189 of the 618 summed seconds, 24 s on 12 workers. Each finer rule runs it for a change to any source file: the folder rule by its wording, the import rules because a system test counts as importing every app. 286 of the 447 other commits touch a source file.
- The folder rule runs every test for a change to `src/tc49/lib`. 120 of the 447 touch it.
- Under the import rule 43 of the 88 source files are reached by every test file, through the harness. A source file is reached by a median of 121 of the 215 test files. With a plugin counted by its fixtures no source file is reached by every test file, and the median is 116. Test files import `tests.harness` for its helpers, so most still reach what it imports.
- A change to `dispatcher/rules.py` runs every test under the import rule. With a plugin counted by its fixtures it runs 141 test files with 578 summed seconds, 73 s on 12 workers. A change to `layout/__main__.py` runs 60 test files, 42 s. A change to `store/server.py` runs 69, 49 s.
- A set takes no less than its slowest test. One test of `bench/test_sweep.py` takes 26 s, and the slowest case of the search 19 s.
- The estimate does not count pytest's start and its collection apart. It scales the whole suite's 78 s, which hold that time once.

## What the numbers do not show

- The faults are a sample of the changes the script can make, and those are not every fault a change can bring.
- A change that alters nothing counts as not noticed.
- A test that noticed no fault in the sample is not shown to be useless.
- Whether a fault alters what the code does, and whether it could cause a hard error, was read from the source. No reading was confirmed by a test, and 18 of the 51 say what they did not settle. 80 of the 120 faults that nothing noticed were not read.
- No fault is put into a keyword argument of a call, a type annotation, a decorator, a class's bases, an `assert` or a block under `TYPE_CHECKING`. A call that only logs is not dropped.
- Where more than ten tests failed on a fault, none ran a second time. A test that failed by itself in such a run counts for that fault.
- The first part counts 1,054 summed seconds and 222 tests of 1 s or more for control's pytest, at d2151139b. The fault run's first run with no fault in has 618 and 166, at 0677aff47. This note does not explain the difference.
- The fault run covers control's Python source and its Python tests. It says nothing about control's vitest, the root checks, occupancy, dccex or bus.
- Part 2 applies the tree at 0677aff47 to earlier commits. A test that a commit ran and that is gone since is not counted, and each test's seconds are from one run.
- Part 2's finer rules do not run a test that imports `tc49` for a change to a doc or other file it reads.
- Part 2 gives the seconds of control's pytest alone. What pyright, vitest and the root checks take is in the first part.

## What the results say

Each row of #2250's "How the results are used", with its numbers and what the row then gives. The rows are proposed and not agreed, and this note decides nothing.

Whether a fault could cause a hard error is read by #2250's proposal: control's accident as [`control/docs/GOALS.md`](../../control/docs/GOALS.md) states it, with a train told over a transit that is not set. The list of hard errors is still open.

### Faults that neither pyright nor a test notices, by part of the source

The row settles where tests are missing. It gives a new test where such a fault could cause a hard error or breaks what a doc states, and none elsewhere.

- Neither noticed 120 of the 1,500 faults, 8 %: the rules 17 of 375, the rest of the dispatcher 15 of 225, layout 27 of 250, lib 28 of 275, store 8 of 150, scheduler 6 of 100, other 19 of 125. With each kind weighted by the part's changes of that kind the shares are 4, 7, 10, 8, 4, 3 and 15 %.
- By kind of change: `True` for `False` 23 %, a number raised by one 20 %, a `raise` dropped 18 %, a call dropped 11 %. Every other kind is at 7 % or less.
- Forty of the 120 were read. 9 alter nothing. 4 alter a check that only tests use. 7 alter a tool a person runs, the recorder or the simulator's clock. 20 alter an app: 7 of them only a log line, an error, a figure on the trace or when a row goes out, and 13 what the app does.
- None of the forty was read as able to cause a hard error by itself. Two were read as able to with a second failure. The number at `dispatcher/rules.py:426` needs another fault that keeps two conflicting transits. The default at `lib/documents.py:117` needs a store that does not answer when a railroad is loaded.
- So the forty give no new test on the ground of a hard error, and two if a second failure counts. The other 80 are listed in table 8 and not read.
- Which doc statement a fault breaks is not collected here.

### For the dispatcher's rules: which kind of test notices each fault

The row settles whether the search has to run before a rules change lands, and how many of its cases. It gives, before landing and only for a change to a file the search reads, the fewest cases that notice what all of them notice, and the rest once a day.

- Of the 375 faults in `dispatcher/rules.py` a test noticed 347 and pyright reported 93. Neither noticed 17.
- `tests/dispatcher/test_rules.py` has 117 tests and takes 0.1 s. It noticed 331 of the 347, and 12 of them alone. The other tests of `tests/dispatcher` noticed 317 and one alone. `tests/system` noticed 270 and the rest of the suite 208, none alone.
- The search noticed 250, and 5 alone. Four of the 5 are in how the state of the rules freezes its maps, at lines 98 and 245 to 247. 45 of the 49 cases noticed each, and pyright reported one. The fifth is the store `chains[train] = kept` dropped at line 868, which one case noticed.
- Seven of the 49 cases notice every even-numbered fault that any case notices. They take 28 of the search's 110 summed seconds, and the slowest takes 19 s. On the odd-numbered faults they miss 4 of 96. Another test noticed 3 of those 4. The one left is the fault at line 868.
- By the row, a change to a file the search reads runs those seven cases before it lands, and the other 42 cases, with 82 summed seconds, run once a day.

### Faults only slow tests notice

The row settles what it costs to run the slow tests once a day. Where the fault could cause a hard error, a fast test is written first. Elsewhere the fault waits a day.

- 166 tests take 1 s or more. They take 493 of the 618 summed seconds.
- Only they noticed 11 of the 1,345 faults a test noticed. pyright reported 5 of the 11. 5 of the 166 noticed no fault.
- 2 of the 11 were read as able to cause a hard error: the call `loaded.follow(bus)` dropped in `dispatcher/__main__.py`, and the loop's condition in `scheduler/__main__.py`. Each leaves an app on the drawing it started on after a railroad is loaded or built again. pyright reports neither. Neither reading is sure: no pair of drawings was traced to an accident.
- One more was read as able to with a second failure, in the layout's loop at `layout/__main__.py:416`. pyright reports it.
- The other 8 cannot: 5 stop an app or keep it from starting, and the others are in a bench tool, in the camera's connection and in a check that only tests use.
- 6 of the 11 are in an app's `__main__.py`. The tests that noticed them start the app or run its loop.
- By the row a fast test comes first for the two, and for the third if a second failure counts. The other 8 wait a day.

### A small set of tests, tried on faults it was not chosen from

The row settles whether a small set can say that something broke. It gives that set to CI.

- 972 faults were noticed by a test and not reported by pyright: 471 with an even number and 501 with an odd one.
- The fewest tests that notice every even-numbered fault are 136, with 34 summed seconds. They miss 160 of the 501 odd-numbered faults, 32 %.
- Chosen by faults for each second, a set notices every even-numbered fault after 198 tests and 9 s, and misses 169, 34 %. Carried on in rounds up to 150 s it has 1,570 tests and misses 80, 16 %. It misses 129 as it passes 50 s and 124 as it passes 100 s.
- The tests under 1 s are not chosen from faults. They are 5,627 tests with 125 summed seconds, and they miss 4 of the 501, 1 %. Over all 972 faults they miss 6.
- So the two sets of #2250 that are chosen by the faults they notice miss 32 and 34 % of the faults they were not chosen from. The set carried on in rounds, which #2250 does not ask for, misses 16 %.
- The tests under 1 s miss 1 %. They are 97 % of the tests and 20 % of the summed seconds. Their 125 summed seconds stand against CI's 150 core-seconds, which also pay for pytest's start, the static checks and vitest.
- The row gives CI a small set that says that something broke. None of the sets chosen from faults does that for more than 84 % of these faults.

### Tests that notice no fault

The row settles which tests may be retired. A test goes when no doc statement rests on it alone and, with faults put into the code it runs, it notices none alone. A test that reads no source runs only when a file it reads changes.

- 696 of the 5,793 tests noticed no fault. They take 16 of the 618 summed seconds, and 5 of them take 1 s or more.
- Most are in `tests/lib`, 350 of its 1,277 tests, and in `tests/system`, 101 of 390. `tests/store` has 64, `tests/layout` 55 and `tests/bench` 32.
- 62 of the 696 are the tests of the 14 files that import no module of `tc49` or `bus`, with 7 summed seconds. A fault in `control/src/tc49` cannot reach them. By the row they run only when a file they read changes.
- 108 tests noticed a fault alone, on 123 faults. They take 20 summed seconds. The other 4,989 tests that noticed a fault noticed none alone, and they take 582 of the 618 summed seconds.
- So the tests that noticed no fault hold 3 % of the time, and the time is in tests that notice faults together with others. Whether one of those may go rests on the row's two conditions. The first, the doc statements, is not collected here. For the second, the run drew 68 % of the changes it can make in the rules and 6 to 22 % in the other parts: outside the rules it does not show that a test notices no fault alone.

### What a finer selection would have run (part 2)

The row settles whether selection brings control's pytest to the seconds the gate's other checks leave of 60 s. It gives the simpler of the two rules that does.

- On the development machine the gate's other checks take 50 s for a control change, so pytest has 10 s.
- Of all 711 commits, the estimate on 12 workers is 10 s or less for 40 % by app folder and for 54 % by import.
- 239 of the 711 touch only Markdown or only `ui`. Both rules run 1 s of tests for them. The exception is 14 Markdown commits that also touch a doc of `bus`: for those the folder rule runs every test.
- Of the 447 commits that touch more, 13 % are at 10 s or less by app folder and 30 % by import. The medians are 41 s and 47 s. At 60 s or less they are 68 % and 63 %.
- `tests/system` alone takes 24 s on 12 workers, and both rules run it for a change to any source file. 286 of the 447 touch one.
- So for a commit that touches only Markdown or only `ui` both rules bring pytest under 10 s, and the folder rule is the simpler. For a commit that touches source neither rule does.

### What other projects do (part 3)

The row settles the tools, and what a red daily run starts. [test-time-in-other-projects.md](test-time-in-other-projects.md) holds it, and its section "What applies here" reads it against the objective. In short:

- For pytest, pytest-testmon chooses tests by the lines each test ran and pytest-impacted by imports. Each account of selection in production that was read names a full run somewhere else.
- Three answers to a red later run were found: a person on duty reverts the change, a tool finds the change by running the failing tests on single commits, or an issue is opened with a time limit.
- No project was found that deletes tests on proof from faults put in on purpose. Research that measured smaller suites found that they miss faults of later commits.
- mutmut for pytest and Stryker for vitest do what `fault_run.py` does and record which tests fail on each fault.
