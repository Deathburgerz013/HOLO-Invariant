# Calculate hardware requirements from a declared budget

Use a saved version 1 hardware inventory or the inventory_before section of
a saved version 1 hardware performance report. This offline command reads
one file and writes JSON to stdout. It runs no workload, probes no hardware,
changes no settings and writes nothing to the retained chain.

## Example

This hypothetical workload requests four physical cores, eight logical
processors, four workers, 4 GiB of shared RAM plus 512 MiB per worker,
10 GiB of storage and 8 GiB on a single GPU.

```powershell
python -m holosim.hardware_requirements report.json --workers 4 --physical-cores 4 --logical-processors 8 --ram-mib 4096 --ram-per-worker-mib 512 --storage-mib 10240 --gpu-mib 8192
```

The RAM requirement is (4096 + 4 × 512) × 1048576 = 6442450944 bytes.
The worker count describes the proposed workload. It need not match the
benchmark pool size. The calculator ignores timing samples and suggestions.
Choose the inputs from a workload specification or measured requirements.
No overhead, safety margin or sharing is inferred.

## Inputs and units

- Declare at least one resource. CPU minima are independent positive
  integers. Workers default to one and do not imply CPU requirements.
- Each of ram, storage and gpu supports --RESOURCE-mib for the fixed
  budget and --RESOURCE-per-worker-mib for the additional amount per
  concurrent worker. Replace RESOURCE with the lowercase resource name.
  Enter nonnegative whole MiB. The additional amount defaults to zero.
  For a purely per-worker budget, explicitly set the fixed amount to zero.
  Each specified total must be positive. Counts and calculated byte
  amounts are limited to signed 64-bit positive integers.
- Source JSON must be UTF-8 and at most 1 MiB. Duplicate keys, nonfinite
  numbers, unsupported versions, inconsistent capacities and changed
  authority flags are rejected. The source digest covers every file byte.
  The timestamp comes from the inventory. Only the relevant inventory
  fields and source envelopes are checked. This does not verify benchmark
  measurements, origin, freshness, device identity or authenticity.
- Success exits 0 even when a deficit is reported. Input validation or
  file errors exit 1. Command syntax errors exit 2.

## Reading the result

MEETS includes an exact fit. DEFICIT gives the missing amount. Headroom
and deficit are nonnegative and use counts for topology and bytes for
memory and storage. UNKNOWN means the observation is missing.
NOT_SPECIFIED means the workload omitted that requirement. Both leave
headroom and deficit null. Zero free bytes is an actual observation.

Available and total capacity are compared separately. A total can meet
the budget while the available space falls short. Freeing resources may
change the latter result. Storage refers only to the working volume at
capture time. Topology describes OS-visible counts, not idle processors,
affinity, scheduling quotas or compute speed.

The entire GPU budget must fit one reported NVIDIA device. The calculator
never adds device capacities or pairs display names with NVIDIA rows.
Indices identify rows only within this inventory. One sufficient reading
gives MEETS. DEFICIT requires a nonempty list with every available reading
known and insufficient. Otherwise a specified GPU budget yields UNKNOWN.
Unreported devices remain outside this comparison.

There is no overall pass, purchase recommendation or performance forecast.
Even matching all declared amounts cannot establish workload compatibility,
successful allocation or completion. See HARDWARE_INVENTORY.md for coverage.
