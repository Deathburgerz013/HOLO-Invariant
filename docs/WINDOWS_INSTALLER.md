# Holo/Sim Windows installer

This recipe creates an unsigned, per-user Windows x64 setup executable for the
existing EnvPath onedir distribution. It uses the installed Inno Setup compiler
and makes no automatic network requests, model downloads, repository commits,
or release uploads. It does not install or start Ollama.

## Build

Use the dedicated Windows Python/PyInstaller environment described in
[WINDOWS_EXECUTABLE.md](WINDOWS_EXECUTABLE.md). Install Inno Setup 6.7.4
separately from its official download page:

https://jrsoftware.org/inno-setup/downloads

Check the vendor's signature and license terms before installing the compiler.
Select a writable D: directory if space is limited. Supply the actual installed
compiler path (the following D: location is only an example):

```powershell
& D:\holo-exe-build-venv\Scripts\python.exe tools/build_windows_installer.py --output D:\holo-installer-build-001 --compiler 'D:\Inno Setup 6\ISCC.exe' --version 0.4.9
```

The output must be a new absolute directory outside the checkout. The new
recipe invokes the existing onedir recipe inside it, rather than taking a
previously configured app or a user data folder as input. It checks the
generated bundle root, x64 PE machine field, entry types and selected data
file names before compilation. The installer script includes only the
generated executable, license and runtime directory. No supplied config or
retained data is copied. These checks do not authenticate the compiler or
prove that arbitrary bundled code contains no secrets.

The generated `HoloSim.iss`, onedir build and setup executable remain under
the supplied output. The setup executable is
`D:\holo-installer-build-001\installer\HoloSimSetup.exe`.
The caller-supplied numeric display version is not a source identity, and the
random build directory identifier is not a commit hash or version ordering.
A failed build may leave partial output; retry in a fresh directory.

## Install and launch

1. Stop any running HoloSim instance with Ctrl+C. Setup does not force-stop
   processes. Use a dedicated new or empty application directory, such as
   `D:\HoloSim-Installed`.
2. Create or choose a persistent **existing** JSON configuration, following
   the launcher documentation. For example, put it at
   `D:\HoloSim-data\HoloSim.json`; both storage paths must be outside the
   entire installation directory. This first installer intentionally requires
   an operator-prepared configuration, not a generated default or migrated
   database.
3. Run HoloSimSetup.exe. Choose the app directory and browse to the existing
   external JSON configuration. The wizard verifies the file exists and
   rejects an ordinary lexical path within the selected application directory.
   It does not parse that file, resolve filesystem aliases, or guarantee the
   storage path selections are valid; the existing launcher performs its own
   checks at launch. Choose real absolute local paths, not aliases or junctions.
4. Setup creates a desktop and Start menu shortcut. Both target the installed
   release executable with the explicit external `--config` argument.
   Open either shortcut to launch. The installed executable itself still has
   the existing sidecar-config default if invoked without arguments. Setup
   does not start the application on completion.

Setup uses per-user installation mode, a stable application identifier and
a fresh `releases\<build-id>` directory. It remembers the selected install
root and config **path** using Inno Setup's previous-data mechanism; it does
not store the config contents. Configuration, chain, projects, Ollama,
and browser-managed data are not installation payloads.

## Upgrade and uninstall

Stop HoloSim before either operation. Build a new installer, run it, keep the
same installation root, and confirm the previous external config selection.
The new installer uses a distinct release directory and updates the two
shortcuts to point there. The old release is not recursively deleted or
overwritten. Running the same installer again against its existing release
directory is rejected; build a fresh installer instead. There is no
automatic downgrade selection, rollback guarantee, release cleanup,
or data migration in this scope.

Inno Setup records installer-managed files for uninstallation under its
stable application identifier. Use Windows Installed apps or the installed
uninstaller to remove the application. The script has no recursive delete,
uninstall-data action, or automatic execution entries. It never manages the
external config, evidence chain, or project database. Earlier installer-managed
release files may remain after an interrupted or unsuccessful operation;
do not treat uninstall as a general filesystem cleanup tool.
Keep backups of user data independently of the application.

## Required live validation

Source tests exercise safe build construction and inspect the script; they
do not compile Pascal Script or prove the wizard, shortcut, upgrade, or
uninstaller works on Windows. Before claiming this scope complete:

- Build the actual setup with the selected Inno compiler.
- Use a disposable external config and data directory and an unused install
  root. Confirm first installation, both shortcuts and local HTTP startup.
- Save a test project, stop HoloSim, build a second installer, select the same
  config and root, confirm shortcuts target the new release and the project
  survives. Confirm no old-release overwrite and no implicit chain creation.
- Stop HoloSim and uninstall. Confirm application/shortcuts are removed as
  observed and config, chain (if supplied) and project database remain
  byte-for-byte unchanged across uninstall.
- Separately test a clean Windows x64 environment with no development Python
  before claiming clean-machine portability. Signing, release publication,
  unattended install, non-x64 Windows and other platforms remain unvalidated.

Inno Setup reference: https://jrsoftware.org/ishelp/
