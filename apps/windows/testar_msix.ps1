# Mede o Prometeu dentro de um pacote MSIX (docs/design/msix.md). Roda no CI, depois de montar.ps1.
# ATENÇÃO: confia num certificado de teste, instala e remove um pacote e grava no AppData do usuário;
# não rode na sua máquina. O pacote tem nome de teste e nada é enviado à Microsoft Store.
#
# 1. empacota a pasta do instalador, assina com um certificado criado aqui e instala;
# 2. grava no AppData de dentro do pacote e confere, de fora, o que aparece;
# 3. abre o MCP de fora pelo caminho do python.exe e pelo alias;
# 4. roda os testes dos limites do worker dentro do pacote;
# 5. abre o aplicativo pelo menu Iniciar, com a configuração de quem já usava o instalador;
# 6. instala uma versão mais nova e repete o MCP; 7. remove o pacote e confere o que ficou.
$ErrorActionPreference = "Stop"
Set-StrictMode -Version Latest
if (-not $env:CI) { throw "Este teste muda o computador; rode só no CI." }
$env:PYTHONUTF8 = "1"
[Console]::OutputEncoding = [Text.UTF8Encoding]::new()

$Nome = "Resende.Prometeu.Teste"
$Publicador = "CN=Prometeu Teste"
$raiz = (Resolve-Path "$PSScriptRoot\..\..").Path
$app = Join-Path $raiz "build\windows\app"
$saida = Join-Path $raiz "build\windows\msix"
$pacote = Join-Path $saida "pacote"
$fora = Join-Path $app "python\python.exe"  # o mesmo Python, sem pacote
$medir = Join-Path $PSScriptRoot "msix\medir.py"
$alias = Join-Path $env:LOCALAPPDATA "Microsoft\WindowsApps\prometeu-python.exe"
$vault = Join-Path $saida "vault"
$medidas = [Collections.Generic.List[string]]::new()

function Rodar([string]$exe, [string[]]$argumentos) {
    & $exe @argumentos | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "Falhou: $exe $($argumentos -join ' ') (código $LASTEXITCODE)" }
}
function Conferir([bool]$certo, [string]$oque) {
    if (-not $certo) { throw "Falhou: $oque" }
    Write-Host "ok: $oque"
}
function Registrar([string]$oque, $valor) {
    $texto = if ($valor -is [string]) { $valor } else { $valor | ConvertTo-Json -Compress -Depth 5 }
    Write-Host "medida: $oque => $texto"
    $medidas.Add("| $oque | $($texto -replace '\|', '/') |")
}
function Medir([string]$exe, [string[]]$argumentos) {
    $texto = & $exe $medir @argumentos 2>&1 | Out-String
    try { ($texto -split "`n" | Where-Object { $_ -like "{*" } | Select-Object -Last 1) | ConvertFrom-Json }
    catch { [pscustomobject]@{ falhou = $texto.Trim(); codigo = $LASTEXITCODE } }
}
function MedirSemAdministrador([string]$exe, [string[]]$argumentos) {
    # O CI roda como administrador; quem instala pela loja, não. O runas tira esses poderes.
    $resposta = Join-Path $saida "comum.json"
    $cmd = Join-Path $saida "comum.cmd"
    Remove-Item $resposta -ErrorAction SilentlyContinue
    $texto = ($argumentos | ForEach-Object { "`"$_`"" }) -join " "
    Set-Content $cmd "@echo off`r`n`"$exe`" `"$medir`" $texto > `"$resposta.parcial`" 2>&1`r`nmove /y `"$resposta.parcial`" `"$resposta`" >nul"
    foreach ($maquina in @("/machine:$($env:PROCESSOR_ARCHITECTURE.ToLower())", "")) {
        # Desde o Windows 11 22H2 o runas só aceita /trustlevel junto com /machine.
        & cmd /c "runas /trustlevel:0x20000 $maquina `"cmd /c $cmd`"" | Out-Null
        if ($LASTEXITCODE -eq 0) { break }
    }
    $prazo = (Get-Date).AddSeconds(90)
    while (-not (Test-Path $resposta) -and (Get-Date) -lt $prazo) { Start-Sleep -Milliseconds 500 }
    $lido = if (Test-Path $resposta) { Get-Content -Raw $resposta } else { "sem resposta (runas: $LASTEXITCODE)" }
    try { ($lido -split "`n" | Where-Object { $_ -like "{*" } | Select-Object -Last 1) | ConvertFrom-Json }
    catch { [pscustomobject]@{ falhou = "$lido".Trim() } }
}
function CompararAppData([string]$rodada, $dentro, $deFora) {
    if (-not $dentro.PSObject.Properties["visto"]) { Registrar "AppData${rodada}: falhou" $dentro; return }
    foreach ($caso in $deFora.PSObject.Properties.Name) {
        $erro = $dentro.erros.PSObject.Properties[$caso]
        Registrar "AppData${rodada}: $caso" "dentro: $($dentro.visto.$caso); fora: $($deFora.$caso)$(if ($erro) { "; $($erro.Value)" })"
    }
}
function Tentar([scriptblock]$bloco) {
    try { & $bloco; "certo" } catch { "erro: $($_.Exception.Message.Trim() -replace '\s+', ' ')" }
}
function Empacotar([string]$versao) {
    $texto = (Get-Content -Raw (Join-Path $PSScriptRoot "msix\AppxManifest.xml")).
        Replace("{Nome}", $Nome).Replace("{Publicador}", $Publicador).
        Replace("{PublicadorVisivel}", "Prometeu Teste").Replace("{Versao}", $versao)
    [IO.File]::WriteAllText((Join-Path $pacote "AppxManifest.xml"), $texto)
    $arquivo = Join-Path $saida "Prometeu-teste-$versao.msix"
    & "$kit\makeappx.exe" pack /o /d $pacote /p $arquivo | Select-Object -Last 15 | Out-Host
    if ($LASTEXITCODE -ne 0) { throw "O makeappx recusou o pacote $versao." }
    Rodar "$kit\signtool.exe" @("sign", "/fd", "SHA256", "/sha1", $digital, $arquivo)
    $arquivo
}
function Instalado { Get-AppxPackage -Name $Nome }

# 1. pacote
$kit = (Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\10.*\x64\makeappx.exe" |
    Sort-Object { [version]$_.Directory.Parent.Name } | Select-Object -Last 1).DirectoryName
Import-Module Appx -UseWindowsPowerShell -WarningAction SilentlyContinue
Registrar "sistema" "$([Environment]::OSVersion.Version); SDK $(Split-Path (Split-Path $kit) -Leaf)"
if (Test-Path $saida) { Remove-Item -Recurse -Force $saida }
New-Item -ItemType Directory -Force $vault, (Join-Path $pacote "imagens") | Out-Null
Copy-Item -Recurse "$app\*" $pacote
$icones = Join-Path $raiz "apps\desktop\src-tauri\icons"
Copy-Item (Join-Path $icones "128x128@2x.png") (Join-Path $pacote "imagens\quadrado.png")
Copy-Item (Join-Path $icones "128x128.png") (Join-Path $pacote "imagens\pequeno.png")

$digital = (New-SelfSignedCertificate -Type Custom -Subject $Publicador -KeyUsage DigitalSignature `
    -CertStoreLocation "Cert:\CurrentUser\My" -FriendlyName "Prometeu: teste do MSIX" `
    -TextExtension @("2.5.29.37={text}1.3.6.1.5.5.7.3.3", "2.5.29.19={text}")).Thumbprint
$cer = Join-Path $saida "teste.cer"
Export-Certificate -Cert "Cert:\CurrentUser\My\$digital" -FilePath $cer | Out-Null
Import-Certificate -FilePath $cer -CertStoreLocation "Cert:\LocalMachine\TrustedPeople" | Out-Null

$primeira = Empacotar "1.0.0.0"
Registrar "tamanho do pacote" "$([math]::Round((Get-Item $primeira).Length / 1MB)) MB"
$resultado = Tentar { Add-AppxPackage -Path $primeira }
if ($resultado -ne "certo") { Get-AppxLog | Select-Object -First 20 | Format-List | Out-Host }
Conferir ($resultado -eq "certo") "o pacote instala ($resultado)"
$antes = Instalado
$familia = $antes.PackageFamilyName
$pythonDoPacote = Join-Path $antes.InstallLocation "python\python.exe"
Registrar "pasta do pacote" $antes.InstallLocation
Conferir (Test-Path $alias) "o alias existe"

# 2. AppData
Registrar "processo aberto pelo alias" (Medir $alias @("quem"))
Registrar "processo de fora" (Medir $fora @("quem"))
Medir $fora @("preparar") | Out-Null
CompararAppData "" (Medir $alias @("gravar")) (Medir $fora @("ler"))
$privada = Join-Path $env:LOCALAPPDATA "Packages\$familia\LocalCache"
Registrar "AppData: o que foi para a área privada" (@(Get-ChildItem -Recurse -File $privada -ErrorAction SilentlyContinue |
    ForEach-Object { $_.FullName.Substring($privada.Length) }) -join "; ")
$roaming = Join-Path $env:APPDATA "PrometeuMedida"
Registrar "filho com o Python do pacote" (Medir $alias @("filho", $pythonDoPacote, "$roaming\filho-dentro.txt"))
Registrar "filho com um Python de fora" (Medir $alias @("filho", $fora, "$roaming\filho-fora.txt"))
foreach ($f in "filho-dentro", "filho-fora") { Registrar "$f.txt visto de fora" "$(Test-Path "$roaming\$f.txt")" }

# O mesmo, sem os poderes de administrador
Registrar "sem administrador, pelo alias" (MedirSemAdministrador $alias @("quem"))
Registrar "sem administrador, pelo caminho do python.exe" (MedirSemAdministrador $pythonDoPacote @("quem"))
$env:PROMETEU_MEDIDA = "Comum"
Medir $fora @("preparar") | Out-Null
CompararAppData ", sem administrador" (MedirSemAdministrador $alias @("gravar")) (Medir $fora @("ler"))
Remove-Item Env:PROMETEU_MEDIDA

# A função do botão "Conectar com IA", com e sem o arquivo do Claude Desktop
Set-Content (Join-Path $vault "nota.md") "# Alfa`n`nTermo magnolia.`n"
$claude = Join-Path $env:APPDATA "Claude"
$config = Join-Path $claude "claude_desktop_config.json"
New-Item -ItemType Directory -Force $claude | Out-Null
Registrar "Conectar com IA, sem arquivo" (Medir $alias @("conectar", $vault))
Registrar "o Claude Desktop vê (sem arquivo)" "$(Test-Path $config)"
[IO.File]::WriteAllText($config, '{"mcpServers": {"outro": {"command": "x"}}}')
Remove-Item -Recurse -Force (Join-Path $privada "Roaming\Claude") -ErrorAction SilentlyContinue
Registrar "Conectar com IA, com arquivo" (Medir $alias @("conectar", $vault))
Registrar "o Claude Desktop vê (com arquivo)" "$((Get-Content -Raw $config) -match 'prometeu')"

# 3. MCP aberto de fora
Rodar $alias @("-P", "-m", "prometeu", "index", "--vault", $vault)
Registrar "MCP pelo caminho do python.exe do pacote" (Medir $fora @("mcp", $vault, $pythonDoPacote, "-P"))
Registrar "MCP pelo alias, caminho completo" (Medir $fora @("mcp", $vault, $alias, "-P"))
Registrar "MCP sem administrador, pelo caminho do python.exe" (MedirSemAdministrador $fora @("mcp", $vault, $pythonDoPacote, "-P"))
Registrar "MCP sem administrador, pelo alias" (MedirSemAdministrador $fora @("mcp", $vault, $alias, "-P"))
Registrar "MCP pelo alias, só o nome" (Medir $fora @("mcp", $vault, "prometeu-python.exe", "-P"))
# O Claude Desktop é em Node e abre o servidor com o cross-spawn, como o SDK de TypeScript do MCP.
$js = Join-Path $saida "cliente.cjs"
Set-Content $js @'
const [modulo, comando, vault] = process.argv.slice(2);
const filho = require(modulo)(comando, ["-P", "-m", "prometeu", "mcp", "serve", "--vault", vault], { shell: false, windowsHide: true });
const fim = (texto) => { console.log(texto); filho.kill(); process.exit(0); };
filho.on("error", (erro) => fim("erro: " + erro.message));
filho.on("exit", (codigo) => fim("saiu com " + codigo));
filho.stdout.once("data", (d) => fim("respondeu: " + JSON.parse(String(d).split("\n")[0]).result.serverInfo.name));
filho.stdin.write(JSON.stringify({ jsonrpc: "2.0", id: 1, method: "initialize", params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "medida", version: "1" } } }) + "\n");
setTimeout(() => fim("sem resposta em 60 s"), 60000);
'@
$modulo = Join-Path $raiz "web\frontend\node_modules\cross-spawn"
foreach ($comando in $alias, "prometeu-python.exe") {
    Registrar "MCP pelo Node, $(Split-Path $comando -Leaf)$(if ($comando -eq $alias) { ' com caminho' })" "$(& node $js $modulo $comando $vault)"
}

# 4. worker
$extra = Join-Path $saida "pytest"
Rodar "python" @("-m", "pip", "install", "--quiet", "--disable-pip-version-check", "--require-hashes", "--target", $extra, "-r", (Join-Path $raiz "requirements-dev.lock"))
Push-Location $raiz
$env:PYTHONPATH = $extra
try {
    Rodar $alias @("-c", "import prometeu, pytest; print(prometeu.__file__, pytest.__file__)")
    & $alias -m pytest -p no:cacheprovider tests/unit/test_supervision_windows.py tests/unit/test_supervision_isolation.py tests/integration/test_worker.py | Tee-Object -Variable testes | Out-Host
    Registrar "testes do worker dentro do pacote" "$($testes | Select-Object -Last 1)"
} finally {
    Remove-Item Env:PYTHONPATH
    Pop-Location
}

# 5. aplicativo, com a configuração que o instalador do GitHub deixou
$appJson = Join-Path $env:APPDATA "Prometeu\app.json"
New-Item -ItemType Directory -Force (Split-Path $appJson) | Out-Null
[IO.File]::WriteAllText($appJson, (@{ vault = $vault } | ConvertTo-Json))
Registrar "abrir pelo menu Iniciar" (Tentar { Start-Process "shell:AppsFolder\$familia!Prometeu" })
$prazo = (Get-Date).AddSeconds(90)
do {
    Start-Sleep -Seconds 2
    $janela = Get-Process pythonw -ErrorAction SilentlyContinue |
        Where-Object { $_.Path -like "$($antes.InstallLocation)*" } | Select-Object -First 1
} until (($janela -and $janela.MainWindowTitle -like "*vault*") -or (Get-Date) -gt $prazo)
Registrar "título da janela" "$(if ($janela) { $janela.MainWindowTitle } else { 'nenhum processo' })"
if ($janela) {
    Start-Sleep -Seconds 12
    Registrar "executável da janela" $janela.Path
    Registrar "servidor da janela" (@(Get-NetTCPConnection -OwningProcess $janela.Id -State Listen -ErrorAction SilentlyContinue |
        ForEach-Object { "$($_.LocalAddress)" } | Sort-Object -Unique) -join ", ")
    Add-Type -AssemblyName System.Drawing, System.Windows.Forms
    $tela = [Windows.Forms.Screen]::PrimaryScreen.Bounds
    $foto = [Drawing.Bitmap]::new($tela.Width, $tela.Height)
    [Drawing.Graphics]::FromImage($foto).CopyFromScreen($tela.Location, [Drawing.Point]::Empty, $tela.Size)
    $foto.Save((Join-Path $saida "janela.png"))
}

# 6. versão nova, com o aplicativo e um servidor MCP abertos
$servidor = Start-Process $alias "-c `"import time; time.sleep(900)`"" -PassThru -WindowStyle Hidden
Start-Sleep -Seconds 3
$segunda = Empacotar "1.0.1.0"
Registrar "atualizar com o Prometeu aberto" (Tentar { Add-AppxPackage -Path $segunda })
if ((Instalado).Version -ne "1.0.1.0") {
    Registrar "atualizar fechando o Prometeu" (Tentar { Add-AppxPackage -Path $segunda -ForceApplicationShutdown })
}
Registrar "o servidor MCP antigo fechou" "$($servidor.HasExited)"
Conferir ((Instalado).Version -eq "1.0.1.0") "a versão nova está instalada"
Registrar "pasta depois de atualizar" (Instalado).InstallLocation
Registrar "MCP pelo caminho antigo, depois de atualizar" (Medir $fora @("mcp", $vault, $pythonDoPacote, "-P"))
Registrar "MCP pelo alias, depois de atualizar" (Medir $fora @("mcp", $vault, $alias, "-P"))
Registrar "processo aberto pelo alias, depois de atualizar" (Medir $alias @("quem"))

# 7. remoção
Registrar "remover" (Tentar { Instalado | Remove-AppxPackage })
Registrar "depois de remover, a área privada existe" "$(Test-Path (Split-Path $privada))"
Registrar "depois de remover, a nota e a configuração antiga existem" "$(Test-Path (Join-Path $vault 'nota.md')); $(Test-Path $appJson)"
Registrar "depois de remover, o alias existe" "$(Test-Path $alias)"
Remove-Item "Cert:\LocalMachine\TrustedPeople\$digital", "Cert:\CurrentUser\My\$digital" -ErrorAction SilentlyContinue

$tabela = @("| Medida | Resultado |", "|---|---|") + $medidas
$tabela | Set-Content (Join-Path $saida "medidas.md")
if ($env:GITHUB_STEP_SUMMARY) { $tabela | Add-Content $env:GITHUB_STEP_SUMMARY }
