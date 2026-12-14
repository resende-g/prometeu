"""G0: ``check_name`` recusa controle/formato/uso privado e formas de largura total.

O nome nunca é normalizado nem renomeado: ou é aceito como veio, ou é recusado com
``VAULT_PATH_OUTSIDE`` e a mesma mensagem de sempre.
"""

import unicodedata
from pathlib import Path
from typing import Literal

import pytest

from prometeu.document.contracts import InputError
from prometeu.vault.layout import VaultLayout, check_name

_MENSAGEM = "Nome de arquivo do vault inválido."


@pytest.fixture
def layout(tmp_path: Path) -> VaultLayout:
    vault = VaultLayout(tmp_path)
    vault.ensure()
    return vault


@pytest.mark.parametrize(
    "caractere",
    [
        "\u200b",  # zero-width space (Cf)
        "\u200c",  # ZWNJ (Cf)
        "\u200d",  # ZWJ (Cf)
        "\u200e",  # LRM (Cf)
        "\u200f",  # RLM (Cf)
        "\u202a",  # LRE (Cf)
        "\u202b",  # RLE (Cf)
        "\u202c",  # PDF (Cf)
        "\u202d",  # LRO (Cf)
        "\u202e",  # RLO (Cf)
        "\u2066",  # LRI (Cf)
        "\u2067",  # RLI (Cf)
        "\u2068",  # FSI (Cf)
        "\u2069",  # PDI (Cf)
        "\ufeff",  # BOM (Cf)
        "\u00ad",  # soft hyphen (Cf)
        "\x85",  # NEL (Cc fora de C0)
        "\u2028",  # separador de linha (Zl)
        "\u2029",  # separador de parágrafo (Zp)
        "\ue000",  # uso privado (Co)
        "\u0378",  # não atribuído (Cn)
    ],
    ids=lambda c: f"U+{ord(c):04X}",
)
def test_recusa_categoria_de_controle_e_formato(caractere: str, layout: VaultLayout) -> None:
    nome = f"nota{caractere}.md"
    with pytest.raises(InputError) as pelo_check:
        check_name(nome, ".md")
    assert pelo_check.value.code == "VAULT_PATH_OUTSIDE"
    with pytest.raises(InputError) as pela_nota:
        layout.note_path("documentos", nome)
    assert pela_nota.value.code == "VAULT_PATH_OUTSIDE"


@pytest.mark.parametrize(
    "nome",
    [
        "\uff2e\uff2f\uff34\uff21\uff0e\uff4d\uff44",  # ＮＯＴＡ．ｍｄ (largura total)
        "\uff0e\uff0e",  # ．． (vira ".." em NFKC)
        "a\uff0e\uff0eb.md",  # a．．b.md
        "nota\uff0fx.md",  # nota／x.md
        "\uff43\uff4f\uff4e.md",  # ｃｏｎ.md
        "nota\u3000x.md",  # espaço ideográfico
        "nota\u3002md",  # IDEOGRAPHIC FULL STOP
        "\uff71.md",  # katakana de meia largura
        "\uffe0.md",  # ￠ (sinal de centavo de largura total)
    ],
)
def test_recusa_caracteres_de_compatibilidade(nome: str, layout: VaultLayout) -> None:
    with pytest.raises(InputError) as pelo_check:
        check_name(nome)
    assert pelo_check.value.code == "VAULT_PATH_OUTSIDE"
    with pytest.raises(InputError) as pela_entrada:
        layout.entrada_path(nome)
    assert pela_entrada.value.code == "VAULT_PATH_OUTSIDE"


def test_recusa_todo_o_bloco_de_formas_de_meia_e_largura_total() -> None:
    for codigo in range(0xFF00, 0xFFF0):
        with pytest.raises(InputError) as caught:
            check_name(f"nota{chr(codigo)}.md")
        assert caught.value.code == "VAULT_PATH_OUTSIDE", f"U+{codigo:04X}"


@pytest.mark.parametrize("forma", ["NFC", "NFD"])
@pytest.mark.parametrize(
    "nome",
    [
        "Lei n\u00ba 13.709.md",
        "Parecer n\u00ba 12.md",
        "1\u00aa Turma.md",
        "art. 5\u00ba.md",
        "S\u00famula 7.md",
        "\ufb01m.md",  # ﬁm.md (ligadura: a forma NFKC passa nas regras)
        "nota\u00b2.md",  # nota².md
    ],
)
def test_aceita_indicadores_ordinais(
    nome: str, forma: Literal["NFC", "NFD"], layout: VaultLayout
) -> None:
    escrito = unicodedata.normalize(forma, nome)
    check_name(escrito, ".md")
    assert layout.note_path("documentos", escrito).name == escrito  # nunca renomeado
    assert layout.entrada_path(escrito).name == escrito


@pytest.mark.parametrize("forma", ["NFC", "NFD"])
@pytest.mark.parametrize("nome", ["ação.md", "Constituição de 1988.md", "über.md", "日本語.md"])
def test_aceita_acentos_em_nfc_e_nfd(
    nome: str, forma: Literal["NFC", "NFD"], layout: VaultLayout
) -> None:
    escrito = unicodedata.normalize(forma, nome)
    check_name(escrito, ".md")
    caminho = layout.note_path("documentos", escrito)
    assert caminho.name == escrito  # nunca renomeado em silêncio


@pytest.mark.parametrize("nome", ["nota\u200b.md", "\uff0e\uff0e", "nota\uff0f.md"])
def test_mensagem_e_codigo_inalterados(nome: str) -> None:
    with pytest.raises(InputError) as caught:
        check_name(nome)
    assert caught.value.code == "VAULT_PATH_OUTSIDE"
    assert str(caught.value) == _MENSAGEM
