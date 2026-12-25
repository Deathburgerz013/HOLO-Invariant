# Repository progress observations

Progress is not a test count, number of commits, number of changed lines or
passing CI badge. The observer records reproducible differences and leaves
their meaning open to review. It does not approve or promote any revision.

## Observation and comparison

On a local commit, compare the first parent with HEAD:

```powershell
python -m holosim.repository_progress --collect --output D:\holo-progress.json
```

Choose a fresh output filename. Without --collect only committed Git tree
differences are observed; no revision code is executed. --collect explicitly
runs the existing pytest collection gate in disposable detached Git worktrees
with per-revision Python environments and dependency installation. Local
uncommitted files are not measured. This is not a sandbox: only run collection
for trusted repository revisions; test collection and installation can execute
code. The observer creates temporary worktree metadata and environments and
removes its worktrees; no source files or retained evidence are intentionally
changed. Use an external temporary directory if the system disk is constrained.

Use --base-sha and --head-sha to select explicit Git commits. The base must be
an ancestor of (or identical to) the head. A missing, non-ancestor or root
baseline is UNKNOWN, never an empty tree. Comparisons use endpoints only; a
range containing several commits does not prove intermediate states passed.
The tree reports changed path, old/new Git object identity and mode, grouped
by declared path surface. Renames are removals/additions, not inferred moves.
Tree parsing accepts UTF-8 paths, up to 10,000 paths per side and 8 MiB of
ls-tree output. These are output acceptance limits, not a process memory cap.

Collection uses the existing identity comparator, recording added, missing
and retained identities and counts. Removal is visible even if the total
increases. Collection failure is UNAVAILABLE, not zero tests. A surviving
identity is not proof that its assertions stayed equivalent. The observer records its Python version, OS and machine architecture;
per-revision installed dependency versions are not captured. Dependency and
platform conditions may vary; neither collection nor tree change proves
functional progress. --require-preserved retains the existing PR gate:
exit 1 on identity loss, 2 if no preserved observation is available.

Optional --junit points to a supplied UTF-8 JUnit file (existing 4 MiB reader,
maximum 20,000 testcase rows); --run-outcome separately records a caller's
run status. The report hashes the exact XML bytes and records row counts for
error, failure, skip, pytest.xfail marker, collection skip marker and rows
without those elements. A narrow exception to the nonempty testcase identity
requirement records the observed pytest collection-skip shape separately:
explicit empty classname, nonblank name, exactly one child element (skipped)
with attributes exactly message="collection skipped" and no nested elements.
Its text, timing and reported name are not used to establish provenance or
individual testcase identity. All other missing identities remain rejected.
The collection_skip_marker count is separate from skipped and does not
establish the number of uncollected tests; it is a caller-supplied XML row
marker, not independently authenticated collection evidence. The category
counts sum to row_count. Older successful receipts omit this new category.
Rows may repeat; non-strict XPASS may be indistinguishable from pass in XML.
These are **not** pytest terminal pass counts or a proof of complete execution.
The association is CALLER_SUPPLIED_NOT_AUTHENTICATED. No historical execution
outcomes are inferred, even when the current run succeeds. The raw XML is
not embedded in the JSON. When supplied runtime rows cannot be recorded,
UNAVAILABLE includes a fixed diagnostic reason: ARTIFACT_NOT_FOUND,
ARTIFACT_READ_FAILED, EMPTY_ARTIFACT, ARTIFACT_TOO_LARGE, INVALID_UTF8,
INVALID_XML, UNSUPPORTED_XML, NO_TESTCASE_ROWS, TESTCASE_ROW_LIMIT, or
MISSING_TESTCASE_IDENTITY. These codes describe the observed rejection, not
its root cause. No raw exception text, input path or partial row counts are
included in the diagnostic. The CLI and CI summary display the same code;
the receipt hash binds it. The 4 MiB and 20,000-row limits and runtime
non-gating behavior are unchanged. No live-model results or capability changes are
automatically inferred from changed files.

## GitHub Actions

The existing Tests workflow runs on pushes to main and PRs targeting main.
It still checks the generated README and executes the full suite, now with
JUnit output in runner temporary storage. The progress step runs after the
suite, including failed suites if dependency installation succeeded. On push
the comparison uses the event before SHA and the checked-out head SHA; on PR
the base SHA and GitHub's checked-out merge commit SHA. It reuses the isolated
collection check instead of executing a second full suite. The PR still
fails on missing collection identities or unavailable collection. Pushes
report those outcomes without automatically approving or blocking a revision;
the full test suite retains its existing failure behavior.

Open the Tests workflow run summary for the counts, then download the
`holo-progress-<sha>-<run-id>-<attempt>` JSON artifact for exact identities.
The report has a canonical JSON SHA-256 (excluding its own hash field).
A hash supports identity checking, not independent authenticity. The job
has read-only repository permissions and does not auto-commit a progress
history. Artifacts request 90-day retention (subject to GitHub policy);
download them for longer preservation. Repeated runs have distinct artifact
names. Missing runs, deleted artifacts, unpushed commits and intermediate
commits inside multi-commit pushes are not individually measured by CI.
Run the local command at those commits if needed.

This is the first bounded observer, not a complete longitudinal benchmark.
A durable append-only archive and comparable historical runtime outcomes,
invariant satisfaction and functional/correction observations remain open.
All outputs deny acceptance, truth and write/execution authority.
