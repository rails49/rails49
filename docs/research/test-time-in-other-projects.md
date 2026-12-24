# Test time: what other projects do

Research for part 3 of rails49/rails49#2250, read on 2026-12-24. That issue sets the goal that a change waits 60 s or less before it lands, with every test run once a day. This note collects what other projects do about six questions:

1. Which tools choose the tests to run from what a change touches, for pytest and for vitest?
2. How do projects split what runs before a change lands from what runs after it, and what happens when the later run goes red?
3. Who retires tests, by what rule and with what proof that nothing is lost?
4. How do projects keep a run from failing with no cause in the change?
5. What does a merge queue, or testing several changes as one, change about the time a change waits?
6. What limits do projects set on the time of one test or of a suite, and how are they kept?

The sources are the projects' own docs and source code, engineering posts by the organisation that runs the system, and papers. They are numbered at the end. A source marked "search summary only" or "abstract only" was not read in full. A page with no date is the page as it was on 2026-12-24.

Pages were read through a fetch tool that returns a summary of the page, so a quote is as that tool returned it. 120 of the quoted phrases and figures, on 59 of the pages, were then looked up in the text of the page itself, and all are there. Two sources could not be looked up that way: Datadog's page, whose text a script loads, and the paper of Inozemtseva and Holmes, whose PDF could not be read. The script that looks them up is in a comment of #2250.

The findings come first, one section a question. [What applies here](#what-applies-here) reads them against the objective of #2250. [Not confirmed](#not-confirmed) lists what was looked for and not found.

## Tools that choose the tests from what a change touches

### vitest: `related`, `--changed`, `forceRerunTriggers`

- `vitest related <files>` runs "only tests that cover a list of source files". It works with static imports and not with dynamic ones. A test that reaches a file only through a dynamic import is not selected. [1]
- `vitest related` cannot be combined with `--changed` or `--since-last-run`. Watch mode is on by default, so a hook such as lint-staged needs `--run` for the command to exit. [1]
- `--changed` runs tests "affected by the changed files". With no value it uses uncommitted changes, staged and unstaged. `--changed HEAD~1`, a commit hash or a branch name selects a different base. [2]
- Vitest reruns all tests of a project when a file that every test file depends on changes: `setupFiles`, `globalSetup`, a custom `runner` or `environment`, `snapshotSerializers`, `.env` files loaded from `envDir`, and the project's config file with everything it imports. It also follows the `@vitest-environment` comment, `__mocks__` files used by `vi.mock` without a factory, and each test's snapshot file. [2]
- Files passed to `toMatchFileSnapshot` are not tracked. [2]
- `forceRerunTriggers` is a list of globs. A match in the changed files runs the whole suite. The default is `['**/package.json', '**/vitest.config.*', '**/vite.config.*']`. The docs say it helps when tests call CLI commands, because Vite cannot build a module graph for those files. [3]
- `--since-last-run` (added in 5.1.0) runs "only the tests whose dependencies were modified since the last run of the test". It turns on `changed`, `recordDependencies` and the `mtime` provider, and needs `cache`. The docs warn that modification times may miss a change, such as a `git checkout` that sets old timestamps. [1]
- `--shard=<index>/<count>` splits all tests into `count` equal parts and runs one part. It cannot be used with `--watch`. [1]
- The fetched pages do not describe how the module graph is built beyond the list above. The docs do not say to run the full suite elsewhere as a backstop. [2]

### Jest: the model for vitest's options

- `--onlyChanged` (`-o`): "Attempts to identify which tests to run based on which files have changed in the current repository. Only works if you're running tests in a git/hg repository at the moment and requires a static dependency graph (ie. no dynamic requires)." [4]
- `--findRelatedTests <files>` takes source files, not test files, and runs the tests that cover them. The docs name pre-commit hooks as the use. `--changedSince` and `--lastCommit` behave like `--onlyChanged` with a different base. With `--changedSince`, if the branch has diverged, only local changes are tested. [4]
- `--watch` runs `jest -o` by default. [4]

### pytest's own cache options

- All of these use the `.pytest_cache` directory. They select by outcome of the last run, not by what the change touches. [5]
- `--lf` runs only the tests that failed in the last run. It reads `cache/lastfailed`, a map of node id to `True`. [5]
- `--ff` runs all tests, failures first. `--nf` runs new tests first, then the rest, sorted by file modification time, newest first. [5]
- `--sw` runs until the first failure, stops, and resumes at that test on the next run. `--stepwise-skip` ignores one failure. [5]
- `--lfnf=all` (default) runs the full suite when there are no known failures. `--lfnf=none` runs nothing and exits successfully. [5]
- The docs recommend `--cache-clear` for CI. [5]
- None of these see what a change touches. A test that never failed is not selected after a change to the code it covers.

### pytest-testmon

- Input: the code each test executes, recorded with Coverage.py. On later runs it compares file contents, so it works with uncommitted changes and without git. Tests that failed last time run again. [6]
- Grain: blocks of code with a start and end line. testmon stores a checksum for each block. A test depends on the blocks it executes. A change to a block that the test did not execute does not select it. [7]
- Stored between runs: `.testmondata` (location set by `TESTMON_DATAFILE`). [6][8]
- Tracked: the project's own code, the Python version and environment variables such as `DJANGO_SETTINGS_MODULE` (separate them with `--testmon-env`), and the versions of installed packages. [8]
- Not tracked, by its own docs: "static files (txt, xml, other project assets)" and "external services reached through the network". [8]
- Its author states the limit: "The limits and reliability of this method are pretty much the same as limits of coverage.py." testmon does not work out real dependencies of executed lines, so it reruns dependent tests on any change to a block. It assumes unexecuted code cannot change a test's outcome. [7]
- Too many tests selected is "most likely by design": renaming a method's parameter counts as a change to the method, its class and its module. [8]
- Because the set of tests changes between runs, testmon can expose tests that depend on each other. The author suggests running tests in reverse order or each in its own process to find them. [8][9]
- CI: the data file travels in the CI cache, or comes from the paid testmon.net service. With a carried file, each job sees only the last result of each test, parallel jobs cannot merge their results, and results stay on their branch. If the cache is evicted, the next run is a full run. [10]
- The fetched pages give no advice to run the full suite elsewhere. They do not mention subprocesses, conftest or dynamic imports. [6][8][10]

### coverage.py dynamic contexts (the base of several plugins)

- `dynamic_context = "test_function"` under `[run]` keeps coverage data apart for each test function. The data is in the `.coverage` SQLite file. Code that runs outside a test goes into an empty-string context. pytest-cov's `--cov-context` uses the same mechanism. [11]
- Subprocesses are not measured unless coverage is started in them: `patch = subprocess` plus `parallel` and `coverage combine`, or `concurrency = multiprocessing`, or `COVERAGE_PROCESS_START` with a `.pth` file. [12]

### pytest-rts (coverage-based, last release 2021)

- Input: a mapping database built by running the full suite under pytest-cov with `--cov-context=test`, stored as a `.coverage` file. `pytest --rts --rts-coverage-db=<path>` runs only tests related to changes in the git working directory. `--rts-from-commit=<hash>` adds committed changes since that commit. [13]
- Keeping the data: the page tells users to build the database from the main branch, run the full suite there in CI, and commit the database or upload it. Pull request jobs use it with the merge-base commit. [13]
- Stated limits: with `--cov-fail-under` the reported percentage does not reflect real coverage, and the command exits with code 5 when no test is selected. The last release is 2.5.0, 17 May 2021. [13]

### pytest-impacted (static, imports)

- Input: git state (uncommitted changes in `unstaged` mode, or committed changes against a base ref in `branch` mode) and import chains read with AST parsing. Grain: module. It follows imports transitively. A changed package `__init__.py` counts as a change to every module in the package. [14]
- It cannot see: non-Python files (JSON fixtures, SQL, YAML) unless the user declares globs; dynamic imports other than a literal module name passed to a call; changed application code reached only through a conftest fixture, unless `--impacted-conftest-imports` is set. A changed conftest selects all tests in its directory and below. [14]
- It marks all tests as impacted when `uv.lock`, `requirements*.txt` or `pyproject.toml` change, when a file matches an `--impacted-invalidate-all` glob, or when a change reaches a plugin module. Without git it runs every test. [14]
- The docs say it favours false positives over false negatives. [14]

### pytest-picked (git status)

- Input: `git status` output. `pytest --picked` runs the tests in modified or untracked test files and folders. `--mode=branch` compares with a parent branch (default `main`). `--picked=first` runs those first and then the rest. [15]
- The README does not say how a change to non-test code maps to tests. The example selects only paths under `tests/`. [15]

### pytest-ekstazi and Ekstazi (Java, 2015)

- Ekstazi records the files each test depends on at run time and needs no version-control integration. On 615 revisions of 32 open-source projects (about 5 million lines), it cut end-to-end testing time by 32% on average and by 54% for longer-running suites. [16]
- pytest-ekstazi stores the dependency tree, last results and hashes in `ekstazi.json`. The first run is a full run. The README says to run it always in the same directory. It does not explain how dependencies are mapped. [17]

### Other coverage-context plugins (small projects)

- pytest-tia switches coverage.py's dynamic context to each test's node id, maps executed lines to functions through the AST, and stores `.tia/map.json` stamped with a git ref. It records files a test opens with an audit hook, so a changed non-`.py` file selects the tests that opened it. [18]
- Its README lists limits: on Python 3.12+ the default `sysmon` coverage core "records only the first test to hit each line and silently drops the rest" (the tool forces the C tracer); a session or module fixture is credited only to the first test that uses it; child processes and non-measured threads are invisible; reflection and `eval` can hide dependencies. It recommends periodic full-suite runs. [18]

### Pants (Python imports) and Nx / Turborepo (build graph)

- Pants infers Python dependencies per file from imports: it reads the symbols each file imports and provides, maps symbols to files, caches the result on disk and in the daemon. It does not infer sub-file dependencies. [19][20]
- Pants cannot infer a dependency on a data file. The user adds it in the BUILD file. An optional "soft imports" mode treats strings that look like module names as dependencies. [19]
- `pants --changed-since=<ref>` uses git to find changed files. `--changed-dependents=direct|transitive` adds the targets that depend on them. A change to a lockfile or a target generator such as `python_requirements` can make every user of any dependency count as changed. [21]
- Nx selects a task when a change touches one of its declared inputs. `dependsOn` alone does not make a task affected, and undeclared inputs are missed. For example, `app:test` that lists only `{projectRoot}/**/*` is not selected by a change in `ui` that `app` imports. A lock file change affects every task by default. The page mentions no periodic full run. [22]
- Turborepo `--affected` is `--filter=...[main...HEAD]`. The grain is the package: any changed file runs all tasks of the package, unless `futureFlags.affectedUsingTaskInputs` is set. In a shallow checkout "all packages will be considered changed". [23]

### Google TAP (2017) and Meta Predictive Test Selection (2018/2019)

- TAP uses a reverse dependency graph over build targets. The affected test targets are all targets that directly or indirectly depend on the changed files. Sets as large as 1.6 million targets were seen. [24]
- TAP does not run all affected targets per change. It bundles commits into milestones. "A milestone is typically cut every 45 minutes during peak development time." Milestones as large as 4.2 million tests were seen, and delays of up to 9 hours. [24]
- Of 5.5 million affected tests analysed in one period, "only 63K ever failed"; 1.23% of test executions found a breakage. The paper reports 99:1 passed to failed targets per change and 43% of targets left in the AFFECTED state on average per change. [24]
- Meta trains a gradient-boosted classifier on test outcomes of the past three months and retrains weekly. Inputs include file change history, historical failure rates of the target, file extensions, project name, number of tests, and minimal build-graph distance between a touched file and the target. [25]
- Stated results: the strategy "selects fewer than a third of the tests that would be selected on the basis of build dependencies", halves infrastructure cost, and targets test recall above 0.95 and change recall above 0.999 (abstract: over 95% of individual test failures and over 99.9% of faulty changes). The figures come from a held-out week of data. [25][26]
- Backstop in the paper: "Once every few hours, all tests are exercised on the most recent version of master branch," and any faulty change that reaches master "will be detected in the stabilization stage". [25]
- Stated limit: "It may fail to select tests that would detect regressions." [25]
- Meta's post says it catches "more than 99.9 percent of all regressions before they are visible to other engineers" in trunk and runs "just a third of all tests that transitively depend on modified code". [27]

### Microsoft Test Impact Analysis (Azure Pipelines, doc updated 2026)

- The doc describes a map from each test method to its dependencies at file level, generated for managed code. [28] The Fowler article says the map is kept in TFS/SQL Server. [29]
- Fallback: for changes TIA cannot reason about, such as an HTML or CSS file, or an unknown file type, "it falls back to running all tests". [28]
- Backstop: "TIA can be conditioned to run all tests at a configured periodicity. Setting this option is recommended". The doc also suggests a check: run impacted tests, then all tests, and compare failures. [28]
- Not supported: .NET Core, data-driven tests, multi-machine topology. Other languages need a user-written dependency map. [28]

### Datadog Test Impact Analysis (pytest and vitest supported)

- Input: per-test coverage. It matches coverage against the files changed in a commit. [30]
- Cannot see: "changes in library dependencies, compiler options, external services, or data files used by data-driven tests". Impacted tests may be skipped in these cases. [30]
- Always-run rules: tracked files such as Dockerfiles, Makefiles and dependency files run all tests; tests can be marked unskippable; `ITR:NoSkip` in a commit message runs all tests. The default branch is excluded automatically so "all of your tests run prior to reaching production". Commits that change more than 5,000 files are not analysed, and tests that cover more than 16,000 files are never skipped. [30]
- Python: `pytest --ddtrace`, needs the `coverage` package, "Incompatible with `pytest-cov`". Coverage data is incomplete when tests are skipped. pytest-xdist and plugins that reorder tests can cause race conditions. [31]
- JavaScript: skips whole test files, not single tests. Vitest needs 1.6.0 or later and does not support browser mode, watch mode or typecheck-only runs. [32]

### Develocity Predictive Test Selection (Gradle, Maven)

- JVM only: Gradle 5.4+ and Maven Surefire/Failsafe 2.22.2+, tests on the JUnit Platform. Not usable for pytest or vitest. [33]
- A model trained on the project's own Build Scan data. It always selects new, changed, failed and flaky tests. "Predictive Test Selection trades testing comprehensiveness for faster feedback." It needs at least 14 days of change history. [33]
- The docs say to use the default mode early (local, pull request) and the `REMAINING_TESTS` mode post-merge, nightly or pre-release, so every test eventually runs. It falls back to all tests when the server is unreachable. [33]

### Launchable / CloudBees

- A model per workspace predicts "which tests are most likely to fail in the shortest amount of testing time". It uses test history, the link between changed files and failed tests, file and test path similarity, and change size and file types. It ranks all tests and cuts the ranked list to a time or confidence target. The page does not say whether to run the full suite elsewhere. [34]
- pytest subsetting works at test-case level from `pytest --collect-only -q` output. (search summary only) [35]

### Shopify (production use, Ruby; 2020)

- Method: run each test while logging method calls and map each file to the tests that touch it. A change selects tests by lookup. The map is built asynchronously, so tests added or changed on the branch also run. [36]
- Misses: "For changes to files that haven't been traced, we run every single test." Metaprogramming hides call paths. "sometimes failing tests won't get selected and get merged to main." [36]
- Backstop: the full suite runs on every deploy, asynchronously. "Pull requests can get merged before the full test suite completes." Failing tests found there are disabled automatically and the code owners are told. Developers ask for the full suite on under 2% of pull requests. [36]
- Numbers: over 150,000 tests; failure recall 99.94% (five failing tests reached main across 8,360 merged commits in two months); about 60% of tests selected overall; about 25% compute saved. [36]
- In 2021, builds that did not select the full suite rose from 45% to over 60%. [37]

### GitLab (production use, Ruby and JavaScript)

- Before approval, a merge request pipeline runs a predictive set of RSpec and Jest tests chosen with the `test_file_finder` gem, Crystalball dynamic mappings and a static `tests.yml` map. After approval it runs the full set. [38]
- An `rspec fail-fast` job runs the tests that cover the change and cancels the pipeline on failure. It does nothing when more than 10 test files relate to the change. [38]
- A merge train pipeline runs no full test pipeline. A `pre-merge-checks` job requires the latest pipeline to be a full (`tier-3`) one, created at most 16 hours earlier (72 hours for stable branches). The full set also runs when the `pipeline:run-all-rspec` label is set or a CI config file changes. [38]
- Crystalball's README says it "implements Regression Test Selection mechanism originally published by Aaron Patterson". It gives no limits. [39]

## What runs before a change lands and what runs after

### Google (TAP, presubmit and post-submit)

- The book states the rule for what goes before submit: "Our general rule of thumb is: only fast, reliable ones." It adds: "You can accept some loss of coverage on presubmit, but that means you need to catch any issues that slip by on post-submit and accept some number of rollbacks." [40]
- Post-submit may be slower and less stable: "On post-submit, you can accept longer times and some instability, as long as you have proper mechanisms to deal with it." [40]
- Presubmit pass rate: "a change that passes the presubmit has a very high likelihood (95%+) of passing the rest of the tests." [40]
- The book gives the average wait to submit as about 11 minutes, often run in the background. TAP handles more than 50,000 unique changes and more than four billion test cases a day. (book published 2020) [40]
- TAP cannot test every change. It bundles related changes, which "reduces the total number of unique tests to be run" and "can obscure which change in the batch caused a test to break." [40]
- A 2017 paper gives the same constraint: "we are unable to regression test each code change individually, resulting in increased lag time between code check-ins and test result feedback to developers." [24]
- The 2017 paper: TAP cuts a milestone about every 45 minutes at peak. Milestones were as large as 4.2 million tests. The authors saw delays of up to 9 hours. On an average day TAP ran more than 13,000 projects, 800,000 builds and 150 million test runs, with about one commit a second. [24]
- The same paper reports that TAP once tried to test each change and found compute grew quadratically with commit rate times test pool size. [24]
- The 2017 paper's own measurements: of 5.5 million affected tests it analysed, only 63,000 ever failed. [24]
- The paper names four quality stages at Google: code review, presubmit, global presubmit and post-submit. [24]
- When post-submit goes red, the book says the change must be fixed quickly "to prevent blocking other engineers." Each team has a Build Cop whose job is "keeping all the tests passing in their particular project, regardless of who breaks them." The Build Cop drops other work to fix the build. [40]
- Rollback: "TAP has recently been upgraded to automatically roll back changes when it has high confidence that they are the culprit." The book calls rollback "the fastest and safest route to fix a build." [40]
- Culprit finding: "TAP automatically splits a failing batch up into individual changes and reruns the tests against each change in isolation." Engineers can also use tools that binary-search a batch. The book says this "can sometimes take a while to converge." [40]
- Release: the continuous build keeps two versions of head. "True head" is the latest committed change. "Green head" is "the latest change the CB has verified." Most teams cut release candidates at green head. Release automation may cut from true head for emergencies and run a minimal test set. [40]
- The book says Google discourages committing new work on top of known failing tests. [40]

### Chromium

- The commit queue (CQ) has a dry run (CQ+1: runs tests, posts results, does nothing more) and a full run (CQ+2: same tests, submits if no new regressions). A "Mega CQ" runs a much larger set for risky changes and is slower. [41]
- Some tests run only on the CI builders after landing, because they are "too slow or too expensive" for the CQ or capacity is limited. A footer, `Include-Ci-Only-Tests`, forces them to run before submit. [41]
- A failing test counts against a change only if it fails with the patch and on retry but passes without the patch. [41]
- The CQ page gives no measured CQ run time. It gives a target for new try builders: median cycle time under 40 minutes, 90th percentile about an hour. [41]
- Gardeners (formerly sheriffs) keep the tree open. Their priorities are: the tree is open, no new test failures, then repair of existing failures. [42]
- They can revert changes they know or suspect cause breakage. Clean reverts can use the Rubber Stamper bot; others need a +1 from another committer. "Gardeners will identify a culprit CL and revert it" when feasible; otherwise they assign bugs to owners. [42]
- When the tree is closed the CQ does not submit, but reverts and fixes can land with the `No-Tree-Checks: true` footer. On-call gardeners appear on the Main Console and are reachable in the #gardening Slack channel. [42]
- LUCI Bisection (formerly GoFindit) is "the culprit finding service for compile and test failures for Chrome Browser." The README says nothing about auto-revert or notification. [43]
- A config file for LUCI Bisection sets limits on creating reverts (10 a day) and submitting reverts (4 a day) (search summary only; one commit of the config, may have changed). [44]
- In 2019 Uber's paper described Chromium's CQ as a two-step process: a pre-commit compile, then a batch picked "every few hours" for a test suite taking "around four hours"; on failure "the entire batch gets rejected" and sheriffs attribute the failure. That is Uber's description from 2019, not the current CQ page. [45]

### Firefox

- Firefox has the `autoland` integration tree. Sheriffs review failures in tier 1 and 2 tasks on sheriffed trees (autoland, mozilla-central, beta, release, ESR). For each failure they decide whether it is a regression or an intermittent. [46]
- Intermittents are annotated in Treeherder under a "Single Tracking Bug", which tracks failures per test file. Sheriffs "needinfo triage owner if enough failures occur"; the page gives 30 failures a week as the current threshold. [46]
- For a regression: "Sheriffs close the tree while they identify and back out the offending patch." The author then fixes the issue and lands again. The sheriff comments on the bug with failure details. [47]
- Closure categories include test failures, build failures, waiting for coverage (too many test jobs pending after a batch of landings; the most frequent and usually short), infrastructure, merges, planned and other. [47]
- In 2017 Mozilla wrote that on autoland, problem changesets are backed out "immediately", with no wait for a follow-up fix. On the older mozilla-inbound, sheriffs waited "within a short timeframe like 5 minutes" for the developer. The post gives no backout rate. [48]
- Backouts happen mostly for bustage, test failures from a specific change, community-reported issues such as startup crashes, performance or memory regressions, and merge-blocking issues. [48]
- Merges from autoland to mozilla-central: sheriffs merge "a few times a day" and an older guide says to choose a changeset with a green PGO run and no backouts after it (search summary only; the wiki pages could not be fetched). [49]

### LLVM

- The LLVM buildbots track commits on main and release branches after merge. The policy says it is "okay to break the build occasionally" and that pull requests should "build and pass premerge checks." [50]
- The committer must address problems their change causes on "all stable LLVM buildbots." Buildbots email when a batch of commits including yours causes a failure; the page notes the email is usually not caused by your change, because changes are batched. [50]
- Revert policy: "it is normal and healthy to have patches reverted." The policy prefers "revert to green" over fixing forward. Revert on serious problems, on a buildbot break that cannot be fixed quickly, on a reproducing test case, on substantial post-commit review feedback, or when another contributor asks. [50]
- Others may revert as a courtesy if the author would revert under these rules. A recent change can be reverted without prior discussion; an old one generally should not be. The revert message must explain why and share a reproducer where possible. [50]
- Release branches: land the change in main first, then backport. [50]

### Rust

- Pull-request CI is a subset (lints, a few test jobs) and takes about 40 minutes. The full suite runs only on the merge commit, after approval, on the `automation/bors/auto` branch, and takes several hours (the page also cites about 2 hours). The page states that a PR must reach the front of the bors queue before the full suite runs, and that merges are serialized, with a maximum of around 10 PRs a day. (page undated) [51]
- The page describes no post-merge or nightly test run for each PR. Its only per-PR testing is before merge, on the merge commit. [51]
- If an auto build fails, the failure is recorded and the PR must be re-approved. [51]
- Tool (submodule) failures are tracked in "toolstate" and do not block merges, but are forbidden about a week before a release. [51]
- Target tier policy: tier 1 targets must build and pass all tests in CI and "will reject patches that fail to build or pass the testsuite." Tier 2 targets must build; tests "may or may not pass." Target maintainers "should regularly run the testsuite" and fix failures in a reasonably timely fashion. [52]
- A tier 2 target may be demoted or removed when it no longer meets the requirements; teams may temporarily disable a target in nightly with notice to the maintainers. [52]

### Go

- Go separates pre-submit "TryBots" from the post-submit dashboard. "Voting Commit-Queue+1 asks CQ to run the CL on the TryBots." The primary post-submit dashboard is at ci.chromium.org/p/golang. [53]
- Low-capacity builders run only post-submit: "low-capacity builders only run code that's already been reviewed & submitted (post-submit testing)." "We only enable pre-submit testing for builders run by the Go team that have a lot of hardware available." The page says nothing on failure handling or notification. [54]
- A Go issue argues that a platform whose breakage would block a release should have its builder run on every CL (search summary only). [55]
- `watchflakes` triages apparent flakes from the build.golang.org dashboards. It posts each flake as a comment on a GitHub issue in the Test Flakes project, matched by a pattern in the issue text. If no issue matches, it creates a new issue labelled NeedsInvestigation, and a person must review it. If a failure matches a closed issue, it reopens that issue. It considers only failures that are not on a completely failing builder and not part of a broad run of failing commits. Each run reviews the past 60 days of failures. [56]
- The Go release-cycle page says release blockers "should usually be tracked as release blockers and worked on urgently" and names the Go Release Team for freeze exceptions. It does not mention builders needing to be green. [57]

### Kubernetes

- Prow defines three job types: presubmits run on pull requests; postsubmits run on push events; periodics run on an interval or cron schedule. [58]
- Release-blocking jobs "should block that release if they do not have at least three successive "green" runs" at go/no-go time. Criteria include running at least every 3 hours, a 75% pass rate over a week, and an owning SIG with an alert email configured. [59]
- The rule is "jobs red, do not release," with occasional authorised exceptions after investigation. A failing blocking job needs an issue showing that someone from the owning SIG is working on it, to be acknowledged and resolved within about a week. [59]
- Release-informing jobs are slower, flakier or less frequent. They need not be green before a release, but "unexplained failures that are not flakes should be considered reason to block the release." [59]
- The Release Signal handbook: "The appropriate response to a failing or flaking job on a blocking or informing dashboard is to open an issue." The issue gets a priority label, a `kind/flake` or `kind/failing-test` label, the milestone and an owner. Release Signal tags the SIG, pings contributors and posts in #release-ci-signal and in the SIG's channel. "Failing 'Blocking' jobs always block the release." [60]
- Bug triage and CI signal were merged into one team, "Release Signal", from the 1.30 cycle (search summary only). [61]

### CPython

- After a push, all corresponding buildbots schedule a build "as soon as possible." Reference-leak builds run periodically and can take several hours. [62]
- "It is the responsibility of core team members to check the automatic build results" after they push. A bot may comment on a merged PR when a stable worker fails but does not catch every failure. [62]
- Core team members must "fix or revert any issue they introduce on the stable buildbots, as soon as possible." The page gives no fixed deadline. [62]
- Release: "all tier 1 and 2 stable builders must be free of persistent failures when the release is cut." Stable builders "are taken into account when making a new release." [62]

### PyTorch

- Workflows: `pull` and `lint` run on every PR and on every commit on main. `trunk` is added automatically when `@pytorchbot merge` is used, and runs on every commit on main. `periodic` and `slow` run every 4 hours on main (periodic holds expensive jobs such as multi-GPU). Nightly binaries run on a nightly branch. The full serial test suite takes over 24 hours, so tests are sharded. (page undated) [63]
- A `viable/strict` branch holds the latest main commit where the blocking set passes. The blocking set is drawn from the trunk, pull, lint and docs-build workflows. It "should closely track main." Three jobs in the set cannot be marked unstable. [64]
- The CI wiki page and the dev-discuss page do not describe trunk-failure handling or on-call. A search summary says `@pytorchbot revert` exists and that a SEV process exists for incidents that break trunk health; neither was fetched. [65]

### Other first-party facts on the post-submit run

- Uber's 2019 paper says that on a red mainline "build sheriffs and engineers need to get involved in order to cherry-pick a set of patches for roll backs," and describes post-submit as the system's tests on all affected dependencies after each commit, finding the patch, and rollback. [45]
- The Uber paper gives a case: hundreds of changes were committed in minutes after passing tests individually; together they caused a performance regression; engineers "spent several hours bisecting the mainline," and the mainline was blocked while they looked. [45]
- GitHub (2020) moved two long integration jobs out of what a merge requires. A failure there opens an issue and tells the author and the code owners, who have 72 hours to fix or revert. After that, deployments stop. CI time fell from 45 to 15 minutes. [66]

## Retiring tests

No source was found where a company or project deletes tests because a mutation run or a coverage run shows them redundant. Mutation testing at Google and Meta is used to add tests, at code review, on changed lines. The rules for deleting a test in the sources are about obsolete, brittle or flaky tests and rest on a person's judgement. Test selection, which skips tests for one change, is the practice at Google and Meta that cuts test time without deleting tests.

### Google: mutation testing at code review

- The 2018 paper describes a "diff-based probabilistic approach to mutation analysis" that cuts mutants by omitting lines with no statement coverage and lines judged uninteresting ("arid lines"). It runs as part of mandatory code review. The paper says it is used by 6,000 engineers on all code changes they author or review and processes about 30% of all diffs that have statement coverage. [67]
- Selection in the 2018 system: at most one mutant per line, the operator picked at random from the applicable ones; only lines changed by the diff, covered, and not arid are mutated. Operators: AOR, LCR, ROR, SBR, UOI. [67]
- Reported result in 2018: over 70,000 diffs, 1.1 million mutants tested, 150,000 findings surfaced; developers rated the surfaced results useful in 20% of cases at the start and 80% after the feedback loop. [67]
- The 2021 paper ("Practical Mutation Testing at Scale") states the reason for not running over the whole code base: the company has a two-billion-line code base and over 500 million daily test executions, and traditional mutation testing could not be used. It mutates only code changed in a review. [68]
- Caps and suppression in 2021: one mutant per line; reported mutants capped at "at most 7 times the number of total files in the changelist"; random pick among surviving mutants; arid nodes (more than 100 expert rules) never get a mutant. Median mutants per changelist: 820 without suppression, 77 with one per line, 7 with arid suppression and one per line. [68]
- Unproductive mutants: before the feedback loop, developers classified 85% of reported mutants as unproductive. An unproductive mutant is "either trivially equivalent to the original program or it is detectable, but adding a test for it would not improve the test suite". Productive mutants rose from 15% to 89%. Each surfaced mutant has "Please fix" and "Not useful" links; those clicks are the productivity signal. [68]
- Scale in 2021: over 24,000 developers, over 1,000 projects, 776,740 changelists, 16,935,148 mutants generated, 2,110,489 surfaced, 66,798 with explicit feedback. Of all generated mutants, 87.5% are killed by the initial test suite. [68]
- Redundancy of mutants: "more than 90% of all lines have a mutant majority fate of 100%" (all mutants on a line are killed, or none are). The authors use this to justify one mutant per line. [69]
- What it is used for: to guide writing new tests. In an analysis of 14,730,562 mutants from 662,584 code changes, developers who saw mutants wrote more tests (rank correlation 0.9 between exposure and changed test hunks, against -0.24 for line coverage only). The authors write that it is "not a fully randomized controlled experiment". [69]
- Link to real faults at Google: for 1043 of 1502 high-priority bug fixes (70%), a live mutant coupled to the fault would have been reported on the bug-introducing change; 459 (30%) had none. [69]
- Nothing in these three sources uses mutation results to decide that a test can be removed. [67][68][69]

### Meta: mutation testing

- Beller et al. (arXiv 2020, revised 2021), a study at Facebook: "Mutation Monkey" took 100 random diffs a day touching the Android platform, applied learned mutation patterns (Defects4J, production crashes, test failures) to changed lines, and submitted mutants outside peak hours. Over two months it made over 15,000 mutants; more than half survived the test suite of unit, integration and system tests (survival around 60–70% per learned operator, against the 15% for generic operators at Google, as the paper cites). [70]
- Per-mutant tests: each mutant was wrapped with logging that records which tests ran the mutated code (2,060 unique tests, 3,586,793 visits). [70]
- Developer study: 26 responded; 22 (84.6%) agreed the mutant exposed a lack of testing; 16 (61.5%) found it helpful; the paper gives both 12 (46.2%) and 11 (42.3%) as the number who would add a test. The largest inhibitor was knowledge outside the code, such as planned deprecation. [70]
- Equivalent mutants: the paper says the learned patterns are "largely non-equivalent by construction". [70]
- Meta, 2025 (ACH, test generation): mutants are used to generate tests for faults no existing test kills, not to remove tests. It generated 9,095 mutants on 10,795 Kotlin classes; engineers accepted 73% of the generated tests. An LLM agent that decides whether a mutant is equivalent had precision 0.79 and recall 0.47, rising to 0.95 and 0.96 with simple preprocessing. 25% of the mutants were trivially syntactically equivalent, against 10–15% the paper cites for rule-based approaches. [71]

### Test suite minimisation: what is lost

- Definition and the older results (Yoo and Harman survey; the copy read here is a 2007 preprint, the journal version is dated 2012): Wong, Horgan, London and Mathur studied ten Unix programs with random test suites and seeded faults; fault detection fell 0% to 1.45% on average for suites of 50–95% block coverage, with size reductions of 1.19% to 44.23%. Rothermel et al. on the Siemens programs reported that "the reduction in fault detection effectiveness was over 50% for more than half of 1,000 test suites considered, with some cases reaching 100%". The survey calls the two results contradictory. [72]
- Shi et al., FSE 2014, 18 projects, 261,235 tests, 3,590 commits: reduction by statement coverage cut suite size by 62.9% on average and lost up to 20.5% of killed mutants. Reduction that keeps every mutant killed by the original suite lost none of those mutants and was 11.9 percentage points larger than the coverage-based one. The paper notes earlier studies found losses of around 40–50% (Rothermel and others) and low losses (Wong and others). It also proposes metrics for how the reduced suite behaves on later versions; the abstract says "the quality of reduced test suites can change after the version where the reduction is performed". [73]
- Same paper: random reduction of the same size lost up to 55.7% of killed mutants. [73]
- Shi et al., FSE 2015, 4,793 commits from 17 projects: "test-suite reduction can have a high loss in fault-detection capability with respect to the changes, whereas a (safe) regression test selection has no loss". [74]
- Shi et al., ISSTA 2018, 1478 failed builds from 32 GitHub projects: Failed-Build Detection Loss (share of failed builds where the reduced suite misses a fault the full suite caught) was up to 52.2%, "higher than suggested by traditional TSR metrics", and "traditional TSR metrics are not good predictors of FBDL". [75]
- Bhatta, Kendemah and Jha, MSR 2025, 24,431 manually confirmed deleted tests from seven Java projects: 91.4% of deleted tests were obsolete (production code deleted), 7% redundant (passing), 1.6% failing. Deleting 20% of the redundant tests reduced code coverage or mutation score. A reduction technique found up to 54% of the redundant tests. [76]
- Google, Yoo, Nilsson and Harman: multi-objective regression test optimisation on 28 code submissions cut testing time by 33%–82% while keeping fault detection; it reduced time to first fault in 86% of cases when fault history was an input, and failed to find fault-revealing subsets when no history was available. The paper says the goal "was not to reduce the number of tests to execute: the continuous build and integration system will ensure that all relevant tests are eventually executed". [77]
- Google test history (Memon et al., 2017): of 5,562,881 test targets, 91.3% passed at least once and never failed in their history; 2.07% (115,160) both passed and failed, of which 46,694 were flakes. [24]
- Meta predictive test selection (2018): a model trained on historical outcomes halves the cost of change-based testing while "over 95% of individual test failures and over 99.9% of faulty changes are still reported". Tests are skipped per change, not deleted. [25]

### Coverage and mutants as stand-ins for real faults

- Inozemtseva and Holmes, ICSE 2014: 31,000 test suites over five Java systems up to 724,000 lines; mutation testing measured effectiveness. "We found that there is a low to moderate correlation between coverage and effectiveness when the number of test cases in the suite is controlled for"; stronger coverage criteria gave no more information; coverage "should not be used as a quality target". [78]
- Just et al., FSE 2014: 357 real faults in 5 programs (321,000 lines). Result: "a statistically significant correlation between mutant detection and real fault detection, independently of code coverage". Coupling of real faults to mutants: 73% coupled, 10% would need new or stronger operators, 17% not coupled to any mutant. [79]
- Papadakis et al., ICSE 2018 (search summary only): the correlation between mutation score and real fault detection is weak once suite size is controlled; suites ranked high by mutation score still detect more real faults than random suites of the same size (CoreBench and Defects4J). [80]

### Equivalent mutants

- The survey by Papadakis et al. says detecting equivalent mutants is a "well-known undecidable problem", so only heuristics are possible. Trivial Compiler Equivalence (comparing compiled object code of mutant and original) identifies "at least 30%" of equivalent mutants; applied to duplicate mutants it finds on average 21% (C) and 5.4% (Java). [81]
- The same survey: redundant mutants can bias experimental results by "approximately 60% for arbitrary experiments"; disjoint mutants were about 9% of all mutants in one study, minimal mutants 1.2% and 4% in two others. [81]
- Google: rule-based heuristics catch some categories (for example Java `size() <= 0` checks and removal of memoisation caches); the paper calls equivalent mutants "a plague in mutation testing" that "cannot generally be detected automatically". Suppression in arid nodes handles unproductive mutants (log statements and similar). [68]
- Meta 2025: LLM equivalence agent figures above. [71]
- SQLite, branch-instruction mutation: "SQLite contains many branch instructions that help the code run faster without changing the output. Such branches generate false-positives during mutation testing." The project marks them with `/*OPTIMIZATION-IF-TRUE*/` and `/*OPTIMIZATION-IF-FALSE*/` comments so the script skips them. [82]
- Stryker excludes compile errors and runtime errors from the score; it counts killed and timeout as detected, survived and no-coverage as undetected; score = detected / (detected + undetected). [83]

### Tools: cost and per-test results

- Stryker (JS/TS): `coverageAnalysis` defaults to `perTest`: "Only the tests that cover a specific mutant are executed for each mutant." Other values: `all` (mutants with no coverage are reported NoCoverage and not tested) and `off` (all tests run for each mutant). Incremental mode stores results in a file to speed the next run. Timeout is `netTime * timeoutFactor + timeoutMS + overheadMs`, with `timeoutMS` default 5000 and a note to raise it on a busy machine. [84]
- Stryker report format: each mutant result can carry `killedBy` ("The test ids that killed this mutant"), `coveredBy`, and `testsCompleted`. The schema says "It is a best practice to bail on first failing test, in which case you can fill this array with that one test." [85]
- Stryker Vitest runner: `perTest` coverage analysis is always on, `vitest.related` defaults to true (only tests related to the mutated files run), the runner uses one worker per Stryker process and bails on first failure unless `disableBail` is set. Browser Mode is not supported. [86]
- PIT: `fullMutationMatrix` (default false) "causes pitest to continue processing after a test fails" and records additional failing tests in XML output; the docs say it is only partly supported and "added mainly for the research community". `timeoutFactor` default 1.25, `timeoutConstant` default 4000 ms; `withHistory` speeds repeat runs. [87]
- mutmut (Python): on Python 3.12+ a stats run records with `sys.monitoring` which tests run each mutated function; a mutant gets only tests that ran its statement. By default it stops at the first failing test (`pytest -x`) and records no list of killers; with `record_all_killers=true` it runs every covering test and writes the failing ones to `mutants/killers/`; the docs say killed mutants then take longer. `type_check_command` (mypy or pyrefly) filters mutants that do not type-check. The docs say "Incidentally tested functions lead to slow mutation testing." [88]
- Cosmic Ray (Python): runs the test suite for each change; keeps a session database of work and results so a run can stop and resume; a test that exceeds the `timeout` is killed and the mutant marked incompetent; the docs recommend configuring the runner "to exit as soon as a failing test case is found". Whether per-test detail is stored beyond the outcome is not stated in the pages read. [89]

### Practice: rules for removing or disabling tests

- Software Engineering at Google (2020), unit-testing chapter: tests that engineers cannot fix "end up getting deleted"; "removing such tests introduce a hole in test coverage, but it also indicates that the test has been providing zero value for perhaps the entire period it has existed". The chapter says the ideal test never changes unless requirements change, and that tests which need changes in a refactoring suggest the refactoring changed behaviour or the test is at the wrong level. No numeric rule. [90]
- pytest documentation, "Flaky tests": "If the functionality is covered by other tests, perhaps the test can be removed. If not, perhaps it can be rewritten at a lower level." It lists `xfail(strict=False)` as "like a manual quarantine, and is rather dangerous to use permanently". No proof procedure. [91]
- Kubernetes contributor guide: a quarantined merge-blocking test needs an issue; "The expectation is for the owning SIG to resolve the flakes and reintroduce the test, or determine the tested functionality is covered via another method and delete the test in question." [92]
- Chromium Chronicle, episode 2 (2019): "Flaky tests ... get disabled over time. Disabled tests mean diminishing test coverage." Owners of directories fix their flaky tests; for an old flaky test, "try to simply re-enable" it. [93]
- PyTorch CI wiki: a test is disabled by opening an issue titled "DISABLED test_name (test.ClassName)" until the issue closes; "you should never disable a test if you're not sure what you're doing"; write permission needed; the list is in `disabled-tests.json`. The page does not give a rule for deleting. [63]
- Uber's test system (overhaul post) has states new, stable, unstable, disabled, deleted; admins can disable, enable or delete tests; the post gives no rule for deletion. [94]
- SQLite: tests are only added ("thousands and thousands of new tests"); about 590 times as much test code as library code (92053.1 KSLOC against 155.8 KSLOC). Mutation of branch instructions is used to find tests that do not constrain a branch, and the page says a branch that makes no difference suggests code that "can be removed" or a missing test. The page describes no removal of tests. [82]
- Spotify (2019): "End to end tests are flaky by nature. Write fewer of them. Instead of having 500 end to end tests for your organization, have 5." No procedure given. [95]

## Runs that fail with no cause in the change

### Causes and their shares

- Luo et al., FSE 2014: 201 commits fixing flaky tests in 51 Apache projects; 161 classified. Async Wait 74 (45%), Concurrency 32 (20%), Test Order Dependency 19 (12%), Resource Leak 11, Network 10, Time 5, IO 4, Randomness 4, Floating Point 3, Unordered Collections 1, hard to classify 40. 78% of flaky tests were flaky the first time written; 96% did not depend on the platform; 74% of order-dependency flakes were fixed by cleaning shared state; 54% of async-wait flakes were fixed with `waitFor`. [96]
- Gruber et al., ICST 2021, Python: 22,352 PyPI projects, 876,186 test cases, 7,571 flaky tests. Order dependency 59%, test infrastructure 28%, the rest (13%) mostly network and randomness. About 170 reruns are needed to be 95% confident a passing test is not flaky. (abstract only) [97]
- Silva et al., 2023: 52 projects (Java, JavaScript, Python), 27 resource configurations; 46.5% of flaky tests in the dataset are resource-affected, meaning they fail under limited CPU or memory. Reducing resources found more flaky failures. (abstract only) [98]
- Google 2017 (Listfield): about 4.2 million tests, about 63 thousand had a flaky run in a week (under 2%). Flaky in a week: 0.5% of small tests, 1.6% of medium, 14% of large. Correlation of flakiness with test binary size r² 0.82 and with RAM use r² 0.76. Share of tests flaky by tool: Java WebDriver 10.45%, Python WebDriver 18.72%, an internal integration tool 14.94%, Android emulator 25.46%, against 1.65% for all tests. [99]
- Google 2016 (Micco): causes named are "concurrency, relying on non-deterministic or undefined behaviors, flaky third party code, infrastructure problems". [100]
- Meta 2018: sources named are random number generators, assumptions about timing of asynchronous operations, races in test code, reliance on production services, and tests poisoning the environment. [25]
- Dropbox 2019: three classes: non-hermetic tests (for example failing on a new UTC day), flaky tests (random numbers, thread scheduling, timeouts, concurrency), and infrastructure flakiness (most often "a test timing out on a poorly performing host"). [101]
- Software Engineering at Google: "tests that rely on sleeps and timeouts will all start failing when the fleet running those tests becomes overloaded, which spirals because those tests need to be rerun more often, increasing the load further." [102]

### Share of failures that are flakes, and the effect of measures

- Google 2016: about 1.5% of all test runs report a flaky result; almost 16% of tests have some flakiness; "about 84% of the transitions we observe from pass to fail involve a flaky test". The insertion rate of new flaky tests was about the same as the fix rate. [100]
- Software Engineering at Google: flake rate "hovers around 0.15%"; "as you approach 1% flakiness, the tests begin to lose value". [103]
- Meta 2018: in test runs used for training, the number of flaked test targets was about four times the number of failed ones (flake = failed on some attempts, passed on another, up to ten attempts). Meta says it does not "believe eradicating test flakiness entirely is economically viable". [25]
- Meta 2020: for unit tests the flakiness score is "well below 1 percent"; for some end-to-end frameworks it "reaches 10 percent". [104]
- GitHub (monolith, year not shown on the fetched page): 1 in 11 commits (about 9%) had a red build from a flaky test; six weeks after a flake-management system it was less than 1 in 200, an 18x drop. About a quarter of tests had failed flaky on three or more branches in two years; only 0.4% of flaky tests failed 100 times or more. [105]
- Slack (mobile, 2022): main-branch pass rate about 20%; 57% of builds failed from test jobs (flaky and failing tests). After automatic suppression, test job failures went from 56.76% to 3.85% and main branch stability from 19.82% to 96% (July 2020 to February 2021). Manual triage took about 28 minutes per failure. [106]
- Spotify (2019): a table showing which tests are flaky reduced flakiness "from 6% to 4% in two months" with nothing else changed. [95]
- Uber (Java): after the disabler and fixes, the post says the number of flaky tests fell by around 85%. Uber (second post): about 1,000 flaky tests of 600K in the Go monorepo and 1K of 350K in Java. [107][94]
- Chromium OS policy page: an illustrative calculation (the page says the numbers are made up): a build flake at 1 in 1,000 builds with 100 builds per commit-queue run means 90.47% of runs pass. [108]

### Retry on failure, and how a pass on retry is recorded

- Google: presubmit can rerun only failing tests, rerun automatically, or mark a test flaky so that it reports failure "only if it fails 3 times in a row". Google's own comment: this "reduces false positives, but encourages developers to ignore flakiness in their own tests". A flaky result is defined as passing and failing "with the same code". [100]
- GitHub: CI retries a failed test three ways: same process, same process with the clock shifted into the future, and a different host. A test that passes on retry is marked flaky and the build stays green. Together with the earlier same-tree-hash comparison, this identified 90% of flaky failures; the two earlier approaches alone found 25%. The retry type also estimates the cause: chance, time-based, or order-dependent. [105]
- Dropbox: rerun a failing test up to ten times; if results differ it is a flake ("We settled on ten retries after some experimentation"); an infrastructure timeout is rerun on a different host. [101]
- Meta: passing runs are not retried; a failure is retried once in the example, and "a failure is merely a hint to run the test again". A test whose flakiness score rises gets a ticket for its owner; one not fixed on time is marked flaky and made ineligible for change-based testing. [104]
- Kubernetes: "zero-flake" policy: "Test jobs must not automatically retry on test failures"; `ginkgo.flakeAttempts=2` removed for e2e tests as of 2019-12-13, confirmed as policy in 2023. [92]
- PyTorch CI: job reruns, step reruns, test-file reruns in a new subprocess (3 times, job fails if all 3 fail) and test reruns in a subprocess (3 times). [63]
- pytest-rerunfailures: `--reruns N`, `--reruns-delay`, per-test `@pytest.mark.flaky(reruns=5)`, `--only-rerun` and `--rerun-except` by exception pattern, `--rerun-exclude-path`; item `execution_count` is readable. The README pages read do not say how the terminal report labels a test that passed on rerun. [109]
- Vitest: `retry` default 0; from 4.1.0 it takes `count`, `delay` and a `condition` regular expression on the error message. The GitHub Actions reporter's job summary "highlights flaky tests that required retries". [110][111]
- Slack: results of a flaky run appear in the test XML as `flakyFailure`; the system disabled a test after a single failure regardless of reruns in its second version. [106]

### Quarantine and disabling

- Google: a tool monitors flakiness and, if too high, "automatically quarantines the test. Quarantining removes the test from the critical path and files a bug"; the post adds it "could easily mask a real race condition or some other bug". [100]
- Dropbox Athena: a test that fails more than once within a few hours in post-submit is "noisy" and ignored in pre-submit but kept in post-submit; a test that flaps across hosts on a previously passing commit is quarantined. Quarantines doubled and manual quarantine was no longer needed. [101]
- Slack: first version filtered results of flaky tests; rolled back because new tests with no history were treated as flaky and failing tests leaked into the main branch. Second version disables the test by pull request (rename in Swift, `@Ignore` in Kotlin) with a Jira ticket for the owning team; 693 Android and 492 iOS pull requests saved about 553 hours of triage. Developers had difficulty re-enabling tests later, so a third step re-runs suppressed tests in quarantine and re-enables them. [106]
- Uber: a test that fails once in the last X runs is "unstable"; stable again after N consecutive passes (Java: 100); Go flaky targets are excluded from CI and flaky cases skipped; tests marked "critical" run regardless. [107][94]
- Kubernetes: add `[Flaky]` to the test name (most CI jobs exclude it) or `[Feature:Foo]` to a set; an issue labeled `priority/critical-urgent`, `lifecycle/frozen`, `kind/flake` must exist. [92]
- PyTorch: issue titled `DISABLED test_name (...)`, tests skipped until the issue closes; a pull request that says "fixes #N" re-enables the test on CI. [63]
- ChromiumOS: revert first; if not possible, disable the test or mark it informational as a last resort. [108]
- pytest docs: `xfail(strict=False)` is "like a manual quarantine, and is rather dangerous to use permanently". [91]

### Run a test many times before it lands (deflake job)

- Spotify: Flakybot, run in a pull request, exercises the engineer's tests quickly and reports whether they are flaky before merge. No numbers given. [95]
- Dropbox: a suspected breakage commit is rerun ten times to separate a flake from a break. [101]
- Uber: a reproducer runs a test in five scenarios: alone, with its class, with its target, under port collision detection, and under increased load. [107]
- Chromium Chronicle: "Once the test is fixed, run it hundreds of times locally." [93]
- Luo et al.: 78% of flaky tests were flaky when first written, which the authors take to mean checking tests when they are added can find most. [96]
- Gruber et al.: about 170 reruns for 95% confidence in Python. [97]
- pytest docs list pytest-flakefinder (from Dropbox) among plugins. [91]

### Random order and shared state

- pytest-randomly: shuffles tests at module, class and function level; prints a base seed (`--randomly-seed=N` repeats it); resets `random.seed()` before each test from the base seed and test id. The README cites research that "dependent tests do exist in practice" and that random order finds them. [112]
- Vitest: `sequence.shuffle` (default false), with `--seed`; Vitest normally sorts by cache so long tests start early, and shuffling loses that speed gain. `isolate` default true. `pool` default `forks`; `threads` cannot use `process.chdir()`. [113][114]
- pytest docs: flakes under pytest-xdist can show test-order reliance; "Tests that modify global state typically cannot be run in parallel"; higher-level tests rely on more state. [91]
- Order-dependence shares: 12% of Luo's classified commits, 59% of flaky tests in Gruber's Python sample. [96][97]
- Slack separates "independent" flaky tests (fail alone) from those "due to systemic issues" (shared state or CI environment), the latter harder to find. [106]
- Spotify: reliance on test order is caused by global state; "reset the state between each test run". [95]

### Fake clocks, no sleeps, waiting on conditions

- Vitest: fake timers (`vi.useFakeTimers`, `vi.advanceTimersByTime`) so tests do not wait out timeouts; with fake timers on, `vi.waitFor` advances them. [115]
- Spotify: wait on predicates that poll application state, "not ... wait statements". [95]
- Kubernetes: "Do not expect actions to happen instantaneously or after a fixed delay"; "Prefer informers and wait loops"; do not use overly tight deadlines. [92]
- Chromium Chronicle: `RunLoop().RunUntilIdle()` before a UI check "is almost surely incorrect"; wait for the specific event. [93]
- Uber: a static checker (ForbidTimedWaitInTests) discourages bounded latch waits in tests; the example of 100 ms is called too short under CPU stress. [107]
- GitHub: time-shifted retry catches tests with a wrong assumption about time (for example 28 days in February). [105]
- Dropbox: a test that fails on a new UTC day is rerun on the latest stable commit to separate environment effects. [101]
- Luo et al.: Async Wait is 45% of classified flaky-test commits; 34% of Async Wait tests use "a simple method call with time delays to enforce orderings". [96]

### Isolating shared resources; fewer workers; running timing-sensitive tests alone

- pytest-xdist `--dist` modes: `load` (default), `loadscope`, `loadfile` (all tests in a file on one worker), `loadgroup` (tests with the same `xdist_group` name on one worker; tests without the mark are distributed normally). `--maxprocesses` caps the worker count set by `-n`. [116]
- Vitest: `maxWorkers` (default all available parallelism minus one); `fileParallelism: false` runs files one at a time and sets `maxWorkers` to 1; the parallelism guide gives a shared database that cannot handle concurrent access as a case for turning it off. Within a file, tests run sequentially unless marked `concurrent`. [114][117]
- pytest-timeout: stops tests that run too long; the README warns it is "not designed for precise timings or performance regressions"; two methods, `signal` (SIGALRM) and `thread`; a timeout in a fixture finaliser under the `signal` method can leave later finalisers unrun. [118]
- Dropbox: tests run in containers with CPU and memory quotas and CPU and NUMA pinning; stragglers remain on a thousand-node cluster. [101]
- Uber: a reproducer scenario with increased load; a port claimer binds IPv4 and IPv6 to avoid port collisions (hard-coded port 6380 is the example). [107]
- Kubernetes: tests must function in parallel with other tests (specific resource names and namespaces) and in a resource-constrained environment. [92]
- Silva et al. (above): limiting CPU and memory in a test run exposed more flaky tests, so a run under load can be used to find them. (abstract only) [98]
- Stryker (mutation runs): `concurrency` defaults to cores minus one if there are more than four cores; `timeoutMS` is to be raised on a busy machine. [84]

## Merge queues and changes tested together

### GitHub merge queue (docs)

- Each queue entry is tested as a merge group built from "the latest base branch, plus all PRs ahead in the queue, plus the PR itself", on temporary branches named like `main/pr-2`. The `gh-readonly-queue/{base_branch}` prefix is used for pushes that third-party CI sees. [119]
- Settings: build concurrency 1 to 100 (the most `merge_group` runs dispatched at once); maximum pull requests to merge 1 to 100; minimum pull requests to merge 1 to 100; a wait time for reaching the minimum; a status check timeout. No defaults are stated for the wait time. [119]
- Merge limits do not combine builds. They apply to the merge into the base branch after one or more `merge_group` builds pass. [119]
- On failure: the failing PR is removed, and the queue rebuilds the temporary branches of the PRs behind it without it. Removal also happens on a CI timeout, on a user request, or on an unresolvable branch protection failure. [119]
- Option "Only merge non-failing pull requests": if off, a failing PR can join a group when the last PR in the group passes, because that build covers the combined changes. [119]
- Jumping the queue causes "a full rebuild of all in-progress pull requests," which can slow merges. [119]
- Checks: the PR must pass its required checks before it is queued. In the queue the required checks run against the group. Queue and PR checks are configured together in branch protection or rulesets. With Actions, the workflow must also trigger on `merge_group`, or "the merge will fail as the required status check will not be reported." [119][120]
- The page does not describe a way to require different checks for the PR and for the queue, and it does not use the words "semantic conflict." The queue's stated purpose is to merge pull requests "into a busy protected branch after required checks pass." [121]

### GitHub's own use (engineering post)

- GitHub's post (undated on the fetched page) says over 500 engineers merge about 2,500 PRs a month in the monorepo. After the change, "average wait time to ship a change" dropped by 33%. It gives no absolute times. [122]
- The earlier "trains" were limited to about 15 PRs and often derailed; developers "sometimes waited 8+ hours only to be removed." The queue "can safely ship 30 or more at once." [122]
- The post states a design goal: "the throughput of the overall system should be favored over fairness to an individual pull request." Conflicting PRs are detected and removed automatically. [122]
- The post does not say which checks run at PR time and which at queue time. [122]

### GitLab merge trains

- Each MR's pipeline runs on its changes combined with the target branch and all earlier MRs in the train. Pipelines for queued MRs run in parallel. The first MR's pipeline is the same as a merged results pipeline. [123]
- If an MR fails it leaves the train; later MRs get new pipelines without it. Default is 20 parallel pipelines per train; the minimum setting is 1. [123]
- The doc says two MRs "can each pass their own pipeline, but their combined changes can still conflict," and the target branch can break although every pipeline succeeded. The recovery is to rebase and add the MR to the train again. [123]
- "Merge immediately" skips the train; those changes are not verified against the other queued MRs. [123]
- The doc does not say whether jobs differ between the MR pipeline and the train pipeline. [123]

### Zuul (OpenStack)

- Zuul's dependent pipeline tests queued changes in parallel by "performing speculative execution of test jobs; it assumes that all jobs will succeed." Jobs for change C merge A, B and C first. [124]
- On failure, the failed change is dropped and "changes that were expecting it to succeed are re-tested without the failed change." [124]
- The stated goal: "A gating system should always test each change applied to the tip of the branch exactly as it is going to be merged." [124]
- The window starts at 20 changes, grows by one after each success and halves after each failure. The page gives no throughput or wait numbers and says "With some projects, it may take hours to test changes." [124]

### Uber SubmitQueue (EuroSys 2019 paper and 2025 follow-ups)

- Pre-submit testing "solely focuses on individual changes, and does not consider concurrent changes." Real conflicts, where each change passes alone but together they break, "can only be captured post-submit." Measured on Uber's Android and iOS monorepos over nine months: with two concurrent, potentially conflicting changes there is a 5% chance of a real conflict, and 40% with 16. [45]
- Staleness matters: changes one to ten hours older than head had a 10% to 20% chance of making the mainline red. [45]
- A queue of one at a time: with 1,000 changes a day at 30 minutes each, "the turnaround time of the last enqueued change will be over 20 days." [45]
- Batching: if the batch fails it is divided and retried; "as the batch size grows... the probability of failure... increases significantly," so turnaround cannot be guaranteed. [45]
- Zuul-style optimistic speculation: a failure aborts the builds that speculated on it. [45]
- SubmitQueue builds a speculation graph with a logistic-regression model, runs the likeliest builds in parallel, and uses a conflict analyser so independent changes commit in parallel. In the paper's simulation with 500 changes an hour and 500 workers, P50, P95 and P99 turnaround were about 1.2 times an oracle's. A single queue "yields the worst turnaround times": at 500 changes an hour, P50, P95 and P99 grew 80, 129 and 132 times the oracle's. [45]
- Uber's later blog and paper (2024 data): P95 wait times fell from 33.69 to 18.64 minutes (Go), 14.86 to 9.91 (iOS) and 25.36 to 17.33 (Android), after changes that avoid wasted builds. The ICSE 2025 abstract reports about 53% less CI resource use and about 37% lower P95 wait. Before, an estimated 40–65% of builds were ended early. [125][126]

### bors-ng and Rust's bors/homu

- bors-ng: `bors r+` runs the test suite and pushes to the base branch if it passes. Batching can be turned off per PR (`bors single on`); `max_batch_size` caps a batch. Two lists of required checks exist: `status` on the merge commit and `pr_status` on the PR commit at r+. A timeout runs from when the merge commit is created. The page says the public bors-ng instance is being phased out in favour of GitHub merge queues. It gives no defaults and does not describe bisecting a failed batch. [127]
- Rust bors: a PR with `r+` is queued after PR CI succeeds. The queue merges it with the latest base in `automation/bors/auto-merge`, pushes to `automation/bors/auto`, and fast-forwards the base if CI passes. One auto build runs at a time, so each PR is tested against the state it will merge into. The queue is processed every 30 seconds. [128]
- Rollups: a person bundles PRs marked `rollup=always/maybe/iffy` into one merge. Failed rollup: find the offending PR from the log analyser, `r-` it, close and recreate the rollup without it. The page gives no formal bisection method and no numbers on time saved; it notes current CI takes about 3 hours and says "the job of the PR queue is to _test_ PRs, not to land them." [129]
- When a rollup merges, bors can build each member separately ("unrolled builds") onto the rollup's parent for performance runs. [128]
- Rust PR checks differ from queue checks: the PR runs a 40-minute subset and the queue runs the full suite. [51]

### Kubernetes Tide

- Tide "runs batch tests and merges multiple PRs together whenever possible" and "ensures that PRs are tested against the most recent base branch commit before they are allowed to merge." Merge pools are per org/repo:branch. [130]
- Source code: a batch is considered only when more than one PR is in the pool and none is pending, and it is triggered only if the batch has more than one PR. The oldest PRs are chosen. A negative batch size limit disables batching; 0 means unlimited. [131][132]
- Single merges wait while a batch runs: "Do not merge PRs while waiting for a batch to complete. We don't want to invalidate the old batch result." Only one pending and one successful batch are considered at a time. [131]
- On batch failure the code has no step that splits the batch. If no new batch is triggered, the serial path can test a single PR. PRs that cannot be merged are excluded from batches at their current head SHA. [131]
- `PrioritizeExistingBatches` (default true): continuing an old batch "allows to re-use all existing test results", while a new batch needs new instances of all tests. [132]
- Required and optional contexts can be set per org, repo or branch; unknown contexts count as required unless `skip-unknown-contexts` is set. `sync_period` defaults to 1m. [133]

### Shopify (search summary only; the posts' relevant passages were not fetched)

- Early queue: after a production-incident freeze, more than 50 PRs could be waiting, and a queue that long could take hours to merge and deploy. Version two ran CI as soon as a PR entered the queue and removed failing PRs. Queued PRs are split into batches sized to the most PRs that can ship in one deploy. [134]
- Shopify's introductory post (fetched) says over 90% of PRs to the core application use Shipit with the merge queue; the queue is encouraged, not enforced; PRs that diverged too far from their merge base can be rejected. It gives no wait times or batch sizes and does not say what happens to other PRs when one fails. [135]

### Chromium CQ and Google TAP

- Chromium's CQ tests a patch on try builders. The page implies the default is to rebase onto the branch tip (the `Cq-No-Rebase` option checks out the patch ref "without rebasing it onto the target branch tip") but does not state it. Passing builds can be reused: for `main` the window is 1,300 commits. [41]
- TAP batches commits into milestones; the book says batching "can obscure which change in the batch caused a test to break" and that TAP splits a failing batch and reruns each change alone. [24][40]

## Limits on the time of a test or a suite

### Google test sizes and Bazel `size` / `timeout`

- Bazel `size` values and defaults: small = 20 MB RAM, 1 CPU, `short` timeout (1 minute); medium (default) = 100 MB, 1 CPU, `moderate` (5 minutes); large = 300 MB, 1 CPU, `long` (15 minutes); enormous = 800 MB, 1 CPU, `eternal` (60 minutes). [136]
- `timeout` labels in seconds: short 60, moderate 300, long 900, eternal 3600. A test with no `timeout` gets the label of its `size`. Any combination is legal. `--test_timeout` overrides in seconds. [137]
- "The whole test target (not individual methods or tests) is given a limited amount of time to run to completion." The runner may kill the test and treat the run as a failure, and must not report a killed test as passing. [137]
- `--test_verbose_timeout_warnings` lists tests whose size is larger than their runtime needs. The page gives recommended minimums per label: short 0, moderate 30, long 300, eternal 900 seconds. [137]
- "Software Engineering at Google" defines the sizes by resources: small tests run in a single process and may not sleep, do I/O or make blocking calls; medium tests may use several processes and threads and only localhost network; large tests may span machines. [103]
- Enforcement in the book is per language. For Java, Google uses "a custom security manager that will cause all tests tagged as small to fail if they attempt to do something prohibited". The book's text gives no time limits. [103]
- The same chapter gives flake figures: a flake rate around 0.15%, and "as you approach 1% flakiness, the tests begin to lose value". [103]

### pytest-timeout (2.4.0)

- Set in seconds in the ini file (`timeout`), the `PYTEST_TIMEOUT` variable, `--timeout` on the command line (highest), or per test with `@pytest.mark.timeout(60)`. 0 disables. No timeout is applied unless one is configured. [118]
- Methods: `signal` (default where SIGALRM exists; fails the test and the run continues) and `thread` (a timer thread ends the whole process, with no teardown). [118]
- The timer covers fixture setup and teardown unless `timeout_func_only` is set. `session_timeout` limits the whole session but is checked only after each test, so "A session timeout is not enough to ensure that a test-suite is guaranteed to finish". The docs say it catches hangs and is not for precise timing. [118]

### pytest `--durations`

- `pytest --durations=10 --durations-min=1.0` lists the 10 slowest durations above 1.0 s. By default durations below 0.005 s are hidden unless `-vv` is given. The page states no default count. It sets no limit and fails nothing. [138]

### vitest

- `testTimeout`: default 5,000 ms in Node and 15,000 ms with browser mode; 0 disables. It is a per-test limit. [139]
- `slowTestThreshold`: default 300 ms. A test over it is reported as slow in the results. It does not fail the test. [140]

### Go

- `-short` is "off by default but set during all.bash so that installing the Go tree can run a sanity check but not spend time running exhaustive tests". A test calls `testing.Short()` and decides to skip. [141][142]
- `-timeout d`: "If a test binary runs longer than duration d, panic." The default is 10 minutes, and 0 disables it. The limit applies to the test binary, not to one test. [141]

### CPython regrtest

- `--timeout` dumps the traceback and exits if a test takes more than the given seconds; it is off by default. `--slowest` (`-o`) prints the 10 slowest tests. [143]
- `-u <resource>` selects resource-intensive tests; `cpu` is "Used for certain CPU-heavy tests". `--fast-ci` ("used by GitHub Actions") sets a 600 s timeout and runs `-u all,-cpu`. `--slow-ci` ("used by buildbot workers") sets 1200 s and runs `-u all`. [143]
- `test.support` constants: `SHORT_TIMEOUT` 30 s, `LONG_TIMEOUT` 5 minutes, `LOOPBACK_TIMEOUT` 10 s, `INTERNET_TIMEOUT` 1 minute. The first two depend on `--timeout`. [144]

### NumPy, SciPy, pandas

- NumPy: a test marked `pytest.mark.slow` runs only in `numpy.test(label='full')` or `spin test -m full`. The default label is `fast`. The page gives no time threshold. [145]
- SciPy: `slow` tests are skipped by default and run with `spin test -m full`. `xslow` tests ("very slow tests (several minutes)") need `SCIPY_XSLOW=1` and are not run by `-m full`. The page gives no threshold for `slow` and says nothing about CI. [146]
- pandas: the marker is defined as "slow: any test taking long (think seconds rather than milliseconds)". The docs advise `-m "not slow and not network and not db and not single_cpu"` for local runs. [147]
- pandas CI (workflow file): the default Ubuntu matrix and two "Future configs" jobs run slow tests. Other jobs (macOS, Windows, 32-bit, musl, sanitizers, minimum versions, locale and others) use `not slow ...`. [148]

### PyTorch slow tests

- A test is on the slow list when its average time across recent CI jobs is over 60 seconds. The script `tools/testing/update_slow_tests.py` has `HAVING AVG(time) > 60.0` in a query over recent commits on `viable/strict`. It leaves out `periodic` workflow runs, ASan jobs, C++ tests, and runs that skipped, failed or errored. [149]
- The script writes `test/slow_tests.json` and opens or updates a pull request named "Update slow tests". [149]
- Marking by hand: the `@slowTest` decorator. `PYTORCH_TEST_WITH_SLOW=1` runs marked tests (default 0). `PYTORCH_TEST_SKIP_FAST=1` skips tests not marked. [150]
- What runs them: the `slow` workflow, described in its header as "slow jobs that are run only periodically because they are too slow to run in every commit". Triggers: pushes to `main` and `release/*`, tags `ciflow/slow/*`, a daily schedule, and manual start. It has no pull request trigger. [151]

### Chromium

- `base/test/test_timeouts.cc` defaults: tiny 100 ms, action 10 s, action max 30 s, test launcher 45 s. The comment says "Test launcher timeout is independent from anything above action timeout." A multiplier applies for sanitizer, debug and coverage builds, and with a debugger the action timeouts become one day. [152]

### Suite time budgets and how they are kept

- Shopify (Feb 2021): the goal was to run the Core monolith CI "in under 10 minutes in the 95th percentile". The p95 went from about 45 to 18 minutes. The suite has over 170,000 tests, growing 20–30% a year. The team built instrumentation that measured build, job and per-command times. The post does not say how the target is enforced. [37]
- Shopify (Mar 2022), "test budget": a fixed time for the test phase. "The CI system executes the tests up to that time bound", and the budget "is an upper bound". Tests are ordered by history so failures appear early; failures were found after running only 70% of the selected suite. [153]
- thoughtbot Test Budget (Mar 2026, RSpec): a suite budget ("your entire test suite should run in under 10 minutes, for example") and per-type budgets ("model tests should run in under 1.5 seconds, system tests under 10 seconds"). `init` sets the suite budget 10% above the current total and per-type budgets at the 99th percentile. The `audit` command reports each violation with its time and limit. A slow test can be allowlisted with a reason and an expiry date; when it expires, the test fails the audit again. The post does not say that CI fails on an audit failure. [154]
- GitHub (2020) set no budget in numbers. It moved long jobs after the merge; see the section on what runs before and after. [66]
- GitLab: a merge train requires a full pipeline created within the last 16 hours (72 for stable branches). The page gives no pipeline time target. [38]

## What applies here

The findings, read against the objective of #2250: a change waits 60 s or less before it lands, on the development machine and in CI, and the two need not run the same tests. A change that could cause a hard error does not land. Any other fault may be found within a day. A red run says that something broke, and what broke is found afterwards. No required test is removed without proof. This section decides nothing.

### Choosing the tests from the change

- Two kinds of tool exist for pytest. pytest-testmon chooses by the lines each test ran, recorded with coverage. [6][7] pytest-impacted chooses by imports. [14] [what-the-tests-do.md](what-the-tests-do.md) measures a rule of the second kind on control's tests.
- What each kind does not see matters for control's tests. testmon tracks no data files, and coverage sees no process a test starts unless it is started there too. [8][12] Control has tests that start apps as processes, and test files that read docs and other files. pytest-impacted follows source reached through a conftest fixture only with `--impacted-conftest-imports`, and runs every test for a change that reaches a plugin module. [14] Control's `tests/conftest.py` names its harness as a plugin.
- testmon's record has to travel from run to run. In CI it comes from the CI cache, jobs that run side by side cannot merge their records, and a cache that is gone means a full run. [10]
- Every tool runs everything for some changes: a lock file, `pyproject.toml`, a config file, a conftest. [14][3][30][21]
- Every account of selection in production names a full run somewhere else. Meta runs every test every few hours, Shopify on each deploy, GitLab in a full pipeline at most 16 hours before a merge. Microsoft's docs recommend a full run at a set period, and Datadog skips nothing on the default branch. [25][36][38][28][30] The daily run of every test in #2250's plan is that run.
- What selection let through, with such a run behind it: at Shopify five failing tests reached `main` in 8,360 merged commits, and Meta reports over 99.9 % of faulty changes caught. [36][26]
- For vitest, `vitest related` and `--changed` choose by static imports and run everything on a match of `forceRerunTriggers`. [1][2][3] #2250 has no measurement of control's vitest under selection.

### Before a change lands and after

- Google's rule for what runs before a change is submitted is the objective's split: "only fast, reliable ones", with what slips by caught afterwards and rolled back. [40]
- Three answers to a red later run were found. A person on duty finds the change and reverts it: Chromium's gardeners, Mozilla's sheriffs, Google's Build Cop. [42][47][40] A tool finds the change by running the failing tests on each change of the batch, and Google's reverts it where it is sure. [40][43] An issue is opened for the owner, with a time limit: Kubernetes, Go's `watchflakes`, and GitHub, where deployments stop after 72 hours. [60][56][66] The first needs someone on duty, and this project has one maintainer.
- A daily run tests a day's commits as one batch, as a milestone does at Google. [24] Which commit broke it is found by running the failing tests on single commits. [40] `main` took about 90 commits a day in the ten days to 2026-12-24, so a binary search over one day takes seven runs of the failing tests.
- A release only from a commit the later run has passed is common: Google's green head, PyTorch's `viable/strict`, "jobs red, do not release" at Kubernetes, CPython's stable builders. [40][64][59][62] It is the condition #2250's plan puts on a release.
- Rust runs its full suite before the merge, on the merge commit, one pull request at a time, and lands about ten a day. [51] That order does not fit a wait of 60 s.

### Retiring tests

- No project was found that deletes tests on proof, from faults put in on purpose or from lines run. Google and Meta put faults into the changed lines at review, to get tests written. [68][70] The rules found for deleting a test are judgements with no step of proof. [90][91][92] Step 4 of #2250's plan, to retire a test with proof, has no example among the sources read.
- Research has measured what a smaller suite loses. Chosen by lines run, it lost up to 20.5 % of the faults the whole suite noticed. Chosen to keep every fault noticed, it lost none of those. [73] On real failed builds of later commits, reduced suites missed all the faults of up to 52.2 % of the builds, and nothing measured when the suite was reduced predicted that. [75] A test that is run later loses nothing in that comparison, and a test that is removed does. [74] This supports #2250 where it does not take lines run as proof and where it counts a set's misses on faults the set was not chosen from. It also says that proof at one commit does not hold for the code that follows.
- Faults put in on purpose stand for most real faults and not for all. 73 % of 357 real faults were coupled to one, and 70 % of 1,502 high-priority bugs at Google. [79][69] A test that notices no fault of a sample may guard against one of the rest.
- Many faults put in are not worth a test. Google's developers judged 85 % of the reported ones unproductive before the tool left out logging and the like. [68] No program can decide whether a change alters what the code does. [81] #2250 reads forty of the faults that nothing noticed for that reason.
- mutmut does for pytest what #2250's `fault_run.py` does. With `record_all_killers` it records every test that fails on a fault, and it can leave out a fault that a type checker reports. [88] Stryker does the same for vitest and names the tests that failed in `killedBy`. [86][85] These are the tools found for a fault run that is repeated, and for control's vitest, which #2250 does not measure.

### Runs that fail with no cause in the change

- The causes here are the causes elsewhere. #2250 counts 27 of 192 branches that were red from load, the sandbox or the network. Waiting on time is the largest cause in Luo's sample, 45 %, and 46.5 % of the flaky tests in Silva's fail when CPU or memory is short. [96][98] Google's book describes tests with sleeps and timeouts that fail together when the machines are loaded. [102]
- Running the test again is the common measure, and it is disputed. Google, GitHub, Dropbox and PyTorch rerun a failing test, and a test that then passes does not fail the run. [100][105][101][63] Kubernetes forbids it. [92] Google writes that it "encourages developers to ignore flakiness in their own tests". [100] `fault_run.py` runs a fault's failing tests a second time on one worker for the same purpose.
- Some measures remove the cause. A test waits on a condition and not for a time, or runs on a clock it sets. [92][95][115] Tests that need a quiet machine run on one worker, with `xdist_group` in pytest-xdist or `fileParallelism` in vitest. [116][114] The root `AGENTS.md` already rules out a test that asserts how much happened in a stretch of real time.
- 78 % of the flaky tests in Luo's sample were flaky when they were first written. [96] Spotify runs a pull request's tests through a tool that says before the merge whether they are flaky. [95]
- Quarantine takes a test out of the run that blocks and opens an issue for it. [100][92][106] Dropbox keeps such a test in its later run. [101] With a daily run of every test, that run is the place for it.

### Merge queues

- A queue runs the required checks a second time, on the change together with those ahead of it. [119] To a wait of 60 s it adds a run.
- What it buys is the change that passes alone and fails with the others. Uber measured a 5 % chance of that for two changes at the same time that may conflict, and 40 % for 16. [45] #2250 has no count of how often `main` was red after two changes that had each passed.
- GitHub's docs describe no way to require other checks in the queue than on the pull request. [119] Rust and bors-ng have two sets. [51][127]
- Testing several changes as one saves runs and costs a search when the batch fails. [40][45] The daily run makes that trade once a day.

### Limits on time

- A limit on one test is kept by a tool: pytest-timeout, vitest's `testTimeout`, Bazel's test sizes. [118][139][137] These end a test that hangs. pytest-timeout's docs say it is not for precise timings. [118] `fault_run.py` uses it at 150 s.
- Slow tests leave the run before landing in two ways. A person marks them: `slow` in NumPy, SciPy and pandas, `-short` in Go. [145][146][147][141] Or their time is measured: PyTorch lists a test that averages over 60 s in recent CI runs, a script opens the pull request that updates the list, and a workflow on a schedule runs the listed tests. [149][151] Step 5 of #2250's plan asks for a limit on the seconds of a test that runs before landing. PyTorch's is the one found that is kept by measurement.
- A budget for a whole suite was found twice. thoughtbot's Test Budget checks each test against a budget for its kind and lets a slow test through with a reason and an end date. [154] Shopify runs the tests in an order taken from their history, up to a fixed time. [153]
- CPython runs one test runner in two settings: `--fast-ci` on pull requests and `--slow-ci` on the machines that build after a merge. [143] That is one project where the two do not run the same tests.

## Not confirmed

- Memon et al.: the phrase on Google test sizes and per-size time limits is not in the paper text read. The book chapter's size table is an image and the fetched text has no time limits. The only time limits for sizes found are Bazel's (1, 5, 15 and 60 minutes). Google Testing Blog's 2010 "Test Sizes" post: the fetched page held only reader comments, so its table was not read.
- Whether the pytest-testmon docs say anything on subprocesses, conftest, dynamic imports or xdist: the pages fetched do not mention them. testmon's own "Test dependencies" page was not found at the URL given in the home page.
- testmon.org's "How this can be reliable in a dynamic language" article was not fetched under that name. The "Determining affected tests" post was used.
- Chromium's regression test selection: its docs page has one line, and the design doc it links was not fetched.
- Launchable's pytest page comes from a search summary only.
- Vitest: how the module graph decides "related" tests beyond static imports and the list in the `changed` page was not in the docs fetched. The Vitest source was not read.
- Pants: the `--changed-since` page does not say how dependency inference and change detection interact. The chat threads (search summary only) say file-level grain and that tests run at the grain of the `python_tests` target.
- Nx: the fetched page does not say how the project graph is built from imports. The Nx page on project graph was not found.
- Turborepo and Nx do not select by Python or by Vitest module imports. They select by package or task input, so they are background only.
- PyTorch: whether the main pull request job skips tests on `test/slow_tests.json` was not read. The "Test tracking and disabling flaky and slow tests" wiki page had no detail, and the source of `common_utils.py` was not fetched. The 60-second threshold is from the current script; the search summary showed older versions of the same script.
- Meta's `engineering.fb.com` post: the fetch gave no date. The post does not say whether full tests still run on every change before trunk; the paper's stabilization stage (every few hours) is the stated backstop.
- GitLab Test Intelligence handbook page: only navigation text came back, so how often mappings are built and their limits are not sourced. No GitLab pipeline time target was found.
- Stripe: nothing found on a suite time budget. GitHub: no explicit budget, only the 72-hour deferred rule. Shopify's 10-minute enforcement mechanism: not stated in the posts read.
- Datadog TIA for vitest: the page gives grain (file) and unsupported modes. Whether it follows dynamic imports was not stated.
- pytest-impacted's PyPI page failed to load; the GitHub README was used. The number of users of pytest-rts, pytest-impacted and pytest-tia was not checked. Only testmon has a stated scale ("millions of CI jobs", GitHub README summary).
- The date of each docs page for pytest, vitest, Jest, Bazel, Nx, Turborepo and Datadog was not shown. They are the current pages as fetched in December 2026.
- Chromium: the claim that the tree should stay open "7 hours out of every 8" and that sheriffs "revert first and ask questions later" came only from a search summary of older sheriff pages. The current gardener page has neither statement and says it does not tell gardeners to revert first. Not sourced.
- Chromium: how long a CQ run takes today. The CQ page gives only targets for new try builders.
- Chromium: whether LUCI Bisection submits reverts automatically and whom it notifies. The README says nothing; the revert limits are from a search summary only.
- Firefox: the autoland-to-mozilla-central merge rules. The Mozilla wiki pages returned an access-denied page. The firefox-source-docs sheriff-duties page returned 404. No fetched page says whether a merge needs a green push. No backout rate was found.
- Firefox "try" server: not read.
- Rust: any nightly or post-merge test run. The CI page describes none. The `nightly` channel's use of bors results was not checked. Rust's bors docs at forge.rust-lang.org/infra/docs/bors.html have no workflow detail.
- Go: whether a red post-submit builder blocks a release, and who is told. The pages read say nothing. No Go revert policy for post-submit failures was found. The `watchflakes` page does not say who sees new issues beyond the NeedsInvestigation label.
- PyTorch: the revert policy and the on-call role. The wiki page "Reverts and the Revert Policy" does not exist at the URL tried; only search summaries mention `@pytorchbot revert` and the SEV process.
- Kubernetes: testgrid pages and the sig-release CI Signal handbook (404). Whether the release-blocking job rules are current for the latest release was not checked.
- CPython: no deadline for reverts; the page states none.
- LLVM: the policy text on buildbots was read; the section on who is told of a revert beyond the commit thread was not found.
- Linux kernel bots (0-day, KernelCI): not researched.
- Google: the book's chapter on testing at scale (chapter 14, larger testing) was not read; chapter 11 has the flake figures only. Bazel's presubmit batching was not found documented.
- Merge queues: GitHub's "About merge queues" page returned 404, so no GitHub text was found on the "passes alone, fails after rebase" case; GitLab and Zuul state it, Tide states "tested against the most recent base branch commit". The GitHub engineering post gives no checks split between PR and queue. GitHub docs give no throughput numbers for a queue.
- Merge queues: GitLab docs give no throughput or wait numbers. Zuul's page gives none. bors-ng's page gives no defaults. Tide: no throughput numbers and no description of splitting a failed batch (the code shows none).
- Shopify: the details on 50 or more waiting PRs, CI at queue entry and batch size came from a search summary; the second post was not fetched.
- Uber: the 2019 paper's figures were read from a copy on a third-party site, not the ACM page. The turnaround ratios are from the paper's simulation, not production.
- Whether any project reports a measured share of changes that pass alone and fail in the queue (other than Uber's 5% and 40% conflict probabilities and the 10–20% breakage rate for stale changes) was not found.
- Rothermel et al., "An empirical study of the effects of minimization on the fault detection capabilities of test suites" (ICSM 1998) and Wong et al. (1998): not fetched. Their results are given only as reported in the Yoo and Harman survey and Shi et al. 2014. The published 2012 version of the survey was not fetched.
- Heimdahl and George on reduction of model-based tests: not looked up.
- Papadakis et al. ICSE 2018: full text not fetched (search summary only). Papadakis et al. ICSE 2015 on Trivial Compiler Equivalence: the PDF could not be fetched (certificate error); the 30% figure is from the 2019-era survey chapter.
- Google Testing Blog posts on mutation testing (April 2021) and any Google rule for deleting a test by number: only the book chapter above states a view; no rule with proof found.
- Any first-party account of deleting tests on a rule after mutation or coverage proof, at Google, Meta, Spotify, Shopify, GitHub, Stripe, Dropbox, Basecamp: none found. The Shopify, Stripe and Basecamp engineering sites were not searched individually.
- Chromium (browser) flake policy page: the `docs/sheriff.md` and `docs/testing/flaky_tests.md` paths returned a move notice or nothing; retry, disable and flake-dashboard rules are therefore only from the Chromium Chronicle (2019) and the ChromiumOS policy page. Chromium mailing-list threads (2017–2018) appeared in search results and were not fetched.
- PyTorch: a rule that closes or re-runs disabled tests automatically was named in a GitHub issue in a search summary and was not fetched; the wiki page read does not state it.
- Meta's separate account of how a test passing on retry is recorded beyond the 2020 post and 2018 paper: not looked up.
- pytest-rerunfailures: how a test that passes on rerun is labelled in the terminal and in JUnit XML is not stated in the README read.
- Parry et al., "A Survey of Flaky Tests" (TOSEM 2021) and the Luo-era follow-ups (DeFlaker, iDFlakies): listed in the pytest docs, not fetched.
- Cosmic Ray: pages for the per-test result format, distributors and baseline run were not read; PIT cost per mutant is not stated in the PIT pages read.
- Stryker's own statement of the cost of a mutation run (time per mutant): not found in the pages read.
- Year of the GitHub, Uber (both posts) and ChromiumOS pages: not shown in the fetched text.
- The 2016 and 2017 Google Testing Blog posts were read from the blog's HTML; the fetch tool returned only comments for them, so the text of the post body was taken from the downloaded page.

## Sources

1. Vitest, Command Line Interface, current docs. https://vitest.dev/guide/cli.html
2. Vitest, config `changed`, current docs. https://vitest.dev/config/changed
3. Vitest, config `forceRerunTriggers`, current docs. https://vitest.dev/config/forcereruntriggers
4. Jest, Jest CLI Options, current docs. https://jestjs.io/docs/cli
5. pytest, How to re-run failed tests and maintain state between test runs, current docs. https://docs.pytest.org/en/stable/how-to/cache.html
6. pytest-testmon, home page, current. https://testmon.org/
7. pytest-testmon, "Determining affected tests", blog post, year not shown in the fetched text. https://testmon.org/blog/determining-affected-tests/
8. pytest-testmon, Local usage ("What testmon tracks", "Troubleshooting"), current. https://testmon.org/local
9. pytest-testmon, "Hidden test dependencies", blog post, year not shown. https://testmon.org/blog/hidden-test-dependencies/
10. pytest-testmon, CI usage, current. https://testmon.org/ci
11. coverage.py, Measurement contexts, current docs. https://coverage.readthedocs.io/en/latest/contexts.html
12. coverage.py, Measuring sub-processes, current docs. https://coverage.readthedocs.io/en/latest/subprocess.html
13. PyPI project page for pytest-rts 2.5.0 (released 2021-05-17). https://pypi.org/project/pytest-rts/
14. promptromp/pytest-impacted README, GitHub, current. https://github.com/promptromp/pytest-impacted (the PyPI page for the same project failed to load in the fetch tool)
15. anapaulagomes/pytest-picked README, GitHub. https://github.com/anapaulagomes/pytest-picked
16. Gligoric, Eloussi, Marinov, "Practical Regression Test Selection with Dynamic File Dependencies", ISSTA 2015, abstract text. https://users.ece.utexas.edu/~gligoric/papers/abstracts/GligoricETAL15Ekstazi.txt
17. Igorxp5/pytest-ekstazi README, GitHub. https://github.com/Igorxp5/pytest-ekstazi
18. breadMSA/pytest-tia README, GitHub. https://github.com/breadMSA/pytest-tia
19. Pants, "Why dependency inference", blog, 2022-10-27. https://www.pantsbuild.org/blog/2022/10/27/why-dependency-inference
20. Pants community chat threads on file-level inference and `--changed-dependents`. https://chat.pantsbuild.org/t/16142201/hi-all-is-there-a-way-to-depend-on-a-single-python-class-and (search summary only)
21. Pants 2.30 docs, Advanced target selection. https://www.pantsbuild.org/2.30/docs/using-pants/advanced-target-selection
22. Nx, Affected, current docs. https://nx.dev/docs/features/ci-features/affected
23. Turborepo, `turbo run` reference, current docs. https://turborepo.dev/docs/reference/run
24. Memon, Gao, Nguyen, Dhanda, Nickell, Siemborski, Micco, "Taming Google-Scale Continuous Testing", ICSE-SEIP 2017. Read from copies of the PDF on course pages: https://web.eecs.umich.edu/~xwangsd/courses/w23/readings/googletest.pdf and https://huang.isis.vanderbilt.edu/cs8395-f23/paper/google-testing-icse-seip-17.pdf . Abstract: https://research.google/pubs/taming-google-scale-continuous-testing/
25. Machalica, Samylkin, Porth, Chandra, "Predictive Test Selection", arXiv 1810.05286, 2018 (ICSE-SEIP 2019). Read as HTML and as PDF. https://ar5iv.labs.arxiv.org/html/1810.05286 and https://arxiv.org/pdf/1810.05286
26. same paper, arXiv abstract page. https://arxiv.org/abs/1810.05286
27. Meta Engineering, "Predictive test selection", blog; date not shown in the fetched text. https://engineering.fb.com/developer-tools/predictive-test-selection/
28. Microsoft Learn, Use Test Impact Analysis (Azure Pipelines), updated 2026-05-07. https://learn.microsoft.com/en-us/azure/devops/pipelines/test/test-impact-analysis
29. Martin Fowler's site, "The Rise of Test Impact Analysis" (secondary source; used only for the map storage detail that Microsoft's own page does not give). https://martinfowler.com/articles/rise-test-impact-analysis.html
30. Datadog, Test Impact Analysis, current docs. https://docs.datadoghq.com/tests/test_impact_analysis/
31. Datadog, Test Impact Analysis setup for Python. https://docs.datadoghq.com/tests/test_impact_analysis/setup/python/
32. Datadog, Test Impact Analysis setup for JavaScript. https://docs.datadoghq.com/tests/test_impact_analysis/setup/javascript/
33. Develocity, Predictive Test Selection user manual, current. https://docs.develocity.ai/predictive-test-selection
34. Launchable, How Launchable selects tests, current. https://help.launchableinc.com/features/predictive-test-selection/how-launchable-selects-tests/
35. Launchable/CloudBees docs for pytest subsetting. https://docs.cloudbees.com/docs/cloudbees-smart-tests/latest/concepts/subset (search summary only)
36. Shopify Engineering, "Spark Joy by Running Fewer Tests", 2020-06-11. https://shopify.engineering/spark-joy-by-running-fewer-tests
37. Shopify Engineering, "Faster Shopify CI", 2021-02-24. https://shopify.engineering/faster-shopify-ci
38. GitLab, Pipelines for the GitLab project (development docs), current. https://docs.gitlab.com/development/pipelines/
39. toptal/crystalball README, GitHub. https://github.com/toptal/crystalball
40. Google, Software Engineering at Google, chapter 23 "Continuous Integration", 2020. https://abseil.io/resources/swe-book/html/ch23.html
41. Chromium project, docs/infra/cq.md (undated). https://chromium.googlesource.com/chromium/src/+/main/docs/infra/cq.md (page is 527,008 characters; only the first 100,000 were read)
42. Chromium project, docs/gardener.md (undated). https://chromium.googlesource.com/chromium/src/+/main/docs/gardener.md
43. Chromium project, luci-go bisection README (undated). https://chromium.googlesource.com/infra/luci/luci-go/+/HEAD/bisection/README.md
44. Chromium project, luci-bisection.cfg in chromium/src, as reported in a search result summary (search summary only). https://chromium.googlesource.com/chromium/src/+/bbad3a62162765c67780c4337a2bdcdb5ab8e760/infra/config/generated/luci/luci-bisection.cfg
45. Ananthanarayanan et al., "Keeping Master Green at Scale", EuroSys 2019. Read from a PDF copy at https://lethain.com/static/blog/2019/eurosys19uber.pdf ; official DOI https://doi.org/10.1145/3302424.3303970 (the ACM page returned 403).
46. Mozilla, "Sheriffed intermittent failures", Firefox source docs (undated). https://source.firefox.dev/docs/testing/sheriffed-intermittents/index.html
47. Mozilla, tree closure doc in the Firefox repository (undated). https://raw.githubusercontent.com/mozilla-firefox/firefox/main/testing/docs/automated-testing/tree-closure.md
48. Mozilla, "Sheriffing and Backouts", 2017. https://blog.mozilla.org/tomcat/2017/04/03/sheriffing-and-backouts/
49. Mozilla wiki pages on merges and tree rules, as reported in a search result summary (search summary only; wiki.mozilla.org returned an access-denied page when fetched). https://wiki.mozilla.org/Sheriffing/How:To:Merges
50. LLVM project, Developer Policy (undated). https://llvm.org/docs/DeveloperPolicy.html (last 3,057 characters not read)
51. Rust project, rustc-dev-guide "Continuous Integration" (undated). https://rustc-dev-guide.rust-lang.org/tests/ci.html
52. Rust project, Target Tier Policy (undated). https://doc.rust-lang.org/rustc/target-tier-policy.html
53. Go project, Go Wiki "LUCI" (undated). https://go.dev/wiki/LUCI
54. Go project, Go Wiki "DashboardBuilders" (undated). https://go.dev/wiki/DashboardBuilders
55. Go issue 29239, as reported in a search result summary (search summary only). https://golang.org/issue/29239
56. Go project, Go Wiki "Watchflakes" (undated). https://go.dev/wiki/Watchflakes
57. Go project, Go Wiki "Go-Release-Cycle" (undated). https://go.dev/wiki/Go-Release-Cycle
58. Kubernetes Prow, "Jobs" (undated). https://docs.prow.k8s.io/docs/jobs/
59. Kubernetes SIG Release, release-blocking-jobs.md (undated). https://github.com/kubernetes/sig-release/blob/master/release-blocking-jobs.md
60. Kubernetes SIG Release, Release Signal role handbook (undated). https://github.com/kubernetes/sig-release/blob/master/release-team/role-handbooks/release-signal/README.md
61. Kubernetes SIG Release CI Signal handbook and release team README, as reported in a search result summary (search summary only; the CI Signal handbook URL returned 404). https://git.k8s.io/sig-release/release-team
62. Python Developer's Guide, "Buildbots" (undated). https://devguide.python.org/testing/buildbots/
63. PyTorch project, wiki "Continuous Integration" (undated). https://github.com/pytorch/pytorch/wiki/Continuous-Integration
64. PyTorch project, "viable/strict" docs (undated). https://docs.pytorch.org/docs/main/community/viable_strict.html
65. PyTorch wiki "Bot commands" and "What is a SEV", as reported in a search result summary (search summary only). https://github.com/pytorch/pytorch/wiki/Bot-commands
66. GitHub Engineering, "Making GitHub CI workflow 3x faster", 2020-10-29 (updated 2021-12-20). https://blog.github.com/engineering/infrastructure/making-github-ci-workflow-3x-faster/
67. Petrović and Ivanković, State of Mutation Testing at Google, ICSE-SEIP 2018 (PDF copy hosted by a university course page; abstract also on the Google Research page). https://web.eecs.umich.edu/~weimerw/2022-481W/readings/mutation-google.pdf and https://research.google/pubs/state-of-mutation-testing-at-google/
68. Petrović, Ivanković, Fraser, Just, Practical Mutation Testing at Scale, 2021 (arXiv:2102.11378; read as HTML version). https://ar5iv.labs.arxiv.org/html/2102.11378
69. Petrović, Ivanković, Fraser, Just, Does Mutation Testing Improve Testing Practices?, ICSE 2021 (arXiv:2103.07189; read as HTML version). https://ar5iv.labs.arxiv.org/html/2103.07189
70. Beller et al., What It Would Take to Use Mutation Testing in Industry – A Study at Facebook, arXiv 2020 (v3 2021). https://ar5iv.labs.arxiv.org/html/2010.13464 (the Meta research page for this title returned an unrelated paper and was not used)
71. Foster et al., Mutation-Guided LLM-based Test Generation at Meta, 2025. https://arxiv.org/pdf/2501.12862
72. Yoo and Harman, Regression Testing Minimisation, Selection and Prioritisation: A Survey (copy read is the 2007 preprint; the journal version in Software Testing, Verification and Reliability, 2012, could not be fetched). https://www.cse.chalmers.se/~feldt/advice/yoo_2010_regression_testing_survey.pdf
73. Shi, Gyori, Gligoric, Zaytsev, Marinov, Balancing Trade-Offs in Test-Suite Reduction, FSE 2014. https://mir.cs.illinois.edu/gyori/pubs/fse14reduction.pdf
74. Shi, Yung, Gyori, Marinov, Comparing and Combining Test-Suite Reduction and Regression Test Selection, FSE 2015 (abstract read). https://mir.cs.illinois.edu/gyori/pubs/fse15.pdf
75. Shi, Gyori, Mahmood, Zhao, Marinov, Evaluating Test-Suite Reduction in Real Software Evolution, ISSTA 2018. https://mir.cs.illinois.edu/gyori/pubs/issta18.pdf
76. Bhatta, Kendemah, Jha, Understanding Test Deletion in Java Applications, MSR 2025. https://hifromajay.github.io/papers/msr25.pdf
77. Yoo, Nilsson, Harman, Faster Fault Finding at Google Using Multi Objective Regression Test Optimisation (year not shown in the fetched text). https://coinse.github.io/publications/pdfs/Yoo2011kx.pdf
78. Inozemtseva and Holmes, Coverage Is Not Strongly Correlated with Test Suite Effectiveness, ICSE 2014. https://cs.ubc.ca/~rtholmes/papers/icse_2014_inozemtseva.pdf
79. Just et al., Are Mutants a Valid Substitute for Real Faults in Software Testing?, FSE 2014. https://homes.cs.washington.edu/~mernst/pubs/mutation-effectiveness-fse2014.pdf
80. Papadakis, Shin, Yoo, Bae, Are mutation scores correlated with real fault detection?, ICSE 2018 (search summary only; the PDF at core.ac.uk returned 403 and the IEEE page returned no text). https://ieeexplore.ieee.org/document/8453121
81. Papadakis, Kintis, Zhang, Jia, Le Traon, Harman, Mutation Testing Advances: An Analysis and Survey (year not shown in the fetched copy). https://mutationtesting.uni.lu/survey.pdf
82. SQLite, How SQLite Is Tested (no date on the page). https://www.sqlite.org/testing.html
83. Stryker, Mutant states and metrics. https://stryker-mutator.io/docs/mutation-testing-elements/mutant-states-and-metrics/
84. StrykerJS configuration. https://stryker-mutator.io/docs/stryker-js/configuration/
85. mutation-testing-elements report schema. https://raw.githubusercontent.com/stryker-mutator/mutation-testing-elements/master/packages/report-schema/src/mutation-testing-report-schema.json
86. StrykerJS Vitest runner. https://stryker-mutator.io/docs/stryker-js/vitest-runner/
87. PIT Maven quick start. https://pitest.org/quickstart/maven/ (the "advanced" page has no mention of fullMutationMatrix)
88. mutmut README (main branch). https://raw.githubusercontent.com/boxed/mutmut/main/README.rst
89. Cosmic Ray, Concepts. https://cosmic-ray.readthedocs.io/en/latest/concepts.html
90. Software Engineering at Google, ch. 12 Unit Testing, 2020. https://abseil.io/resources/swe-book/html/ch12.html
91. pytest documentation, Flaky tests (main branch). https://raw.githubusercontent.com/pytest-dev/pytest/main/doc/en/explanation/flaky.rst
92. Kubernetes community, contributors/devel/sig-testing/flaky-tests.md. https://raw.githubusercontent.com/kubernetes/community/master/contributors/devel/sig-testing/flaky-tests.md
93. Chromium Chronicle episode 2, Vasilii, May 2019. https://developer.chrome.com/blog/chromium-chronicle-2.md.txt
94. Uber, Flaky tests overhaul (date not shown in the fetch). https://www.uber.com/blog/flaky-tests-overhaul/ (read through the fetch tool's summary only)
95. Spotify Engineering, Test Flakiness – Methods for identifying and dealing with flaky tests, 2019-11-18. https://engineering.atspotify.com/2019/11/test-flakiness-methods-for-identifying-and-dealing-with-flaky-tests/
96. Luo, Hariri, Eloussi, Marinov, An Empirical Analysis of Flaky Tests, FSE 2014. https://mir.cs.illinois.edu/marinov/publications/LuoETAL14FlakyTestsAnalysis.pdf
97. Gruber, Lukasczyk, Kroiß, Fraser, An Empirical Study of Flaky Tests in Python, ICST 2021 (abstract only). https://arxiv.org/abs/2101.09077
98. Silva et al., The Effects of Computational Resources on Flaky Tests, arXiv 2023 (abstract only). https://arxiv.org/abs/2310.12132
99. Listfield, Where do our flaky tests come from?, Google Testing Blog, 2017-04-17. https://testing.googleblog.com/2017/04/where-do-our-flaky-tests-come-from.html
100. Micco, Flaky Tests at Google and How We Mitigate Them, Google Testing Blog, 2016-05-27. https://testing.googleblog.com/2016/05/flaky-tests-at-google-and-how-we.html
101. Shah, Athena: Our automated build health management system, Dropbox, 2019-05-22. https://dropbox.tech/infrastructure/athena-our-automated-build-health-management-system
102. Software Engineering at Google, ch. 14 Larger Testing, 2020. https://abseil.io/resources/swe-book/html/ch14.html
103. Winters, Manshreck, Wright, "Software Engineering at Google", chapter 11 "Testing Overview", 2020. https://abseil.io/resources/swe-book/html/ch11.html
104. Meta Engineering, Probabilistic flakiness, 2020-12-10. https://engineering.fb.com/2020/12/10/developer-tools/probabilistic-flakiness/ (formulas are images and were not read)
105. GitHub Engineering, Reducing flaky builds by 18x (year not shown on the fetched page). https://github.blog/engineering/infrastructure/reducing-flaky-builds-by-18x/
106. Patel, Handling Flaky Tests at Scale: Auto Detection & Suppression, Engineering at Slack, 2022-04-05. https://slack.engineering/handling-flaky-tests-at-scale-auto-detection-suppression/
107. Uber, Handling flaky unit tests in Java (date not shown in the fetch). https://www.uber.com/blog/handling-flaky-tests-java/ (read through the fetch tool's summary only)
108. ChromiumOS developer library, Breakage and Flake Policy (ChromiumOS, not the browser; no date). https://chromium.org/chromium-os/developer-library/guides/testing/breakages-and-flakes
109. pytest-rerunfailures README (master). https://raw.githubusercontent.com/pytest-dev/pytest-rerunfailures/master/README.rst
110. Vitest docs, config/retry (main). https://raw.githubusercontent.com/vitest-dev/vitest/main/docs/config/retry.md
111. Vitest docs, guide/reporters (main). https://raw.githubusercontent.com/vitest-dev/vitest/main/docs/guide/reporters.md
112. pytest-randomly README (main). https://raw.githubusercontent.com/pytest-dev/pytest-randomly/main/README.rst
113. Vitest docs, config/sequence (main). https://raw.githubusercontent.com/vitest-dev/vitest/main/docs/config/sequence.md
114. Vitest docs, config/isolate, config/pool, config/fileparallelism, config/maxworkers (main). https://raw.githubusercontent.com/vitest-dev/vitest/main/docs/config/pool.md
115. Vitest docs, guide/mocking/timers (main). https://raw.githubusercontent.com/vitest-dev/vitest/main/docs/guide/mocking/timers.md
116. pytest-xdist docs, distribution (master). https://raw.githubusercontent.com/pytest-dev/pytest-xdist/master/docs/distribution.rst
117. Vitest docs, guide/parallelism (main). https://raw.githubusercontent.com/vitest-dev/vitest/main/docs/guide/parallelism.md
118. pytest-timeout, README and the PyPI page of 2.4.0. https://raw.githubusercontent.com/pytest-dev/pytest-timeout/main/README.rst and https://pypi.org/project/pytest-timeout/
119. GitHub Docs, "Managing a merge queue" (undated). https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/configuring-pull-request-merges/managing-a-merge-queue
120. GitHub Docs, "Events that trigger workflows" (undated). https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows
121. GitHub Docs, "Merging a pull request with a merge queue" (undated). https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request-with-a-merge-queue
122. GitHub Engineering, "How GitHub uses merge queue to ship hundreds of changes every day" (year not shown on the fetched page). https://blog.github.com/engineering/engineering-principles/how-github-uses-merge-queue-to-ship-hundreds-of-changes-every-day/
123. GitLab Docs, "Merge trains" (undated). https://docs.gitlab.com/ci/pipelines/merge_trains/
124. Zuul project, "Project Gating" (undated). https://zuul-ci.org/docs/zuul/latest/gating.html
125. Uber Engineering, "Slashing CI Costs at Uber" (undated; data from January to June 2024). https://www.uber.com/blog/slashing-ci-costs-at-uber
126. Uber authors, "CI at Scale: Lean, Green, and Fast", ICSE 2025, abstract only. https://arxiv.org/abs/2501.03440 (the PDF could not be read by the fetch tool)
127. bors-ng, documentation (undated). https://bors.tech/documentation/
128. rust-lang/bors, docs/design.md (undated). https://github.com/rust-lang/bors/blob/main/docs/design.md
129. Rust project, Forge "Rollups" (undated). https://forge.rust-lang.org/release/rollups.html
130. Kubernetes Prow, Tide (undated). https://docs.prow.k8s.io/docs/components/core/tide/
131. kubernetes-sigs/prow, pkg/tide/tide.go (source code, read through a fetch tool summary of the file). https://raw.githubusercontent.com/kubernetes-sigs/prow/main/pkg/tide/tide.go
132. kubernetes-sigs/prow, pkg/config/tide.go (source code, read through a fetch tool summary of the file). https://raw.githubusercontent.com/kubernetes-sigs/prow/main/pkg/config/tide.go
133. Kubernetes Prow, Tide configuration (undated). https://docs.prow.k8s.io/docs/components/core/tide/config/
134. Shopify Engineering, "Successfully merging the work of 1000+ developers", as reported in a search result summary (search summary only; not fetched). https://shopify.engineering/successfully-merging-work-1000-developers
135. Shopify Engineering, "Scaling a Majestic Monolith: the merge queue" (undated). https://shopify.engineering/introducing-the-merge-queue
136. Bazel, Common definitions (test `size` and `timeout`), current docs. https://bazel.build/reference/be/common-definitions
137. Bazel, Test Encyclopedia, current docs. https://bazel.build/reference/test-encyclopedia
138. pytest, How to invoke pytest (profiling test duration), current docs. https://docs.pytest.org/en/stable/how-to/usage.html
139. Vitest, config `testTimeout`, current docs. https://vitest.dev/config/testtimeout
140. Vitest, config `slowTestThreshold`, current docs. https://vitest.dev/config/slowtestthreshold
141. Go source, `cmd/go/internal/test/test.go` (help text for test flags), master branch. https://raw.githubusercontent.com/golang/go/master/src/cmd/go/internal/test/test.go
142. Go, package testing (`Short`). https://pkg.go.dev/testing#Short
143. CPython source, `Lib/test/libregrtest/cmdline.py`, main branch. https://raw.githubusercontent.com/python/cpython/main/Lib/test/libregrtest/cmdline.py
144. Python docs, `test` package (`test.support` timeout constants, `-u`). https://docs.python.org/3/library/test.html
145. NumPy, Testing guidelines, devdocs. https://numpy.org/devdocs/reference/testing.html
146. SciPy, Testing (`spin test`), docs. https://docs.scipy.org/doc/scipy/dev/contributor/devpy_test.html
147. pandas, Contributing to the code base, dev docs. https://pandas.pydata.org/docs/dev/development/contributing_codebase.html
148. pandas, `.github/workflows/unit-tests.yml`, main branch. https://github.com/pandas-dev/pandas/blob/main/.github/workflows/unit-tests.yml
149. PyTorch, `tools/testing/update_slow_tests.py`, main branch. https://github.com/pytorch/pytorch/blob/main/tools/testing/update_slow_tests.py
150. PyTorch wiki, Running and writing tests. https://github.com/pytorch/pytorch/wiki/Running-and-writing-tests
151. PyTorch, `.github/workflows/slow.yml`, main branch. https://github.com/pytorch/pytorch/blob/main/.github/workflows/slow.yml
152. Chromium source, `base/test/test_timeouts.cc`, main branch. https://chromium.googlesource.com/chromium/src.git/+/main/base/test/test_timeouts.cc
153. Shopify Engineering, "Test Budget: time-constrained CI feedback", 2022-03-07. https://shopify.engineering/test-budget-time-constrained-ci-feedback
154. thoughtbot, "Introducing Test Budget: a linter for test performance", 2026-03-17. https://thoughtbot.com/blog/introducing-test-budget
