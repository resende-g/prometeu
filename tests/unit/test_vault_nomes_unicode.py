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


@pytest.mark.parametrize(
    "caractere",
    [
        "\u034f",  # COMBINING GRAPHEME JOINER (Mn)
        "\ufe00",  # seletor de variação (Mn)
        "\ufe0f",  # seletor de variação 16 (Mn)
        "\u3164",  # HANGUL FILLER (Lo)
        "\uffa0",  # HALFWIDTH HANGUL FILLER (Lo)
        "\u061c",  # ARABIC LETTER MARK
        "\u115f",  # HANGUL CHOSEONG FILLER (Lo)
        "\u1160",  # HANGUL JUNGSEONG FILLER (Lo)
        "\u17b4",  # KHMER VOWEL INHERENT AQ (Mn)
        "\u17b5",  # KHMER VOWEL INHERENT AA (Mn)
        "\u180b",  # MONGOLIAN FREE VARIATION SELECTOR ONE (Mn)
        "\u180f",  # MONGOLIAN FREE VARIATION SELECTOR FOUR (Mn)
        "\U0001bca0",  # SHORTHAND FORMAT LETTER OVERLAP
        "\U0001d173",  # MUSICAL SYMBOL BEGIN BEAM
        "\U000e0100",  # seletor de variação suplementar (Mn)
        "\U000e01ef",  # seletor de variação suplementar (Mn)
        "\U000e0001",  # LANGUAGE TAG
        "\U000e0fff",  # fim do bloco E0000–E0FFF
    ],
    ids=lambda c: f"U+{ord(c):04X}",
)
def test_recusa_ignoraveis_fora_de_c(caractere: str, layout: VaultLayout) -> None:
    nome = f"nota{caractere}.md"
    with pytest.raises(InputError) as pelo_check:
        check_name(nome, ".md")
    assert pelo_check.value.code == "VAULT_PATH_OUTSIDE"
    assert str(pelo_check.value) == _MENSAGEM
    with pytest.raises(InputError) as pela_nota:
        layout.note_path("documentos", nome)
    assert pela_nota.value.code == "VAULT_PATH_OUTSIDE"


def test_recusa_todo_default_ignorable_code_point() -> None:
    intervalos = [
        (0x00AD, 0x00AD),
        (0x034F, 0x034F),
        (0x061C, 0x061C),
        (0x115F, 0x1160),
        (0x17B4, 0x17B5),
        (0x180B, 0x180F),
        (0x200B, 0x200F),
        (0x202A, 0x202E),
        (0x2060, 0x206F),
        (0x3164, 0x3164),
        (0xFE00, 0xFE0F),
        (0xFEFF, 0xFEFF),
        (0xFFA0, 0xFFA0),
        (0xFFF0, 0xFFF8),
        (0x1BCA0, 0x1BCA3),
        (0x1D173, 0x1D17A),
        (0xE0000, 0xE0FFF),
    ]
    for inicio, fim in intervalos:
        for codigo in range(inicio, fim + 1):
            with pytest.raises(InputError) as caught:
                check_name(f"nota{chr(codigo)}.md", ".md")
            assert caught.value.code == "VAULT_PATH_OUTSIDE", f"U+{codigo:04X}"


@pytest.mark.parametrize("quantidade", [200, 86, 100])
def test_recusa_nome_cjk_acima_de_255_bytes_utf8(quantidade: int) -> None:
    nome = "日" * quantidade  # 3 bytes cada; 86 → 258 bytes
    with pytest.raises(InputError) as caught:
        check_name(nome)
    assert caught.value.code == "VAULT_PATH_OUTSIDE"
    assert str(caught.value) == _MENSAGEM


def test_aceita_nome_cjk_com_exatamente_255_bytes(layout: VaultLayout) -> None:
    nome = "日" * 85  # 255 bytes UTF-8, 85 unidades UTF-16
    check_name(nome)
    assert layout.entrada_path(nome).name == nome


def test_recusa_nome_fora_do_bmp_acima_de_255_bytes() -> None:
    # 4 bytes UTF-8 e 2 unidades UTF-16 cada: 64 → 256 bytes (o limite em bytes é o que vale).
    with pytest.raises(InputError) as caught:
        check_name("\U00020000" * 64)
    assert caught.value.code == "VAULT_PATH_OUTSIDE"


def test_aceita_nome_fora_do_bmp_no_limite_de_bytes(layout: VaultLayout) -> None:
    nome = "\U00020000" * 63  # 252 bytes UTF-8, 126 unidades UTF-16
    check_name(nome)
    assert layout.entrada_path(nome).name == nome


def test_mede_a_forma_nfd_em_bytes(layout: VaultLayout) -> None:
    nfc_85 = "á" * 85  # NFC: 170 bytes; NFD: 255 bytes (aceito)
    nfc_86 = "á" * 86  # NFC: 172 bytes; NFD: 258 bytes (recusado)
    for forma in ("NFC", "NFD"):
        check_name(unicodedata.normalize(forma, nfc_85))  # type: ignore[arg-type]
    for forma in ("NFC", "NFD"):
        with pytest.raises(InputError) as caught:
            check_name(unicodedata.normalize(forma, nfc_86))  # type: ignore[arg-type]
        assert caught.value.code == "VAULT_PATH_OUTSIDE"
        assert str(caught.value) == _MENSAGEM
    assert layout.entrada_path(nfc_85).name == nfc_85


@pytest.mark.parametrize(
    "barra",
    [
        "\u2215",  # DIVISION SLASH
        "\u2044",  # FRACTION SLASH
        "\u29f8",  # BIG SOLIDUS
        "\u29f9",  # BIG REVERSE SOLIDUS
        "\ufe68",  # SMALL REVERSE SOLIDUS
    ],
    ids=lambda c: f"U+{ord(c):04X}",
)
def test_recusa_barras_falsas(barra: str, layout: VaultLayout) -> None:
    nome = f"a{barra}b.md"
    with pytest.raises(InputError) as pelo_check:
        check_name(nome, ".md")
    assert pelo_check.value.code == "VAULT_PATH_OUTSIDE"
    assert str(pelo_check.value) == _MENSAGEM
    with pytest.raises(InputError) as pela_nota:
        layout.note_path("documentos", nome)
    assert pela_nota.value.code == "VAULT_PATH_OUTSIDE"


def test_aceita_nomes_legitimos_de_sempre(layout: VaultLayout) -> None:
    for nome in ("Lei nº 13.709.md", "1ª Turma.md", "ação.md", "日本語.md"):
        for forma in ("NFC", "NFD"):
            escrito = unicodedata.normalize(forma, nome)  # type: ignore[arg-type]
            check_name(escrito, ".md")
            assert layout.note_path("documentos", escrito).name == escrito
