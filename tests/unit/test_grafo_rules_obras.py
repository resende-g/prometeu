"""Regra de obras (G7): ``cita`` (trecho → obra) por ISBN em seção de referências e
``exemplar_de`` (documento → obra) pelo ISBN do documento (decisão Q3).

Só Markdown sintético escrito aqui; nenhuma fixture do corpus anotado.
"""

import time

import pytest

import prometeu
from prometeu.document.contracts import Severity
from prometeu.graph.modelo import LimitesIndice, NotaLida, TipoAresta, TipoNo
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras import Extracao
from prometeu.graph.regras.obras import RegraObras

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: Manual de teste\n---\n"
DOC = "doc-3f2a1c9e"
ISBN13 = "978-85-472-0123-4"
ISBN10 = "0-306-40615-2"


def ler(texto: str, cabecalho: str = CAB, limites: LimitesIndice | None = None) -> NotaLida:
    return LeitorMarkdown().ler(
        "nota.md", (cabecalho + texto).encode("utf-8"), limites or LimitesIndice()
    )


def destinos(extracao: Extracao) -> list[str]:
    return [a.destino for a in extracao.arestas]


# --- testes que falham primeiro (plano G7) ----------------------------------------------------


def test_abnt_apenas_secoes_referencias() -> None:
    corpo = (
        f"DINIZ, Maria Helena. **Direito Civil**. São Paulo: Saraiva, 2020. ISBN {ISBN13}.\n\n"
        "## Referências\n\n"
        f"SILVA, José. **Teoria**. Rio: Atlas, 2021. ISBN {ISBN13}.\n\n"
        "## Outra seção\n\n"
        f"COSTA, Ana. **Outra**. Rio: Atlas, 2021. ISBN {ISBN10}.\n"
    )

    extracao = RegraObras().extrair(ler(corpo))

    assert destinos(extracao) == ["obra-isbn-9788547201234"]
    assert [n.tipo for n in extracao.nos] == [TipoNo.OBRA]
    aresta = extracao.arestas[0]
    assert aresta.tipo is TipoAresta.CITA
    assert aresta.origem.startswith(f"{DOC}#")
    assert aresta.evidencia.regra == "obras"


def test_isbn_digito_verificador() -> None:
    corpo = (
        "## Bibliografia\n\n"
        f"Válido 13: ISBN {ISBN13}. Inválido 13: ISBN 978-85-472-0123-5.\n\n"
        f"Válido 10: ISBN {ISBN10}. Inválido 10: ISBN 0-306-40615-3.\n"
    )

    extracao = RegraObras().extrair(ler(corpo))

    # ISBN-10 vira ISBN-13 (978 + 9 dígitos + novo dígito verificador): a mesma obra, um nó só.
    assert destinos(extracao) == ["obra-isbn-9788547201234", "obra-isbn-9780306406157"]


# --- seções ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "titulo",
    [
        "Referências",
        "REFERÊNCIAS",
        "Referencias",
        "Bibliografia",
        "Obras Citadas",
        "Obras citadas:",
    ],
)
def test_titulos_de_secao_aceitos(titulo: str) -> None:
    extracao = RegraObras().extrair(ler(f"## {titulo}\n\nVeja ISBN {ISBN13}.\n"))

    assert destinos(extracao) == ["obra-isbn-9788547201234"]


def test_subsecao_herda_a_secao_de_referencias() -> None:
    extracao = RegraObras().extrair(ler(f"## Referências\n\n### Livros\n\nISBN {ISBN13}.\n"))

    assert destinos(extracao) == ["obra-isbn-9788547201234"]


def test_secao_irma_nao_herda() -> None:
    corpo = f"## Referências\n\nx\n\n## Notas\n\nISBN {ISBN13}.\n"

    assert RegraObras().extrair(ler(corpo)).arestas == ()


def test_isbn_sem_secao_e_ignorado() -> None:
    assert RegraObras().extrair(ler(f"ISBN {ISBN13}\n")).arestas == ()


# --- formatos de ISBN --------------------------------------------------------------------------


@pytest.mark.parametrize(
    "texto",
    [
        f"ISBN {ISBN13}",
        "ISBN 9788547201234",
        "ISBN: 978-85-472-0123-4",
        "ISBN-13: 978-85-472-0123-4",
    ],
)
def test_formas_do_isbn_13(texto: str) -> None:
    extracao = RegraObras().extrair(ler(f"## Referências\n\n{texto}.\n"))

    assert destinos(extracao) == ["obra-isbn-9788547201234"]
    nota = ler(f"## Referências\n\n{texto}.\n")
    trecho = next(t for t in nota.trechos if "ISBN" in t.texto)
    aresta = extracao.arestas[0]
    assert trecho.texto[aresta.evidencia.inicio : aresta.evidencia.fim] == texto


def test_isbn_10_com_x_no_final() -> None:
    extracao = RegraObras().extrair(ler("## Referências\n\nISBN 0-8044-2957-X.\n"))

    assert destinos(extracao) == ["obra-isbn-9780804429573"]


def test_isbn_colado_em_mais_digitos_nao_vale() -> None:
    extracao = RegraObras().extrair(
        ler("## Referências\n\nISBN 978-85-472-0123-45 e ISBN 12345.\n")
    )

    assert extracao.arestas == ()


def test_palavra_terminada_em_isbn_nao_vale() -> None:
    extracao = RegraObras().extrair(ler(f"## Referências\n\nXISBN {ISBN13}.\n"))

    assert extracao.arestas == ()


def test_isbn_10_seguido_de_ano_continua_valendo() -> None:
    extracao = RegraObras().extrair(ler(f"## Referências\n\nISBN {ISBN10} 2020.\n"))

    assert destinos(extracao) == ["obra-isbn-9780306406157"]


# --- nós e arestas -----------------------------------------------------------------------------


def test_no_da_obra_e_compartilhado() -> None:
    extracao = RegraObras().extrair(ler(f"## Referências\n\nISBN {ISBN13}.\n"))

    (no,) = extracao.nos
    assert no.id == "obra-isbn-9788547201234"
    assert no.tipo is TipoNo.OBRA
    assert no.arquivo is None
    assert no.ancora is None
    assert no.atributos == {"isbn": "9788547201234"}
    assert "ISBN" in no.titulo


def test_isbn_repetido_gera_um_no_e_uma_ocorrencia_por_aparicao() -> None:
    corpo = (
        f"## Referências\n\nISBN {ISBN13}.\n\nOutra vez: ISBN {ISBN13}.\n\nIsso ISBN {ISBN10}.\n"
    )

    extracao = RegraObras().extrair(ler(corpo))

    assert len(extracao.arestas) == 3
    assert [n.id for n in extracao.nos] == ["obra-isbn-9788547201234", "obra-isbn-9780306406157"]
    assert len({(a.origem, a.evidencia.inicio) for a in extracao.arestas}) == 3


def test_evidencia_completa() -> None:
    nota = ler(f"## Referências\n\nDINIZ. ISBN {ISBN13}.\n")

    aresta = RegraObras().extrair(nota).arestas[0]

    trecho = next(t for t in nota.trechos if "ISBN" in t.texto)
    assert aresta.origem == f"{DOC}#{trecho.ancora}" or aresta.origem.endswith(trecho.ancora)
    assert aresta.evidencia.arquivo == "nota.md"
    assert aresta.evidencia.trecho == aresta.origem
    assert aresta.evidencia.regra_versao == 1
    assert aresta.evidencia.prometeu_versao == prometeu.__version__
    assert trecho.texto[aresta.evidencia.inicio : aresta.evidencia.fim] == f"ISBN {ISBN13}"


# --- exemplar_de (Q3) --------------------------------------------------------------------------


def cabecalho_com_isbn(isbn: str) -> str:
    return CAB.replace(
        "titulo: Manual de teste\n",
        "titulo: Manual de teste\norigem:\n  arquivo: livro.epub\n  formato: epub\n"
        f'  isbn: "{isbn}"\n',
    )


def test_exemplar_de_vem_do_isbn_do_documento() -> None:
    nota = ler("Corpo sem referências.\n", cabecalho_com_isbn(ISBN13))

    extracao = RegraObras().extrair(nota)

    assert destinos(extracao) == ["obra-isbn-9788547201234"]
    aresta = extracao.arestas[0]
    assert aresta.tipo is TipoAresta.EXEMPLAR_DE
    assert aresta.origem == DOC
    assert aresta.evidencia.trecho == f"{DOC}#@isbn"
    assert (aresta.evidencia.inicio, aresta.evidencia.fim) == (0, len(ISBN13))
    assert [n.id for n in extracao.nos] == ["obra-isbn-9788547201234"]


def test_exemplar_de_e_cita_compartilham_o_no() -> None:
    nota = ler(f"## Referências\n\nISBN {ISBN13}.\n", cabecalho_com_isbn(ISBN13))

    extracao = RegraObras().extrair(nota)

    assert sorted(a.tipo.value for a in extracao.arestas) == ["cita", "exemplar_de"]
    assert len(extracao.nos) == 1


def test_sem_isbn_do_documento_nao_ha_exemplar_de() -> None:
    nota = ler(f"## Referências\n\nISBN {ISBN13}.\n")

    assert all(a.tipo is TipoAresta.CITA for a in RegraObras().extrair(nota).arestas)


def test_isbn_invalido_do_documento_nao_gera_exemplar_de() -> None:
    nota = ler("Corpo.\n", cabecalho_com_isbn("978-85-472-0123-5"))

    assert RegraObras().extrair(nota).arestas == ()


# --- contrato ----------------------------------------------------------------------------------


def test_identidade_e_ordem_deterministica() -> None:
    regra = RegraObras()
    nota = ler(f"## Referências\n\nISBN {ISBN10}.\n\nISBN {ISBN13}.\n")

    assert (regra.nome, regra.versao) == ("obras", 1)
    assert regra.extrair(nota) == regra.extrair(nota)


def test_teto_de_ocorrencias_vira_aviso() -> None:
    corpo = "## Referências\n\n" + "".join(f"ISBN {ISBN13}.\n\n" for _ in range(5))

    extracao = RegraObras(LimitesIndice(max_ocorrencias=2)).extrair(ler(corpo))

    assert len(extracao.arestas) == 2
    (aviso,) = extracao.diagnosticos
    assert aviso.code == "INDEX_LIMIT"
    assert aviso.severity is Severity.WARNING
    assert aviso.count == 3
    assert "ISBN" not in aviso.message


def test_expressao_linear_com_entrada_hostil() -> None:
    corpo = "## Referências\n\n" + "ISBN " * 20000 + "978-85-1234567-8\n\n" + "9-" * 20000 + "\n"
    nota = ler(corpo, limites=LimitesIndice(max_nota_bytes=2_000_000))

    inicio = time.monotonic()
    RegraObras().extrair(nota)

    assert time.monotonic() - inicio < 2.0
