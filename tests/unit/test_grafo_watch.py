"""``--watch`` (G10): laço da stdlib com varredura, relógio e indexador injetáveis.

Nenhum teste dorme de verdade: ``dormir`` é um objeto de teste que, no caso integrado, também
mexe no vault entre as passadas.
"""

from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from prometeu.document.contracts import GraphIndexError
from prometeu.graph.indexer import ResultadoIndexacao
from prometeu.vault.layout import VaultLayout

Assinaturas = dict[str, tuple[int, int]]


class Indexador:
    """Dublê de ``indexar_vault``: guarda o ``somente`` de cada chamada."""

    def __init__(
        self, resultados: list[ResultadoIndexacao | GraphIndexError] | None = None
    ) -> None:
        self.chamadas: list[Mapping[str, tuple[int, int]] | None] = []
        self._resultados = list(resultados or [])

    def __call__(
        self, vault: Path, *, somente: Mapping[str, tuple[int, int]] | None = None, **_: Any
    ) -> ResultadoIndexacao:
        self.chamadas.append(None if somente is None else dict(somente))
        if self._resultados:
            seguinte = self._resultados.pop(0)
            if isinstance(seguinte, GraphIndexError):
                raise seguinte
            return seguinte
        return ResultadoIndexacao()


class Varreduras:
    """Dublê de ``varrer``: devolve uma varredura por chamada (a última se repete)."""

    def __init__(self, *sequencia: Assinaturas) -> None:
        self._sequencia = list(sequencia)
        self.chamadas = 0

    def __call__(self, vault: Path) -> Assinaturas:
        indice = min(self.chamadas, len(self._sequencia) - 1)
        self.chamadas += 1
        return self._sequencia[indice]


class Sono:
    def __init__(self) -> None:
        self.pausas: list[float] = []

    def __call__(self, segundos: float) -> None:
        self.pausas.append(segundos)


def test_constantes_do_intervalo() -> None:
    from prometeu.graph.watch import INTERVALO_MAXIMO_S, INTERVALO_MINIMO_S, INTERVALO_PADRAO_S

    assert (INTERVALO_MINIMO_S, INTERVALO_PADRAO_S, INTERVALO_MAXIMO_S) == (1.0, 2.0, 60.0)


@pytest.mark.parametrize("intervalo", [0.0, 0.5, 60.1, 3600.0, float("nan"), float("inf")])
def test_intervalo_fora_de_1_a_60_e_recusado(tmp_path: Path, intervalo: float) -> None:
    from prometeu.graph.watch import observar

    with pytest.raises(ValueError, match="intervalo"):
        observar(tmp_path, intervalo_s=intervalo, max_passadas=1)


@pytest.mark.parametrize("intervalo", [1.0, 2.0, 60.0])
def test_intervalo_valido_e_usado_entre_as_passadas(tmp_path: Path, intervalo: float) -> None:
    from prometeu.graph.watch import observar

    sono = Sono()
    passadas = observar(
        tmp_path,
        intervalo_s=intervalo,
        varrer=Varreduras({}),
        indexar=Indexador(),
        dormir=sono,
        max_passadas=3,
    )

    assert passadas == 3
    assert sono.pausas == [intervalo, intervalo]  # não dorme depois da última passada


def test_primeira_passada_indexa_tudo_e_depois_so_o_que_ficou_igual(tmp_path: Path) -> None:
    from prometeu.graph.watch import observar

    a, b = (1, 10), (2, 20)
    varrer = Varreduras(
        {"a.md": a},  # passada 1: indexação normal
        {"a.md": a, "novo.md": b},  # passada 2: novo.md apareceu agora
        {"a.md": a, "novo.md": b},  # passada 3: novo.md igual em duas varreduras seguidas
    )
    indexar = Indexador(
        [
            ResultadoIndexacao(novos=1),
            ResultadoIndexacao(adiados=1),  # novo.md ficou para depois
            ResultadoIndexacao(novos=1),
        ]
    )

    observar(tmp_path, varrer=varrer, indexar=indexar, dormir=Sono(), max_passadas=3)

    assert indexar.chamadas == [None, {"a.md": a}, {"a.md": a, "novo.md": b}]


def test_arquivo_que_muda_a_cada_varredura_nunca_e_processado(tmp_path: Path) -> None:
    from prometeu.graph.watch import observar

    varrer = Varreduras(
        {"estavel.md": (1, 1), "escrevendo.md": (1, 1)},
        {"estavel.md": (1, 1), "escrevendo.md": (2, 5)},
        {"estavel.md": (1, 1), "escrevendo.md": (3, 9)},
        {"estavel.md": (1, 1), "escrevendo.md": (4, 12)},
    )
    indexar = Indexador([ResultadoIndexacao(), ResultadoIndexacao(adiados=1)] * 2)

    observar(tmp_path, varrer=varrer, indexar=indexar, dormir=Sono(), max_passadas=4)

    assert [c for c in indexar.chamadas[1:]] == [{"estavel.md": (1, 1)}] * 3
    assert all("escrevendo.md" not in (c or {}) for c in indexar.chamadas[1:])


def test_so_o_tamanho_diferente_tambem_conta_como_mudanca(tmp_path: Path) -> None:
    from prometeu.graph.watch import observar

    varrer = Varreduras({"a.md": (1, 10)}, {"a.md": (1, 11)}, {"a.md": (1, 11)})
    indexar = Indexador([ResultadoIndexacao(), ResultadoIndexacao(adiados=1), ResultadoIndexacao()])

    observar(tmp_path, varrer=varrer, indexar=indexar, dormir=Sono(), max_passadas=3)

    assert indexar.chamadas[1] == {}
    assert indexar.chamadas[2] == {"a.md": (1, 11)}


def test_vault_parado_nao_chama_o_indexador_de_novo(tmp_path: Path) -> None:
    from prometeu.graph.watch import PassadaWatch, observar

    passadas: list[PassadaWatch] = []
    indexar = Indexador([ResultadoIndexacao(novos=1)])

    observar(
        tmp_path,
        varrer=Varreduras({"a.md": (1, 1)}),
        indexar=indexar,
        dormir=Sono(),
        max_passadas=4,
        ao_passar=passadas.append,
    )

    assert len(indexar.chamadas) == 1  # as outras 3 varreduras são iguais e a passada completou
    assert [p.numero for p in passadas] == [1, 2, 3, 4]
    assert [p.resultado is None for p in passadas] == [False, True, True, True]


def test_adiados_impedem_o_atalho_de_vault_parado(tmp_path: Path) -> None:
    from prometeu.graph.watch import observar

    indexar = Indexador([ResultadoIndexacao(adiados=1), ResultadoIndexacao(adiados=1)])

    observar(
        tmp_path,
        varrer=Varreduras({"a.md": (1, 1)}),
        indexar=indexar,
        dormir=Sono(),
        max_passadas=3,
    )

    assert len(indexar.chamadas) == 3  # a passada anterior não completou: segue tentando


def test_remocao_e_processada_na_mesma_passada(tmp_path: Path) -> None:
    from prometeu.graph.watch import observar

    varrer = Varreduras({"a.md": (1, 1), "b.md": (2, 2)}, {"a.md": (1, 1)})
    indexar = Indexador()

    observar(tmp_path, varrer=varrer, indexar=indexar, dormir=Sono(), max_passadas=2)

    assert indexar.chamadas == [None, {"a.md": (1, 1)}]


def test_trava_ocupada_pula_a_passada_e_o_laco_continua(tmp_path: Path) -> None:
    from prometeu.graph.watch import PassadaWatch, observar

    passadas: list[PassadaWatch] = []
    indexar = Indexador(
        [
            GraphIndexError("INDEX_LOCKED", "O índice está em uso por outro processo."),
            ResultadoIndexacao(novos=1),
        ]
    )

    observar(
        tmp_path,
        varrer=Varreduras({"a.md": (1, 1)}),
        indexar=indexar,
        dormir=Sono(),
        max_passadas=2,
        ao_passar=passadas.append,
    )

    assert [(p.bloqueada, p.resultado is not None) for p in passadas] == [
        (True, False),
        (False, True),
    ]
    assert indexar.chamadas == [None, {"a.md": (1, 1)}]


def test_outros_erros_do_indice_param_o_laco(tmp_path: Path) -> None:
    from prometeu.graph.watch import observar

    indexar = Indexador([GraphIndexError("INDEX_CORRUPT", "índice corrompido")])

    with pytest.raises(GraphIndexError) as erro:
        observar(
            tmp_path,
            varrer=Varreduras({}),
            indexar=indexar,
            dormir=Sono(),
            max_passadas=3,
        )

    assert erro.value.code == "INDEX_CORRUPT"


def test_parar_encerra_o_laco_sem_nova_passada(tmp_path: Path) -> None:
    from prometeu.graph.watch import observar

    pedidos = iter([False, False, True])
    indexar = Indexador()

    passadas = observar(
        tmp_path,
        varrer=Varreduras({"a.md": (1, 1)}),
        indexar=indexar,
        dormir=Sono(),
        parar=lambda: next(pedidos),
    )

    assert passadas == 2


def test_ctrl_c_durante_a_pausa_sobe_para_o_chamador(tmp_path: Path) -> None:
    from prometeu.graph.watch import observar

    def interrompe(_: float) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        observar(
            tmp_path, varrer=Varreduras({}), indexar=Indexador(), dormir=interrompe, max_passadas=5
        )


def test_integrado_arquivo_novo_so_entra_na_segunda_varredura_igual(tmp_path: Path) -> None:
    import sqlite3

    from prometeu.graph.indexer import TravaIndice
    from prometeu.graph.watch import PassadaWatch, observar

    vault = tmp_path / "vault"
    vault.mkdir()
    VaultLayout(vault).ensure()
    (vault / "Antiga.md").write_text("# Antiga\n", encoding="utf-8")
    passos: list[str] = []

    def dormir(_: float) -> None:
        passos.append("dormiu")
        if len(passos) == 1:  # entre as passadas 1 e 2 surge uma nota
            (vault / "Nova.md").write_text("# Nova\n", encoding="utf-8")
        # a trava não é mantida entre as passadas: dá para pegá-la aqui
        trava = TravaIndice(vault)
        trava.adquirir()
        trava.liberar()

    def caminhos() -> list[str]:
        conexao = sqlite3.connect(
            f"file:{(vault / '.prometeu' / 'indice.sqlite').as_posix()}?mode=ro", uri=True
        )
        try:
            return [
                linha[0] for linha in conexao.execute("SELECT caminho FROM arquivos ORDER BY 1")
            ]
        finally:
            conexao.close()

    vistas: list[list[str]] = []

    def ao_passar(passada: PassadaWatch) -> None:
        vistas.append(caminhos())

    observar(vault, dormir=dormir, max_passadas=3, ao_passar=ao_passar)

    assert vistas == [["Antiga.md"], ["Antiga.md"], ["Antiga.md", "Nova.md"]]
