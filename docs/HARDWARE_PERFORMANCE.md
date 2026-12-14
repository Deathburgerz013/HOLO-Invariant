# Measured CPU and memory workloads

Run from the checkout with Python 3.10 or later. This opt-in benchmark
uses CPU time and private RAM. Save work and keep background activity
comparable across runs. The command prints a JSON report to stdout.

```powershell
python -m holosim.hardware_performance --workers 2 --repeats 5
```

Defaults are two parallel workers and five measured batches. Choose two
or four workers and three to twenty repeats. The one-worker baseline
always runs first. Both modes use the same four jobs per batch. Each
spawned process allocates and touches two private 4 MiB buffers in addition
to interpreter overhead. A startup barrier precedes timing. Each workload
has one discarded warmup batch per mode. Parent wall time includes task
dispatch and collecting results. The run does not access a retained chain.

| Workload | Job | Counted work per batch |
|---|---|---|
| integer | 150,000 Python steps of (1664525 x + 1013904223) modulo 2^32, seeded by job index | 600,000 steps |
| read_sum | Python sum over a 4 MiB bytes object | 16 MiB |
| write_fill | 16 native memset fills of a 4 MiB bytearray | 256 MiB |
| copy | 16 memoryview assignments from bytes to a 4 MiB buffer | 256 MiB |
| sha256 | Four updates of a fresh SHA-256 state with a 4 MiB block | 64 MiB |

The source block repeats bytes 0 through 255. Each fill uses job index
plus pass index, both zero-based. Result checks compare ordered return
values against the single-worker warmup. Fill and copy return an endpoint
sum, which cannot validate the entire buffer. An inconsistent result or
nonpositive measured interval stops the run.

## Interpreting the report

- inventory_before gives context before the workload. Available resources
  can change during a run. The report includes device names and capacities.
- Each sample contains elapsed nanoseconds and the count of distinct
  processes returning results. Participation does not establish simultaneous
  execution, CPU affinity or how many physical cores ran the work.
- Median absolute deviation is the median distance from the median duration.
  Throughput is work per batch divided by the median duration in seconds.
  Divide byte rates by 1,048,576 for MiB/s. Copy counts payload once.
- Speedup is one-worker median time divided by parallel median time.
  Values below one indicate a slower parallel run for this workload.
  Ordering, contention, power state, cache reuse and runtime libraries
  can affect results. Recheck surprising differences across sessions.
- These are end-to-end Python workload measurements. They establish no
  peak CPU instruction rate, physical memory bandwidth, GPU speed, model
  inference rate or general hardware adequacy.
