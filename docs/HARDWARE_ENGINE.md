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
