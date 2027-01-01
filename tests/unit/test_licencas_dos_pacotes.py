"""Os avisos de licença das bibliotecas vão dentro do instalador do Windows e do ``.deb``."""

import re
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
WINDOWS = RAIZ / "apps" / "windows"


def _ler(caminho: str) -> str:
    return (RAIZ / caminho).read_text("utf-8")


def _comandos(caminho: str) -> str:
    """O script sem comentários."""
    linhas = _ler(caminho).splitlines()
    return "\n".join(x for x in linhas if not x.lstrip().startswith("#"))


def test_o_instalador_do_windows_leva_os_avisos() -> None:
    montagem = _comandos("apps/windows/montar.ps1")
    for arquivo in (r"prometeu\web\static\licencas.txt", "licencas-de-terceiros.txt"):
        assert re.search(rf"Copy-Item .*{re.escape(arquivo)}.*\$licencas", montagem), arquivo


def test_o_ci_confere_os_avisos_no_windows_instalado() -> None:
    teste = _comandos("apps/windows/testar_atualizacao.ps1")
    for arquivo in ("interface.txt", "licencas-de-terceiros.txt"):
        assert arquivo in teste, arquivo


def test_os_avisos_do_windows_sao_das_versoes_travadas() -> None:
    """Ao trocar a versão, confira de novo o texto: o WebView2 vem dentro do pywebview."""
    travadas = dict(re.findall(r"^(\S+)==(\S+)", _ler("apps/windows/requirements-app.lock"), re.M))
    avisos = (WINDOWS / "licencas-de-terceiros.txt").read_text("utf-8")
    for biblioteca in ("pywebview", "proxy-tools"):
        assert f"{biblioteca} {travadas[biblioteca]}" in avisos, biblioteca
    assert "Copyright (C) Microsoft Corporation" in avisos
    assert "Armin Ronacher" in avisos


def test_o_deb_leva_os_avisos_da_interface_e_nao_leva_o_webview2() -> None:
    montagem = _comandos("apps/linux/montar.sh")
    assert re.search(r"/interface/licencas\.txt .*\$app/licencas/", montagem)
    assert "site-packages/webview/lib" in montagem
