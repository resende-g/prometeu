"""Notas de entidade (G11): montagem, proteção por hash e publicação (arquitetura 4.2, 5 passo 8).

Só dados sintéticos em ``tmp_path``. A integração com o indexador está em
``tests/integration/test_grafo_entidades_integracao.py``.
"""

import os
from pathlib import Path

import pytest

from prometeu.document.contracts import InputError
from prometeu.graph.modelo import LimitesIndice, Origem
from prometeu.markdown.exporter import SENTINEL, verify_generated_hash
from prometeu.vault.layout import VaultLayout

NORMA = "norma-lei-13709-2018-art-7"
CAMINHO_NORMA = Path("prometeu") / "normas" / "lei-13709-2018-art-7.md"


def _layout(tmp_path: Path) -> VaultLayout:
    vault = tmp_path / "vault"
    vault.mkdir()
    layout = VaultLayout(vault)
    layout.ensure()
    return layout


def _citacao(doc: str, ancora: str | None, pasta: str = "prometeu/documentos") -> object:
    from prometeu.graph.entidades import Citacao

    return Citacao(doc, f"{pasta}/{doc}.md", ancora)


def _linhas_de_citacao(texto: str) -> list[str]:
    return [linha for linha in texto.splitlines() if linha.startswith("- ")]


# --- pasta e nome por tipo ----------


@pytest.mark.parametrize(
    ("id_entidade", "pasta", "nome"),
    [
        ("norma-lei-13709-2018-art-7", "normas", "lei-13709-2018-art-7.md"),
        ("julgado-stj-resp-1234567", "julgados", "stj-resp-1234567.md"),
        ("orgao-stf", "orgaos", "stf.md"),
        ("obra-isbn-9788547201234", "obras", "isbn-9788547201234.md"),
        ("pessoa-maria-souza-0a1b2c3d", "pessoas", "maria-souza-0a1b2c3d.md"),
    ],
)
def test_pasta_e_nome_por_tipo(id_entidade: str, pasta: str, nome: str) -> None:
    from prometeu.graph.entidades import destino_da_entidade

    assert destino_da_entidade(id_entidade) == (pasta, nome)


def test_pastas_de_entidade_sao_as_cinco_da_arquitetura() -> None:
    from prometeu.graph.entidades import PASTAS_ENTIDADE

    assert PASTAS_ENTIDADE == ("normas", "julgados", "orgaos", "obras", "pessoas")


@pytest.mark.parametrize(
    "id_ruim",
    [
        "doc-3f2a1c9e",  # documento não é entidade
        "tag-lgpd",
        "url-0123456789abcdef",
        "norma-",
        "norma-Lei",  # maiúscula
        "norma-../fora",
        "norma-a/b",
        "norma-a b",
        "norma-" + "a" * 250,  # o parser só reconhece id de até 201 caracteres depois do prefixo
        "",
    ],
)
def test_id_fora_do_padrao_e_recusado(id_ruim: str) -> None:
    from prometeu.graph.entidades import destino_da_entidade

    with pytest.raises(InputError) as erro:
        destino_da_entidade(id_ruim)

    assert erro.value.code == "VAULT_PATH_OUTSIDE"


@pytest.mark.parametrize(
    "nome", ["../fora.md", "CON.md", "a/b.md", "sem-extensao", ".md", "x\x00.md"]
)
def test_validar_nome_entidade_recusa(nome: str) -> None:
    from prometeu.graph.entidades import validar_nome_entidade

    with pytest.raises(InputError) as erro:
        validar_nome_entidade(nome)

    assert erro.value.code == "VAULT_PATH_OUTSIDE"


def test_validar_nome_entidade_aceita_nome_simples() -> None:
    from prometeu.graph.entidades import validar_nome_entidade

    validar_nome_entidade("lei-13709-2018-art-7.md")


# --- montagem da nota ----------


def test_citado_em_ordenado() -> None:
    from prometeu.graph.entidades import montar_nota_entidade

    citacoes = [
        _citacao("doc-bbbbbbbb", "p-0002"),
        _citacao("doc-aaaaaaaa", "p-0010"),
        _citacao("doc-aaaaaaaa", "p-0002"),
        _citacao("doc-bbbbbbbb", "p-0001"),
        _citacao("doc-aaaaaaaa", "i-0001"),
    ]
    nota = montar_nota_entidade(NORMA, "Lei 13.709/2018, art. 7º", citacoes)

    itens = _linhas_de_citacao(nota.text)
    ordem = [(item.split("|")[1].split("]]")[0]) for item in itens]
    assert ordem == [
        "doc-aaaaaaaa ^i-0001",
        "doc-aaaaaaaa ^p-0002",
        "doc-aaaaaaaa ^p-0010",  # numérico, não lexicográfico entre larguras diferentes
        "doc-bbbbbbbb ^p-0001",
        "doc-bbbbbbbb ^p-0002",
    ]


def test_ancora_numerica_ordena_por_numero_e_nao_por_texto() -> None:
    from prometeu.graph.entidades import montar_nota_entidade

    citacoes = [_citacao("doc-aaaaaaaa", "p-10000"), _citacao("doc-aaaaaaaa", "p-0009")]
    nota = montar_nota_entidade(NORMA, "Lei", citacoes)

    itens = _linhas_de_citacao(nota.text)
    assert "p-0009" in itens[0] and "p-10000" in itens[1]


def test_citado_em_repetido_vira_um_so_item() -> None:
    from prometeu.graph.entidades import montar_nota_entidade

    citacoes = [_citacao("doc-aaaaaaaa", "p-0001")] * 3
    nota = montar_nota_entidade(NORMA, "Lei", citacoes)

    assert len(_linhas_de_citacao(nota.text)) == 1


def test_teto_de_itens_e_linha_e_mais_n() -> None:
    from prometeu.graph.entidades import montar_nota_entidade

    citacoes = [_citacao(f"doc-{n:08x}", "p-0001") for n in range(7)]
    nota = montar_nota_entidade(NORMA, "Lei", citacoes, max_citado_em=5)

    itens = _linhas_de_citacao(nota.text)
    assert len(itens) == 5
    assert "doc-00000004" in itens[-1] and "doc-00000005" not in nota.text  # os 5 primeiros
    assert "… e mais 2" in nota.text.splitlines()


def test_teto_padrao_e_o_de_limites_500() -> None:
    from prometeu.graph.entidades import montar_nota_entidade

    citacoes = [_citacao(f"doc-{n:08x}", "p-0001") for n in range(503)]
    nota = montar_nota_entidade(NORMA, "Lei", citacoes)

    assert len(_linhas_de_citacao(nota.text)) == 500
    assert "… e mais 3" in nota.text.splitlines()


def test_sem_excesso_nao_tem_linha_e_mais() -> None:
    from prometeu.graph.entidades import montar_nota_entidade

    citacoes = [_citacao(f"doc-{n:08x}", "p-0001") for n in range(5)]
    nota = montar_nota_entidade(NORMA, "Lei", citacoes, max_citado_em=5)

    assert "e mais" not in nota.text


def test_nota_montada_tem_hash_intacto_e_e_lida_como_entidade() -> None:
    from prometeu.graph.entidades import montar_nota_entidade
    from prometeu.graph.parser import LeitorMarkdown

    nota = montar_nota_entidade(
        NORMA, "Lei 13.709/2018, art. 7º", [_citacao("doc-aaaaaaaa", "p-0001")]
    )

    assert nota.filename == "lei-13709-2018-art-7.md"
    assert verify_generated_hash(nota.text)
    assert nota.text.count("\n" + SENTINEL + "\n") == 1
    assert nota.text.endswith(SENTINEL + "\n## Notas\n")
    assert "\r" not in nota.text
    lida = LeitorMarkdown().ler(
        "prometeu/normas/" + nota.filename, nota.text.encode(), LimitesIndice()
    )
    assert lida.origem is Origem.ENTIDADE
    assert lida.links == ()  # os wikilinks de "Citado em" não são lidos: só a seção do usuário
    assert [t.texto for t in lida.trechos] == ["Notas"]  # (P3)


def test_titulo_hostil_nao_forja_sentinela_nem_quebra_o_cabecalho() -> None:
    from prometeu.graph.entidades import montar_nota_entidade
    from prometeu.markdown import frontmatter

    hostil = f"Lei\n{SENTINEL}\n---\nid: x\n# [[alvo]] %%"
    nota = montar_nota_entidade(NORMA, hostil, [])

    assert nota.text.count(SENTINEL) == 1
    assert nota.text.endswith(SENTINEL + "\n## Notas\n")
    dados, _ = frontmatter.parse(nota.text)
    assert dados["id"] == NORMA and dados["tipo"] == "norma"
    assert verify_generated_hash(nota.text)


def test_caminho_com_sintaxe_de_wikilink_vira_codigo_e_nunca_link() -> None:
    from prometeu.graph.entidades import Citacao, montar_nota_entidade

    perigoso = Citacao("nota-0123456789abcdef", "Pasta/a]] [[b|c#d^e.md", "b-0001")
    nota = montar_nota_entidade(NORMA, "Lei", [perigoso])

    (item,) = _linhas_de_citacao(nota.text)
    assert "[[" not in item and "]]" not in item
    assert "nota-0123456789abcdef" in item


def test_citacao_de_frontmatter_e_de_trecho_sintetico_nao_viram_bloco() -> None:
    from prometeu.graph.entidades import montar_nota_entidade

    citacoes = [_citacao("doc-aaaaaaaa", "@autores"), _citacao("doc-aaaaaaaa", "b-0003")]
    nota = montar_nota_entidade(NORMA, "Lei", citacoes)

    texto = "\n".join(_linhas_de_citacao(nota.text))
    assert "#^" not in texto  # nada de âncora de bloco que não existe no documento
    assert "(autores)" in texto and "(b-0003)" in texto


def test_sem_citacao_a_secao_fica_vazia_com_aviso_de_texto() -> None:
    from prometeu.graph.entidades import montar_nota_entidade

    nota = montar_nota_entidade(NORMA, "Lei", [])

    assert "## Citado em" in nota.text
    assert _linhas_de_citacao(nota.text) == []
    assert "Nenhuma citação no momento." in nota.text


def test_montagem_e_deterministica_byte_a_byte() -> None:
    from prometeu.graph.entidades import montar_nota_entidade

    a = montar_nota_entidade(NORMA, "Lei", [_citacao("doc-aaaaaaaa", "p-0001")])
    b = montar_nota_entidade(NORMA, "Lei", [_citacao("doc-aaaaaaaa", "p-0001")])

    assert a.text == b.text


# --- publicação ----------


def test_publicar_cria_cada_tipo_na_sua_pasta(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    ids = {
        "norma-lei-1-2000": "normas",
        "julgado-stj-resp-1": "julgados",
        "orgao-stf": "orgaos",
        "obra-isbn-9788547201234": "obras",
        "pessoa-maria-0a1b2c3d": "pessoas",
    }
    notas = {i: {"titulo": f"Título {i}", "citacoes": []} for i in ids}

    resultado = publicar_notas_entidade(layout, notas)

    assert resultado.avisos == ()
    for id_entidade, pasta in ids.items():
        nome = id_entidade.split("-", 1)[1] + ".md"
        assert (layout.root / "prometeu" / pasta / nome).is_file()
    assert sorted(resultado.escritas) == sorted(
        f"prometeu/{pasta}/{i.split('-', 1)[1]}.md" for i, pasta in ids.items()
    )


def test_publicar_pasta_que_nao_e_de_entidade_levanta_e_nada_e_escrito(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    for pasta in ("documentos", "anexos", "_entrada", "../fora", "", "NORMAS"):
        with pytest.raises(InputError) as erro:
            publicar_notas_entidade(layout, {NORMA: {"titulo": "Lei", "citacoes": []}}, pasta=pasta)
        assert erro.value.code == "VAULT_PATH_OUTSIDE"
        assert "pasta" in str(erro.value).lower() and "permitida" in str(erro.value).lower()
    assert list((layout.root / "prometeu" / "documentos").iterdir()) == []
    assert list((layout.root / "prometeu" / "normas").iterdir()) == []


def test_publicar_pasta_diferente_da_do_tipo_nao_escreve_e_avisa(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)

    resultado = publicar_notas_entidade(
        layout,
        {NORMA: {"titulo": "Lei", "citacoes": []}},
        pasta="orgaos",
    )

    assert resultado.escritas == ()
    assert [a.code for a in resultado.avisos] == ["INDEX_NOTE_SKIPPED"]
    assert list((layout.root / "prometeu" / "orgaos").iterdir()) == []
    assert list((layout.root / "prometeu" / "normas").iterdir()) == []


@pytest.mark.parametrize("id_entidade", ["orgao-con", "pessoa-aux", "obra-nul"])
def test_nome_recusado_por_check_name_nao_escreve_e_avisa(tmp_path: Path, id_entidade: str) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)

    resultado = publicar_notas_entidade(
        layout,
        {id_entidade: {"titulo": "Reservado", "citacoes": []}},
    )

    assert resultado.escritas == ()
    assert [a.code for a in resultado.avisos] == ["INDEX_NOTE_SKIPPED"]
    assert [p for p in layout.root.rglob("*.md")] == []


def test_publicar_id_fora_do_padrao_avisa_sem_escrever(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)

    resultado = publicar_notas_entidade(
        layout,
        {"norma-../../fora": {"titulo": "x", "citacoes": []}},
    )

    assert [a.code for a in resultado.avisos] == ["INDEX_NOTE_SKIPPED"]
    assert [p for p in layout.root.rglob("*.md")] == []
    assert not (layout.root.parent / "fora.md").exists()


def test_republicar_igual_nao_escreve(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    notas = {NORMA: {"titulo": "Lei", "citacoes": [_citacao("doc-aaaaaaaa", "p-0001")]}}
    publicar_notas_entidade(layout, notas)
    caminho = layout.root / CAMINHO_NORMA
    antes = (caminho.read_bytes(), caminho.stat().st_mtime_ns)

    trocas: list[object] = []
    monkeypatch.setattr(os, "replace", lambda *a, **k: trocas.append(a))
    monkeypatch.setattr(os, "link", lambda *a, **k: trocas.append(a))
    resultado = publicar_notas_entidade(layout, notas)

    assert resultado.escritas == () and resultado.inalteradas == 1
    assert trocas == []
    assert (caminho.read_bytes(), caminho.stat().st_mtime_ns) == antes


def test_atualiza_citado_em_e_preserva_secao_do_usuario_e_tags(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    publicar_notas_entidade(
        layout,
        {NORMA: {"titulo": "Lei", "citacoes": [_citacao("doc-aaaaaaaa", "p-0001")]}},
    )
    caminho = layout.root / CAMINHO_NORMA
    texto = caminho.read_text(encoding="utf-8")
    texto = texto.replace("tags: []", "tags: [minha-tag]")
    texto = texto.replace("## Notas\n", "## Notas\n\nMinha anotação.\n")
    caminho.write_bytes(texto.encode("utf-8"))

    resultado = publicar_notas_entidade(
        layout,
        {NORMA: {"titulo": "Lei", "citacoes": [_citacao("doc-bbbbbbbb", "p-0003")]}},
    )

    novo = caminho.read_text(encoding="utf-8")
    assert resultado.avisos == () and resultado.escritas == (CAMINHO_NORMA.as_posix(),)
    assert "doc-bbbbbbbb" in novo and "doc-aaaaaaaa" not in novo
    assert novo.endswith("## Notas\n\nMinha anotação.\n")
    assert "tags: [minha-tag]" in novo
    assert verify_generated_hash(novo)


def test_entidade_nao_sobrescreve_parte_gerada_editada(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    entrada = {NORMA: {"titulo": "Lei", "citacoes": [_citacao("doc-aaaaaaaa", "p-0001")]}}
    publicar_notas_entidade(layout, entrada)
    caminho = layout.root / CAMINHO_NORMA
    editado = caminho.read_text(encoding="utf-8").replace("## Citado em", "## Citado em (meu)", 1)
    caminho.write_bytes(editado.encode("utf-8"))

    resultado = publicar_notas_entidade(
        layout,
        {NORMA: {"titulo": "Lei", "citacoes": [_citacao("doc-bbbbbbbb", "p-0001")]}},
    )

    assert caminho.read_bytes() == editado.encode("utf-8")  # nem um byte mudou
    assert resultado.escritas == ()
    assert [a.code for a in resultado.avisos] == ["INDEX_ENTITY_NOTE_EDITED"]
    assert resultado.avisos[0].count == 1
    assert CAMINHO_NORMA.as_posix() in resultado.avisos[0].message
    assert not list((layout.root / ".prometeu").rglob("*.md"))  # sem backup: nada foi trocado


def test_nota_do_usuario_no_mesmo_nome_nunca_e_sobrescrita(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    caminho = layout.root / CAMINHO_NORMA
    caminho.write_bytes(b"# Minha nota sobre a lei\n\nTexto meu.\n")

    resultado = publicar_notas_entidade(layout, {NORMA: {"titulo": "Lei", "citacoes": []}})

    assert caminho.read_bytes() == b"# Minha nota sobre a lei\n\nTexto meu.\n"
    assert [a.code for a in resultado.avisos] == ["INDEX_ENTITY_NOTE_EDITED"]


def test_nota_gerada_de_outra_entidade_no_mesmo_nome_nao_e_sobrescrita(tmp_path: Path) -> None:
    from prometeu.graph.entidades import montar_nota_entidade, publicar_notas_entidade

    layout = _layout(tmp_path)
    # nota intacta (hash confere), mas de outra entidade: o usuário a copiou para este nome
    outra = montar_nota_entidade("norma-lei-9999-2000", "Outra", [])
    caminho = layout.root / CAMINHO_NORMA
    caminho.write_bytes(outra.text.encode("utf-8"))

    resultado = publicar_notas_entidade(layout, {NORMA: {"titulo": "Lei", "citacoes": []}})

    assert caminho.read_bytes() == outra.text.encode("utf-8")
    assert [a.code for a in resultado.avisos] == ["INDEX_ENTITY_NOTE_EDITED"]


def test_edicao_so_na_secao_do_usuario_nao_e_edicao_da_parte_gerada(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    publicar_notas_entidade(layout, {NORMA: {"titulo": "Lei", "citacoes": []}})
    caminho = layout.root / CAMINHO_NORMA
    caminho.write_bytes(caminho.read_bytes() + b"\nTexto livre do usuario.\n")

    resultado = publicar_notas_entidade(layout, {NORMA: {"titulo": "Lei", "citacoes": []}})

    assert resultado.avisos == () and resultado.inalteradas == 1
    assert caminho.read_bytes().endswith(b"Texto livre do usuario.\n")


# --- órfãs (P8) ----------


def test_orfa_regenera_com_citado_em_vazio_avisa_e_nunca_apaga(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    publicar_notas_entidade(
        layout,
        {NORMA: {"titulo": "Lei", "citacoes": [_citacao("doc-aaaaaaaa", "p-0001")]}},
    )
    caminho = layout.root / CAMINHO_NORMA
    caminho.write_bytes(caminho.read_bytes().replace(b"## Notas\n", b"## Notas\n\nMeu texto.\n"))

    resultado = publicar_notas_entidade(
        layout,
        {NORMA: {"titulo": "Lei", "citacoes": [], "orfa": True}},
    )

    novo = caminho.read_text(encoding="utf-8")
    assert "doc-aaaaaaaa" not in novo and "Nenhuma citação no momento." in novo
    assert novo.endswith("## Notas\n\nMeu texto.\n")  # a seção do usuário fica
    assert [a.code for a in resultado.avisos] == ["INDEX_ENTITY_ORPHAN"]
    assert resultado.escritas == (CAMINHO_NORMA.as_posix(),)


def test_orfa_sem_nota_no_disco_nao_cria_nada(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)

    resultado = publicar_notas_entidade(
        layout,
        {NORMA: {"titulo": "Lei", "citacoes": [], "orfa": True}},
    )

    assert resultado.escritas == () and resultado.avisos == ()
    assert list((layout.root / "prometeu" / "normas").iterdir()) == []


def test_orfa_com_nota_editada_avisa_editada_e_nao_reescreve(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    publicar_notas_entidade(
        layout,
        {NORMA: {"titulo": "Lei", "citacoes": [_citacao("doc-aaaaaaaa", "p-0001")]}},
    )
    caminho = layout.root / CAMINHO_NORMA
    editado = caminho.read_bytes().replace(b"## Citado em", b"## Citado em (meu)")
    caminho.write_bytes(editado)

    resultado = publicar_notas_entidade(
        layout,
        {NORMA: {"titulo": "Lei", "citacoes": [], "orfa": True}},
    )

    assert caminho.read_bytes() == editado
    assert [a.code for a in resultado.avisos] == ["INDEX_ENTITY_NOTE_EDITED"]


# --- avisos agregados ----------


def test_avisos_do_mesmo_codigo_viram_um_so_diagnostico_com_contagem(tmp_path: Path) -> None:
    from prometeu.graph.entidades import publicar_notas_entidade

    layout = _layout(tmp_path)
    ids = [f"norma-lei-{n}-2000" for n in range(8)]
    publicar_notas_entidade(layout, {i: {"titulo": "Lei", "citacoes": []} for i in ids})
    for id_ in ids:
        nota = layout.root / "prometeu" / "normas" / (id_.split("-", 1)[1] + ".md")
        nota.write_bytes(nota.read_bytes().replace(b"## Citado em", b"## Citado em (meu)"))

    resultado = publicar_notas_entidade(layout, {i: {"titulo": "Lei", "citacoes": []} for i in ids})

    (aviso,) = resultado.avisos
    assert aviso.code == "INDEX_ENTITY_NOTE_EDITED" and aviso.count == 8
    assert "prometeu/normas/lei-0-2000.md" in aviso.message  # amostra, em ordem de caminho
    assert "lei-7-2000" not in aviso.message and "e mais 3" in aviso.message


def test_codigos_novos_estao_registrados_como_avisos() -> None:
    from prometeu.document.codes import NEW_ERROR_CODES, NEW_WARNING_CODES

    novos = {"INDEX_ENTITY_NOTE_EDITED", "INDEX_ENTITY_ORPHAN"}
    assert novos <= NEW_WARNING_CODES
    assert not novos & set(NEW_ERROR_CODES)
