# Pytest correction snapshot

Capture a single case with pytest's built-in JUnit reporting before applying a
correction and again afterward. Use separate paths for the two reports.

```powershell
python -m pytest 'tests/test_example.py::test_case' --junitxml=D:/before.xml
# Apply the exact patch saved as D:/correction.patch.
python -m pytest 'tests/test_example.py::test_case' --junitxml=D:/retry.xml
python -m holosim.pytest_correction_snapshot --before D:/before.xml --patch D:/correction.patch --retry D:/retry.xml --output D:/snapshot.json
```

Each report must contain a single testcase identity. Repeated elements for that
identity can retain multiple findings, such as a failure followed by a teardown
error. Select the case again using the new ID if the patch changes its name.
The original must report an error or failure. A retry can pass, fail, error, or
be skipped. The JSON records every JUnit finding and embeds the original XML,
patch, and retry XML as Base64 bytes with SHA-256 hashes. Each input is limited
to 4 MiB. The output must be a new file.

The pairing is operator supplied. A passing report records a passing retry
under the conditions of that run. Patch application, test equivalence, and root
cause require additional evidence.

## Retry without a patch

For an incident such as an interrupted dependency fetch, capture the failing case
and its retry as separate single-case JUnit reports. Use `--no-patch` when you have
no patch to attach.

```powershell
python -m holosim.pytest_correction_snapshot --before D:/before.xml --no-patch --retry D:/retry.xml --output D:/snapshot.json
```

This writes version 2 with `correction_patch: null` and preserves both reports
with their hashes. This records the absence of a supplied patch. Verifying that
the code and environment were unchanged requires separate evidence. Snapshots
created with `--patch` keep the version 1 format.

## Select a case from a full report

Use `--before-case CLASSNAME NAME` when the original report contains multiple
testcase identities. Copy the exact `classname` and `name` attributes from the
JUnit `testcase` element, including any parameter ID. Use `--retry-case` in the
same way if the retry report contains multiple identities. Each selector applies
to its own report. Omit a selector when that report contains one identity.

```powershell
python -m holosim.pytest_correction_snapshot --before D:/full.xml --before-case 'tests.test_example' 'test_case[offline]' --no-patch --retry D:/retry.xml --output D:/snapshot.json
```

The summary includes every finding for the selected identity. The embedded XML
and its hash cover the entire original file, including other testcases. Each
report is subject to the existing 4 MiB limit.

## Verify a saved snapshot

```powershell
python -m holosim.pytest_correction_snapshot --verify D:/snapshot.json
```

Verification reads one UTF-8 JSON file up to 64 MiB. This separate limit
allows room for Base64 and escaped findings but can exclude unusually large
serialized summaries. Each decoded artifact still has the 4 MiB limit.
The verifier recomputes SHA-256 for each artifact, selects the recorded
identity in each embedded report, and compares all findings, outcomes and
metadata. Version 1 requires a patch and version 2 requires a null patch.
No original files are needed. Nothing is executed, applied or rewritten.

Exit 0 prints INTERNAL_CONSISTENCY_ONLY, the exact snapshot file SHA-256,
version, outcomes and denied authority flags. Exit 1 indicates a read or
validation failure. Exit 2 indicates invalid arguments. A failing retry can
still be a consistent record. Compare the snapshot digest against a separately
trusted copy to detect coordinated replacements, including changes to the
selected identities. Internal consistency alone cannot establish origin,
test equivalence, patch application or cause.

## Compare correction history

```powershell
python -m holosim.pytest_correction_snapshot --history D:/first.json D:/second.json
```

Supply one or more snapshot paths. Each input passes through the same checks
as `--verify`. Invalid input stops the whole comparison with exit 1 and no
partial JSON. Bad arguments exit 2. Success prints JSON to stdout with exit 0.
The command reads only the supplied snapshots and maintains no database.
The output includes diagnostic text which may contain sensitive information.

Each group matches the original classname, name and ordered list of findings
(kind, message and detail) exactly. Even a changed traceback line can split
groups. Records identify each distinct snapshot by its file SHA-256 and show
both XML hashes, retry identity and outcome, and the supplied patch hash
(null for a patchless retry). Ordering is deterministic and has no time meaning.

Within a group, repeated copies, reformatted snapshots and different retries
of the same original XML contribute one original report. A repeated diagnostic
requires at least two distinct original XML hashes and a nonblank failure or
error message or detail. Even a timestamp change in the XML changes its hash.
This measures report diversity only. It cannot establish independent runs,
chronology, equivalent tests, an applied fix or a common cause.

## Look up a current failure

```powershell
python -m holosim.pytest_correction_snapshot --lookup D:/current.xml --case 'tests.test_example' 'test_case[offline]' --history D:/first.json D:/second.json
```

Use a current pytest JUnit report (up to 4 MiB) and one or more saved
snapshots. Omit `--case` for a single identity. The selected case needs a
failure or error with a nonblank message or detail. The command checks every
snapshot, including unrelated ones. Invalid evidence exits 1 without a
partial result. Invalid usage exits 2. A completed lookup exits 0 even when
`matches` is empty. The JSON includes potentially sensitive diagnostic text.

Compare the current identity and all ordered findings exactly against the
original side of each snapshot. A traceback change can prevent a match.
Snapshots with the same original XML bytes as the query appear separately
under `same_report_snapshot_sha256`. They contribute no matches.
`distinct_matching_reports` counts other original XML hashes. Multiple
retry records for one report remain visible with their evidence hashes,
retry identities and outcomes. A null patch hash means no patch was supplied.
The command reads only the supplied files. It never runs tests or applies
patches. Different XML hashes alone cannot establish independent executions,
time order or cause. A passing retry leaves the effectiveness of any supplied
patch unresolved.

## Automatic diagnostics during pytest

Enable the plugin explicitly and choose a fresh JUnit path for every run.

```powershell
python -m pytest -p holosim.pytest_suite_diagnostics -q --tb=short --junitxml=D:/run-001.xml --holo-history D:/prior.json tests
```

Repeat `--holo-history` for additional snapshots. Omit it to capture failures
without comparison. No directories are searched. Ordinary pytest runs are
unchanged. With the plugin active, a missing JUnit option or existing report
path is a usage error. Use a private run directory outside the source tree.

After a nonzero pytest exit with reported problems, the plugin prints a
summary to stderr and creates `D:/run-001.xml.diagnostics.json` beside the
example report. The companion embeds the complete original XML once with
its SHA-256 and Base64 bytes. It includes sensitive diagnostic text.
Keep both files. The companion is a run summary, not a retry snapshot.
Use the original XML for a later snapshot once a retry exists.

Each failing or errored identity keeps its ordered findings, including
teardown errors. Passing and skipped identities are omitted. Cases without
identity or diagnostic text remain visible but cannot match. The plugin
uses the same exact comparisons and same-report exclusion as lookup.
Each supplied snapshot is verified before reporting matches. The summary
shows matching snapshot and patch hashes and recorded retry identities and
outcomes. A pass cannot establish that a change fixed the problem.

Successful runs create only the requested XML. An invalid history input,
unsupported or oversized report (over 4 MiB), missing findings on nonzero
exit or existing companion produces an unavailable message and leaves the
pytest result intact. The plugin never retries, applies a patch or writes
to the retained chain. An interrupted process that never finishes its
JUnit report cannot provide these diagnostics.
