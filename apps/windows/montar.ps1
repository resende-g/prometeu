# Monta o instalador do Prometeu para Windows (x64). Rode na raiz do repositório, no Windows,
# com Python 3.13, Node 22 e Inno Setup 6. Saída: build\windows\Prometeu-Setup-<versão>.exe
#
# 1. compila a interface web (web/frontend → src/prometeu/web/static);
# 2. gera o wheel do Prometeu;
# 3. baixa o Python 3.13 oficial do NuGet e confere o SHA-256;
# 4. instala nele as dependências travadas por hash, o pywebview e o wheel;
# 5. confere que o Python embutido importa tudo e roda o prometeu;
# 6. gera as imagens das telas e compila o instalador com o Inno Setup.
#
# Com -SoPasta, para na pasta build\windows\app, sem o instalador (é o que o pacote MSIX usa).
param([switch]$SoPasta)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest

$PythonVersao = "3.13.17"
$PythonSha256 = "dce409744b088f94c6e37ba41f8100c384c27e029e843237364c602d30d475e5"
$PythonUrl = "https://api.nuget.org/v3-flatcontainer/python/$PythonVersao/python.$PythonVersao.nupkg"

$raiz = (Resolve-Path "$PSScriptRoot\..\..").Path
$saida = Join-Path $raiz "build\windows"
$app = Join-Path $saida "app"
$python = Join-Path $app "python"

function Rodar([string]$exe, [string[]]$argumentos) {
    & $exe @argumentos
    if ($LASTEXITCODE -ne 0) { throw "Falhou: $exe $($argumentos -join ' ') (código $LASTEXITCODE)" }
}

if (Test-Path $saida) { Remove-Item -Recurse -Force $saida }
New-Item -ItemType Directory -Force $app | Out-Null

# 1. interface web
Push-Location (Join-Path $raiz "web\frontend")
try {
    Rodar "npm" @("ci", "--no-audit", "--no-fund")
    Rodar "npm" @("run", "build:prod")
} finally { Pop-Location }

# 2. wheel
Rodar "python" @("-m", "pip", "install", "--quiet", "build==1.6.0")
Rodar "python" @("-m", "build", "--wheel", "--outdir", (Join-Path $saida "dist"), $raiz)
$wheel = (Get-ChildItem (Join-Path $saida "dist") -Filter "prometeu-*.whl" | Select-Object -First 1).FullName
$versao = ((Split-Path $wheel -Leaf) -split "-")[1]

# 3. Python oficial (pacote NuGet "python"), com o hash conferido
$pacote = Join-Path $saida "python.zip"
Invoke-WebRequest -Uri $PythonUrl -OutFile $pacote -UseBasicParsing
$hash = (Get-FileHash $pacote -Algorithm SHA256).Hash
if ($hash -ine $PythonSha256) { throw "SHA-256 do Python não confere: $hash" }
$nuget = Join-Path $saida "nuget"
Expand-Archive -Path $pacote -DestinationPath $nuget
Move-Item (Join-Path $nuget "tools") $python

# 4. dependências travadas por hash e o próprio Prometeu
$py = Join-Path $python "python.exe"
$pip = @("-m", "pip", "install", "--no-warn-script-location", "--disable-pip-version-check")
Rodar $py ($pip + @("--require-hashes", "-r", (Join-Path $raiz "requirements.lock")))
Rodar $py ($pip + @("--require-hashes", "-r", (Join-Path $raiz "requirements-mcp.lock")))
Rodar $py ($pip + @("--require-hashes", "--no-deps", "-r", (Join-Path $PSScriptRoot "requirements-app.lock")))
Rodar $py ($pip + @("--no-deps", $wheel))

# 5. conferências do que vai no instalador
Rodar $py @("-c", "import webview, clr, prometeu.app, prometeu.web.server; print('ok')")
Rodar $py @("-m", "prometeu", "--help")
if (-not (Test-Path (Join-Path $python "Lib\site-packages\prometeu\web\static\favicon.ico"))) {
    throw "A interface web não entrou no pacote."
}

# Os atalhos usam prometeu-busto.ico: com nome novo, o Windows não reaproveita a imagem antiga que
# guardou de prometeu.ico. O nome antigo continua, para quem fixou o Prometeu na barra de tarefas.
$icone = Join-Path $raiz "apps\desktop\src-tauri\icons\icon.ico"
Copy-Item $icone (Join-Path $app "prometeu-busto.ico")
Copy-Item $icone (Join-Path $app "prometeu.ico")
Copy-Item (Join-Path $PSScriptRoot "prometeu.cmd") (Join-Path $app "prometeu.cmd")
Copy-Item (Join-Path $raiz "LICENSE") (Join-Path $app "LICENSE.txt")
Copy-Item (Join-Path $raiz "NOTICE") (Join-Path $app "NOTICE.txt")

# Avisos de licença. O Python traz o dele em python\LICENSE.txt, e cada biblioteca Python, em
# <biblioteca>.dist-info; licencas-de-terceiros.txt tem os que faltam nelas.
$licencas = Join-Path $app "licencas"
New-Item -ItemType Directory -Force $licencas | Out-Null
Copy-Item (Join-Path $python "Lib\site-packages\prometeu\web\static\licencas.txt") (Join-Path $licencas "interface.txt")
Copy-Item (Join-Path $PSScriptRoot "licencas-de-terceiros.txt") $licencas

if ($SoPasta) { Write-Host "Pasta: $app"; return }

# 6. instalador, com o busto nas telas dele
$assistente = Join-Path $saida "assistente"
Rodar $py @((Join-Path $raiz "docs\brand\gerar_icones.py"), "--assistente", $assistente)
$iscc = Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"
if (-not (Test-Path $iscc)) { $iscc = "iscc" }
Rodar $iscc @("/Qp", "/DFonte=$app", "/DVersao=$versao", "/DAssistente=$assistente", "/O$saida", (Join-Path $PSScriptRoot "prometeu.iss"))
Get-ChildItem $saida -Filter "Prometeu-Setup-*.exe" | ForEach-Object { Write-Host "Instalador: $($_.FullName)" }
