; Compile after packaging/prepare.py and the PyInstaller onedir build.
; No startup task, service, auto-launch, camera use or profile deletion.
#include "version.iss"

[Setup]
AppId={{9775F2AA-5F2D-4828-9542-7DACD822ACDA}
AppName=Zone
AppVersion={#ZoneVersion}-beta.11
AppPublisher=Gramercy Systems 212 Inc
DefaultDirName={localappdata}\Programs\Zone
DefaultGroupName=Zone
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.22000
OutputDir=..\dist
OutputBaseFilename=Zone-{#ZoneVersion}-beta.11-Windows-x64-Setup
LicenseFile=installer-license.txt
SetupIconFile=zone.ico
UninstallDisplayIcon={app}\Zone.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=no
RestartApplications=no
DisableWelcomePage=no
UninstallDisplayName=Zone
VersionInfoVersion={#ZoneVersion}.11
VersionInfoCompany=Gramercy Systems 212 Inc
VersionInfoProductName=Zone
VersionInfoCopyright=Copyright 2026 Gramercy Systems 212 Inc

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
english.DesktopShortcut=Create a desktop shortcut
english.ReleaseCameraFailed=Could not ask Zone to release its camera. Close Zone and try again.
english.SafeUpdateFailed=Zone did not confirm a safe update. Its files have not been replaced. Close Zone and try again.
english.OpenAfterUpdate=Zone was updated. Open it from Start to continue; your settings are saved.
english.CloseBeforeUninstall=Close Zone before uninstalling so its camera and history can be released safely.

; Generated only against the selected local compiler and complete supplied
; CustomMessages. With no define, this installer offers English alone.
#ifdef ZoneInstallerLanguages
#include ZoneInstallerLanguages
#endif

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopShortcut}"; Flags: unchecked

[Files]
Source: "..\dist\Zone\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Zone"; Filename: "{app}\Zone.exe"
Name: "{userdesktop}\Zone"; Filename: "{app}\Zone.exe"; Tasks: desktopicon

; Intentionally no [Run] or [UninstallDelete]. Installation does not start
; tracking. Uninstall removes installed files and leaves the local profile.

[Code]
var
  PreparedUpdate: Boolean;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
  Existing: String;
begin
  Result := '';
  PreparedUpdate := False;
  Existing := ExpandConstant('{app}\Zone.exe');
  if FileExists(Existing) then begin
    if not Exec(Existing, '--prepare-update {#ZoneExeSHA256}', '', SW_HIDE, ewWaitUntilTerminated, Code) then
      Result := CustomMessage('ReleaseCameraFailed')
    else if Code = 0 then
      PreparedUpdate := True
    else if Code <> 10 then
      Result := CustomMessage('SafeUpdateFailed');
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Code: Integer;
begin
  if (CurStep = ssPostInstall) and PreparedUpdate then begin
    if not Exec(ExpandConstant('{app}\Zone.exe'), '--resume-update', '', SW_SHOWNORMAL, ewNoWait, Code) then
      MsgBox(CustomMessage('OpenAfterUpdate'), mbInformation, MB_OK);
  end;
end;

function InitializeUninstall(): Boolean;
var
  Code: Integer;
begin
  Result := Exec(ExpandConstant('{app}\Zone.exe'), '--prepare-update {#ZoneExeSHA256}', '', SW_HIDE, ewWaitUntilTerminated, Code);
  if Result then Result := (Code = 0) or (Code = 10);
  if not Result then MsgBox(CustomMessage('CloseBeforeUninstall'), mbError, MB_OK);
end;
