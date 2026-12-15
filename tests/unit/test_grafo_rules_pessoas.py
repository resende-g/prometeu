"""Regra de pessoas (G8): ``autor_de`` do frontmatter e das referências; sem fusão de homônimos.

Só Markdown sintético escrito aqui; nenhuma fixture do corpus anotada.
"""

import hashlib

import pytest

from prometeu.document.contracts import Severity
from prometeu.graph.modelo import LimitesIndice, NotaLida, TipoAresta, TipoNo
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras._base import Extracao
from prometeu.graph.regras.pessoas import RegraPessoas

DOC = "doc-3f2a1c9e"
OUTRO = "doc-aaaaaaaa"
CANARIO = "CANARIOSECRETO"


def cab(autores: str, doc: str = DOC) -> str:
    return f"---\nprometeu: 1\ntipo: documento\nid: {doc}\ntitulo: Teste\nautores: {autores}\n---\n"


def ler(texto: str, caminho: str = "nota.md", limites: LimitesIndice | None = None) -> NotaLida:
    return LeitorMarkdown().ler(caminho, texto.encode("utf-8"), limites or LimitesIndice())


def pessoas(texto: str) -> Extracao:
    return RegraPessoas().extrair(ler(texto))


def ids_das_pessoas(extracao: Extracao) -> list[str]:
    return [no.id for no in extracao.nos if no.tipo is TipoNo.PESSOA]


def id_esperado(slug: str, doc: str, chave: str) -> str:
    resumo = hashlib.sha256(f"{doc}\n{chave}".encode()).hexdigest()[:8]
    return f"pessoa-{slug}-{resumo}"


# --- teste que falha primeiro (plano G8, decisão Q2) -----------------------------------------


def test_sem_fusao_homonimos() -> None:
    """Dois documentos com "Maria Souza" e sem obra/ISBN em comum: duas pessoas."""
    um = pessoas(cab('["Maria Souza"]', DOC) + "Texto.\n")
    dois = pessoas(cab('["Maria Souza"]', OUTRO) + "Outro texto.\n")

    (id_um,) = ids_das_pessoas(um)
    (id_dois,) = ids_das_pessoas(dois)

    assert id_um != id_dois
    assert id_um.startswith("pessoa-maria-souza-") and id_dois.startswith("pessoa-maria-souza-")
    assert um.arestas[0].destino == DOC and dois.arestas[0].destino == OUTRO


def test_abreviado_nao_funde_com_o_nome_completo() -> None:
    extracao = pessoas(cab('["Maria Souza", "M. Souza"]') + "Texto.\n")

    ids = ids_das_pessoas(extracao)

    assert len(ids) == len(set(ids)) == 2
    assert {no.titulo for no in extracao.nos} == {"Maria Souza", "M. Souza"}


def test_o_id_da_pessoa_leva_o_documento_e_e_estavel() -> None:
    """Id = ``pessoa-<slug>-<8 hex de documento + chave>``: reproduzível, sem estado."""
    extracao = pessoas(cab('["Maria Souza"]') + "Texto.\n")

    assert ids_das_pessoas(extracao) == [id_esperado("maria-souza", DOC, "maria souza")]
    assert pessoas(cab('["Maria Souza"]') + "Texto.\n") == extracao


def test_mesmo_nome_no_mesmo_documento_e_uma_pessoa() -> None:
    # caixa, acento decomposto e "Sobrenome, Nome" são o mesmo nome dentro do documento
    extracao = pessoas(cab('["Maria Souza", "MARIA SOUZA", "Souza, Maria"]') + "Texto.\n")

    assert len(ids_das_pessoas(extracao)) == 1
    assert len(extracao.arestas) == 1  # a mesma aresta idêntica conta uma vez


def test_nos_de_pessoa_sao_entidades_compartilhadas_com_chave_para_fusao_futura() -> None:
    (no,) = pessoas(cab('["José da Silva"]') + "Texto.\n").nos

    assert (no.tipo, no.titulo, no.arquivo, no.ancora) == (
        TipoNo.PESSOA,
        "José da Silva",
        None,
        None,
    )
    assert no.id.startswith("pessoa-jose-da-silva-")
    # a chave normalizada e o documento ficam nos atributos: G10/G11 podem agrupar por obra
    # em comum sem mudar o id
    assert dict(no.atributos) == {"chave": "jose da silva", "documento": DOC}


# --- autores do frontmatter ------------------------------------------------------------------


def test_autor_do_frontmatter_vira_autor_de_documento() -> None:
    nota = ler(cab('["Maria Souza", "João da Silva"]') + "Texto.\n")

    extracao = RegraPessoas().extrair(nota)

    assert [(a.destino, a.tipo) for a in extracao.arestas] == [(DOC, TipoAresta.AUTOR_DE)] * 2
    assert [a.origem for a in extracao.arestas] == ids_das_pessoas(extracao)
    assert [n.titulo for n in extracao.nos] == ["Maria Souza", "João da Silva"]


def test_evidencia_do_autor_aponta_para_o_pseudotrecho_de_autores() -> None:
    nota = ler(cab('["Maria Souza", "João da Silva"]') + "Texto.\n")

    primeira, segunda = RegraPessoas().extrair(nota).arestas

    juntos = "Maria Souza\nJoão da Silva"
    for aresta, nome in ((primeira, "Maria Souza"), (segunda, "João da Silva")):
        ev = aresta.evidencia
        assert ev.trecho == f"{DOC}#@autores"
        assert juntos[ev.inicio : ev.fim] == nome
        assert (ev.regra, ev.regra_versao, ev.arquivo) == ("pessoas", 1, "nota.md")
        assert ev.prometeu_versao


def test_autores_como_texto_simples_e_ponto_e_virgula() -> None:
    extracao = pessoas(cab('"Maria Souza; João da Silva"') + "Texto.\n")

    assert [n.titulo for n in extracao.nos] == ["Maria Souza", "João da Silva"]


@pytest.mark.parametrize(
    "autor",
    [
        "[[congresso-nacional]]",  # link para nota, não nome
        "Maria",  # um nome só: sem sobrenome não há evidência
        "Microsoft Word",  # ferramenta, não pessoa
        "Presidência da República",  # órgão
        "Maria Souza e João Lima",  # duas pessoas numa entrada ambígua
        "Maria Souza, João Lima",  # ambígua: não é "Sobrenome, Nome"
        "Maria Souza et al.",
        "Maria Souza & João Lima",
        "maria.souza@exemplo.com",
        "Maria 2 Souza",
        "",
    ],
)
def test_entradas_que_nao_sao_um_nome_de_pessoa_nao_ligam(autor: str) -> None:
    extracao = pessoas(cab(f'["{autor}"]') + "Texto.\n")

    assert extracao == Extracao((), (), ())


def test_nota_do_usuario_nao_tem_autores() -> None:
    nota = ler("---\ntags: [a]\nautores: [Maria Souza]\n---\n# T\n\nTexto.\n")

    assert RegraPessoas().extrair(nota) == Extracao((), (), ())


def test_nota_sem_autores() -> None:
    assert pessoas(cab("[]") + "Texto.\n") == Extracao((), (), ())


# --- referências ----------------------------------------------------------------------------

REF = (
    "# Doc\n\n## Referências\n\n"
    "- SOUZA, Maria Helena. Direito Civil. São Paulo: X, 2020. ISBN 978-85-472-0123-4.\n"
)


def test_referencia_com_isbn_valido_liga_pessoa_a_obra() -> None:
    nota = ler(cab("[]") + REF)

    extracao = RegraPessoas().extrair(nota)

    (aresta,) = extracao.arestas
    assert (aresta.destino, aresta.tipo) == ("obra-isbn-9788547201234", TipoAresta.AUTOR_DE)
    (no,) = extracao.nos
    assert (no.id, no.titulo) == (aresta.origem, "Maria Helena Souza")
    assert no.id == id_esperado("maria-helena-souza", DOC, "maria helena souza")
    trecho = next(t for t in nota.trechos if "SOUZA" in t.texto)
    ev = aresta.evidencia
    assert ev.trecho == f"{DOC}#{trecho.ancora}"
    assert trecho.texto[ev.inicio : ev.fim] == "SOUZA, Maria Helena"


def test_isbn_10_vira_o_id_isbn_13() -> None:
    texto = REF.replace("978-85-472-0123-4", "0-306-40615-2")

    (aresta,) = pessoas(cab("[]") + texto).arestas

    assert aresta.destino == "obra-isbn-9780306406157"


def test_referencia_com_isbn_invalido_nao_liga() -> None:
    texto = REF.replace("978-85-472-0123-4", "978-85-472-0123-5")

    assert pessoas(cab("[]") + texto) == Extracao((), (), ())


def test_referencia_sem_isbn_nao_liga() -> None:
    texto = REF.replace(" ISBN 978-85-472-0123-4.", "")

    assert pessoas(cab("[]") + texto) == Extracao((), (), ())


def test_referencia_fora_de_secao_de_referencias_nao_liga() -> None:
    texto = REF.replace("## Referências", "## Introdução")

    assert pessoas(cab("[]") + texto) == Extracao((), (), ())


def test_subsecao_de_referencias_conta() -> None:
    texto = REF.replace("## Referências", "## Bibliografia\n\n### Doutrina")

    assert len(pessoas(cab("[]") + texto).arestas) == 1


def test_varios_autores_na_referencia_e_iniciais() -> None:
    texto = (
        "# Doc\n\n## Obras Citadas\n\n"
        "- LIMA, João; SOUZA, M. A. Obra Conjunta. 2019. ISBN 978-0-306-40615-7.\n"
    )

    extracao = pessoas(cab("[]") + texto)

    assert [n.titulo for n in extracao.nos] == ["João Lima", "M. A. Souza"]
    assert {a.destino for a in extracao.arestas} == {"obra-isbn-9780306406157"}
    assert len(extracao.arestas) == 2


def test_texto_sem_padrao_de_autor_nao_liga_mesmo_com_isbn() -> None:
    texto = "# Doc\n\n## Referências\n\nver a obra citada (ISBN 978-85-472-0123-4).\n"

    assert pessoas(cab("[]") + texto) == Extracao((), (), ())


def test_autor_do_frontmatter_e_da_referencia_no_mesmo_documento_e_a_mesma_pessoa() -> None:
    texto = cab('["Maria Helena Souza"]') + REF

    extracao = pessoas(texto)

    assert len(ids_das_pessoas(extracao)) == 1
    assert {a.destino for a in extracao.arestas} == {DOC, "obra-isbn-9788547201234"}


def test_mesma_pessoa_em_duas_obras_gera_duas_arestas_e_um_no_p1() -> None:
    texto = REF + "- SOUZA, Maria Helena. Outra. 2021. ISBN 978-0-306-40615-7.\n"

    extracao = pessoas(cab("[]") + texto)

    assert len(ids_das_pessoas(extracao)) == 1
    assert len(extracao.arestas) == 2  # ocorrências; a agregação em sinapse é do indexador


# --- limites, ordem e segurança -----------------------------------------------------------------


def test_ordem_e_deterministica() -> None:
    texto = cab('["Zélia Lima", "Ana Souza"]') + REF

    primeira = pessoas(texto)

    assert pessoas(texto) == primeira
    assert [n.titulo for n in primeira.nos] == ["Zélia Lima", "Ana Souza", "Maria Helena Souza"]


def test_teto_de_ocorrencias_avisa_index_limit() -> None:
    nomes = ", ".join(f'"Nome{chr(97 + i)} Sobre{chr(97 + i)}"' for i in range(6))
    nota = ler(cab(f"[{nomes}]") + "Texto.\n", limites=LimitesIndice(max_ocorrencias=4))

    extracao = RegraPessoas(LimitesIndice(max_ocorrencias=4)).extrair(nota)

    assert len(extracao.arestas) == 4 and len(extracao.nos) == 4
    (aviso,) = extracao.diagnosticos
    assert (aviso.code, aviso.severity, aviso.count) == ("INDEX_LIMIT", Severity.WARNING, 2)


def test_diagnostico_nunca_leva_texto_da_nota() -> None:
    nomes = ", ".join(f'"{CANARIO}{chr(97 + i)} Sobre{chr(97 + i)}"' for i in range(6))
    extracao = RegraPessoas(LimitesIndice(max_ocorrencias=2)).extrair(
        ler(cab(f"[{nomes}]") + "Texto.\n")
    )

    assert extracao.diagnosticos
    assert CANARIO not in "".join(d.message for d in extracao.diagnosticos)


def test_nome_e_versao_da_regra() -> None:
    regra = RegraPessoas()

    assert (regra.nome, regra.versao) == ("pessoas", 1)


def test_titulo_do_no_respeita_max_titulo() -> None:
    longo = "Maria " + "Souza" * 28
    nota = ler(cab(f'["{longo}"]') + "Texto.\n")

    extracao = RegraPessoas(LimitesIndice(max_titulo=20)).extrair(nota)

    assert extracao.nos and all(len(no.titulo) <= 20 for no in extracao.nos)


def test_entrada_patologica_termina_rapido() -> None:
    texto = "# D\n\n## Referências\n\n" + "SOUZA, " * 20000 + "\n\n" + "A, " * 20000 + "\n"

    extracao = pessoas(cab("[]") + texto)

    assert extracao.arestas == ()
