# Holo/Sim Windows executable (EnvPath)

This first distribution is a PyInstaller **one-directory** Windows console
application. It packages the EnvPath Python entry point and its discovered
runtime dependencies. It is not a native compiler, installer, signed release,
or replacement for the rest of the Holo/Sim development tools. Windows frozen
execution and compatibility with a computer without Python must be observed
separately from source tests.

## Build on Windows

Use a dedicated Windows Python 3.13 virtual environment. The packaging
dependency is deliberately separate from the project's normal test dependencies.
For example, from the repository root (adjust paths to unused folders):

```powershell
python -m venv D:\holo-exe-build-venv
& D:\holo-exe-build-venv\Scripts\python.exe -m pip install --no-cache-dir pyinstaller==6.22.3
& D:\holo-exe-build-venv\Scripts\python.exe tools/build_windows_executable.py --output D:\holo-exe-build-001
```

For a low-space C: drive, set TEMP and TMP to an existing D: directory during
virtual environment creation and dependency installation. The recipe itself
places PyInstaller's work, cache, spec, temporary and distribution directories
under the supplied output. The output must be a new absolute directory outside
the checkout; its parent must already exist. The recipe does not install
dependencies or publish artifacts. A failed build may leave its own partial
output; use a fresh folder on retry.

The resulting app is `D:\holo-exe-build-001\dist\HoloSim\HoloSim.exe`.
Keep the whole HoloSim directory, including `_internal`, together. Moving just
the executable is not supported. A pinned packaging tool is not a lock of all
transitive dependencies and does not imply identical builds.

PyInstaller build and platform documentation:
https://pyinstaller.org/en/stable/usage.html

## Configure and launch

Create a UTF-8 file named `HoloSim.json` next to HoloSim.exe. The following is
an example only; select the actual desired chain and editable project database
before starting. The launcher will not create a configuration or copy the
existing chain or projects for you.

```json
{
  "chain_file": "D:/Holo-Invariant/holo_memory.jsonl",
  "projects_file": "D:/HoloSim-data/projects.sqlite3",
  "model": "llama3.2:1b",
  "port": 8767
}
```

All four fields are required. Paths must be absolute, outside the application
directory, ending in .jsonl and .sqlite3 respectively. A missing chain stays
absent and displays zero retained records; select the correct file explicitly.
Projects use the existing EnvPath SQLite store, which can create its database
and parent when accessed. To reuse prior projects, select their actual existing
database instead. The launcher does not migrate, seed, or repair either source.
These checks are not a filesystem sandbox against concurrent local changes.

Double-click HoloSim.exe. It opens the existing EnvPath page using the system
browser and keeps a console visible; Ctrl+C in that console stops the server.
If the browser does not open, use the printed loopback URL. Closing a browser
tab does not stop the server. Stop another EnvPath instance using the selected
port before launch. A missing or invalid config or port binding failure is
reported in the console, not replaced with implicit defaults. On Windows
the workspace listener uses exclusive socket address binding rather than
address reuse. A conflicting launch fails without taking over the original
listener. A recently closed connection can delay reuse of the same port;
wait for it to release rather than overriding the binding. Other server
implementations, including the separate emulator and book servers, are not
changed by this correction.

Chat requires an independently running Ollama service and selected model.
No Ollama installation, model download, or service start is performed.
The existing local endpoint and CPU request behavior are reused. Internet
search/open remain disabled unless explicitly configured. Optional fields:
`"internet_search": "searxng"` (or `"brave"`), `"searxng_port": 8080` for
SearXNG only, and `"internet_open": true`. Existing provider requirements and
per-turn consent are unchanged. Emulator and separate Continuity Book server
configuration are not exposed by this first launcher; the original Python CLI
remains available for those options.

For diagnosis, HoloSim.exe accepts `--config ABSOLUTE_PATH` and
`--no-browser`. Other settings go in the config rather than arbitrary command
arguments. Do not put retained data or credentials in the application bundle.

## Validation before release

Run the source-level launcher tests and the normal full suite, then build on
Windows and run the actual distribution from outside the checkout with a
disposable configuration and chain. Confirm the page, explicit paths, evidence
search, project storage, browser launch, port conflict, and Ctrl+C shutdown.
Check the chain bytes before and after; test live Ollama separately. Confirm
that the bundled app launches without access to a development Python
installation before claiming that portability. Optional hardware/tool
behaviors, other operating systems, signed distribution, installer and
upgrades remain unvalidated. Do not commit the generated executable, runtime
folder or user configuration to the source repository.
