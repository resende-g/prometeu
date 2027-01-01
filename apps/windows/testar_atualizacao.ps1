# Testa "Atualizar agora" de ponta a ponta com o instalador recém-montado (roda no CI, depois de
# montar.ps1). ATENÇÃO: instala e desinstala o Prometeu do usuário atual e troca a configuração
# dele; não rode na sua máquina.
#
# 1. instala em silêncio e aponta a configuração para um vault de teste;
# 2. abre o aplicativo, confere que a janela tem o ícone do Prometeu (e não o do Python) e abre um
#    segundo processo do mesmo Python (como o MCP de um cliente de IA);
# 3. chama, no Python instalado, a mesma função do botão, com o instalador;
# 4. confere que os processos antigos fecharam, que não sobrou arquivo da versão anterior, que a
#    configuração e o vault ficaram e que o aplicativo abriu de novo sozinho.
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
if (-not $env:CI) { throw "Este teste troca a instalação do usuário; rode só no CI." }

$raiz = (Resolve-Path "$PSScriptRoot\..\..").Path
$instalador = (Get-ChildItem (Join-Path $raiz "build\windows") -Filter "Prometeu-Setup-*.exe" | Select-Object -First 1).FullName
$app = Join-Path $env:LOCALAPPDATA "Programs\Prometeu"
$python = Join-Path $app "python\python.exe"
$pythonw = Join-Path $app "python\pythonw.exe"
$temp = Join-Path ([IO.Path]::GetTempPath()) "prometeu-teste-atualizacao"

function Conferir([bool]$certo, [string]$oque) {
    if (-not $certo) { throw "Falhou: $oque" }
    Write-Host "ok: $oque"
}
function Aplicativos {
    # Quem chama usa @(Aplicativos): sem nenhum processo, o PowerShell devolve $null.
    @(Get-CimInstance Win32_Process -Filter "Name='pythonw.exe'" |
        Where-Object { $_.ExecutablePath -eq $pythonw -and $_.CommandLine -like "*prometeu.app*" })
}

Add-Type -AssemblyName System.Drawing
Add-Type -Namespace Prometeu -Name Janela -MemberDefinition @'
[DllImport("user32.dll", EntryPoint = "SendMessageW")]
public static extern IntPtr SendMessage(IntPtr janela, int mensagem, IntPtr w, IntPtr l);
'@
function Desenho([IntPtr]$icone) {
    # Os pontos do ícone, para comparar dois que o sistema já abriu.
    $imagem = [Drawing.Icon]::FromHandle($icone).ToBitmap()
    $pontos = foreach ($y in 0..($imagem.Height - 1)) {
        foreach ($x in 0..($imagem.Width - 1)) { $imagem.GetPixel($x, $y).ToArgb() }
    }
    "$($imagem.Width)x$($imagem.Height):$($pontos -join ',')"
}

# 1. primeira instalação
$p = Start-Process $instalador "/VERYSILENT /SUPPRESSMSGBOXES /SP- /NORESTART" -PassThru -Wait
Conferir ($p.ExitCode -eq 0) "primeira instalação"
Conferir (Test-Path $python) "Python embutido no lugar"
$atalho = Join-Path ([Environment]::GetFolderPath("Programs")) "Prometeu.lnk"
$iconeDoAtalho = ((New-Object -ComObject WScript.Shell).CreateShortcut($atalho).IconLocation -split ",")[0]
$iconeNovo = Join-Path $raiz "apps\desktop\src-tauri\icons\icon.ico"
Conferir ((Split-Path $iconeDoAtalho -Leaf) -eq "prometeu-busto.ico") "o atalho usa o ícone do busto"
foreach ($i in @($iconeDoAtalho, (Join-Path $app "prometeu.ico"))) {
    Conferir ((Get-FileHash $i).Hash -eq (Get-FileHash $iconeNovo).Hash) "$(Split-Path $i -Leaf) é o ícone atual"
}
foreach ($aviso in @(@("interface.txt", "react-dom"), @("licencas-de-terceiros.txt", "Microsoft Corporation"))) {
    $texto = Get-Content -Raw (Join-Path $app "licencas\$($aviso[0])")
    Conferir ($texto.Contains($aviso[1])) "licencas\$($aviso[0]) tem o aviso de $($aviso[1])"
}
Start-Sleep -Seconds 2
Conferir (@(Aplicativos).Count -eq 0) "instalação silenciosa comum não abre o aplicativo"

$vault = Join-Path $temp "vault"
New-Item -ItemType Directory -Force $vault | Out-Null
Set-Content (Join-Path $vault "nota.md") "# Nota de teste"
$config = Join-Path $env:APPDATA "Prometeu\app.json"
New-Item -ItemType Directory -Force (Split-Path $config) | Out-Null
[IO.File]::WriteAllText($config, (@{ vault = $vault } | ConvertTo-Json))
$velho = Join-Path $app "python\Lib\site-packages\sobra_da_versao_antiga.py"
Set-Content $velho "x = 1"

# 2. processos usando a instalação
$janela = Start-Process $pythonw "-m prometeu.app" -WorkingDirectory $app -PassThru
$mcp = Start-Process $python '-c "import sqlite3, time; time.sleep(900)"' -PassThru -WindowStyle Hidden
Start-Sleep -Seconds 8
Conferir (-not $mcp.HasExited) "processo parecido com o MCP rodando"
Conferir (-not $janela.HasExited) "aplicativo aberto antes de atualizar"
$prazo = (Get-Date).AddSeconds(40)
do {
    Start-Sleep -Seconds 1
    $janela.Refresh()
} until ($janela.MainWindowHandle -ne 0 -or (Get-Date) -gt $prazo)
Conferir ($janela.MainWindowHandle -ne 0) "a janela apareceu"
$favicon = [Drawing.Icon]::new((Join-Path $app "python\Lib\site-packages\prometeu\web\static\favicon.ico"))
$doPython = [Drawing.Icon]::ExtractAssociatedIcon($pythonw)
# WM_GETICON (0x7F) com ICON_BIG (1): o que a barra de tarefas e o Alt+Tab mostram.
$naJanela = [Prometeu.Janela]::SendMessage($janela.MainWindowHandle, 0x7F, [IntPtr]1, [IntPtr]::Zero)
Conferir ($naJanela -ne [IntPtr]::Zero) "a janela tem ícone próprio"
Conferir ((Desenho $naJanela) -ne (Desenho $doPython.Handle)) "o ícone da janela não é o do Python"
Conferir ((Desenho $naJanela) -eq (Desenho $favicon.Handle)) "o ícone da janela é o do Prometeu"

# 3. a mesma chamada do botão
$baixado = Join-Path $temp (Split-Path $instalador -Leaf)
Copy-Item $instalador $baixado
$codigo = Join-Path $temp "atualizar.py"
Set-Content $codigo @'
import sys
from pathlib import Path
from prometeu.application import atualizar
assert atualizar.pasta_da_instalacao() is not None, sys.executable
atualizar.abrir_instalador(Path(sys.argv[1]))
'@
$inicio = Get-Date
& $python $codigo $baixado
Conferir ($LASTEXITCODE -eq 0) "a instalação se reconhece e abre o instalador"

# 4. resultado
$fim = $inicio.AddMinutes(5)
do {
    Start-Sleep -Seconds 2
    $reabertos = @(Aplicativos | Where-Object { $_.ProcessId -ne $janela.Id -and $_.CreationDate -gt $inicio })
} until ($reabertos.Count -gt 0 -or (Get-Date) -gt $fim)
$log = [IO.Path]::ChangeExtension($baixado, ".log")
if ($reabertos.Count -eq 0 -and (Test-Path $log)) { Get-Content $log -Tail 60 }
Conferir ($reabertos.Count -gt 0) "o aplicativo abriu de novo sozinho"
Conferir $janela.HasExited "a janela antiga fechou"
Conferir $mcp.HasExited "o processo que usava o Prometeu fechou"
Conferir (-not (Test-Path $velho)) "não sobrou arquivo da versão anterior"
Conferir ((Get-Content $config -Raw | ConvertFrom-Json).vault -eq $vault) "a configuração ficou"
Conferir (Test-Path (Join-Path $vault "nota.md")) "o vault ficou"
Start-Sleep -Seconds 6
Conferir ($null -ne (Get-Process -Id $reabertos[0].ProcessId -ErrorAction SilentlyContinue)) "o aplicativo novo continua aberto"
& $python -m prometeu --help | Out-Null
Conferir ($LASTEXITCODE -eq 0) "o prometeu instalado por cima roda"

Aplicativos | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Process (Join-Path $app "unins000.exe") "/VERYSILENT /SUPPRESSMSGBOXES /NORESTART" -Wait
