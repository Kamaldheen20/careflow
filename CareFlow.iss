; CareFlow Advanced - offline Windows x64 installer
; Compile from the careflow-python project folder.
; Prerequisite: redist\MicrosoftEdgeWebView2RuntimeInstallerX64.exe

[Setup]
AppId=CareFlow.Advanced.Desktop
AppName=CareFlow Advanced
AppVersion=1.0.0
AppPublisher=CareFlow
DefaultDirName={localappdata}\Programs\CareFlow
DisableDirPage=yes
DefaultGroupName=CareFlow
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64os
MinVersion=10.0
OutputDir=installer
OutputBaseFilename=CareFlow_Setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
UninstallDisplayName=CareFlow Advanced
UninstallDisplayIcon={app}\CareFlow.exe
CloseApplications=yes
RestartApplications=no

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: checkedonce

[Files]
Source: "redist\MicrosoftEdgeWebView2RuntimeInstallerX64.exe"; Flags: dontcopy noencryption
Source: "dist\CareFlow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\CareFlow"; Filename: "{app}\CareFlow.exe"; WorkingDir: "{app}"
Name: "{group}\Backup and Recovery"; Filename: "{app}\CareFlow.exe"; Parameters: "--maintenance"; WorkingDir: "{app}"
Name: "{group}\Uninstall CareFlow"; Filename: "{uninstallexe}"
Name: "{userdesktop}\CareFlow"; Filename: "{app}\CareFlow.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\CareFlow.exe"; Description: "Launch CareFlow"; Flags: nowait postinstall skipifsilent

[Code]
const
  WebViewKey = 'Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  WebViewInstaller = 'MicrosoftEdgeWebView2RuntimeInstallerX64.exe';

function WebViewInstalledAt(RootKey: Integer): Boolean;
var
  Version: String;
begin
  Result := False;
  if RegQueryStringValue(RootKey, WebViewKey, 'pv', Version) then
    Result := (Trim(Version) <> '') and (Version <> '0.0.0.0');
end;

function WebViewInstalled: Boolean;
begin
  Result := WebViewInstalledAt(HKLM32) or WebViewInstalledAt(HKCU);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
begin
  Result := '';
  if WebViewInstalled then
    Exit;

  try
    ExtractTemporaryFile(WebViewInstaller);
    if not Exec(
      ExpandConstant('{tmp}\') + WebViewInstaller,
      '/silent /install',
      '',
      SW_SHOW,
      ewWaitUntilTerminated,
      ResultCode
    ) then
    begin
      Result := 'Could not start the offline WebView2 Runtime installer.';
      Exit;
    end;

    if not WebViewInstalled then
      Result := 'WebView2 Runtime installation could not be verified. ' +
        'Exit code: ' + IntToStr(ResultCode) + '. Please retry setup ' +
        'after installing the included Microsoft WebView2 Runtime.';
  except
    Result := 'Could not extract or install the offline WebView2 Runtime.';
  end;
end;

// Existing SQLite data and backups are outside the installation folder.
// No uninstall or update directive deletes these folders.
