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
