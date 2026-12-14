"""Tipos do parser de nota (arquitetura 3.2): imutáveis, com os limites da tabela e invariantes."""

import dataclasses

import pytest

from prometeu.graph.modelo import LimitesIndice, Link, NotaLida, Origem, Secao, Trecho


def _trecho(
    ancora: str = "p-0001", texto: str = "Olá mundo", secao: str | None = "s-0001"
) -> Trecho:
    return Trecho(ancora=ancora, bloco="paragrafo", texto=texto, secao=secao, linha=3)


def _nota(**mudancas: object) -> NotaLida:
    base: dict[str, object] = {
        "caminho": "teste.md",
        "sha256": "a" * 64,
        "id": "doc-11111111",
        "origem": Origem.PROMETEU,
        "titulo": "Teste",
        "frontmatter": {"prometeu": 1, "autores": ["Ana"]},
        "tags": ("lgpd",),
        "secoes": (Secao(id="s-0001", nivel=1, titulo="Teste", pai=None),),
        "trechos": (_trecho(),),
        "links": (),
        "diagnosticos": (),
    }
    base.update(mudancas)
    return NotaLida(**base)  # type: ignore[arg-type]


def test_origem_tem_os_tres_valores_da_arquitetura() -> None:
    assert {o.value for o in Origem} == {"prometeu", "entidade", "usuario"}


def test_limites_padrao_seguem_a_tabela_da_arquitetura() -> None:
    limites = LimitesIndice()

    assert limites.max_nota_bytes == 4 * 1024 * 1024
    assert limites.max_trechos == 20_000
    assert limites.max_links == 5_000
    assert limites.max_ocorrencias == 10_000
    assert limites.max_titulo == 300
    assert limites.max_trecho_fts == 8_000
    assert limites.max_citado_em == 500
    assert limites.orcamento_regras_s == 2.0


@pytest.mark.parametrize(
    "campo",
    [
        "max_nota_bytes",
        "max_trechos",
        "max_links",
        "max_ocorrencias",
        "max_titulo",
        "max_trecho_fts",
        "max_citado_em",
        "orcamento_regras_s",
    ],
)
@pytest.mark.parametrize("valor", [0, -1, float("nan"), float("inf")])
def test_limites_recusam_valor_nao_positivo_ou_nao_finito(campo: str, valor: float) -> None:
    with pytest.raises(ValueError, match="limites"):
        LimitesIndice(**{campo: valor})  # type: ignore[arg-type]


def test_limite_titulo_minimo_cabe_a_reticencias() -> None:
    with pytest.raises(ValueError, match="limites"):
        LimitesIndice(max_titulo=1)


def test_tipos_sao_imutaveis() -> None:
    nota = _nota()
    for objeto, campo in (
        (nota, "titulo"),
        (nota.trechos[0], "texto"),
        (nota.secoes[0], "titulo"),
        (Link("a", None, "p-0001", 0, 1, "wikilink"), "alvo"),
        (LimitesIndice(), "max_links"),
    ):
        with pytest.raises(dataclasses.FrozenInstanceError):
            setattr(objeto, campo, "x")


def test_frontmatter_da_nota_e_somente_leitura_e_profundamente_imutavel() -> None:
    nota = _nota(frontmatter={"autores": ["Ana"], "origem": {"formato": "pdf"}})

    with pytest.raises(TypeError):
        nota.frontmatter["novo"] = 1  # type: ignore[index]
    assert nota.frontmatter["autores"] == ("Ana",)
    with pytest.raises(TypeError):
        nota.frontmatter["origem"]["formato"] = "x"  # type: ignore[index]


def test_notas_iguais_sao_iguais_e_tem_o_mesmo_hash() -> None:
    assert _nota() == _nota()
    assert hash(_nota()) == hash(_nota())


@pytest.mark.parametrize("nivel", [0, 7])
def test_secao_recusa_nivel_fora_de_1_a_6(nivel: int) -> None:
    with pytest.raises(ValueError, match="nível"):
        Secao(id="s-0001", nivel=nivel, titulo="x", pai=None)


def test_trecho_recusa_bloco_desconhecido_e_linha_zero() -> None:
    with pytest.raises(ValueError, match="(?i)bloco"):
        Trecho(ancora="p-0001", bloco="html", texto="x", secao=None, linha=1)
    with pytest.raises(ValueError, match="(?i)linha"):
        Trecho(ancora="p-0001", bloco="paragrafo", texto="x", secao=None, linha=0)


def test_link_recusa_forma_desconhecida_e_intervalo_vazio_ou_negativo() -> None:
    with pytest.raises(ValueError, match="(?i)forma"):
        Link("a", None, "p-0001", 0, 1, "html")
    for inicio, fim in ((2, 2), (3, 2), (-1, 2)):
        with pytest.raises(ValueError, match="(?i)intervalo"):
            Link("a", None, "p-0001", inicio, fim, "wikilink")


def test_nota_recusa_link_com_fim_alem_do_texto() -> None:
    texto = "Olá mundo"
    link = Link("a", None, "p-0001", 4, len(texto) + 1, "wikilink")

    with pytest.raises(ValueError, match="fora do texto") as erro:
        _nota(links=(link,))
    assert texto not in str(erro.value)


def test_nota_aceita_link_ate_o_ultimo_caractere() -> None:
    texto = "Olá mundo"
    link = Link("a", None, "p-0001", 0, len(texto), "wikilink")

    assert _nota(links=(link,)).links == (link,)


def test_nota_recusa_link_de_trecho_inexistente() -> None:
    with pytest.raises(ValueError, match="trecho"):
        _nota(links=(Link("a", None, "p-0099", 0, 1, "wikilink"),))


def test_nota_recusa_ancora_de_trecho_repetida() -> None:
    with pytest.raises(ValueError, match="repetid"):
        _nota(trechos=(_trecho(), _trecho()))


def test_nota_recusa_secao_inexistente_em_trecho_e_pai() -> None:
    with pytest.raises(ValueError, match="(?i)seção"):
        _nota(trechos=(_trecho(secao="s-0042"),))
    with pytest.raises(ValueError, match="(?i)seção"):
        _nota(secoes=(Secao(id="s-0001", nivel=2, titulo="x", pai="s-0042"),))
