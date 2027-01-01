"""Abre o aplicativo de verdade numa janela e confere o que só aparece com um motor real.

Roda no contêiner ou no CI, com X11 (``xvfb-run``) ou Wayland (``weston`` sem tela), como usuário
comum. Usa uma configuração e dois vaults sintéticos numa pasta temporária: não toca nos seus::

    xvfb-run -a python apps/linux/testar_janela.py [--capturas <pasta>]

1. primeira abertura: o seletor de pasta aparece e a escolha abre o Universo;
2. o Universo desenha, e o Grafo detalhado tem um contexto WebGL vivo;
3. "Procurar atualizações" mostra a versão nova e o link abre no navegador do sistema; com o Python
   do pacote, mostra também o comando de instalação, que dá para selecionar;
4. "Mudar de vault" pergunta outra pasta e reabre nela;
5. com um PDF grande em leitura, fechar a janela encerra o servidor, a observação e os processos
   filhos, e nenhuma nota aparece depois.

A consulta ao GitHub e o ``xdg-open`` são de mentira: o roteiro não usa a internet.

O produto não tem gancho de teste. O roteiro guarda a janela que o ``prometeu.app`` cria, lê a
página por ``run_js`` (o ``evaluate_js`` usa ``eval``, que a CSP não libera) e responde ao seletor
de pasta do GTK por código, no lugar do clique da pessoa.
"""

import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

RAIZ = Path(__file__).resolve().parents[2]
PRAZO_S = 40.0

_WEBGL = """(() => {
  const telas = [...document.querySelectorAll('[data-testid="grafo-canvas"] canvas')];
  for (const t of telas) {
    const gl = t.getContext('webgl2') || t.getContext('webgl');
    if (!gl) continue;
    const info = gl.getExtension('WEBGL_debug_renderer_info');
    return JSON.stringify({
      vivo: !gl.isContextLost(), erro: gl.getError(), versao: gl.getParameter(gl.VERSION),
      placa: info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER),
      largura: t.width, altura: t.height,
    });
  }
  return JSON.stringify({ vivo: false, telas: telas.length });
})()"""

_UNIVERSO = """(() => {
  const t = document.querySelector('canvas');
  const c = t && t.getContext('2d');
  if (!c || !t.width) return JSON.stringify({ cores: 0 });
  const d = c.getImageData(0, 0, t.width, t.height).data;
  const cores = new Set();
  for (let i = 0; i < d.length; i += 4 * 97) cores.add((d[i] << 16) | (d[i + 1] << 8) | d[i + 2]);
  return JSON.stringify({ cores: cores.size, largura: t.width, altura: t.height });
})()"""

_VIDRO = """(() => {
  const alvo = document.querySelector('.chapa');
  if (!alvo) return JSON.stringify(null);
  const e = getComputedStyle(alvo);
  return JSON.stringify(e.backdropFilter || e.webkitBackdropFilter || 'none');
})()"""


_COMANDO = """(() => {
  const c = document.querySelector('.painel__caminho code');
  if (!c) return JSON.stringify(null);
  const e = getComputedStyle(c);
  return JSON.stringify({ texto: c.textContent, selecao: e.userSelect || e.webkitUserSelect });
})()"""

NOVA = "99.0.0"
PAGINA_DA_NOVA = f"https://github.com/resende-g/prometeu/releases/tag/v{NOVA}"


def clicar(rotulo: str, tipo: str = "button") -> str:
    """Clica no botão (ou no link, com ``tipo="a"``) com esse nome; ``"true"`` se achou."""
    alvo = json.dumps(rotulo)
    return f"""(() => {{
      const b = [...document.querySelectorAll('{tipo}')].find(
        (x) => x.getAttribute('aria-label') === {alvo} || x.textContent.trim() === {alvo});
      if (b) b.click();
      return JSON.stringify(Boolean(b));
    }})()"""


def marcar(rotulo: str) -> str:
    """Marca a caixa com esse texto; devolve ``"true"`` quando ela já aparece marcada."""
    return f"""(() => {{
      const r = [...document.querySelectorAll('label')].find(
        (x) => x.textContent.trim() === {json.dumps(rotulo)});
      const c = r && r.querySelector('input[type=checkbox]');
      if (c && !c.checked && !c.disabled) c.click();
      return JSON.stringify(Boolean(c && c.checked));
    }})()"""


class Roteiro:
    def __init__(self, vaults: list[Path], capturas: Path | None, abertos: Path) -> None:
        self.vaults = vaults
        self.abertos = abertos  # o que foi pedido ao navegador do sistema
        self.capturas = capturas
        self.janela: Any = None
        self.endereco = ("", 0)
        self.falhas: list[str] = []

    def conferir(self, certo: bool, oque: str, detalhe: object = "") -> None:
        print(f"{'ok' if certo else 'FALHOU'}: {oque} {detalhe}".rstrip(), flush=True)
        if not certo:
            self.falhas.append(oque)

    def esperar(self, condicao: Callable[[], bool], prazo_s: float = PRAZO_S) -> bool:
        fim = time.monotonic() + prazo_s
        while time.monotonic() < fim:
            if condicao():
                return True
            time.sleep(0.2)
        return False

    def ler(self, script: str) -> Any:
        texto = self.janela.run_js(script)
        return json.loads(texto) if isinstance(texto, str) and texto else None

    def clicar(self, rotulo: str, tipo: str = "button") -> bool:
        return self.esperar(lambda: self.ler(clicar(rotulo, tipo)) is True, 15)

    def capturar(self, nome: str) -> None:
        if self.capturas is None or not os.environ.get("DISPLAY"):
            return
        programa = shutil.which("import")
        if programa:
            self.capturas.mkdir(parents=True, exist_ok=True)
            arquivo = self.capturas / f"{nome}.png"
            subprocess.run([programa, "-window", "root", str(arquivo)], check=False)

    def responder_seletor(self, pasta: Path) -> bool:
        """Espera o seletor de pasta aparecer, escolhe ``pasta`` e confirma."""
        from gi.repository import GLib, Gtk

        visto = threading.Event()
        fim = time.monotonic() + PRAZO_S

        def tentar() -> bool:
            for janela in Gtk.Window.list_toplevels():
                if isinstance(janela, Gtk.FileChooserDialog) and janela.get_visible():
                    if janela.get_filename() == str(pasta):
                        janela.response(Gtk.ResponseType.OK)
                        visto.set()
                        return False
                    janela.set_filename(str(pasta))
            return time.monotonic() < fim

        GLib.timeout_add(300, tentar)
        return visto.wait(PRAZO_S)

    def interface_aberta(self, vault: Path) -> bool:
        def pronta() -> bool:
            url = self.janela.get_current_url() or ""
            if not url.startswith("http://127.0.0.1:"):
                return False
            partes = urlsplit(url)
            self.endereco = (partes.hostname or "", partes.port or 0)
            return bool(self.janela.title == f"Prometeu · {vault.name}")

        return self.esperar(pronta) and self.esperar(
            lambda: (self.ler(_UNIVERSO) or {}).get("cores", 0) > 20
        )

    def rodar(self) -> None:
        try:
            # Antes disso o pywebview ainda importa o GTK, e o ``gi`` não aceita duas threads.
            self.janela.events.shown.wait(PRAZO_S)
            self._rodar()
        except Exception as erro:
            self.conferir(False, "roteiro sem exceção", repr(erro))
        finally:
            self.janela.destroy()

    def _rodar(self) -> None:
        primeiro, outro = self.vaults
        self.conferir(self.responder_seletor(primeiro), "o seletor de pasta aparece e responde")
        self.conferir(self.interface_aberta(primeiro), "o Universo desenha", self.ler(_UNIVERSO))
        self.conferir("blur" in str(self.ler(_VIDRO)), "o motor aceita o desfoque do vidro")
        self.capturar("universo")
        self.conferir(self.clicar("Grafo detalhado"), "abre o Grafo detalhado")
        self.esperar(lambda: bool((self.ler(_WEBGL) or {}).get("vivo")), 15)
        time.sleep(1.5)  # o sigma precisa de alguns quadros para assentar
        gl = self.ler(_WEBGL) or {}
        self.conferir(bool(gl.get("vivo")) and gl.get("erro") == 0, "WebGL no grafo", gl)
        self.capturar("grafo")
        antigo = self.endereco
        self.conferir(self.clicar("Configurações"), "abre as Configurações")
        time.sleep(1)
        self.capturar("configuracoes")
        self._procurar_atualizacoes()
        self.conferir(self.clicar("Mudar de vault"), "pede para mudar de vault")
        self.conferir(self.responder_seletor(outro), "o seletor aparece de novo")
        self.conferir(self.interface_aberta(outro), "reabre no outro vault")
        self.conferir(not atende(antigo), "o servidor do vault anterior parou")
        self.capturar("outro-vault")
        self._ler_documento(outro)

    def _procurar_atualizacoes(self) -> None:
        from prometeu.application.atualizacoes import nome_do_deb
        from prometeu.application.atualizar import veio_do_deb

        pagina = self.janela.get_current_url()
        self.conferir(self.clicar("Procurar atualizações"), "procura atualizações")
        self.conferir(self.clicar("Baixar a versão nova", "a"), "mostra o link da versão nova")
        certo = self.esperar(self.abertos.exists, 15)
        pedidos = self.abertos.read_text("utf-8").split() if certo else []
        self.conferir(pedidos == [PAGINA_DA_NOVA], "o link abre no navegador do sistema", pedidos)
        self.conferir(self.janela.get_current_url() == pagina, "a janela continua no Prometeu")
        comando = self.ler(_COMANDO)
        self.capturar("atualizacoes")
        if veio_do_deb():
            esperado = {"texto": f"sudo apt install ./{nome_do_deb(NOVA)}", "selecao": "text"}
            self.conferir(comando == esperado, "mostra o comando do pacote", comando)
        else:
            self.conferir(comando is None, "fora do pacote, não mostra o comando dele", comando)

    def _ler_documento(self, vault: Path) -> None:
        """Deixa um PDF grande em leitura, para a janela fechar no meio dela."""
        self.clicar("Configurações")
        caixa = marcar("Ler automaticamente a pasta de entrada")
        self.conferir(
            self.esperar(lambda: self.ler(caixa) is True, 15), "liga a leitura automática"
        )
        criar_pdf(vault / "prometeu" / "_entrada" / "grande.pdf")
        lendo = self.esperar(lambda: any("prometeu.worker" in c for c in filhos()), 20)
        self.conferir(lendo, "um documento está em leitura ao fechar")


def atende(endereco: tuple[str, int]) -> bool:
    try:
        with socket.create_connection(endereco, timeout=1):
            return True
    except OSError:
        return False


def observando() -> bool:
    return any("observar_vault" in t.name for t in threading.enumerate())


def filhos() -> list[str]:
    """Linha de comando dos processos do Prometeu abertos por este (só Linux)."""
    achados = []
    for pasta in Path("/proc").glob("[0-9]*"):
        try:
            comando = (pasta / "cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
        if "-m prometeu" in comando and int(pasta.name) != os.getpid():
            achados.append(comando.strip())
    return achados


def criar_vault(pasta: Path, quantas: int) -> Path:
    (pasta / "leis").mkdir(parents=True)
    for i in range(quantas):
        outra = (i + 1) % quantas
        texto = f"# Nota {i}\n\nVer [[nota-{outra}]] e o art. {i + 1}º da Lei 13.709/2018.\n"
        (pasta / ("leis" if i % 2 else ".") / f"nota-{i}.md").write_text(texto, "utf-8")
    return pasta


def navegador_de_mentira(pasta: Path) -> Path:
    """Põe na frente do ``PATH`` um ``xdg-open`` que só anota o endereço; devolve a anotação."""
    anotacao = pasta / "abertos.txt"
    programa = pasta / "bin" / "xdg-open"
    programa.parent.mkdir()
    programa.write_text(f"#!/bin/sh\nprintf '%s\\n' \"$1\" >> '{anotacao}'\n", "utf-8")
    programa.chmod(0o755)
    os.environ["PATH"] = f"{programa.parent}{os.pathsep}{os.environ['PATH']}"
    os.environ.pop("BROWSER", None)
    return anotacao


def criar_pdf(destino: Path) -> None:
    sys.path.insert(0, str(RAIZ))
    from tests.support.pdf import TextLine, write_pdf

    linhas = [TextLine(f"Linha {i} de texto sintético.", 72, 780 - 16 * i) for i in range(44)]
    write_pdf(destino, [linhas] * 300)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--capturas", type=Path, help="pasta para as imagens da tela (só X11)")
    args = parser.parse_args(argv)

    with tempfile.TemporaryDirectory(prefix="prometeu-janela-") as nome:
        temp = Path(nome).resolve()
        os.environ["XDG_CONFIG_HOME"] = str(temp / "config")
        vaults = [criar_vault(temp / "primeiro", 24), criar_vault(temp / "segundo", 6)]
        roteiro = Roteiro(vaults, args.capturas, navegador_de_mentira(temp))

        import webview

        import prometeu
        from prometeu import app
        from prometeu.application import atualizacoes

        atualizacoes.procurar = lambda: atualizacoes.Resultado(
            prometeu.__version__, NOVA, True, PAGINA_DA_NOVA, None, instalador=True, deb=True
        )
        criar = webview.create_window

        def guardar(*posicionais: Any, **nomeados: Any) -> Any:
            roteiro.janela = criar(*posicionais, **nomeados)
            threading.Thread(target=roteiro.rodar, daemon=True).start()
            return roteiro.janela

        webview.create_window = guardar
        codigo = app.main([])
        roteiro.conferir(codigo == 0, "o aplicativo saiu sem erro", codigo)
        # O pywebview avisa o fechamento em outra thread, que o Python espera antes de sair.
        abriu = roteiro.endereco[1] > 0
        parou = roteiro.esperar(lambda: not atende(roteiro.endereco), 10)
        roteiro.conferir(abriu and parou, "o servidor parou")
        roteiro.conferir(roteiro.esperar(lambda: not observando(), 10), "a observação parou")
        sobrou = not roteiro.esperar(lambda: not filhos(), 5)
        roteiro.conferir(not sobrou, "nenhum processo do Prometeu ficou", filhos() or "")
        notas = [str(p) for p in (vaults[1] / "prometeu" / "documentos").rglob("*.md")]
        roteiro.conferir(not notas, "o documento interrompido não virou nota", notas or "")
    print("FALHOU" if roteiro.falhas else "tudo certo", flush=True)
    return 1 if roteiro.falhas else 0


if __name__ == "__main__":
    sys.exit(main())
