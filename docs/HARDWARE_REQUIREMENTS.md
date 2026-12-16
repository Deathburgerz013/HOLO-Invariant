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

## Plan whole instances

Use the same inputs to ask how many identical copies fit the declared
budgets. For example, each copy below needs one physical core, two logical
processors, 1536 MiB of RAM, 10 GiB of storage and 2 GiB on one GPU.

```powershell
python -m holosim.hardware_capacity_planning report.json --workers 2 --physical-cores 1 --logical-processors 2 --ram-mib 1024 --ram-per-worker-mib 256 --storage-mib 10240 --gpu-mib 2048
```

Each instance pays its own fixed cost once plus the per-worker cost for
each worker. Include overhead in the declared amounts. CPU minima become
exclusive counts per copy. Both scenarios use the same observed topology.
Neither measures idle cores or guarantees scheduling.

Divide each declared resource observation by its per-instance requirement
and round down. Omitted constraints do not participate. For a GPU budget
all copies must fit on a single reported NVIDIA device. Take the best
individual limit, never a sum. Device rows describe alternative placements.

The smallest known limit gives known_upper_bound. Missing observations
leave max_instances null unless a known zero rules out even one copy, or
the only uncertainty is GPU capacity and a measured GPU reaches the host
ceiling. With no known limits the upper bound is also null. Check
unknown_resources even when the count is known. A partially observed GPU
set may hide a tie. Only confirmed ties appear in known_limiting_resources.

Remaining amounts subtract the joint count times each cost. Null means
no resolved count, missing or omitted data, or a GPU that cannot host the
entire group. The available and total scenarios are independent. The
total scenario ignores current use. Neither scenario reserves resources,
predicts throughput or proves that a workload will run.

## Simulate hardware replacements

Use one saved v1 inventory or performance report and one saved
[workload profile](HARDWARE_ENGINE.md). Compare each proposed configuration
against the same original inputs. For example, try 32 GiB of RAM alone,
then a single 16 GiB GPU alone.

```powershell
python -m holosim.hardware_upgrade_simulation two.json --profile example.json --new-ram-mib 32768
python -m holosim.hardware_upgrade_simulation two.json --profile example.json --new-gpu-mib 16384
```

Combine flags to model simultaneous changes. Use --new-storage-mib for
the working volume. Each flag sets an absolute positive total in MiB,
bounded by signed 64-bit bytes. Supply at least one replacement. Repeated
flags and changes to resources absent from the workload are rejected.
A GPU replacement models one device in place of the entire reported
device set. No GPU capacities are pooled. CPU topology stays fixed.

The report binds both inputs by SHA-256. saved_totals describes the
original inventory. replacement_bytes lists only the changed inputs.
Compare baseline_total and hypothetical_total for the same declared
budget. instance_delta is hypothetical minus baseline, including zero
and negative results. If either count is unresolved the delta is null.
Inspect known_upper_bound, unknown_resources and known_limiting_resources
in each scenario. The capacity planner's tie and unknown rules apply.

These are total-capacity ceilings. Future free bytes, physical support,
performance, cost and workload success are unknown. No purchase advice,
hardware probe, benchmark, allocation, settings change or retained-chain
write occurs. Input hashes identify bytes without authenticating them.
Exit 0 includes inconclusive scenarios. Validation failures exit 1 and
argument syntax errors exit 2. Errors emit no partial JSON.

## Calculate requirements for a target number of instances

Start with a [saved workload profile](HARDWARE_ENGINE.md). The first
command calculates minimums alone. The second also checks a saved v1
inventory or the inventory embedded in a v1 performance report.

```powershell
python -m holosim.hardware_target_requirements --profile example.json --instances 8
python -m holosim.hardware_target_requirements two.json --profile example.json --instances 8
```

Each copy pays its own fixed cost and all its worker costs. Multiply
each declared CPU count by the target. For each memory or storage budget
the required bytes equal instances times (fixed MiB plus workers times
per-worker MiB) times 1,048,576. Worker count implies no CPU minimum.
The target and every declared product must fit a positive signed 64-bit
integer. Omitted requirements are null and impose no constraint.

For the two-worker example in HARDWARE_ENGINE.md, eight copies require
8 physical cores, 16 logical processors, 12 GiB RAM, 80 GiB working-volume
space and 16 GiB on one GPU. These are minimums under that declaration.

Without an inventory, source, available and total are null. With one,
each scenario lists every confirmed deficit and every unknown. Margins
use counts for CPU and bytes elsewhere. CPU topology applies to both
scenarios. Each GPU row is an alternative for the entire group. Any
reported NVIDIA device meeting the target suffices. A GPU deficit needs
a nonempty list with every device below target. Otherwise an unresolved
GPU requirement stays unknown. Any confirmed shortfall makes the scenario
DEFICIT, even alongside unknowns. Otherwise missing required observations
yield UNKNOWN and all declared constraints meeting the target yield MEETS.

SHA-256 identifies the captured input bytes. No measurement, benchmark
verification, allocation, proof of compatibility or purchase advice follows.
Exit 0 includes deficits and unknowns. Invalid data exits 1 and command
syntax errors exit 2. Errors emit no partial JSON.

## Combine different workloads

Supply one to 64 pairs of saved profile paths and positive copy counts.
Omit the inventory to calculate requirements alone. To check a saved
inventory or performance report, put its path before the workload flags.

For example, start with example.json from the [profile guide](HARDWARE_ENGINE.md).
Create a second hypothetical profile at a new path, then combine two copies
of the first profile with one copy of the second.

```powershell
python -m holosim.hardware_workload_profile --output second.json --physical-cores 2 --logical-processors 4 --ram-mib 4096 --gpu-mib 4096 --storage-mib 20480
python -m holosim.hardware_mixed_workloads two.json --workload example.json 2 --workload second.json 1
```

This mix declares 4 physical cores, 8 logical processors, 7 GiB RAM,
40 GiB working-volume space and 8 GiB on one GPU. These are example
budgets. Actual application consumption may differ.

Each entry retains its index, profile SHA-256, copy count, per-copy
declaration and scaled contribution. Repeated entries count again.
An identical path spelling reuses its first validated profile. The
64-entry cap bounds input work. Counts, products and sums must fit
positive signed 64-bit integers. Each copy pays its own fixed and worker
costs. A missing constraint adds nothing and remains null if all entries
omit it. Omission can understate real needs.

With an inventory, available and total use the target calculator's
comparison rules. Positive headroom is the amount left under the
declarations. CPU comparisons use topology only. All GPU costs must fit
together on one reported NVIDIA device. Device rows are alternatives.
Known deficits and unresolved constraints are both listed. Without an
inventory, source and both comparisons are null.

This offline calculation does not probe hardware, start applications,
reserve resources, update a retained chain or establish that workloads
can run together. Exit 0 includes deficits and unknowns. Invalid inputs
exit 1 and argument syntax errors exit 2 without partial JSON.
