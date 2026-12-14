"""Parser de nota Markdown (G2): bytes → ``NotaLida``, sem abrir arquivo e sem resolver nada.

Só Markdown sintético escrito aqui. A cada comportamento da tarefa corresponde ao menos um teste.
"""

import dataclasses
import hashlib
import random
import subprocess
import sys
import textwrap
import time
import unicodedata

import pytest

from prometeu.document.contracts import ExtractionError, Severity
from prometeu.graph.modelo import LimitesIndice, Link, NotaLida, Origem, Secao, Trecho
from prometeu.graph.parser import LeitorMarkdown, LeitorNota
from prometeu.markdown.exporter import SENTINEL, escape_text

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: LGPD comentada\n---\n"
CANARIO = "CANARIO_SECRETO_G2"


def ler(texto: str, caminho: str = "nota.md", limites: LimitesIndice | None = None) -> NotaLida:
    return LeitorMarkdown().ler(caminho, texto.encode("utf-8"), limites or LimitesIndice())


def textos(nota: NotaLida) -> list[str]:
    return [trecho.texto for trecho in nota.trechos]


def codigo_do_erro(texto: str | bytes, limites: LimitesIndice | None = None) -> str:
    dados = texto if isinstance(texto, bytes) else texto.encode("utf-8")
    with pytest.raises(ExtractionError) as erro:
        LeitorMarkdown().ler("nota.md", dados, limites or LimitesIndice())
    return erro.value.code


# --- testes que falham primeiro (plano G2) -----------------------------------------------


def test_parser_extrai_trechos_com_posicao() -> None:
    corpo = (
        "\n# LGPD comentada\n\n## Bases legais\n\n"
        "O tratamento exige [[Lei 13.709|LGPD]] e base legal. ^p-0001\n\n"
        "- item um ^i-0001\n- item dois ^i-0002\n\n"
        "| Base | Artigo |\n| --- | --- |\n| Consentimento | art. 7º, I |\n\n^t-0001\n\n"
        f"{SENTINEL}\n## Notas\n\nminha anotação\n"
    )

    nota = ler(CAB + corpo)

    assert nota.trechos == (
        Trecho("b-0001", "titulo", "LGPD comentada", "s-0001", 8),
        Trecho("b-0002", "titulo", "Bases legais", "s-0002", 10),
        Trecho("p-0001", "paragrafo", "O tratamento exige LGPD e base legal.", "s-0002", 12),
        Trecho("i-0001", "item", "item um", "s-0002", 14),
        Trecho("i-0002", "item", "item dois", "s-0002", 15),
        Trecho("t-0001", "tabela", "Base\tArtigo\nConsentimento\tart. 7º, I", "s-0002", 17),
        Trecho("b-0003", "titulo", "Notas", "s-0003", 24),
        Trecho("b-0004", "paragrafo", "minha anotação", "s-0003", 26),
    )
    paragrafo = nota.trechos[2]
    inicio = paragrafo.texto.index("LGPD")
    assert nota.links == (Link("Lei 13.709", None, "p-0001", inicio, inicio + 4, "wikilink"),)
    assert paragrafo.texto[nota.links[0].inicio : nota.links[0].fim] == "LGPD"


def test_parser_valida_limites() -> None:
    cinco = CAB + "\n\n".join(f"Parágrafo {i}." for i in range(5)) + "\n"
    ler(cinco, limites=LimitesIndice(max_trechos=5))  # no limite: passa

    assert codigo_do_erro(cinco, LimitesIndice(max_trechos=4)) == "INDEX_LIMIT"
    assert codigo_do_erro("x" * 11, LimitesIndice(max_nota_bytes=10)) == "INDEX_LIMIT"
    ler("x" * 10, limites=LimitesIndice(max_nota_bytes=10))  # exatamente no limite: passa
    muitos = CAB + " ".join(f"[[a{i}]]" for i in range(10))
    nota = ler(muitos, limites=LimitesIndice(max_links=3))
    assert [link.alvo for link in nota.links] == ["a0", "a1", "a2"]
    [aviso] = nota.diagnosticos
    assert (aviso.code, aviso.severity, aviso.count) == ("INDEX_LIMIT", Severity.WARNING, 7)
    for link in nota.links:  # `NotaLida` exige 0 <= inicio < fim <= len(texto)
        assert 0 <= link.inicio < link.fim <= len(nota.trechos[0].texto)


# --- 1. bytes, UTF-8, BOM, CRLF ----------------------------------------------------------


def test_leitor_satisfaz_o_protocol_leitor_nota() -> None:
    assert isinstance(LeitorMarkdown(), LeitorNota)


def test_parser_nunca_abre_arquivo(monkeypatch: pytest.MonkeyPatch, tmp_path: object) -> None:
    import builtins
    import io
    import os
    import pathlib

    def proibido(*_: object, **__: object) -> None:
        raise AssertionError("o parser não pode abrir arquivo")

    for objeto, nome in (
        (builtins, "open"),
        (io, "open"),
        (os, "open"),
        (pathlib.Path, "open"),
        (pathlib.Path, "read_bytes"),
        (pathlib.Path, "read_text"),
    ):
        monkeypatch.setattr(objeto, nome, proibido)

    nota = ler(CAB + "Texto.\n", caminho="nao/existe/nota.md")

    assert textos(nota) == ["Texto."]


def test_utf8_invalido_pula_a_nota_sem_citar_o_conteudo() -> None:
    assert codigo_do_erro(b"# T\n\xff\xfe\xfa texto\n") == "INDEX_NOTE_SKIPPED"


def test_byte_nulo_pula_a_nota() -> None:
    assert codigo_do_erro("# T\n\x00binario\n") == "INDEX_NOTE_SKIPPED"


def test_bom_e_removido_e_o_frontmatter_ainda_e_reconhecido() -> None:
    nota = ler("\ufeff" + CAB + "Texto.\n")

    assert nota.origem is Origem.PROMETEU
    assert nota.trechos == (Trecho("b-0001", "paragrafo", "Texto.", None, 7),)


def test_crlf_e_cr_isolado_equivalem_a_lf() -> None:
    lf = CAB + "\n# Título\n\nPrimeira linha\nsegunda linha [[a]]\n\n- item\n"
    crlf = lf.replace("\n", "\r\n")
    cr = lf.replace("\n", "\r")

    base = ler(lf)
    assert dataclasses.replace(ler(crlf), sha256=base.sha256) == base
    assert dataclasses.replace(ler(cr), sha256=base.sha256) == base
    assert ler(crlf).sha256 == hashlib.sha256(crlf.encode()).hexdigest() != base.sha256


def test_sha256_e_dos_bytes_lidos() -> None:
    dados = (CAB + "Texto.\n").encode()

    assert (
        LeitorMarkdown().ler("n.md", dados, LimitesIndice()).sha256
        == hashlib.sha256(dados).hexdigest()
    )


def test_frontmatter_ilegivel_pula_a_nota() -> None:
    assert codigo_do_erro("---\nprometeu: 1\nid: [\n---\nTexto\n") == "INDEX_NOTE_SKIPPED"
    assert codigo_do_erro("---\ntitulo: sem fechamento\nTexto\n") == "INDEX_NOTE_SKIPPED"


def test_frontmatter_hostil_nao_trava_nem_e_lido_por_inteiro() -> None:
    inicio = time.monotonic()
    espacos = "---\na" + " " * 200_000 + "x\n---\nTexto\n"
    grande = "---\n" + "a: b\n" * 20_000 + "---\nTexto\n"

    assert codigo_do_erro(espacos) == "INDEX_NOTE_SKIPPED"
    assert codigo_do_erro(grande) == "INDEX_NOTE_SKIPPED"
    assert time.monotonic() - inicio < 1.0


def test_linha_em_branco_depois_do_frontmatter_conta_para_a_linha_do_trecho() -> None:
    nota = ler("---\ntitulo: x\n---\n\n\nTexto.\n")

    assert nota.trechos[0].linha == 6


# --- 2. origem, id, título, frontmatter, tags --------------------------------------------


def test_origem_prometeu_exige_versao_1_tipo_documento_e_id_valido() -> None:
    assert ler(CAB + "x\n").origem is Origem.PROMETEU
    assert ler(CAB + "x\n").id == "doc-3f2a1c9e"
    for cabecalho in (
        "---\nprometeu: 2\ntipo: documento\nid: doc-3f2a1c9e\n---\n",
        "---\nprometeu: true\ntipo: documento\nid: doc-3f2a1c9e\n---\n",
        "---\nprometeu: 1\ntipo: nota\nid: doc-3f2a1c9e\n---\n",
        "---\nprometeu: 1\ntipo: documento\nid: doc-ZZ\n---\n",
        "---\nprometeu: 1\ntipo: documento\n---\n",
        "---\ntipo: documento\nid: doc-3f2a1c9e\n---\n",
    ):
        assert ler(cabecalho + "x\n").origem is Origem.USUARIO, cabecalho


def test_origem_entidade_para_nota_de_entidade_gerada() -> None:
    cabecalho = (
        "---\nprometeu: 1\ntipo: norma\nid: norma-lei-13709-2018-art-7\n"
        'parte_de: "[[lei-13709-2018]]"\n---\n'
    )

    nota = ler(cabecalho + "# Lei\n")

    assert (nota.origem, nota.id) == (Origem.ENTIDADE, "norma-lei-13709-2018-art-7")
    outra = "---\nprometeu: 1\ntipo: norma\nid: pessoa-ana\n---\n"  # prefixo diferente do tipo
    assert ler(outra).origem is Origem.USUARIO


def test_nota_do_usuario_tem_id_pelo_caminho_e_titulo_pelo_nome_do_arquivo() -> None:
    caminho = "Pasta/Minha Nota ção.md"
    nota = ler("Texto.\n", caminho=caminho)

    esperado = hashlib.sha256(unicodedata.normalize("NFC", caminho).encode()).hexdigest()[:16]
    assert (nota.origem, nota.id, nota.titulo) == (
        Origem.USUARIO,
        f"nota-{esperado}",
        "Minha Nota ção",
    )
    assert nota.frontmatter == {}


def test_id_do_usuario_usa_o_caminho_em_nfc() -> None:
    nfd = unicodedata.normalize("NFD", "ação.md")
    nfc = unicodedata.normalize("NFC", "ação.md")

    assert ler("x\n", caminho=nfd).id == ler("x\n", caminho=nfc).id


def test_titulo_da_nota_gerada_vem_do_frontmatter_e_cai_no_primeiro_h1() -> None:
    assert ler(CAB + "x\n").titulo == "LGPD comentada"
    sem_titulo = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\n---\n\n## Dois\n\n# Um\n"
    assert ler(sem_titulo).titulo == "Um"
    assert (
        ler("---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\n---\nx\n", "a/b.md").titulo == "b"
    )


def test_frontmatter_da_nota_gerada_guarda_as_chaves_validadas() -> None:
    nota = ler(CAB + "x\n")

    assert nota.frontmatter["id"] == "doc-3f2a1c9e"
    assert nota.frontmatter["prometeu"] == 1
    assert nota.frontmatter["titulo"] == "LGPD comentada"


def test_tags_vem_so_do_frontmatter() -> None:
    em_linha = "---\ntags: [lgpd, privacidade]\n---\nTexto #nao-e-tag\n"
    em_bloco = "---\ntags:\n  - lgpd\n  - privacidade\n---\nx\n"
    escalar = "---\ntags: lgpd\n---\nx\n"

    assert ler(em_linha).tags == ("lgpd", "privacidade")
    assert ler(em_bloco).tags == ("lgpd", "privacidade")
    assert ler(escalar).tags == ("lgpd",)
    assert ler("x #tag\n").tags == ()


def test_tags_sao_normalizadas_sem_repeticao_e_o_ilegivel_vira_vazio() -> None:
    assert ler('---\ntags: ["#lgpd", lgpd, " ", dados/pessoais]\n---\nx\n').tags == (
        "lgpd",
        "dados/pessoais",
    )
    assert ler("---\ntags: 5\n---\nx\n").tags == ()


def test_tags_acima_do_teto_ficam_nos_primeiros_com_aviso() -> None:
    nota = ler("---\ntags: [a, b, c, d, e]\n---\nx\n", limites=LimitesIndice(max_links=3))

    assert nota.tags == ("a", "b", "c")
    [aviso] = nota.diagnosticos
    assert (aviso.code, aviso.count) == ("INDEX_LIMIT", 2)


def test_titulo_maior_que_o_limite_e_cortado_com_reticencias() -> None:
    limites = LimitesIndice(max_titulo=10)
    cabecalho = f"---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: {'A' * 50}\n---\n"

    nota = ler(cabecalho + "# " + "B" * 50 + "\n", limites=limites)

    assert nota.titulo == "A" * 9 + "…"
    assert nota.secoes[0].titulo == "B" * 9 + "…"
    assert nota.trechos[0].texto == "B" * 50  # o trecho segue inteiro
    assert ler(cabecalho.replace("A" * 50, "A" * 10) + "x\n", limites=limites).titulo == "A" * 10


# --- 3. trechos: âncoras, sentinela, nota de entidade, texto plano -----------------------


def test_ancoras_p_t_i_valem_so_na_parte_gerada_da_nota_do_prometeu() -> None:
    corpo = f"\nGerado. ^p-0001\n\n{SENTINEL}\nDo usuário. ^p-0002\n\n- usuário ^i-0001\n"

    nota = ler(CAB + corpo)

    assert [(t.ancora, t.texto) for t in nota.trechos] == [
        ("p-0001", "Gerado."),
        ("b-0001", "Do usuário."),
        ("b-0002", "usuário"),
    ]


def test_nota_do_usuario_nao_tem_ancora_propria() -> None:
    nota = ler("Primeiro ^p-0001\n\nSegundo ^i-0001\n\n^t-0001\n")

    assert [(t.ancora, t.texto) for t in nota.trechos] == [
        ("b-0001", "Primeiro"),
        ("b-0002", "Segundo"),
    ]


def test_ancora_de_tipo_errado_na_parte_gerada_vira_sintetica() -> None:
    nota = ler(CAB + "Parágrafo ^i-0001\n\n- item ^p-0001\n")

    assert [t.ancora for t in nota.trechos] == ["b-0001", "b-0002"]


def test_ancora_repetida_na_parte_gerada_pula_a_nota() -> None:
    assert codigo_do_erro(CAB + "Um ^p-0001\n\nDois ^p-0001\n") == "INDEX_NOTE_SKIPPED"
    assert codigo_do_erro(CAB + "- a ^i-0001\n- b ^i-0001\n") == "INDEX_NOTE_SKIPPED"
    assert codigo_do_erro(CAB + "| a |\n\n^t-0001\n\n| b |\n\n^t-0001\n") == "INDEX_NOTE_SKIPPED"


def test_ancora_repetida_so_na_secao_do_usuario_nao_e_problema() -> None:
    nota = ler(CAB + f"Um ^p-0001\n\n{SENTINEL}\nx ^p-0001\n\ny ^p-0001\n")

    assert [t.ancora for t in nota.trechos] == ["p-0001", "b-0001", "b-0002"]


def test_corpo_depois_da_sentinela_vira_b_nnnn_na_ordem_dos_blocos() -> None:
    nota = ler(CAB + f"\nGerado. ^p-0001\n\n{SENTINEL}\n## Notas\n\nUm.\n\nDois.\n")

    assert [t.ancora for t in nota.trechos] == ["p-0001", "b-0001", "b-0002", "b-0003"]


def test_nota_gerada_sem_sentinela_indexa_o_corpo_inteiro() -> None:
    assert [t.ancora for t in ler(CAB + "Um ^p-0001\n\nDois\n").trechos] == ["p-0001", "b-0001"]


def test_so_a_primeira_sentinela_separa_e_as_outras_nao_sao_texto() -> None:
    nota = ler(CAB + f"Gerado ^p-0001\n\n{SENTINEL}\nA\n\n{SENTINEL}\n\nB\n")

    assert textos(nota) == ["Gerado", "A", "B"]


def test_nota_de_entidade_so_indexa_a_secao_do_usuario() -> None:
    cabecalho = "---\nprometeu: 1\ntipo: norma\nid: norma-lei-13709-2018-art-7\n---\n"
    corpo = (
        "\n# Lei 13.709/2018, art. 7º\n\n## Citado em\n\n"
        '- [[lgpd-comentada-3f2a1c#^p-0001]] — "O tratamento…"\n\n'
        f"{SENTINEL}\n## Notas\n\nMinha nota sobre [[outra]].\n"
    )

    nota = ler(cabecalho + corpo)

    assert nota.origem is Origem.ENTIDADE
    assert textos(nota) == ["Notas", "Minha nota sobre outra."]
    assert [s.titulo for s in nota.secoes] == ["Notas"]
    assert [link.alvo for link in nota.links] == ["outra"]


def test_nota_de_entidade_sem_sentinela_nao_tem_trechos() -> None:
    cabecalho = "---\nprometeu: 1\ntipo: orgao\nid: orgao-stf\n---\n"

    nota = ler(cabecalho + "# STF\n\n## Citado em\n\n- algo\n")

    assert (nota.trechos, nota.secoes, nota.links) == ((), (), ())


@pytest.mark.parametrize(
    "texto",
    [
        "Lei 13.709/2018, art. 7º, inciso I — consentimento.",
        "a*b_c [x](y) <z> | ~~ ^ % = $ # ! & `k` \\ fim",
        "veja http://exemplo.org/a_b e www.exemplo.org ou ana@exemplo.org",
        "1. não é lista; - nem isto; + nem isto; > nem citação",
        "[[não é wikilink]] e ![[nem embed]] e [^1] e <b>nem tag</b>",
        "&amp; &#65; &nbsp;",
    ],
)
def test_texto_plano_desfaz_o_escape_do_exportador(texto: str) -> None:
    # a parte gerada escapa o texto do documento; o texto plano é o texto original
    nota = ler(CAB + "\n" + escape_text(texto, line_start=True) + " ^p-0001\n")

    assert textos(nota) == [texto]
    assert nota.links == ()


def test_texto_plano_sem_enfase_codigo_tags_html_nem_notas() -> None:
    corpo = (
        "**negrito** *itálico* __sublinhado__ ~~riscado~~ ==destaque==\n\n"
        "snake_case_nome e 2 * 3 e a == b\n\n"
        "Veja `[[nao]] e *isto*` aqui\n\n"
        "a <strong>b</strong> c<br>d <em>e</em>\n\n"
        "1 < 2 e 3 > 2\n\n"
        "Texto[^1] com nota.\n\n"
        "A &amp; B &#8212; C &nbsp;&desconhecida;\n\n"
        "Fim \\*literal\\* e \\# e \\\\\n"
    )

    assert textos(ler(corpo)) == [
        "negrito itálico sublinhado riscado destaque",
        "snake_case_nome e 2 * 3 e a == b",
        "Veja [[nao]] e *isto* aqui",
        "a b c d e",
        "1 < 2 e 3 > 2",
        "Texto com nota.",
        "A & B — C  &desconhecida;",
        "Fim *literal* e # e \\",
    ]


def test_bloco_de_codigo_vira_um_trecho_sem_links_e_sem_as_cercas() -> None:
    nota = ler("Antes\n\n```python\nx = [[1]]\n# comentário\n```\n\n~~~\nsem fechar\n")

    assert textos(nota) == ["Antes", "x = [[1]]\n# comentário", "sem fechar"]
    assert nota.links == ()
    assert [t.bloco for t in nota.trechos] == ["paragrafo"] * 3


def test_paragrafo_com_varias_linhas_junta_com_quebra_e_a_linha_e_a_primeira() -> None:
    nota = ler("Um\n   dois  \ntrês\n\nOutro\n")

    assert nota.trechos[0] == Trecho("b-0001", "paragrafo", "Um\ndois\ntrês", None, 1)
    assert nota.trechos[1].linha == 5


def test_listas_itens_aninhados_ordenados_e_tarefas() -> None:
    nota = ler("- a\n  - b\n    - [ ] c\n* d\n+ [x] e\n1. f\n2) g\n10. h\n")

    assert textos(nota) == ["a", "b", "c", "d", "e", "f", "g", "h"]
    assert {t.bloco for t in nota.trechos} == {"item"}


def test_item_continua_nas_linhas_seguintes_ate_o_proximo_bloco() -> None:
    nota = ler("- primeiro\n  continuação\n- segundo\n\nParágrafo\n")

    assert [(t.bloco, t.texto) for t in nota.trechos] == [
        ("item", "primeiro\ncontinuação"),
        ("item", "segundo"),
        ("paragrafo", "Parágrafo"),
    ]


def test_citacao_e_callout_viram_paragrafos_sem_marcadores() -> None:
    nota = ler("> citação\n> continua\n\n> [!note] Título do aviso\n> corpo\n>> fundo\n")

    assert textos(nota) == ["citação\ncontinua", "Título do aviso\ncorpo\nfundo"]


def test_linha_horizontal_e_comentario_de_bloco_id_isolado_nao_sao_trechos() -> None:
    nota = ler("A\n\n---\n\nB\n\n* * *\n\n^abc123\n\nC ^xyz\n")

    assert textos(nota) == ["A", "B", "C"]


def test_tabela_markdown_sem_ancora_e_tabela_html_com_ancora() -> None:
    gfm = "| A | B |\n|---|:-:|\n| 1 | [[x\\|y]] |\n"
    html = (
        '<table>\n<thead>\n<tr><th colspan="2">Cab &#91;1&#93;</th></tr>\n</thead>\n<tbody>\n'
        "<tr><td>a</td><td><strong>b</strong><sup>1</sup></td></tr>\n</tbody>\n</table>\n\n^t-0001\n"
    )

    nota_gfm = ler(gfm)
    nota_html = ler(CAB + "\n" + html)

    assert nota_gfm.trechos == (Trecho("b-0001", "tabela", "A\tB\n1\ty", None, 1),)
    assert (nota_gfm.links[0].alvo, nota_gfm.links[0].forma) == ("x", "wikilink")
    assert nota_html.trechos == (Trecho("t-0001", "tabela", "Cab [1]\na\tb", None, 8),)


def test_embed_isolado_e_nota_de_rodape_viram_trechos_sinteticos() -> None:
    corpo = "\n![[prometeu/anexos/lgpd-3f2a1c9e/img-1.png|figura um]]\n\n[^1]: Nota de rodapé.\n"

    nota = ler(CAB + corpo)

    assert textos(nota) == ["figura um", "Nota de rodapé."]
    assert (nota.links[0].alvo, nota.links[0].forma) == (
        "prometeu/anexos/lgpd-3f2a1c9e/img-1.png",
        "embed",
    )


# --- 4. seções ---------------------------------------------------------------------------


def test_secoes_tem_id_nivel_titulo_e_pai() -> None:
    nota = ler("# A\n\n## B\n\n### C\n\n## D\n\n# E\n\n#### F\n")

    assert nota.secoes == (
        Secao("s-0001", 1, "A", None),
        Secao("s-0002", 2, "B", "s-0001"),
        Secao("s-0003", 3, "C", "s-0002"),
        Secao("s-0004", 2, "D", "s-0001"),
        Secao("s-0005", 1, "E", None),
        Secao("s-0006", 4, "F", "s-0005"),
    )


def test_secao_pula_niveis_e_texto_antes_do_primeiro_titulo_fica_sem_secao() -> None:
    nota = ler("Antes\n\n# A\n\n### C\n\nDepois\n")

    assert nota.secoes[1] == Secao("s-0002", 3, "C", "s-0001")
    assert [t.secao for t in nota.trechos] == [None, "s-0001", "s-0002", "s-0002"]


def test_so_ha_titulo_com_um_a_seis_marcadores_e_espaco() -> None:
    nota = ler("####### sete\n\n#semespaco\n\n## Título ##\n\n##\n\n###### seis\n\n   # recuado\n")

    assert [(s.nivel, s.titulo) for s in nota.secoes] == [
        (2, "Título"),
        (6, "seis"),
        (1, "recuado"),
    ]
    assert textos(nota)[:2] == ["####### sete", "#semespaco"]


def test_titulo_da_secao_e_texto_plano_e_o_titulo_tambem_e_trecho_com_links() -> None:
    nota = ler("# Sobre **a** [[Lei X|lei]] e `código`\n")

    assert nota.secoes[0].titulo == "Sobre a lei e código"
    assert nota.trechos[0].bloco == "titulo"
    assert nota.links[0].trecho == nota.trechos[0].ancora


# --- 5. links ----------------------------------------------------------------------------


def _unico(nota: NotaLida) -> tuple[Link, str]:
    [link] = nota.links
    [trecho] = [t for t in nota.trechos if t.ancora == link.trecho]
    return link, trecho.texto[link.inicio : link.fim]


@pytest.mark.parametrize(
    ("fonte", "alvo", "ancora", "forma", "visivel"),
    [
        ("[[nota]]", "nota", None, "wikilink", "nota"),
        ("[[nota|apelido]]", "nota", None, "wikilink", "apelido"),
        ("[[nota#Seção]]", "nota", "Seção", "wikilink", "nota#Seção"),
        ("[[nota#^abc|veja]]", "nota", "^abc", "wikilink", "veja"),
        ("[[nota#a#b]]", "nota", "a#b", "wikilink", "nota#a#b"),
        ("[[ nota ]]", "nota", None, "wikilink", "nota"),
        ("[[#Seção]]", "", "Seção", "wikilink", "#Seção"),
        ("[[nota|]]", "nota", None, "wikilink", "nota"),
        ("[[../../acima/segredo]]", "../../acima/segredo", None, "wikilink", "../../acima/segredo"),
        ("![[figura.png]]", "figura.png", None, "embed", "figura.png"),
        ("![[figura.png|100]]", "figura.png", None, "embed", "figura.png"),
        ("![[figura.png|100x50]]", "figura.png", None, "embed", "figura.png"),
        ("![[figura.png|legenda]]", "figura.png", None, "embed", "legenda"),
        ("![[nota#Seção]]", "nota", "Seção", "embed", "nota#Seção"),
        ("[texto](outra.md)", "outra.md", None, "markdown", "texto"),
        ("[texto](outra.md#sec)", "outra.md", "sec", "markdown", "texto"),
        ("[texto](<Outra nota.md>)", "Outra nota.md", None, "markdown", "texto"),
        ("[texto](#sec)", "", "sec", "markdown", "texto"),
        ("[**negrito** e _it_](x.md)", "x.md", None, "markdown", "negrito e it"),
        ('[texto](x.md "Título")', "x.md", None, "markdown", "texto"),
        ("[site](https://exemplo.org/a#b)", "https://exemplo.org/a#b", None, "markdown", "site"),
        ("[](x.md)", "x.md", None, "markdown", "x.md"),
        ("![alt](figura.png)", "figura.png", None, "embed", "alt"),
        ("![](figura.png)", "figura.png", None, "embed", "figura.png"),
        ("**[[a]]**", "a", None, "wikilink", "a"),
    ],
)
def test_forma_de_link_alvo_cru_ancora_e_posicao(
    fonte: str, alvo: str, ancora: str | None, forma: str, visivel: str
) -> None:
    nota = ler(f"Antes {fonte} depois\n")

    link, trecho_visivel = _unico(nota)
    assert (link.alvo, link.ancora_alvo, link.forma) == (alvo, ancora, forma)
    assert trecho_visivel == visivel
    assert nota.trechos[0].texto.startswith("Antes ")
    assert nota.trechos[0].texto.endswith(" depois")
    assert link.inicio == len("Antes ")


@pytest.mark.parametrize(
    "fonte",
    [
        "[[]]",
        "[[|so apelido]]",
        "[[a\nb]]",
        "[[a [b]]",
        "[x](",
        "[x]()",
        "[x] (y)",
        "[x][y]",
        "[ref]: http://exemplo.org",
        "http://exemplo.org/a_b?x=1",
        "<https://exemplo.org>",
        "www.exemplo.org",
        "`[[a]]`",
        "``[[a]] ` [[b]]``",
        "\\[[a]]",
        "\\[x](y)",
    ],
)
def test_o_que_nao_e_link_nao_vira_link(fonte: str) -> None:
    assert ler(f"{fonte}\n").links == ()


def test_url_solta_e_autolink_ficam_no_texto_sem_virar_link() -> None:
    nota = ler("Veja http://exemplo.org/a e <https://exemplo.org/b> também.\n")

    assert nota.links == ()
    assert textos(nota) == ["Veja http://exemplo.org/a e https://exemplo.org/b também."]


def test_varios_links_em_ordem_e_posicoes_em_code_points() -> None:
    nota = ler("😀 [[a]] e [b](c.md) e ![[d]]\n\n[[e]]\n")

    visiveis = [
        (
            link.alvo,
            link.trecho,
            nota.trechos[0 if link.trecho == "b-0001" else 1].texto[link.inicio : link.fim],
        )
        for link in nota.links
    ]
    assert visiveis == [
        ("a", "b-0001", "a"),
        ("c.md", "b-0001", "b"),
        ("d", "b-0001", "d"),
        ("e", "b-0002", "e"),
    ]
    assert nota.trechos[0].texto == "😀 a e b e d"
    assert nota.links[0].inicio == 2  # um code point para o emoji, não dois


def test_link_em_celula_de_tabela_html_e_markdown_com_alvo_e_ancora() -> None:
    html = (
        '<table>\n<tr><td><a href="x.md#s" title="t">veja</a></td>'
        '<td><a href="https://e.org/?a=1&amp;b=2">site</a></td></tr>\n</table>\n\n^t-0001\n'
    )

    nota = ler(CAB + "\n" + html)

    assert [(lk.alvo, lk.ancora_alvo, lk.forma) for lk in nota.links] == [
        ("x.md", "s", "markdown"),
        ("https://e.org/?a=1&b=2", None, "markdown"),
    ]
    assert nota.trechos[0].texto == "veja\tsite"


def test_link_nunca_e_resolvido_nem_acessa_nada() -> None:
    nota = ler("[[Nota que existe]] [[../fora]] [a](C:/Windows/system.ini)\n")

    assert [link.alvo for link in nota.links] == [
        "Nota que existe",
        "../fora",
        "C:/Windows/system.ini",
    ]


def test_links_de_nota_gerada_apontam_para_a_ancora_do_trecho() -> None:
    nota = ler(CAB + "\nVeja [[a]]. ^p-0001\n\n- item [[b]] ^i-0001\n")

    assert [(lk.alvo, lk.trecho) for lk in nota.links] == [("a", "p-0001"), ("b", "i-0001")]


# --- 6. limites --------------------------------------------------------------------------


def test_trechos_vazios_nao_contam_para_o_limite() -> None:
    corpo = "\n" + "\n".join(["---", "", "***", "^abc", "", "##", ""] * 100) + "\nÚnico\n"

    nota = ler(corpo, limites=LimitesIndice(max_trechos=1))

    assert textos(nota) == ["Único"]


def test_nota_acima_do_limite_de_trechos_para_cedo() -> None:
    corpo = "\n\n".join("x" for _ in range(200_000))  # ~400 KB, 200 mil blocos
    inicio = time.monotonic()

    assert codigo_do_erro(corpo, LimitesIndice(max_trechos=1000)) == "INDEX_LIMIT"
    assert time.monotonic() - inicio < 1.0


# --- 8. nada de texto da nota em diagnóstico ou exceção ----------------------------------


def _mensagens(texto: str, limites: LimitesIndice) -> list[str]:
    dados = texto.encode("utf-8")
    try:
        nota = LeitorMarkdown().ler("nota.md", dados, limites)
    except ExtractionError as erro:
        return [erro.code, str(erro), repr(erro)]
    return [parte for d in nota.diagnosticos for parte in (d.code, d.message, repr(d))]


@pytest.mark.parametrize(
    ("texto", "limites"),
    [
        (CAB + f"{CANARIO} " * 100, LimitesIndice(max_nota_bytes=100)),
        (CAB + "\n\n".join(f"{CANARIO} {i}" for i in range(10)), LimitesIndice(max_trechos=3)),
        (CAB + " ".join(f"[[{CANARIO}{i}]]" for i in range(10)), LimitesIndice(max_links=3)),
        (f"---\ntags: [{CANARIO}1, {CANARIO}2, {CANARIO}3]\n---\nx\n", LimitesIndice(max_links=1)),
        (f"---\nprometeu: 1\nid: [{CANARIO}\n---\nx\n", LimitesIndice()),
        (f"---\n{CANARIO}\n---\nx\n", LimitesIndice()),
        (f"---\ntitulo: sem fim {CANARIO}\nx\n", LimitesIndice()),
        (CAB + f"{CANARIO} ^p-0001\n\n{CANARIO} ^p-0001\n", LimitesIndice()),
        (f"{CANARIO}\x00", LimitesIndice()),
    ],
)
def test_diagnosticos_e_excecoes_nunca_trazem_texto_da_nota(
    texto: str, limites: LimitesIndice
) -> None:
    mensagens = _mensagens(texto, limites)

    assert mensagens
    assert not any(CANARIO in mensagem for mensagem in mensagens)


def test_utf8_invalido_nao_vaza_o_conteudo() -> None:
    with pytest.raises(ExtractionError) as erro:
        LeitorMarkdown().ler("n.md", f"{CANARIO}".encode() + b"\xff", LimitesIndice())

    assert CANARIO not in str(erro.value) + repr(erro.value)
    assert erro.value.__cause__ is None and erro.value.__suppress_context__


# --- 9. imutabilidade e determinismo -----------------------------------------------------


def test_nota_lida_e_imutavel_e_o_resultado_e_determinista() -> None:
    dados = (CAB + "Texto [[a]] ^p-0001\n\n# T\n").encode()
    leitor = LeitorMarkdown()

    primeira = leitor.ler("n.md", dados, LimitesIndice())
    segunda = LeitorMarkdown().ler("n.md", dados, LimitesIndice())

    assert primeira == segunda
    assert hash(primeira) == hash(segunda)
    with pytest.raises(dataclasses.FrozenInstanceError):
        primeira.titulo = "x"  # type: ignore[misc]
    with pytest.raises(TypeError):
        primeira.frontmatter["x"] = 1  # type: ignore[index]
    assert isinstance(primeira.trechos, tuple) and isinstance(primeira.links, tuple)


def test_leitor_nao_guarda_estado_entre_notas() -> None:
    leitor = LeitorMarkdown()
    a = leitor.ler("a.md", b"Um\n\nDois\n", LimitesIndice())
    leitor.ler("b.md", b"Outro\n\n- x\n\n# H\n", LimitesIndice())

    assert leitor.ler("a.md", b"Um\n\nDois\n", LimitesIndice()) == a


# --- 7. tempo linear (T19) ---------------------------------------------------------------

_SCRIPT_LINEAR = textwrap.dedent(
    """\
    import sys, time
    from prometeu.document.contracts import ExtractionError
    from prometeu.graph.modelo import LimitesIndice
    from prometeu.graph.parser import LeitorMarkdown

    N = 1_000_000
    CAB = "---\\nprometeu: 1\\ntipo: documento\\nid: doc-11111111\\n---\\n"
    PAYLOADS = {
        "colchetes": "[" * N,
        "colchetes_fecham": "]" * N,
        "titulos": "#" * N,
        "titulos_linhas": "# a\\n" * (N // 4),
        "wikilinks": "[[a]]" * (N // 5),
        "wikilinks_abertos": "[[a" * (N // 3),
        "md_abertos": "[a](b" * (N // 5),
        "md_validos": "[a](b) " * (N // 7),
        "imagens": "![" * (N // 2),
        "crases_alternadas": "`` ` " * (N // 5),
        "escapes": "\\\\" * N,
        "entidades": "&#1" * (N // 3),
        "menores": "<a " * (N // 3),
        "citacoes": ">" * N,
        "marcadores": "- " * (N // 2),
        "tabela": "|a" * (N // 2),
        "enfase": "*a" * (N // 2),
        "linhas_curtas": "x\\n" * (N // 2),
        "linhas_vazias": "\\n" * N,
        "html": "<table>" + "<td>x</td>" * (N // 10),
        "cercas": "```\\n" * (N // 4),
        "ancoras": "a ^" * (N // 3),
    }
    leitor = LeitorMarkdown()
    for nome, corpo in PAYLOADS.items():
        print("INICIO", nome, flush=True)
        dados = (CAB + corpo).encode("utf-8")
        inicio = time.monotonic()
        try:
            leitor.ler("n.md", dados, LimitesIndice())
            resultado = "ok"
        except ExtractionError as erro:
            resultado = erro.code
        print(nome, f"{time.monotonic() - inicio:.3f}", resultado, sep="\\t", flush=True)
    """
)


def test_um_milhao_de_marcadores_termina_em_tempo_linear() -> None:
    resultado = subprocess.run(
        [sys.executable, "-c", _SCRIPT_LINEAR],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
    )

    assert resultado.returncode == 0, resultado.stderr[-400:]
    linhas = [
        linha.split("\t")
        for linha in resultado.stdout.splitlines()
        if not linha.startswith("INICIO")
    ]
    assert len(linhas) == 22
    for nome, segundos, desfecho in linhas:
        assert float(segundos) < 3.0, f"{nome}: {segundos} s"
        assert desfecho in {"ok", "INDEX_LIMIT", "INDEX_NOTE_SKIPPED"}, f"{nome}: {desfecho}"


# --- propriedade: qualquer sequência de sintaxe produz uma NotaLida válida ---------------


def test_texto_sintatico_aleatorio_sempre_produz_nota_valida_e_determinista() -> None:
    sorteio = random.Random(42)
    alfabeto = list("[]()!#|^`*_~<>&:/\\ \n\t-+=.a1;\"'%@é😀") + ["[[", "]]", "![[", "](", "\n\n"]
    leitor = LeitorMarkdown()
    for _ in range(600):
        corpo = "".join(sorteio.choice(alfabeto) for _ in range(sorteio.randint(0, 160)))
        for cabecalho in ("", CAB):
            dados = (cabecalho + corpo).encode("utf-8")
            try:
                nota = leitor.ler("a/b.md", dados, LimitesIndice())
            except ExtractionError as erro:
                assert erro.code in {"INDEX_LIMIT", "INDEX_NOTE_SKIPPED"}
                continue
            assert nota == leitor.ler("a/b.md", dados, LimitesIndice())
            textos_por_ancora = {t.ancora: t.texto for t in nota.trechos}
            assert all(t.texto.strip() for t in nota.trechos)
            for link in nota.links:
                assert 0 <= link.inicio < link.fim <= len(textos_por_ancora[link.trecho])
