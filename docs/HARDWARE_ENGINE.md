# Unified hardware report

Compare saved measurements and calculate capacity for the same proposed
workload at both observation times. Use one two-worker and one four-worker
version 1 performance report in either order. See HARDWARE_PERFORMANCE.md
for measurement instructions and HARDWARE_REQUIREMENTS.md for budget units.

```powershell
python -m holosim.hardware_engine two.json four.json --workers 2 --physical-cores 1 --logical-processors 2 --ram-mib 1024 --ram-per-worker-mib 256 --storage-mib 10240 --gpu-mib 2048 --summary
```

The example budgets 1536 MiB RAM per instance. The two workers belong to
that hypothetical instance. They do not select a benchmark or follow a
benchmark suggestion. Specify at least one resource. Omitted constraints
do not participate in the capacity limit.

## Reading the result

- Summary mode returns the declared budget, benchmark suggestions and
  reasons, both source digests, inventory timestamps, and the available
  and total instance limits for each observation. Null means unresolved.
  A known upper bound alone does not establish a feasible count.
- Omit --summary for the full report. The comparison section retains
  both baselines and the comparator's context and decisions. The keys
  2 and 4 in observations identify the original benchmark pool sizes.
  Each entry contains its own selected inventory fields, measurement
  samples, conditions, requirements and capacity plan. The report omits
  unrelated inventory metadata. Review hardware details before sharing.
- Separate captures can have different free RAM, storage or GPU readings.
  No readings are combined across reports. Each plan treats GPUs as
  alternative placements. CPU counts are topology limits only.
- The comparator requires compatible known CPU, total RAM, environment
  and benchmark conditions. An incompatible pair stops the whole report.
  Missing GPU readings can leave capacity unknown even for a valid pair.
  The standalone calculators remain available for individual inventories.

## Evidence limits

Each file is read once with a 1 MiB limit and one overflow detection byte.
Every section uses the captured bytes for that source. SHA-256 identifies
the input, including whitespace. Neither file is modified. Both output
modes validate the complete pair before emitting JSON. Exit 0 includes
unknowns and deficits. Invalid inputs exit 1 and CLI syntax errors exit 2.

Internal consistency cannot authenticate a source or establish that two
measurements came from the same physical computer. These are saved
observations, not current availability. No live inventory, workload,
allocation, tuning or retained-chain update occurs. The results cannot
predict future throughput or establish that the declared workload runs.

## Save a workload once

Create a new file with the same hypothetical two-worker budget used for
capacity planning. The creator validates the budget before opening the
destination, refuses existing paths and runs no measurements.

```powershell
python -m holosim.hardware_workload_profile --output example.json --workers 2 --physical-cores 1 --logical-processors 2 --ram-mib 1024 --ram-per-worker-mib 256 --storage-mib 10240 --gpu-mib 2048
```

Reuse that file with compatible saved reports. Each command stands alone.

```powershell
python -m holosim.hardware_requirements two.json --profile example.json
python -m holosim.hardware_capacity_planning two.json --profile example.json
python -m holosim.hardware_engine two.json four.json --profile example.json --summary
```

Use exactly one profile or inline budget flags. Even an explicit default
conflicts with a profile. All three readers capture the profile once and
include its exact byte SHA-256 in profile_source alongside the original
report identities. Reformatting changes the digest. A digest identifies
bytes and cannot establish who chose a budget or whether it is realistic.

Version 1 uses UTF-8 JSON up to 1 MiB. The only fields are type
(hardware_workload_profile), version (integer 1), budget, accepted and
truth_claimed (both false), write_authority and execution_authority (both
NONE). Budget keys are the integer flags from
[hardware requirements](HARDWARE_REQUIREMENTS.md) with leading dashes
removed and other dashes replaced by underscores. Omitted workers default
to one, omitted per-worker amounts to zero. Unspecified resources impose
no constraint. At least one resource is required. Duplicate keys, unknown
fields, nulls, booleans in budgets and invalid amounts fail validation.

Profiles contain declarations only. They never launch workloads, change
settings or write to the retained chain. A successful calculation does
not prove compatibility, performance or successful allocation.
