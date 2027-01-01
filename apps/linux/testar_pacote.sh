#!/usr/bin/env bash
# Instala o .deb, usa como usuário comum e remove. Mexe nos pacotes do sistema: só roda num
# contêiner descartável, como root, na raiz do repositório montada em /fonte:
#
#   docker run --rm --init --shm-size 1g --volume "$PWD:/fonte:ro" ubuntu:24.04 \
#     /fonte/apps/linux/testar_pacote.sh /fonte/build/linux/prometeu_<versão>_amd64.deb
#
# 1. instala sem os pacotes recomendados: o que falta em "Depends" aparece aqui;
# 2. roda o comando, lê um PDF sintético e responde como servidor MCP;
# 3. abre a janela de verdade (testar_janela.py) com o Python do pacote, em X11 e em Wayland;
# 4. abre pelo atalho do menu e confere o nome e o ícone que a janela informa ao sistema;
# 5. instala uma versão mais nova por cima, com o comando que a interface mostra;
# 6. remove (com remove e com purge) e confere que as notas e a configuração não mudaram.
set -euo pipefail

if [ ! -f /.dockerenv ]; then
  echo "Só rode num contêiner descartável: este roteiro instala e remove pacotes." >&2
  exit 1
fi
deb="$(realpath "${1:?informe o arquivo .deb}")"
raiz="$(cd "$(dirname "$0")/../.." && pwd)"
py=/opt/prometeu/python/bin/python3
casa=/home/pessoa
vault="$casa/Minhas notas"
export DEBIAN_FRONTEND=noninteractive

como_pessoa() {
  (cd "$casa" && runuser -u pessoa -- env HOME="$casa" "$@")
}
etapa() { printf '\n== %s\n' "$*"; }
falhar() {
  echo "FALHOU: $*" >&2
  exit 1
}
igual_a_antes() {
  retrato > /tmp/depois
  cmp /tmp/antes /tmp/depois || falhar "as notas ou a configuração mudaram"
}
retrato() { (cd "$casa" && find "Minhas notas" .config -type f -print0 | sort -z | xargs -0 sha256sum); }

. /etc/os-release
instalar() {
  apt-get install -y -qq --no-install-recommends "$@" > /tmp/instalar.log 2>&1 \
    || { tail -n 30 /tmp/instalar.log; falhar "a instalação de $*"; }
}

etapa "instalar em $PRETTY_NAME"
apt-get update -qq
instalar "$deb"
dpkg --verify prometeu
useradd --create-home pessoa

etapa "bibliotecas do sistema"
find /opt/prometeu -name '*.so*' -type f -exec ldd {} + 2> /dev/null | grep "not found" \
  && falhar "falta biblioteca em Depends"
como_pessoa "$py" -I - <<'PY'
import ssl
from pathlib import Path
import webview.platforms.gtk as janela
assert janela.renderer == "gtkwebkit2"
pasta = ssl.get_default_verify_paths().capath
assert pasta and any(Path(pasta).glob("*.0")), f"sem certificados em {pasta}"
PY

etapa "comando e leitura de um PDF"
como_pessoa prometeu --help > /dev/null
como_pessoa mkdir "$vault"
como_pessoa "$py" -I - "$raiz" "$casa/exemplo.pdf" <<'PY'
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from tests.support.pdf import TextLine, write_pdf
write_pdf(Path(sys.argv[2]), [[TextLine(f"Linha {i} de texto.", 72, 780 - 16 * i) for i in range(30)]])
PY
como_pessoa prometeu ingest "$casa/exemplo.pdf" --vault "$vault"
find "$vault" -name '*.md' | grep -q . || falhar "o PDF não virou nota"
como_pessoa prometeu index --vault "$vault" > /dev/null

etapa "servidor MCP, com o comando que Conectar com IA registra"
como_pessoa "$py" -I - "$vault" <<'PY'
import json
import subprocess
import sys
from pathlib import Path
from prometeu.application.conectar_ia import comando_mcp
comando = comando_mcp(Path(sys.argv[1]))
assert comando[0] == "/opt/prometeu/python/bin/python3", comando  # não muda entre versões
pedido = {
    "jsonrpc": "2.0", "id": 1, "method": "initialize",
    "params": {"protocolVersion": "2025-06-18", "capabilities": {},
               "clientInfo": {"name": "teste", "version": "1"}},
}
fim = subprocess.run(
    comando, input=json.dumps(pedido) + "\n", capture_output=True, text=True, timeout=60
)
resposta = json.loads(fim.stdout.splitlines()[0])
print(resposta["result"]["serverInfo"])
PY

etapa "janela em X11"
instalar xvfb xauth dbus x11-utils libgtk-3-bin
na_tela() {
  como_pessoa xvfb-run --auto-servernum --server-args="-screen 0 1400x900x24" \
    dbus-run-session -- "$@"
}
na_tela "$py" "$raiz/apps/linux/testar_janela.py"

etapa "janela em Wayland"
instalar weston
como_pessoa bash -s "$py" "$raiz/apps/linux/testar_janela.py" <<'SH' || falhar "a janela em Wayland"
export XDG_RUNTIME_DIR="$HOME/execucao"
mkdir -m 700 "$XDG_RUNTIME_DIR"
# Até o weston 11, o backend é pedido pelo nome do arquivo.
backend=headless
weston --version | grep -qE ' (9|10|11)\.' && backend=headless-backend.so
weston --backend="$backend" --width=1400 --height=900 --socket=teste --idle-time=0 \
  < /dev/null > "$HOME/weston.log" 2>&1 &
for _ in $(seq 50); do
  [ -S "$XDG_RUNTIME_DIR/teste" ] && break
  sleep 0.2
done
[ -S "$XDG_RUNTIME_DIR/teste" ] || { cat "$HOME/weston.log"; exit 1; }
env -u DISPLAY WAYLAND_DISPLAY=teste GDK_BACKEND=wayland XDG_SESSION_TYPE=wayland \
  dbus-run-session -- "$1" "$2" < /dev/null
SH

etapa "atalho do menu"
como_pessoa "$py" -I - "$vault" <<'PY'
import sys
from pathlib import Path
from prometeu.app import Configuracao, pasta_de_configuracao
Configuracao(Path(sys.argv[1])).salvar(pasta_de_configuracao())
PY
[ -f "$casa/.config/prometeu/app.json" ] || falhar "a configuração não está onde deveria"
na_tela env LANG=C.UTF-8 bash -s <<'SH' || falhar "o atalho não abriu a janela como deveria"
id=io.github.resende_g.Prometeu
gtk-launch "$id"
for _ in $(seq 60); do
  janela="$(xwininfo -root -tree | grep "Minhas notas.*(\"$id\" \"$id\")" | awk '{print $1; exit}')"
  [ -n "$janela" ] && break
  sleep 0.5
done
xprop -id "${janela:?a janela não apareceu com o nome do atalho}" WM_CLASS
xprop -id "$janela" _NET_WM_ICON | grep -q "Icon (" && echo "tem o ícone do Prometeu"
SH

etapa "atualizar por cima, com o comando que a interface mostra"
pkill -u pessoa || true
retrato > /tmp/antes
mkdir /tmp/download
dpkg-deb --raw-extract "$deb" /tmp/nova
sed -i 's/^Version: .*/Version: 99.0.0/' /tmp/nova/DEBIAN/control
dpkg-deb --root-owner-group -Znone --build /tmp/nova /tmp/download/prometeu_99.0.0_amd64.deb > /dev/null
(cd /tmp/download && instalar ./prometeu_99.0.0_amd64.deb)
[ "$(dpkg-query -W -f '${Version}' prometeu)" = 99.0.0 ] || falhar "a versão nova não entrou"
dpkg --verify prometeu
como_pessoa prometeu --help > /dev/null
igual_a_antes

etapa "remover sem apagar nada da pessoa"
conferir_remocao() {
  [ ! -e /opt/prometeu ] && [ ! -e /usr/bin/prometeu ] || falhar "sobrou arquivo do pacote"
  igual_a_antes
}
apt-get remove -y -qq prometeu > /dev/null
conferir_remocao
instalar "$deb"
apt-get purge -y -qq prometeu > /dev/null
conferir_remocao
echo "$(wc -l < /tmp/antes) arquivos da pessoa iguais"
printf '\ntudo certo em %s\n' "$PRETTY_NAME"
