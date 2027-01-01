"""Aplicativo de desktop do Prometeu: o Universo numa janela própria (gate J, J8).

``python -m prometeu.app`` (o atalho do instalador do Windows usa ``pythonw.exe``):

1. pergunta a pasta do vault na primeira vez (e com ``--escolher-vault``) e a guarda em
   ``%APPDATA%\\Prometeu\\app.json`` (``~/.config/prometeu/app.json`` fora do Windows);
2. indexa o vault e continua observando as mudanças, como ``prometeu index --watch``;
3. sobe o servidor web local (só ``127.0.0.1``, com token) e abre a interface numa janela do
   pywebview, que usa o motor do Edge (WebView2) no Windows e o WebKitGTK no Linux
   (``docs/design/linux-janela.md``).

O pywebview é dependência só do aplicativo (``apps/windows/requirements-app.lock``), não do
núcleo: sem ele, o módulo explica o que falta e sai com código 1. Ao fechar a janela, o servidor,
a observação e a leitura em andamento param. Nada sai da máquina; a internet só entra nos cliques
em "Procurar atualizações" e "Atualizar agora" (este, só no aplicativo instalado pelo instalador do
Windows).
"""

import argparse
import html
import json
import os
import sys
import threading
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

import prometeu

__all__ = ["Configuracao", "main", "pasta_de_configuracao", "vault_valido"]

APP_ID: Final = "Resende.Prometeu"
APP_ID_LINUX: Final = "io.github.resende_g.Prometeu"  # o nome do atalho em apps/linux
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
    ".girar{width:34px;height:34px;margin:0 auto 1rem;border-radius:50%;box-sizing:border-box;"
    "border:3px solid #2c3036;border-top-color:#d92332;animation:g .9s linear infinite}"
    "@keyframes g{to{transform:rotate(1turn)}}"
    # Com as animações do sistema desligadas, o aro pulsa em vez de girar: ainda mostra atividade.
    "@media (prefers-reduced-motion:reduce){.brasa{animation:none}"
    ".girar{animation:p 1.8s ease-in-out infinite}}"
)


def tela(mensagem: str, detalhe: str = "", *, carregando: bool = False) -> str:
    """Página local (sem rede) com o nome e uma linha de estado; texto sempre escapado."""
    sinal = "girar" if carregando else "brasa"
    extra = f"<p>{html.escape(detalhe)}</p>" if detalhe else ""
    return (
        f"<!doctype html><html lang='pt-BR'><meta charset='utf-8'><style>{_ESTILO}</style>"
        f"<main><div class='{sinal}'></div><h1>Prometeu</h1><p>{html.escape(mensagem)}</p>"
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


def _identidade_no_linux() -> None:
    """Liga a janela ao atalho do pacote: por este nome o painel acha o ícone e o título."""
    if sys.platform != "linux":
        return
    try:
        import gi  # type: ignore[import-not-found]

        gi.require_version("Gdk", "3.0")
        gi.require_version("Gtk", "3.0")
        from gi.repository import GLib  # type: ignore[import-not-found]

        GLib.set_prgname(APP_ID_LINUX)  # antes do GTK, que na falta dele usa o nome do Python
        from gi.repository import Gdk, Gtk

        Gdk.set_program_class(APP_ID_LINUX)
        Gtk.Window.set_default_icon_name(APP_ID_LINUX)
    except (ImportError, ValueError):
        pass  # sem o GTK, ``webview.start`` falha em seguida e ``main`` explica o que instalar


def _icone_da_janela(janela: Any) -> None:
    """No Windows, a janela aparece com o ícone do Prometeu, e não com o do ``pythonw.exe``.

    O pywebview chama a função de ``start`` antes de criar a janela do sistema: ali ainda não há
    onde pôr o ícone. ``before_show`` roda na thread da janela, já criada e ainda escondida.
    """
    if sys.platform != "win32" or not _ICONE.is_file():
        return

    def trocar() -> None:
        from System.Drawing import Icon  # type: ignore[import-not-found]

        janela.native.Icon = Icon(str(_ICONE))

    with suppress(AttributeError):  # pywebview antigo não tem este evento
        janela.events.before_show += trocar


def _perguntar_pasta(janela: Any, webview: Any) -> Path | None:
    """Seletor de pasta do sistema; ``None`` se a pessoa cancelou ou a pasta não serve."""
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
        self.troca: threading.Thread | None = None
        self._encerrada = False
        self._trava = threading.Lock()

    def iniciar(self, janela: Any, webview: Any, config: Configuracao, pasta: Path) -> None:
        vault = config.vault
        if vault is None or not vault_valido(vault):
            janela.load_html(tela("Escolha a pasta das suas notas (o vault)."))
            vault = _perguntar_pasta(janela, webview)
        if vault is None:
            janela.load_html(tela("Nenhuma pasta escolhida.", "Feche e abra o Prometeu de novo."))
            return
        if vault != config.vault:
            config.vault = vault
            config.salvar(pasta)
        self._abrir(janela, webview, config, pasta, vault)

    def _abrir(
        self,
        janela: Any,
        webview: Any,
        config: Configuracao,
        pasta: Path,
        vault: Path,
        dica: str = "",
    ) -> bool:
        """Indexa e serve ``vault``; em caso de falha explica na janela e devolve ``False``."""
        from prometeu.application.atualizar import Atualizador
        from prometeu.document.contracts import PrometeuError
        from prometeu.graph.watch import observar
        from prometeu.web.server import ServidorWeb

        janela.set_title(f"{TITULO} · {vault.name}")
        janela.load_html(tela("Acendendo o universo…", f"Indexando {vault}", carregando=True))
        primeira = threading.Event()
        falha: list[str] = []
        parar = threading.Event()
        with self._trava:
            if self._encerrada:
                return False
            self.parar_evento = parar

        def observar_vault() -> None:
            try:
                observar(
                    vault,
                    parar=parar.is_set,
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
            janela.load_html(tela("Não foi possível indexar o vault.", falha[0] + dica))
            return False
        try:
            servidor = ServidorWeb(
                vault=vault,
                watch=True,
                atualizador=Atualizador.da_instalacao(fechar=janela.destroy),
                trocar_vault=lambda: self._trocar(janela, webview, config, pasta),
            )
            servidor.iniciar()
        except PrometeuError as erro:
            parar.set()
            detalhe = f"{erro.code}: {erro}{dica}"
            janela.load_html(tela("Não foi possível abrir a interface.", detalhe))
            return False
        with self._trava:
            encerrada = self._encerrada
            if not encerrada:
                self.servidor = servidor
        if encerrada:  # a janela fechou enquanto o vault abria
            servidor.parar()
            return False
        janela.load_url(servidor.url_inicial)
        return True

    def _trocar(self, janela: Any, webview: Any, config: Configuracao, pasta: Path) -> bool:
        """Pergunta outra pasta e, se for diferente, reabre a janela nela.

        A reabertura roda em outra thread: quem chama é uma requisição do servidor que vai
        parar, e ela precisa responder antes.
        """
        novo = _perguntar_pasta(janela, webview)
        if novo is None or (config.vault is not None and novo == config.vault):
            return False
        self.troca = threading.Thread(
            target=self._reabrir, args=(janela, webview, config, pasta, novo), daemon=True
        )
        self.troca.start()
        return True

    def _reabrir(
        self, janela: Any, webview: Any, config: Configuracao, pasta: Path, novo: Path
    ) -> None:
        janela.load_html(tela("Trocando de vault…", str(novo), carregando=True))
        self._desligar()
        dica = " Feche e abra o Prometeu para voltar ao vault anterior."
        if self._abrir(janela, webview, config, pasta, novo, dica):
            config.vault = novo  # só guarda o que abriu: uma falha não prende a próxima abertura
            config.salvar(pasta)

    def _desligar(self) -> None:
        with self._trava:
            servidor, self.servidor = self.servidor, None
            self.parar_evento.set()
        if servidor is not None:
            servidor.parar()

    def parar(self) -> None:
        with self._trava:
            self._encerrada = True
        self._desligar()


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
            "O aplicativo precisa do pywebview (vem no Prometeu instalado). "
            "Sem ele, use: prometeu graph serve --vault <vault>",
            file=sys.stderr,
        )
        return 1
    _identidade_no_windows()
    _identidade_no_linux()
    pasta = pasta_de_configuracao()
    config = Configuracao.carregar(pasta)
    if args.escolher_vault:
        config.vault = None
    sessao = _Sessao()
    janela = webview.create_window(
        f"{TITULO} {prometeu.__version__}",
        html=tela("Abrindo…", carregando=True),
        width=1360,
        height=860,
        min_size=(900, 600),
        background_color="#090A0C",
    )
    janela.events.closed += sessao.parar
    _icone_da_janela(janela)
    # Sem o motor fixo, o pywebview tenta o Qt primeiro no KDE.
    motor = {"gui": "gtk"} if sys.platform == "linux" else {}
    try:
        webview.start(sessao.iniciar, (janela, webview, config, pasta), private_mode=True, **motor)
    except webview.WebViewException:
        if sys.platform != "linux":
            raise
        print(
            "Não foi possível abrir a janela: falta o WebKitGTK 4.1. No Ubuntu e no Debian ele "
            "vem nos pacotes gir1.2-webkit2-4.1 e gir1.2-gtk-3.0. "
            "Sem ele, use: prometeu graph serve --vault <vault>",
            file=sys.stderr,
        )
        return 1
    finally:
        sessao.parar()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
