# Hardware inventory

Run from the checkout in the environment you want to inspect.

```powershell
python -m holosim.hardware_inventory
```

The command prints JSON to stdout. It makes no changes to hardware settings,
runs no load test and appends nothing to the retained chain. It does not
request hostnames, serial numbers or device UUIDs. The reported model names
and capacities may still identify a machine. Review before sharing.

## Reading the result

- OS, release and machine architecture reuse the performance observation
  environment fields. Logical processor count comes from Python's
  os.cpu_count(). Neither model text nor logical count supplies missing
  physical topology. Virtual machines and containers may expose a subset
  of hardware or report more resources than a process can use.
- Windows queries local processor, OS and video controller classes through
  Windows PowerShell CIM without profiles. Core counts are summed across
  reported processors. TotalVisibleMemorySize and FreePhysicalMemory are
  converted to bytes by multiplying by 1024. This is OS-visible physical
  memory. Installed module capacity and reclaimable memory can differ.
- Linux reads physical ID and core ID pairs from /proc/cpuinfo and
  MemTotal and MemAvailable from /proc/meminfo. Linux available memory
  and Windows free physical memory use different definitions.
- working_volume covers only the filesystem containing the working
  directory. Its values come from shutil.disk_usage.
- display_adapters lists Windows controller names. nvidia_smi independently
  reports NVIDIA names and total and free memory converted from MiB to bytes
  when the utility is present in the Windows system directory or /usr/bin.
  Never sum these lists or pair them by position. Other GPU memory and
  general Linux adapter enumeration are outside this first pass.
- available_percent is 100 times available bytes divided by total bytes,
  rounded to two decimals. Missing readings are null (UNKNOWN). Zero free
  bytes is a real observation. An inconsistent free value above total is
  discarded. Each external query has a 15-second timeout. Missing tools,
  timeouts or unavailable providers can yield partial results.

The completion timestamp follows sequential observations. This is neither
an atomic snapshot nor a benchmark. No prediction of throughput, supported
workloads, upgrade requirements or physical design follows from it.
