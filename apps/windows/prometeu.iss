; Instalador do Prometeu para Windows (Inno Setup 6). Compilado por montar.ps1, que passa
; /DFonte=<pasta montada>, /DAssistente=<imagens das telas> e /DVersao=<versão do wheel>.
; Instala só para o usuário (sem administrador) em %LOCALAPPDATA%\Programs\Prometeu.

#ifndef Fonte
  #error Passe /DFonte=<pasta montada por montar.ps1>
#endif
#ifndef Assistente
  #error Passe /DAssistente=<pasta das imagens geradas por montar.ps1>
#endif
#ifndef Versao
  #define Versao "0.0.0"
#endif

[Setup]
AppId={{6F3A4B7E-2C1D-4E8F-9A0B-5D7C3E1F2A94}
AppName=Prometeu
AppVersion={#Versao}
AppVerName=Prometeu {#Versao}
AppPublisher=Gabriel Almeida Resende
AppPublisherURL=https://github.com/resende-g/prometeu
DefaultDirName={localappdata}\Programs\Prometeu
DefaultGroupName=Prometeu
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputBaseFilename=Prometeu-Setup-{#Versao}
SetupIconFile={#Fonte}\prometeu-busto.ico
UninstallDisplayIcon={app}\prometeu-busto.ico
UninstallDisplayName=Prometeu
LicenseFile={#Fonte}\LICENSE.txt
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
WizardSmallImageFile={#Assistente}\pequena-*.bmp
WizardImageFile={#Assistente}\lateral-*.bmp
; No fim, avisa o Explorer para reler os ícones (atalho fixado na barra de tarefas incluído).
ChangesAssociations=yes
CloseApplications=yes

[Languages]
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "Criar um atalho na Área de Trabalho"; GroupDescription: "Atalhos:"

[Files]
Source: "{#Fonte}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; Atualização por cima: sem isto, arquivos que saíram da versão nova ficariam para trás.
Type: filesandordirs; Name: "{app}\python\Lib\site-packages"

[Icons]
Name: "{autoprograms}\Prometeu"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m prometeu.app"; WorkingDir: "{app}"; IconFilename: "{app}\prometeu-busto.ico"; AppUserModelID: "Resende.Prometeu"; Comment: "O universo do seu conhecimento"
Name: "{autoprograms}\Prometeu (trocar o vault)"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m prometeu.app --escolher-vault"; WorkingDir: "{app}"; IconFilename: "{app}\prometeu-busto.ico"; AppUserModelID: "Resende.Prometeu"
Name: "{autodesktop}\Prometeu"; Filename: "{app}\python\pythonw.exe"; Parameters: "-m prometeu.app"; WorkingDir: "{app}"; IconFilename: "{app}\prometeu-busto.ico"; AppUserModelID: "Resende.Prometeu"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: "-m prometeu.app"; WorkingDir: "{app}"; Description: "Abrir o Prometeu"; Flags: nowait postinstall skipifsilent
; "Atualizar agora" (src/prometeu/application/atualizar.py) instala com /SILENT /REABRIR=1.
Filename: "{app}\python\pythonw.exe"; Parameters: "-m prometeu.app"; WorkingDir: "{app}"; Flags: nowait skipifnotsilent; Check: PediuParaReabrir

[UninstallDelete]
; caches .pyc criados ao rodar; a configuração (%APPDATA%\Prometeu) e o vault não são tocados
Type: filesandordirs; Name: "{app}\python"

[Code]
function PediuParaReabrir: Boolean;
begin
  Result := ExpandConstant('{param:REABRIR|0}') = '1';
end;
