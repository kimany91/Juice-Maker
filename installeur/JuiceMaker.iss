; Construit sortie\JuiceMaker-Setup.exe :  iscc /DVersion=0.0.1 installeur\JuiceMaker.iss
; Installation pour l'utilisateur seul : aucun droit administrateur n'est demandé.
#ifndef Version
  #error Donner la version : iscc /DVersion=0.0.1
#endif

[Setup]
AppId={{6B0E0C5B-7B0B-4B52-9C2B-3D5A1F7E8C01}
AppName=Juice Maker
AppVersion={#Version}
AppPublisher=Juice Maker
DefaultDirName={localappdata}\Programs\Juice Maker
DisableDirPage=yes
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\sortie
OutputBaseFilename=JuiceMaker-Setup
SetupIconFile=icone.ico
UninstallDisplayIcon={app}\JuiceMaker.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
; Sinon l'app ouverte en fin d'installation hérite de cette protection de Windows, qui lui interdit de
; suivre le lien de dossier créé par uv vers Python : plus aucun projet Python ne s'installe (erreur 448).
RedirectionGuard=no

[Languages]
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\JuiceMaker\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Juice Maker"; Filename: "{app}\JuiceMaker.exe"
Name: "{autodesktop}\Juice Maker"; Filename: "{app}\JuiceMaker.exe"

[Run]
Filename: "{app}\JuiceMaker.exe"; Description: "Ouvrir Juice Maker"; Flags: nowait postinstall skipifsilent
Filename: "{app}\JuiceMaker.exe"; Flags: nowait; Check: OuvrirDemande

[Code]
const
  CleWebView = 'Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';

{ /OUVRIR : ouvre l'app après une installation silencieuse (utilisé par tests/test_ouverture.py). }
function OuvrirDemande: Boolean;
var
  I: Integer;
begin
  Result := False;
  for I := 1 to ParamCount do
    if CompareText(ParamStr(I), '/OUVRIR') = 0 then
      Result := True;
end;

function OpenProcess(Acces: DWORD; Heritage: BOOL; Numero: DWORD): THandle; external 'OpenProcess@kernel32.dll stdcall';
function WaitForSingleObject(Objet: THandle; Delai: DWORD): DWORD; external 'WaitForSingleObject@kernel32.dll stdcall';
function CloseHandle(Objet: THandle): BOOL; external 'CloseHandle@kernel32.dll stdcall';

{ /APRES=numéro : une mise à jour lancée par Juice Maker attend qu'il ait fini de se fermer. }
function PrepareToInstall(var RedemarragePC: Boolean): String;
var
  Processus: THandle;
begin
  Result := '';
  Processus := OpenProcess($00100000, False, StrToIntDef(ExpandConstant('{param:APRES|0}'), 0));
  if Processus <> 0 then
  begin
    WaitForSingleObject(Processus, 30000);
    CloseHandle(Processus);
  end;
end;

function WebViewPresent: Boolean;
var
  Version: String;
begin
  Result := RegQueryStringValue(HKLM32, 'SOFTWARE\' + CleWebView, 'pv', Version)
    or RegQueryStringValue(HKCU, 'Software\' + CleWebView, 'pv', Version);
  Result := Result and (Version <> '') and (Version <> '0.0.0.0');
end;

{ La fenêtre utilise WebView2, déjà présent sur Windows 11 et la plupart des Windows 10.
  S'il manque, on l'installe ; en cas d'échec, Juice Maker s'ouvrira dans le navigateur. }
procedure CurStepChanged(Etape: TSetupStep);
var
  Code: Integer;
begin
  if (Etape = ssPostInstall) and not WebViewPresent then
    try
      DownloadTemporaryFile('https://go.microsoft.com/fwlink/p/?LinkId=2124703', 'webview2.exe', '', nil);
      Exec(ExpandConstant('{tmp}\webview2.exe'), '/silent /install', '', SW_HIDE, ewWaitUntilTerminated, Code);
    except
      Log('WebView2 non installé : ' + GetExceptionMessage);
    end;
end;

procedure CurUninstallStepChanged(Etape: TUninstallStep);
begin
  if (Etape = usPostUninstall) and DirExists(ExpandConstant('{localappdata}\JuiceMaker')) then
    if SuppressibleMsgBox('Supprimer aussi toutes les apps installées dans Juice Maker et leurs fichiers ?',
        mbConfirmation, MB_YESNO or MB_DEFBUTTON2, IDNO) = IDYES then
      DelTree(ExpandConstant('{localappdata}\JuiceMaker'), True, True, True);
end;
