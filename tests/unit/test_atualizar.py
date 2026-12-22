"""Atualizar agora: download conferido, uma por vez, e o Prometeu só fecha com tudo certo."""

import contextlib
import hashlib
import io
import sys
import threading
import time
import urllib.error
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from prometeu.application import atualizar as at
from prometeu.application.atualizacoes import AtualizacaoIndisponivel, Resultado

_EXE = b"MZ" + bytes(range(256)) * 3000
_NOME = "Prometeu-Setup-0.4.0.exe"
_BASE = "https://github.com/resende-g/prometeu/releases/download/v0.4.0/"


class _Resposta(io.BytesIO):
    def __init__(self, dados: bytes) -> None:
        super().__init__(dados)
        self.headers = {"Content-Length": str(len(dados))}


def _github(exe: bytes = _EXE, somas: str | None = None) -> tuple[Any, list[str]]:
    texto = f"{hashlib.sha256(_EXE).hexdigest()}  {_NOME}\n" if somas is None else somas
    pedidos: list[str] = []

    @contextlib.contextmanager
    def abrir(url: str) -> Iterator[_Resposta]:
        pedidos.append(url)
        yield _Resposta(texto.encode() if url.endswith("SHA256SUMS.txt") else exe)

    return abrir, pedidos


def test_baixa_da_release_oficial_confere_e_apaga_o_instalador_antigo(tmp_path: Path) -> None:
    (tmp_path / "Prometeu-Setup-0.3.3.exe").write_bytes(b"antigo")
    (tmp_path / "outro.txt").write_text("não é nosso", "utf-8")
    abrir, pedidos = _github()
    vistos: list[tuple[int, int | None]] = []
    arquivo = at.baixar_instalador(
        "0.4.0", tmp_path, abrir=abrir, andamento=lambda b, t: vistos.append((b, t))
    )
    assert pedidos == [_BASE + "SHA256SUMS.txt", _BASE + _NOME]
    assert arquivo.read_bytes() == _EXE
    assert vistos[-1] == (len(_EXE), len(_EXE))
    assert sorted(p.name for p in tmp_path.iterdir()) == [_NOME, "outro.txt"]


@pytest.mark.parametrize(
    "opcoes, trecho",
    [
        ({"exe": _EXE + b"x"}, "não confere"),
        ({"somas": ""}, "SHA-256"),
        ({"somas": "0" * 64 + "  outro.exe\n"}, "SHA-256"),
        ({"somas": f"{'0' * 64}  {_NOME}\n{'1' * 64}  {_NOME}\n"}, "SHA-256"),
        ({"somas": "x" * 70_000}, "grande demais"),
    ],
)
def test_arquivo_que_nao_confere_nunca_fica_no_disco(
    tmp_path: Path, opcoes: dict[str, Any], trecho: str
) -> None:
    abrir, _ = _github(**opcoes)
    with pytest.raises(AtualizacaoIndisponivel, match=trecho):
        at.baixar_instalador("0.4.0", tmp_path, abrir=abrir)
    assert list(tmp_path.iterdir()) == []


def test_instalador_grande_demais_e_numero_estranho_sao_recusados(tmp_path: Path) -> None:
    abrir, pedidos = _github()
    with pytest.raises(AtualizacaoIndisponivel, match="grande demais"):
        at.baixar_instalador("0.4.0", tmp_path, abrir=abrir, maximo=1000)
    assert list(tmp_path.iterdir()) == []
    pedidos.clear()
    with pytest.raises(AtualizacaoIndisponivel, match="inesperado"):
        at.baixar_instalador("0.4.0/../../x", tmp_path, abrir=abrir)
    assert pedidos == []


@pytest.mark.parametrize(
    "erro, trecho",
    [
        (urllib.error.URLError("offline"), "conexão"),
        (urllib.error.HTTPError(_BASE, 404, "", {}, None), "não entregou"),  # type: ignore[arg-type]
        (TimeoutError(), "parou no meio"),
    ],
)
def test_falhas_de_rede_viram_mensagem_simples(
    tmp_path: Path, erro: Exception, trecho: str
) -> None:
    def abrir(_url: str) -> Any:
        raise erro

    with pytest.raises(AtualizacaoIndisponivel, match=trecho):
        at.baixar_instalador("0.4.0", tmp_path, abrir=abrir)


def test_so_a_instalacao_do_windows_se_atualiza(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executavel = tmp_path / "python" / "pythonw.exe"
    executavel.parent.mkdir()
    monkeypatch.setattr(sys, "platform", "linux")
    assert at.pasta_da_instalacao(executavel) is None
    monkeypatch.setattr(sys, "platform", "win32")
    assert at.pasta_da_instalacao(executavel) is None  # um Python qualquer
    (tmp_path / "unins000.exe").touch()
    assert at.pasta_da_instalacao(executavel) == tmp_path


def test_o_instalador_reabre_o_prometeu(tmp_path: Path) -> None:
    argumentos = at.argumentos_do_instalador(tmp_path / _NOME)
    assert argumentos[0] == str(tmp_path / _NOME)
    assert {"/SILENT", "/NORESTART", "/CLOSEAPPLICATIONS", "/REABRIR=1"} <= set(argumentos)
    receita = Path(__file__).resolve().parents[2] / "apps" / "windows" / "prometeu.iss"
    assert "{param:REABRIR|0}" in receita.read_text("utf-8")


def _nova(**troca: Any) -> Resultado:
    campos: dict[str, Any] = {
        "atual": "0.3.3",
        "ultima": "0.4.0",
        "ha_nova": True,
        "url": "",
        "publicada_em": None,
        "instalador": True,
    }
    return Resultado(**{**campos, **troca})


class _Caso:
    """Um ``Atualizador`` com tudo que sai do processo trocado por registro."""

    def __init__(self, tmp_path: Path, **troca: Any) -> None:
        self.feitos: list[str] = []
        opcoes: dict[str, Any] = {
            "pasta": tmp_path,
            "consultar": _nova,
            "baixar": self._baixar,
            "abrir": lambda _arquivo: self.feitos.append("abriu"),
            "pausa_s": 0.0,
        }
        self.at = at.Atualizador(lambda: self.feitos.append("fechou"), **{**opcoes, **troca})

    def _baixar(self, versao: str, pasta: Path, *, andamento: Callable[..., None]) -> Path:
        andamento(5, 10)
        self.feitos.append(f"baixou {versao}")
        return pasta / _NOME

    def reservar(self) -> Callable[[], None]:
        self.feitos.append("reservou")
        return lambda: self.feitos.append("liberou")


def test_baixa_reserva_abre_e_so_entao_fecha(tmp_path: Path) -> None:
    caso = _Caso(tmp_path)
    assert caso.at.estado() == {"estado": "parado"}
    assert caso.at.iniciar(caso.reservar) is True
    caso.at.esperar(5)
    assert caso.feitos == ["baixou 0.4.0", "reservou", "abriu", "fechou"]
    assert caso.at.estado() == {"estado": "instalando", "versao": "0.4.0"}
    assert caso.at.iniciar(caso.reservar) is False  # já está instalando


def test_espera_a_leitura_em_andamento_terminar(tmp_path: Path) -> None:
    caso = _Caso(tmp_path)
    livre = threading.Event()
    caso.at.iniciar(lambda: caso.reservar() if livre.is_set() else None)
    fim = time.monotonic() + 5
    while caso.at.estado()["estado"] != "esperando" and time.monotonic() < fim:
        time.sleep(0.01)
    assert caso.feitos == ["baixou 0.4.0"]
    livre.set()
    caso.at.esperar(5)
    assert caso.feitos[-1] == "fechou"

    ocupado = _Caso(tmp_path, prazo_ocupado_s=0.0)
    ocupado.at.iniciar(lambda: None)
    ocupado.at.esperar(5)
    assert "sendo lido" in ocupado.at.estado()["mensagem"]
    assert "abriu" not in ocupado.feitos and "fechou" not in ocupado.feitos


def _falha_ao_abrir(_arquivo: Path) -> None:
    raise OSError(5, "C:\\segredo")


@pytest.mark.parametrize(
    "troca, trecho",
    [
        ({"consultar": lambda: _nova(ha_nova=False)}, "mais nova"),
        ({"consultar": lambda: _nova(instalador=False)}, "não traz"),
        ({"abrir": _falha_ao_abrir}, "abrir o instalador"),
    ],
)
def test_se_algo_falha_o_prometeu_continua_aberto_e_da_para_tentar_de_novo(
    tmp_path: Path, troca: dict[str, Any], trecho: str
) -> None:
    caso = _Caso(tmp_path, **troca)
    caso.at.iniciar(caso.reservar)
    caso.at.esperar(5)
    estado = caso.at.estado()
    assert estado["estado"] == "falhou" and trecho in estado["mensagem"]
    assert "segredo" not in estado["mensagem"]
    assert "fechou" not in caso.feitos
    assert caso.feitos.count("reservou") == caso.feitos.count("liberou")
    assert caso.at.iniciar(caso.reservar) is True
    caso.at.esperar(5)
