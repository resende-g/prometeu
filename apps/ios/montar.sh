#!/bin/bash
# Monta o Prometeu para iPhone. Precisa de um Mac com Xcode 26, Node 22 e Python 3.15.
#
#   apps/ios/montar.sh preparar    baixa o Python para iOS, compila a interface e junta o motor
#   apps/ios/montar.sh testar      roda os testes num simulador de iPhone 16e
#   apps/ios/montar.sh ipa         gera build/ios/Prometeu-<versão>.ipa, sem assinatura de conta
#
# O .ipa precisa ser assinado com a conta Apple de quem instala (apps/ios/README.md).
set -euo pipefail

PYTHON_VERSAO="3.15.3"
PYTHON_SHA256="0b397be1701f9a82169a0105fb726ec094b42cf0c8e8e53a0a23eb459481278e"
PYTHON_URL="https://www.python.org/ftp/python/$PYTHON_VERSAO/python-$PYTHON_VERSAO-iOS-XCframework.tar.gz"
SIMULADOR="iPhone 16e"

aqui="$(cd "$(dirname "$0")" && pwd)"
raiz="$(cd "$aqui/../.." && pwd)"
saida="${raiz:?}/build/ios"
embutido="${aqui:?}/embutido"
versao="$(sed -n 's/^version = "\(.*\)"$/\1/p' "$raiz/pyproject.toml" | head -1)"
python="${PYTHON:-python3.15}"

compilar() { # .pyc que valem sempre: a data dos arquivos muda na instalação
  "$python" -m compileall -q -j 0 --invalidation-mode unchecked-hash -s "$1" -p "$2" "$1"
}

preparar() {
  "$python" -c 'import sys; sys.exit(sys.version_info[:2] != (3, 15))' ||
    { echo "Use o Python 3.15 (variável PYTHON)."; exit 1; }
  mkdir -p "$saida"
  local pacote="$saida/python-$PYTHON_VERSAO.tar.gz"
  [ -f "$pacote" ] || curl -fsSL --retry 3 -o "$pacote" "$PYTHON_URL"
  echo "$PYTHON_SHA256  $pacote" | shasum -a 256 -c -

  rm -rf "${embutido:?}"
  mkdir -p "$embutido/app"
  tar -xzf "$pacote" -C "$embutido" ./Python.xcframework
  local quadro="$embutido/Python.xcframework" lib
  # O que o aplicativo não usa. Sem _ssl e _hashlib não há OpenSSL: ele não acessa a internet.
  for lib in "$quadro/lib/python3.15" "$quadro"/ios-*/lib-*/python3.15; do
    rm -rf "${lib:?}"/{test,idlelib,tkinter,turtledemo,ensurepip,pydoc_data,venv}
    find "${lib:?}" -name __pycache__ -type d -prune -exec rm -rf {} +
    rm -f "${lib:?}"/lib-dynload/{_test,_ctypes_test,xx,_xx,_ssl,_hashlib,_tkinter}*
  done
  compilar "$quadro/lib/python3.15" python

  (cd "$raiz/web/frontend" && npm ci --no-audit --no-fund && npm run build:prod)
  rsync -a --exclude __pycache__ "$raiz/src/prometeu" "$embutido/app/"
  test -f "$embutido/app/prometeu/web/static/favicon.ico" || { echo "A interface não entrou."; exit 1; }
  compilar "$embutido/app" app
  cp "$raiz/LICENSE" "$raiz/NOTICE" "$embutido/app/"
}

testar() {
  # Um aparelho só destes testes, com o iOS mais novo que o Xcode tiver.
  local aparelho
  xcrun simctl delete "Prometeu ($SIMULADOR)" 2>/dev/null || true
  aparelho="$(xcrun simctl create "Prometeu ($SIMULADOR)" "$SIMULADOR")"
  xcrun simctl list devices | grep -B 40 "$aparelho" | grep -E "^--|$aparelho" | tail -2
  rm -rf "${saida:?}/testes.xcresult" "${saida:?}/telas"
  local certo=0
  xcodebuild test -project "$aqui/Prometeu.xcodeproj" -scheme Prometeu \
    -destination "platform=iOS Simulator,id=$aparelho" \
    -derivedDataPath "$saida/dd" -resultBundlePath "$saida/testes.xcresult" \
    -parallel-testing-enabled NO "$@" || certo=$?
  xcrun xcresulttool export attachments --path "$saida/testes.xcresult" --output-path "$saida/telas" || true
  xcrun simctl delete "$aparelho" || true
  return "$certo"
}

ipa() {
  xcodebuild build -project "$aqui/Prometeu.xcodeproj" -scheme Prometeu -configuration Release \
    -destination "generic/platform=iOS" -derivedDataPath "$saida/dd" \
    CODE_SIGNING_ALLOWED=NO MARKETING_VERSION="$versao" CURRENT_PROJECT_VERSION="${NUMERO:-1}"
  local pacote="$saida/pacote" app="$saida/pacote/Payload/Prometeu.app" quadro
  rm -rf "${pacote:?}"
  mkdir -p "$pacote/Payload"
  cp -R "$saida/dd/Build/Products/Release-iphoneos/Prometeu.app" "$app"
  for quadro in "$app"/Frameworks/*.framework; do codesign --force --sign - --timestamp=none "$quadro"; done
  codesign --force --sign - --timestamp=none "$app"
  codesign --verify --deep --strict "$app"
  if find "$app" \( -name '*.so' -o -name '*.dylib' \) | grep .; then
    echo "O iOS não aceita biblioteca solta: tudo tem de estar em Frameworks."
    exit 1
  fi
  (cd "$pacote" && rm -f "${saida:?}/Prometeu-$versao.ipa" && zip -qry "$saida/Prometeu-$versao.ipa" Payload)
  ls -lh "$saida/Prometeu-$versao.ipa"
}

case "${1:-}" in
  preparar) preparar ;;
  testar) testar "${@:2}" ;;
  ipa) ipa ;;
  *) sed -n '2,9p' "$0"; exit 2 ;;
esac
