#!/bin/bash
# Etapa do Xcode: põe no aplicativo o Prometeu (app/) e a biblioteca padrão do Python (python/), e
# transforma cada módulo compilado num framework assinado, como o iOS exige.
set -eo pipefail
cd "$PROJECT_DIR"
if [ ! -d embutido/Python.xcframework ]; then
  echo "error: falta o Python embutido. Rode: apps/ios/montar.sh preparar"
  exit 1
fi
# Sem assinatura configurada, assina no próprio Mac ("-"); quem instala assina de novo.
export EXPANDED_CODE_SIGN_IDENTITY="${EXPANDED_CODE_SIGN_IDENTITY:--}"
rsync -a --delete embutido/app/ "${CODESIGNING_FOLDER_PATH:?}/app/"
# shellcheck disable=SC1091
source embutido/Python.xcframework/build/utils.sh
install_python embutido/Python.xcframework app
