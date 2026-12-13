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
