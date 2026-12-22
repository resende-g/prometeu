"""Aplicativo de desktop do Prometeu: o Universo numa janela própria (gate J, J8).

``python -m prometeu.app`` (o atalho do instalador do Windows usa ``pythonw.exe``):

1. pergunta a pasta do vault na primeira vez (e com ``--escolher-vault``) e a guarda em
   ``%APPDATA%\\Prometeu\\app.json`` (``~/.config/prometeu/app.json`` fora do Windows);
2. indexa o vault e continua observando as mudanças, como ``prometeu index --watch``;
3. sobe o servidor web local (só ``127.0.0.1``, com token) e abre a interface numa janela do
   pywebview, que usa o motor do Edge (WebView2) no Windows.

O pywebview é dependência só do aplicativo (``apps/windows/requirements-app.lock``), não do
núcleo: sem ele, o módulo explica o que falta e sai com código 1. Ao fechar a janela, o servidor
e a observação param. Nada sai da máquina; a internet só entra nos cliques em "Procurar
atualizações" e "Atualizar agora" (este, só no aplicativo instalado pelo instalador do Windows).
"""

import argparse
import html
import json
import os
import sys
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import prometeu

__all__ = ["Configuracao", "main", "pasta_de_configuracao", "vault_valido"]

APP_ID: Final = "Resende.Prometeu"
TITULO: Final = "Prometeu"
_ARQUIVO: Final = "app.json"
_MAX_CONFIG_BYTES: Final = 64 * 1024
_ICONE: Final = Path(__file__).resolve().parent / "web" / "static" / "favicon.ico"


def pasta_de_configuracao(ambiente: dict[str, str] | None = None) -> Path:
    env = dict(os.environ) if ambiente is None else ambiente
    if sys.platform == "win32":
        base = env.get("APPDATA")
        return (Path(base) if base else Path.home() / "AppData" / "Roaming") / "Prometeu"
    xdg = env.get("XDG_CONFIG_HOME")
    return (Path(xdg) if xdg else Path.home() / ".config") / "prometeu"


def vault_valido(caminho: Path | None) -> bool:
    return caminho is not None and caminho.is_dir() and not caminho.is_symlink()


@dataclass(slots=True)
class Configuracao:
    vault: Path | None = None

    @classmethod
    def carregar(cls, pasta: Path) -> "Configuracao":
        """Configuração salva; arquivo ausente, grande ou inválido vira configuração vazia."""
        arquivo = pasta / _ARQUIVO
        try:
            if arquivo.is_symlink() or arquivo.stat().st_size > _MAX_CONFIG_BYTES:
                return cls()
            dados = json.loads(arquivo.read_text("utf-8"))
        except (OSError, ValueError):
            return cls()
        vault = dados.get("vault") if isinstance(dados, dict) else None
        return cls(Path(vault) if isinstance(vault, str) and vault else None)

    def salvar(self, pasta: Path) -> None:
        pasta.mkdir(parents=True, exist_ok=True)
        temporario = pasta / f".{_ARQUIVO}.tmp"
        corpo = {"vault": None if self.vault is None else str(self.vault)}
        temporario.write_text(json.dumps(corpo, ensure_ascii=False, indent=2) + "\n", "utf-8")
        os.replace(temporario, pasta / _ARQUIVO)


# --- telas enquanto o servidor não sobe ---------------------------------------------------------

_ESTILO: Final = (
    "html,body{margin:0;height:100%;background:#090a0c;color:#f2f0eb;"
    "font-family:system-ui,'Segoe UI',sans-serif}"
    "main{height:100%;display:grid;place-content:center;text-align:center;gap:.6rem}"
    "h1{margin:0;font:italic 400 3rem 'Palatino Linotype',Palatino,Georgia,serif}"
    "p{margin:0;color:#aeb3b8}.brasa{width:14px;height:14px;margin:0 auto 1rem;border-radius:50%;"
    "background:radial-gradient(#f3a65a,#d92332 60%,transparent 70%);"
    "animation:p 1.6s ease-in-out infinite}@keyframes p{50%{opacity:.35}}"
    "@media (prefers-reduced-motion:reduce){.brasa{animation:none}}"
)


def tela(mensagem: str, detalhe: str = "") -> str:
    """Página local (sem rede) com o nome e uma linha de estado; texto sempre escapado."""
    extra = f"<p>{html.escape(detalhe)}</p>" if detalhe else ""
    return (
        f"<!doctype html><html lang='pt-BR'><meta charset='utf-8'><style>{_ESTILO}</style>"
        f"<main><div class='brasa'></div><h1>Prometeu</h1><p>{html.escape(mensagem)}</p>"
        f"{extra}</main></html>"
    )


# --- janela --------------------------------------------------------------------------------------


def _identidade_no_windows() -> None:
    """Agrupa a janela sob o atalho do instalador (ícone do Prometeu na barra de tarefas)."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)
    except (AttributeError, OSError):
        pass


def _icone_da_janela(janela: Any) -> None:
    """No Windows, troca o ícone da barra de título (o do ``pythonw.exe``) pelo do Prometeu."""
    if sys.platform != "win32" or not _ICONE.is_file():
        return
    try:
        from System import Action  # type: ignore[import-not-found]
        from System.Drawing import Icon  # type: ignore[import-not-found]

        forma = janela.native
        forma.Invoke(Action(lambda: setattr(forma, "Icon", Icon(str(_ICONE)))))
    except Exception:  # cosmético: a janela funciona com o ícone padrão
        pass


def _escolher_vault(janela: Any, webview: Any) -> Path | None:
    janela.load_html(tela("Escolha a pasta do seu vault do Obsidian."))
    tipo = getattr(getattr(webview, "FileDialog", None), "FOLDER", None)
    if tipo is None:
        tipo = webview.FOLDER_DIALOG
    escolha = janela.create_file_dialog(tipo)
    if not escolha:
        return None
    caminho = Path(escolha[0] if isinstance(escolha, (list, tuple)) else escolha)
    return caminho if vault_valido(caminho) else None


class _Sessao:
    """Observação do vault e servidor web de uma janela; ``parar`` desliga os dois."""

    def __init__(self) -> None:
        self.parar_evento = threading.Event()
        self.servidor: Any = None
        self.observador: threading.Thread | None = None

    def iniciar(self, janela: Any, webview: Any, config: Configuracao, pasta: Path) -> None:
        from prometeu.application.atualizar import Atualizador
        from prometeu.document.contracts import PrometeuError
        from prometeu.graph.watch import observar
        from prometeu.web.server import ServidorWeb

        _icone_da_janela(janela)
        vault = config.vault if vault_valido(config.vault) else _escolher_vault(janela, webview)
        if vault is None:
            janela.load_html(tela("Nenhuma pasta escolhida.", "Feche e abra o Prometeu de novo."))
            return
        if vault != config.vault:
            config.vault = vault
            config.salvar(pasta)
        janela.set_title(f"{TITULO} · {vault.name}")
        janela.load_html(tela("Acendendo o universo…", f"Indexando {vault}"))
        primeira = threading.Event()
        falha: list[str] = []

        def observar_vault() -> None:
            try:
                observar(
                    vault,
                    parar=self.parar_evento.is_set,
                    ao_passar=lambda _passada: primeira.set(),
                )
            except PrometeuError as erro:
                falha.append(f"{erro.code}: {erro}")
            finally:
                primeira.set()

        self.observador = threading.Thread(target=observar_vault, daemon=True)
        self.observador.start()
        primeira.wait()
        if falha:
            janela.load_html(tela("Não foi possível indexar o vault.", falha[0]))
            return
        try:
            self.servidor = ServidorWeb(
                vault=vault,
                watch=True,
                atualizador=Atualizador.da_instalacao(fechar=janela.destroy),
            )
            self.servidor.iniciar()
        except PrometeuError as erro:
            janela.load_html(tela("Não foi possível abrir a interface.", f"{erro.code}: {erro}"))
            return
        janela.load_url(self.servidor.url_inicial)

    def parar(self) -> None:
        self.parar_evento.set()
        if self.servidor is not None:
            self.servidor.parar()
            self.servidor = None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="prometeu-app", description="Prometeu em janela própria.")
    parser.add_argument(
        "--escolher-vault", action="store_true", help="pergunta a pasta do vault de novo"
    )
    args = parser.parse_args(argv)
    try:
        import webview  # type: ignore[import-not-found]
    except ImportError:
        print(
            "O aplicativo precisa do pywebview (instalado pelo instalador do Windows). "
            "Sem ele, use: prometeu graph serve --vault <vault>",
            file=sys.stderr,
        )
        return 1
    _identidade_no_windows()
    pasta = pasta_de_configuracao()
    config = Configuracao.carregar(pasta)
    if args.escolher_vault:
        config.vault = None
    sessao = _Sessao()
    janela = webview.create_window(
        f"{TITULO} {prometeu.__version__}",
        html=tela("Abrindo…"),
        width=1360,
        height=860,
        min_size=(900, 600),
        background_color="#090A0C",
    )
    janela.events.closed += sessao.parar
    try:
        webview.start(sessao.iniciar, (janela, webview, config, pasta), private_mode=True)
    finally:
        sessao.parar()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
