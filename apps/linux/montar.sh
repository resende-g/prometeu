#!/usr/bin/env bash
# Monta o pacote do Prometeu para Ubuntu e Debian (amd64). Rode na raiz do repositório, no Linux,
# com Docker, curl e Node 22. Saída: build/linux/prometeu_<versão>_amd64.deb
#
# Na máquina:
#   1. compila a interface web, sem mexer em src/, e junta as licenças das bibliotecas dela;
#   2. baixa o Python 3.13 do python-build-standalone e confere o SHA-256.
# Num contêiner do Ubuntu 22.04, o sistema mais antigo que o pacote aceita: o que é compilado
# nele abre também nos mais novos.
#   3. compila o PyGObject, o pycairo e o wheel do Prometeu com as ferramentas travadas;
#   4. instala tudo no Python do pacote, corta o que não é usado e compila os .pyc;
#   5. confere que o Python cortado importa tudo e roda o prometeu;
#   6. valida o atalho e a ficha do menu e gera o .deb.
set -euo pipefail

PYTHON_VERSAO="3.13.18"
PYTHON_EDICAO="20261215"
PYTHON_SHA256="ff74eb4cbfedf13968cb04545b4626bbcd1c05bf976f7dbaa625cb5143ef44b7"
PYTHON_URL="https://github.com/astral-sh/python-build-standalone/releases/download/$PYTHON_EDICAO/cpython-$PYTHON_VERSAO%2B$PYTHON_EDICAO-x86_64-unknown-linux-gnu-install_only_stripped.tar.gz"
IMAGEM="ubuntu:22.04@sha256:f8094bc50f643efc04935a4bc01e4050c7e117cfaefc6653c8215aa876f7762f"
ID="io.github.resende_g.Prometeu"

na_maquina() {
  local raiz saida
  raiz="$(cd "$(dirname "$0")/../.." && pwd)"
  saida="$raiz/build/linux"
  rm -rf "$saida"
  mkdir -p "$saida"

  # 1. interface web
  cd "$raiz/web/frontend"
  npm ci --no-audit --no-fund
  npm run build -- --outDir "$saida/interface" --emptyOutDir
  licencas_da_interface > "$saida/licencas-da-interface.txt"

  # 2. Python, com o hash conferido
  curl --fail --location --silent --show-error --output "$saida/python.tar.gz" "$PYTHON_URL"
  echo "$PYTHON_SHA256  $saida/python.tar.gz" | sha256sum --check

  # A data do commit deixa iguais dois pacotes montados do mesmo código.
  docker run --rm --init --volume "$raiz:/fonte:ro" --volume "$saida:/saida" \
    --env SOURCE_DATE_EPOCH="$(git -C "$raiz" log -1 --format=%ct)" \
    "$IMAGEM" /fonte/apps/linux/montar.sh --no-conteiner
  echo "Pacote: $(ls "$saida"/prometeu_*_amd64.deb)"
}

licencas_da_interface() {
  local pasta licenca
  echo "Licenças das bibliotecas que vão na interface web do Prometeu."
  npm ls --omit=dev --all --parseable | tail -n +2 | sort -u | while read -r pasta; do
    licenca="$(find "$pasta" -maxdepth 1 -iname 'licen[cs]e*' | head -n 1)"
    if [ -z "$licenca" ]; then
      echo "Biblioteca sem arquivo de licença: $pasta" >&2
      exit 1
    fi
    printf '\n%s\n%s\n%s\n\n' "$(printf '=%.0s' {1..80})" "${pasta##*/node_modules/}" \
      "$(printf '=%.0s' {1..80})"
    cat "$licenca"
  done
}

no_conteiner() {
  local linux=/fonte/apps/linux pacote=/tmp/pacote rodas=/tmp/rodas ferramentas=/tmp/ferramentas
  local app="$pacote/opt/prometeu"
  local py="$app/python/bin/python3" bibliotecas="$app/python/lib/python3.13" versao deb
  export DEBIAN_FRONTEND=noninteractive
  export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1 PIP_ROOT_USER_ACTION=ignore
  umask 022

  apt-get update -qq
  apt-get install -y -qq --no-install-recommends ca-certificates gcc g++ pkg-config \
    libgirepository1.0-dev libcairo2-dev desktop-file-utils appstream > /dev/null
  mkdir -p "$app/licencas"
  tar -xzf /saida/python.tar.gz -C "$app"

  # 3. o que só existe em código-fonte. O PyGObject precisa do pycairo já instalado.
  "$py" -m venv "$ferramentas"
  export PATH="$ferramentas/bin:$PATH"
  python -m pip install --quiet --require-hashes --no-deps --only-binary :all: \
    -r "$linux/requirements-montagem.lock"
  sed -n '/^pycairo==/,/[^\\]$/p' "$linux/requirements-app.lock" > /tmp/pycairo.txt
  python -m pip wheel --quiet --require-hashes --no-deps --no-build-isolation \
    --wheel-dir "$rodas" -r /tmp/pycairo.txt
  python -m pip install --quiet --no-index --no-deps "$rodas"/pycairo-*.whl
  python -m pip wheel --quiet --require-hashes --no-deps --no-build-isolation \
    --wheel-dir "$rodas" -r "$linux/requirements-app.lock"
  mkdir /tmp/prometeu
  cp -r /fonte/src /fonte/pyproject.toml /fonte/README.md /fonte/LICENSE /tmp/prometeu
  rm -rf /tmp/prometeu/src/prometeu/web/static
  cp -r /saida/interface /tmp/prometeu/src/prometeu/web/static
  python -m pip wheel --quiet --no-index --no-deps --no-build-isolation \
    --wheel-dir "$rodas" /tmp/prometeu
  versao="$(basename "$rodas"/prometeu-*.whl | cut -d - -f 2)"
  if ! [[ "$versao" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
    echo "Versão que o Debian ordenaria errado: $versao" >&2
    exit 1
  fi

  # 4. o Python do pacote
  "$py" -m pip install --quiet --no-compile --require-hashes --no-deps -r /fonte/requirements.lock
  "$py" -m pip install --quiet --no-compile --require-hashes --no-deps \
    -r /fonte/requirements-mcp.lock
  "$py" -m pip install --quiet --no-compile --no-index --no-deps "$rodas"/*.whl
  "$py" -m pip check
  cortar "$app/python"
  # Em /opt o Python não consegue gravar os .pyc. "unchecked-hash" não depende da data do
  # arquivo, que o dpkg-deb troca.
  find "$app" -name __pycache__ -prune -exec rm -rf {} +
  "$py" -I -m compileall -q -j 0 --invalidation-mode unchecked-hash -s "$pacote" "$bibliotecas"

  # 5. conferências do que vai no pacote
  "$py" -I -c "import cairo, gi, mcp, sqlite3, ssl, webview, prometeu.app, prometeu.web.server"
  "$py" -I -m prometeu --help > /dev/null
  if [ ! -f "$bibliotecas/site-packages/prometeu/web/static/favicon.ico" ]; then
    echo "A interface web não entrou no pacote." >&2
    exit 1
  fi

  # 6. comando, menu, licenças e o .deb
  install -D -m 755 "$linux/prometeu" "$pacote/usr/bin/prometeu"
  install -D -m 644 "$linux/$ID.desktop" "$pacote/usr/share/applications/$ID.desktop"
  install -D -m 644 "$linux/$ID.metainfo.xml" "$pacote/usr/share/metainfo/$ID.metainfo.xml"
  "$py" -I /fonte/docs/brand/gerar_icones.py --linux "$pacote/usr/share/icons/hicolor"
  desktop-file-validate "$pacote/usr/share/applications/$ID.desktop"
  appstreamcli validate --no-net "$pacote/usr/share/metainfo/$ID.metainfo.xml"
  install -D -m 644 "$linux/debian/copyright" "$pacote/usr/share/doc/prometeu/copyright"
  # Em /opt: instalações mínimas do Ubuntu descartam o resto de /usr/share/doc.
  cp "$linux/licencas-do-python.txt" /saida/licencas-da-interface.txt /fonte/NOTICE "$app/licencas"
  chmod -R u=rwX,go=rX "$pacote"
  mkdir "$pacote/DEBIAN"
  (cd "$pacote" && find opt usr -type f -print0 | sort -z | xargs -0 md5sum) > /tmp/md5sums
  sed -e "s/@VERSAO@/$versao/" -e "s/@TAMANHO@/$(du -sk "$pacote" | cut -f 1)/" \
    "$linux/debian/control" > "$pacote/DEBIAN/control"
  cp /tmp/md5sums "$pacote/DEBIAN/md5sums"
  deb="/saida/prometeu_${versao}_amd64.deb"
  # xz: o padrão do Ubuntu (zstd) não abre em ferramentas mais antigas.
  dpkg-deb --root-owner-group -Zxz --build "$pacote" "$deb"
  chown --reference=/saida "$deb"
}

# Tira do Python o que o Prometeu não usa: as interfaces em Tcl/Tk, os arquivos para compilar
# contra o Python, a biblioteca para embuti-lo em outro programa, o pip e os testes. O _dbm sai
# também pela licença: ele embute o Berkeley DB (Sleepycat).
cortar() {
  cd "$1"
  find bin -mindepth 1 ! -name python ! -name python3 ! -name python3.13 -delete
  rm -rf include share lib/pkgconfig lib/libpython3* lib/libtcl* lib/tcl* lib/tk* lib/itcl* \
    lib/thread*
  cd lib/python3.13
  rm -rf config-3.13-* ensurepip idlelib pydoc_data tkinter turtle.py turtledemo \
    site-packages/pip site-packages/pip-*.dist-info
  rm -f lib-dynload/{_tkinter,_dbm,_xxtestfuzz,xxsubtype}.*
  cd /
}

if [ "${1:-}" = "--no-conteiner" ]; then
  no_conteiner
else
  na_maquina
fi
