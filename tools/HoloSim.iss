; Compiled from a fresh onedir build by build_windows_installer.py.
; The recipe prepends ReleaseId and DisplayVersion definitions.

[Setup]
AppId=HOLO-Invariant.EnvPath.Windows.CanyonBrockHaney
AppName=HoloSim
AppVersion={#DisplayVersion}
AppPublisher=Canyon Brock Haney
DefaultDirName={localappdata}\Programs\HoloSim
DefaultGroupName=HoloSim
DisableProgramGroupPage=yes
DisableDirPage=no
UsePreviousAppDir=yes
UninstallLogMode=append
SetupMutex=HOLO-Invariant.EnvPath.Windows.Setup
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
ArchitecturesInstallIn64BitMode=x64os
MinVersion=10.0
OutputDir=installer
OutputBaseFilename=HoloSimSetup
UninstallDisplayIcon={app}\releases\{#ReleaseId}\HoloSim.exe
CloseApplications=no
RestartApplications=no
WizardStyle=modern
Compression=lzma2
SolidCompression=yes

[Files]
Source: "onedir\dist\HoloSim\HoloSim.exe"; DestDir: "{app}\releases\{#ReleaseId}"; Flags: ignoreversion
Source: "onedir\dist\HoloSim\LICENSE"; DestDir: "{app}\releases\{#ReleaseId}"; Flags: ignoreversion
Source: "onedir\dist\HoloSim\_internal\*"; DestDir: "{app}\releases\{#ReleaseId}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\HoloSim\HoloSim"; Filename: "{app}\releases\{#ReleaseId}\HoloSim.exe"; Parameters: "--config ""{code:ConfigPath}"""; WorkingDir: "{app}\releases\{#ReleaseId}"
Name: "{userdesktop}\HoloSim"; Filename: "{app}\releases\{#ReleaseId}\HoloSim.exe"; Parameters: "--config ""{code:ConfigPath}"""; WorkingDir: "{app}\releases\{#ReleaseId}"

[Code]
var
  ConfigPage: TInputFileWizardPage;
  SelectedConfig: String;
  PreviousRoot: String;

procedure InitializeWizard;
begin
  PreviousRoot := GetPreviousData('InstallRoot', '');
  ConfigPage := CreateInputFilePage(wpSelectDir,
    'Select the existing HoloSim configuration',
    'Keep configuration and retained data outside the installation.',
    'Select an existing JSON configuration. Setup does not copy or modify it. Stop any running HoloSim before installation.');
  ConfigPage.Add('Configuration file:', 'JSON files|*.json', '.json');
  ConfigPage.Values[0] := GetPreviousData('ConfigPath', '');
end;

function ConfigPath(Param: String): String;
begin
  Result := SelectedConfig;
end;

function ConfigError: String;
var
  P, Root: String;
begin
  Result := 'Select an existing absolute JSON configuration outside the installation directory.';
  P := ConfigPage.Values[0];
  if Length(P) < 3 then Exit;
  if (P[2] <> ':') or (P[3] <> '\') then Exit;
  if CompareText(ExtractFileExt(P), '.json') <> 0 then Exit;
  if not FileExists(P) then Exit;
  P := ExpandFileName(P);
  Root := AddBackslash(ExpandFileName(WizardDirValue));
  if Pos(Lowercase(Root), Lowercase(P)) = 1 then Exit;
  SelectedConfig := P;
  Result := '';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  ErrorText: String;
begin
  Result := True;
  if CurPageID = ConfigPage.ID then
  begin
    ErrorText := ConfigError;
    if ErrorText <> '' then
    begin
      MsgBox(ErrorText, mbError, MB_OK);
      Result := False;
    end;
  end;
end;

function DirectoryHasEntries(Root: String): Boolean;
var
  Entry: TFindRec;
begin
  Result := False;
  if FindFirst(AddBackslash(Root) + '*', Entry) then
  begin
    try
      repeat
        if (Entry.Name <> '.') and (Entry.Name <> '..') then
        begin
          Result := True;
          Exit;
        end;
      until not FindNext(Entry);
    finally
      FindClose(Entry);
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Root, Target: String;
begin
  Result := ConfigError;
  if Result <> '' then Exit;
  Root := ExpandFileName(WizardDirValue);
  if PreviousRoot <> '' then
  begin
    if CompareText(AddBackslash(Root), AddBackslash(PreviousRoot)) <> 0 then
    begin
      Result := 'Keep the existing installation directory for an upgrade. Uninstall first to change it.';
      Exit;
    end;
  end
  else if FileExists(Root) or DirectoryHasEntries(Root) then
  begin
    Result := 'Select a new or empty dedicated directory for the first installation.';
    Exit;
  end;
  Target := ExpandConstant('{app}\releases\{#ReleaseId}');
  if DirExists(Target) or FileExists(Target) then
    Result := 'This build directory already exists. Use a newly built installer for an upgrade.';
end;

procedure RegisterPreviousData(PreviousDataKey: Integer);
begin
  SetPreviousData(PreviousDataKey, 'InstallRoot', ExpandFileName(WizardDirValue));
  SetPreviousData(PreviousDataKey, 'ConfigPath', SelectedConfig);
end;
