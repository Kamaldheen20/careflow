; CareFlow Advanced - architecture-aware offline Windows installer
; Compile from the careflow-python project folder using a 32-bit Inno Setup installer compiler mode.
; Required: dist\CareFlow and x64 + ARM64 WebView2 standalone installers.
; Optional: dist-x86\CareFlow and the x86 WebView2 standalone installer.
#define IncludeX86 FileExists(AddBackslash(SourcePath) + "dist-x86\CareFlow\CareFlow.exe") && FileExists(AddBackslash(SourcePath) + "redist\MicrosoftEdgeWebView2RuntimeInstallerX86.exe")

[Setup]
AppId=CareFlow.Advanced.Desktop
AppName=CareFlow Advanced
AppVersion=1.0.1
AppPublisher=CareFlow
DefaultDirName={localappdata}\Programs\CareFlow
DisableDirPage=yes
DefaultGroupName=CareFlow
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
#if IncludeX86
ArchitecturesAllowed=x64compatible or x86os
#else
ArchitecturesAllowed=x64compatible
#endif
MinVersion=10.0
OutputDir=installer
OutputBaseFilename=CareFlow_Setup_Universal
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
Source: "redist\MicrosoftEdgeWebView2RuntimeInstallerARM64.exe"; Flags: dontcopy noencryption
#if IncludeX86
Source: "redist\MicrosoftEdgeWebView2RuntimeInstallerX86.exe"; Flags: dontcopy noencryption
#endif
Source: "dist\CareFlow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Check: IsX64Compatible
#if IncludeX86
Source: "dist-x86\CareFlow\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs; Check: IsX86OS
#endif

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
  WebViewInstallerX64 = 'MicrosoftEdgeWebView2RuntimeInstallerX64.exe';
  WebViewInstallerArm64 = 'MicrosoftEdgeWebView2RuntimeInstallerARM64.exe';
  WebViewInstallerX86 = 'MicrosoftEdgeWebView2RuntimeInstallerX86.exe';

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

function InstallerForArchitecture: String;
begin
  if IsArm64 then
    Result := WebViewInstallerArm64
  else if IsX64OS then
    Result := WebViewInstallerX64
  else
    Result := WebViewInstallerX86;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  ResultCode: Integer;
  InstallerName: String;
begin
  Result := '';
  if WebViewInstalled then
    Exit;

  try
    InstallerName := InstallerForArchitecture;
    ExtractTemporaryFile(InstallerName);
    if not Exec(
      ExpandConstant('{tmp}\') + InstallerName,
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
        'Exit code: ' + IntToStr(ResultCode) + '. Please retry after installing ' +
        'the correct Microsoft WebView2 Runtime.';
  except
    Result := 'Could not extract or install the offline WebView2 Runtime.';
  end;
end;

// Existing SQLite data and backups are outside the installation folder.
// No uninstall or update directive deletes these folders.
