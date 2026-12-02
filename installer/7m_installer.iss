; LEGACY — not used. It kept originals in <game>\_7M_backup, which CONSTITUTION_7M.md
; pillar 2 item 14 forbids. scripts/build_installer.py now builds the themed installer
; from installer/app/Installer7M.cs instead.
;
; 7M localization installer template (Inno Setup 6). Generated values come from
; scripts/build_installer.py through #define lines in the generated header.
; Never edit a generated copy by hand; edit this template or the game's JSON.

#include "game.iss"

[Setup]
AppId={#AppId}
AppName={#AppTitle}
AppVersion={#AppVersion}
AppPublisher=تعريبات 7M
VersionInfoDescription={#AppTitle}
DefaultDirName={code:GuessGameDir}
DirExistsWarning=no
AppendDefaultDirName=no
UsePreviousAppDir=yes
DisableProgramGroupPage=yes
CreateUninstallRegKey=yes
UninstallDisplayName={#AppTitle}
UninstallFilesDir={app}\_7M_uninstall
PrivilegesRequired=admin
OutputDir={#OutputDir}
OutputBaseFilename={#OutputName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ShowLanguageDialog=no
InfoAfterFile={#GuideFile}
#ifdef WizardImage
WizardImageFile={#WizardImage}
#endif
#ifdef WizardSmallImage
WizardSmallImageFile={#WizardSmallImage}
#endif

[Languages]
Name: "ar"; MessagesFile: "{#ArabicIsl}"

[Messages]
ar.SelectDirLabel3=اختر مجلد تثبيت اللعبة (المجلد الذي فيه {#MarkerFile}).
ar.SelectDirBrowseLabel=إذا لم يكن المسار صحيحاً فاضغط «استعراض» واختر مجلد اللعبة.

[Files]
Source: "{#PayloadDir}\*"; DestDir: "{app}"; Flags: ignoreversion overwritereadonly recursesubdirs createallsubdirs uninsneveruninstall

[Code]
const
  BackupDir = '_7M_backup';

#include "files.iss"

function Lower(const S: String): String;
begin
  Result := Lowercase(S);
end;

function IsGameDir(const Dir: String): Boolean;
begin
  Result := (Dir <> '') and FileExists(AddBackslash(Dir) + '{#MarkerFile}');
end;

{ Steam: the default library plus every "path" in libraryfolders.vdf }
function FindSteamDir(): String;
var
  SteamPath, Vdf, Line, P: String;
  Lines: TArrayOfString;
  I, Q1, Q2: Integer;
begin
  Result := '';
  if '{#SteamFolder}' = '' then Exit;
  if not RegQueryStringValue(HKCU, 'Software\Valve\Steam', 'SteamPath', SteamPath) then
    if not RegQueryStringValue(HKLM, 'SOFTWARE\WOW6432Node\Valve\Steam', 'InstallPath', SteamPath) then Exit;
  StringChangeEx(SteamPath, '/', '\', True);
  P := AddBackslash(SteamPath) + 'steamapps\common\{#SteamFolder}';
  if IsGameDir(P) then begin Result := P; Exit; end;
  Vdf := AddBackslash(SteamPath) + 'steamapps\libraryfolders.vdf';
  if not LoadStringsFromFile(Vdf, Lines) then Exit;
  for I := 0 to GetArrayLength(Lines) - 1 do begin
    Line := Trim(Lines[I]);
    if Pos('"path"', Lower(Line)) = 1 then begin
      Delete(Line, 1, 6);
      Q1 := Pos('"', Line);
      if Q1 > 0 then begin
        Delete(Line, 1, Q1);
        Q2 := Pos('"', Line);
        if Q2 > 0 then begin
          P := Copy(Line, 1, Q2 - 1);
          StringChangeEx(P, '\\', '\', True);
          P := AddBackslash(P) + 'steamapps\common\{#SteamFolder}';
          if IsGameDir(P) then begin Result := P; Exit; end;
        end;
      end;
    end;
  end;
end;

{ Epic: each launcher manifest names its InstallLocation }
function FindEpicDir(): String;
var
  FindRec: TFindRec;
  Dir, Text, Key, P: String;
  Raw: AnsiString;
  K, E: Integer;
begin
  Result := '';
  if '{#EpicFolder}' = '' then Exit;
  P := ExpandConstant('{commonpf}\Epic Games\{#EpicFolder}');
  if IsGameDir(P) then begin Result := P; Exit; end;
  Dir := ExpandConstant('{commonappdata}\Epic\EpicGamesLauncher\Data\Manifests\');
  if FindFirst(Dir + '*.item', FindRec) then
  try
    repeat
      if LoadStringFromFile(Dir + FindRec.Name, Raw) then begin
        Text := String(Raw);
        Key := '"InstallLocation": "';
        K := Pos(Key, Text);
        if K > 0 then begin
          P := Copy(Text, K + Length(Key), 1024);
          E := Pos('"', P);
          if E > 0 then begin
            P := Copy(P, 1, E - 1);
            StringChangeEx(P, '\\', '\', True);
            if (Pos(Lower('{#EpicFolder}'), Lower(P)) > 0) and IsGameDir(P) then begin
              Result := P; Exit;
            end;
          end;
        end;
      end;
    until not FindNext(FindRec);
  finally
    FindClose(FindRec);
  end;
end;

function GuessGameDir(Param: String): String;
begin
  Result := FindSteamDir();
  if Result = '' then Result := FindEpicDir();
  if Result = '' then Result := ExpandConstant('{#FallbackDir}');
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and not IsGameDir(WizardDirValue) then begin
    MsgBox('هذا ليس مجلد اللعبة: لم يُعثر فيه على {#MarkerFile}.' + #13#10 +
           'اختر المجلد الصحيح لتثبيت اللعبة.', mbError, MB_OK);
    Result := False;
  end;
end;

procedure ClearReadOnly(const Path: String);
var
  Code: Integer;
begin
  if FileExists(Path) then
    Exec(ExpandConstant('{sys}\attrib.exe'), '-r "' + Path + '"', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

{ Keep the files found before the first install, once; a reinstall never overwrites them }
procedure BackupOriginals();
var
  I: Integer;
  Src, Dst: String;
begin
  for I := 0 to GetArrayLength(GameFiles) - 1 do begin
    Src := ExpandConstant('{app}\') + GameFiles[I];
    Dst := ExpandConstant('{app}\' + BackupDir + '\') + GameFiles[I];
    if FileExists(Src) and not FileExists(Dst) and not FileExists(Dst + '.absent') then begin
      ForceDirectories(ExtractFileDir(Dst));
      if not FileCopy(Src, Dst, False) then
        RaiseException('تعذر حفظ نسخة من ' + GameFiles[I]);
    end else if not FileExists(Src) and not FileExists(Dst) and not FileExists(Dst + '.absent') then begin
      ForceDirectories(ExtractFileDir(Dst));
      SaveStringToFile(Dst + '.absent', '', False);
    end;
    ClearReadOnly(Src);
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssInstall then BackupOriginals();
end;

procedure RestoreOriginals();
var
  I: Integer;
  Target, Saved: String;
begin
  for I := 0 to GetArrayLength(GameFiles) - 1 do begin
    Target := ExpandConstant('{app}\') + GameFiles[I];
    Saved := ExpandConstant('{app}\' + BackupDir + '\') + GameFiles[I];
    ClearReadOnly(Target);
    if FileExists(Saved) then begin
      if not FileCopy(Saved, Target, False) then
        MsgBox('تعذرت استعادة ' + GameFiles[I] + '. استخدم «التحقق من سلامة الملفات» في المنصة.', mbError, MB_OK);
    end else if FileExists(Saved + '.absent') then
      DeleteFile(Target);
  end;
  DelTree(ExpandConstant('{app}\' + BackupDir), True, True, True);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then RestoreOriginals();
end;
