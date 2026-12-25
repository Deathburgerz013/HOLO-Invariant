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

## Operator-managed receipt history

Keep downloaded artifacts before retention expires. Extract each JSON receipt
without rewriting or normalizing it. Use a dedicated, existing directory
outside the Git checkout, for example:

```powershell
New-Item -ItemType Directory -Path D:\holo-progress-history
python -m holosim.repository_progress_history import --archive D:\holo-progress-history --receipt D:\downloaded\holo-progress.json
python -m holosim.repository_progress_history inspect --archive D:\holo-progress-history --base-sha cbb9205 --head-sha d77e6ab
```

Import explicitly copies the supplied bytes under their raw SHA-256 filename.
It verifies the version-1 canonical receipt hash, rejects duplicate JSON
fields and checks the projected status, identity and authority boundaries.
It does not validate every field, replay Git tree or execution results,
authenticate GitHub, or recover raw JUnit XML that was not preserved.
Existing bytes are never replaced. Exact duplicate bytes are idempotent;
distinct byte representations and distinct receipts for the same endpoints
remain separate. The original downloaded ZIP can be preserved separately.

The archive directory must be operator-controlled, dedicated to these JSON
files, and support atomic hard links (for example, NTFS). The importer
flushes a temporary file and exclusively links it into place; it does not
fall back to an overwrite. Interrupted imports can leave temporary files.
Unexpected entries, corrupt or renamed receipts, and limit violations make
inspection/import fail closed; no automatic cleanup or repair occurs.
The bounds are 16 MiB per receipt, 1,024 receipts and 256 MiB aggregate
receipt bytes. These are bounded-read/acceptance limits, not a sandbox or
filesystem quota. Operate on a quiescent local directory; this is not a
concurrent, adversary-resistant or physically immutable store. Links and
reparse points at the inspected archive/file entries are rejected, but
hostile ancestor paths and concurrent replacement are not secured.
Back up the archive externally; deleting it or replacing valid receipts
with other valid receipts cannot be detected without an independent inventory.

Inspection is read-only and compares at most 1,024 adjacent first-parent
edges in the named local Git history. Both endpoints must resolve, with the
base on the bounded first-parent walk from the head. Exact endpoint receipts
appear on each edge, including unavailable or unsuccessful observations.
NO_ARCHIVED_RECEIPT means no exact edge receipt in this archive, not that
the commit failed, never ran, or had no changes. Multi-commit ranges, unknown
baselines and observations outside the walk remain in other_receipts; they
do not fill intermediate edges. Multiple reports on an edge are not merged,
ranked, or treated as independent executions. The output binds its own
canonical JSON with history_sha256 and preserves reported statuses separately
from collection and runtime claims. Older version-1 receipts without runtime
reason or collection-skip count remain readable; missing categories are not
invented. No new CI write, automatic download, or automatic archive import
is added.

This remains a bounded observer and local history, not a complete
longitudinal benchmark. Comparable historical runtime conditions,
invariant satisfaction, semantic progress and independent provenance
remain open. All outputs deny acceptance, truth and write/execution authority;
the explicit import operation authorizes only that operator-requested copy.
