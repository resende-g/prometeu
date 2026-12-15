"""Invariante "incremental == do zero" (arquitetura, seção 5; ``tdd.md`` seção 6; G10).

Uma sequência de operações com semente fixa (criar, editar, renomear, apagar notas; criar a
nota-alvo de um link quebrado; editar nota de entidade; copiar uma nota gerada; nota que fica
ilegível e volta) é aplicada a um vault sintético, com indexação incremental depois de cada
passo. Ao fim, ``--rebuild`` no mesmo vault: o dump canônico (regra única de
``tests/support/grafo_dump.py``) tem de ser **idêntico byte a byte**.

``test_incremental_igual_do_zero_a_cada_passo`` vai além: depois de cada operação compara o
índice incremental com o de uma cópia do vault indexada do zero, o que localiza a operação que
quebrou a igualdade.
"""

import random
import shutil
from collections.abc import Callable
from pathlib import Path

import pytest
from tests.support.grafo_dump import diferencas, dump_canonico
from tests.support.vault import VaultConfig, gerar_vault_sintetico

from prometeu.markdown.exporter import SENTINEL
from prometeu.vault.layout import VaultLayout

DB = Path(".prometeu") / "indice.sqlite"
_CONFIG = VaultConfig(
    seed=42,
    n_documentos=8,
    n_entidades_norma=4,
    n_entidades_julgado=3,
    n_entidades_orgao=2,
    n_entidades_obra=2,
    n_entidades_pessoa=3,
    n_notas_usuario=6,
)

Operacao = Callable[[Path, random.Random], str]


def _escrever(caminho: Path, texto: str) -> None:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding="utf-8", newline="\n")


def _documentos(vault: Path) -> list[Path]:
    return sorted((vault / "prometeu" / "documentos").glob("*.md"))


def _usuarios(vault: Path) -> list[Path]:
    return sorted((vault / "usuario").glob("*.md"))


def _criar_documento(vault: Path, sorteio: random.Random) -> str:
    sufixo = f"{sorteio.randrange(16**8):08x}"
    _escrever(
        vault / "prometeu" / "documentos" / f"novo-{sufixo}.md",
        f"---\nprometeu: 1\ntipo: documento\nid: doc-{sufixo}\ntitulo: Novo {sufixo}\n"
        f"autores: [Maria Helena Diniz]\ntags: [lgpd, novo]\n---\n# Novo {sufixo}\n\n"
        "O art. 7º da Lei 13.709/2018 trata das bases legais; veja [[Alvo novo]] e "
        f"http://exemplo.invalid/{sufixo}. ^p-0001\n\n"
        "## Referências\n\n"
        "DINIZ, Maria Helena. Curso de Direito Civil. São Paulo: Saraiva, 2020. "
        "ISBN 978-85-309-7890-7. ^p-0002\n\n"
        f"{SENTINEL}\n## Notas\n\nVeja [[anotacao-001]].\n",
    )
    return "criar documento"


def _criar_nota_do_usuario(vault: Path, sorteio: random.Random) -> str:
    numero = sorteio.randrange(100, 999)
    _escrever(
        vault / "usuario" / f"nova-{numero}.md",
        f"---\ntags: [rascunho]\n---\n# Nova {numero}\n\nLeia [[Alvo novo]] e [[anotacao-002]] "
        "e a Súmula 123 do STJ, REsp 1.234.567/SP.\n",
    )
    return "criar nota do usuário"


def _editar_documento(vault: Path, sorteio: random.Random) -> str:
    alvo = sorteio.choice(_documentos(vault))
    texto = alvo.read_text(encoding="utf-8")
    marca = f"\n\nParágrafo novo {sorteio.randrange(1000)} sobre o STF e [[anotacao-003]].\n"
    _escrever(alvo, texto.replace(f"\n\n{SENTINEL}", marca + f"\n{SENTINEL}", 1))
    return "editar documento"


def _editar_tags(vault: Path, sorteio: random.Random) -> str:
    alvo = sorteio.choice(_documentos(vault))
    texto = alvo.read_text(encoding="utf-8")
    assert "tags:" in texto
    _escrever(alvo, texto.replace("legislação", "direito-administrativo", 1))
    return "editar tags"


def _renomear(vault: Path, sorteio: random.Random) -> str:
    alvo = sorteio.choice(_usuarios(vault)[1:])
    alvo.rename(alvo.with_name("renomeada.md"))
    return "renomear nota do usuário"


def _apagar_documento(vault: Path, sorteio: random.Random) -> str:
    sorteio.choice(_documentos(vault)).unlink()
    return "apagar documento"


def _apagar_usuario(vault: Path, sorteio: random.Random) -> str:
    sorteio.choice(_usuarios(vault)[1:]).unlink()
    return "apagar nota do usuário"


def _criar_alvo_do_link_quebrado(vault: Path, sorteio: random.Random) -> str:
    _escrever(vault / "pasta" / "Alvo novo.md", "# Alvo novo\n\n## Detalhe\n\nTexto do alvo.\n")
    return "criar o alvo do link quebrado"


def _criar_segundo_alvo_ambiguo(vault: Path, sorteio: random.Random) -> str:
    _escrever(vault / "outra" / "Alvo novo.md", "# Outro alvo\n")
    return "criar um segundo alvo (ambíguo)"


def _editar_nota_de_entidade(vault: Path, sorteio: random.Random) -> str:
    alvo = sorteio.choice(sorted((vault / "prometeu" / "normas").glob("*.md")))
    texto = alvo.read_text(encoding="utf-8")
    _escrever(alvo, texto + f"{SENTINEL}\n## Minhas notas\n\nVeja [[anotacao-004]].\n")
    return "editar nota de entidade"


def _copiar_nota_gerada(vault: Path, sorteio: random.Random) -> str:
    original = sorteio.choice(_documentos(vault))
    copia = original.with_name("0-copia-" + original.name)  # ordena antes: toma o id
    shutil.copyfile(original, copia)
    return "copiar nota gerada (id duplicado)"


def _apagar_a_primeira_copia(vault: Path, sorteio: random.Random) -> str:
    next(iter(sorted((vault / "prometeu" / "documentos").glob("0-copia-*.md")))).unlink()
    return "apagar o dono do id duplicado"


def _tornar_ilegivel(vault: Path, sorteio: random.Random) -> str:
    sorteio.choice(_usuarios(vault)[1:]).write_bytes(b"\xff\xfe\x00 nao e UTF-8")
    return "tornar uma nota ilegível"


def _consertar_ilegivel(vault: Path, sorteio: random.Random) -> str:
    for nota in _usuarios(vault):
        if nota.read_bytes().startswith(b"\xff\xfe"):
            _escrever(nota, "# Consertada\n\nVeja [[Alvo novo]].\n")
    return "consertar a nota ilegível"


def _tocar_sem_mudar(vault: Path, sorteio: random.Random) -> str:
    alvo = sorteio.choice(_documentos(vault))
    alvo.write_bytes(alvo.read_bytes())  # mesmo conteúdo, mtime novo
    return "tocar sem mudar o conteúdo"


def _ignorar_pasta(vault: Path, sorteio: random.Random) -> str:
    _escrever(vault / ".prometeu" / "ignorar", "pasta/*\n")
    return "ignorar a pasta do alvo"


def _apagar_a_pasta_inteira(vault: Path, sorteio: random.Random) -> str:
    shutil.rmtree(vault / "outra")
    return "apagar uma pasta inteira"


SEQUENCIA: tuple[Operacao, ...] = (
    _criar_documento,
    _criar_nota_do_usuario,
    _editar_documento,
    _editar_tags,
    _renomear,
    _apagar_documento,
    _apagar_usuario,
    _criar_alvo_do_link_quebrado,
    _criar_segundo_alvo_ambiguo,
    _editar_nota_de_entidade,
    _copiar_nota_gerada,
    _tocar_sem_mudar,
    _apagar_a_primeira_copia,
    _tornar_ilegivel,
    _consertar_ilegivel,
    _apagar_a_pasta_inteira,
    _ignorar_pasta,
)


def _vault_inicial(tmp_path: Path) -> Path:
    vault = tmp_path / "vault"
    gerar_vault_sintetico(vault, _CONFIG)
    VaultLayout(vault).ensure()
    return vault


def _conferir_invariantes(vault: Path) -> None:
    from prometeu.graph.store import abrir_escrita

    with abrir_escrita(vault / DB) as indice:
        assert indice.arestas_sem_no() == ()
        assert indice.conexao.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("semente", [42, 2026])
def test_incremental_igual_do_zero(tmp_path: Path, semente: int) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault_inicial(tmp_path)
    sorteio = random.Random(semente)
    indexar_vault(vault)

    for operacao in SEQUENCIA:
        operacao(vault, sorteio)
        indexar_vault(vault)  # incremental
        _conferir_invariantes(vault)
    incremental = dump_canonico(vault / DB)

    resultado = indexar_vault(vault, reconstruir=True)  # do zero, no mesmo vault final
    do_zero = dump_canonico(vault / DB)

    assert resultado.reconstruido
    assert incremental == do_zero, "\n".join(diferencas(incremental, do_zero))
    assert len(incremental) > 10_000  # o vault sintético não está vazio


def test_incremental_igual_do_zero_a_cada_passo(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault_inicial(tmp_path)
    sorteio = random.Random(7)
    indexar_vault(vault)

    for numero, operacao in enumerate(SEQUENCIA, start=1):
        descricao = operacao(vault, sorteio)
        indexar_vault(vault)
        copia = tmp_path / f"copia-{numero}"
        shutil.copytree(
            vault, copia, ignore=shutil.ignore_patterns("indice.sqlite*", "indice.lock")
        )
        indexar_vault(copia)  # do zero: a cópia não tem índice
        incremental, do_zero = dump_canonico(vault / DB), dump_canonico(copia / DB)
        assert incremental == do_zero, f"depois de '{descricao}': " + "; ".join(
            diferencas(incremental, do_zero)
        )
        shutil.rmtree(copia)


def test_reindexar_sem_mudanca_nao_muda_o_dump(tmp_path: Path) -> None:
    from prometeu.graph.indexer import indexar_vault

    vault = _vault_inicial(tmp_path)
    indexar_vault(vault)
    antes = dump_canonico(vault / DB)

    indexar_vault(vault)

    assert dump_canonico(vault / DB) == antes
