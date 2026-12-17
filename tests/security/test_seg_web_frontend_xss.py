"""T12 (gate I, I9): contrato do painel Markdown contra XSS, verificado no repositório.

A sanitização mora no front (``PainelMarkdown.tsx``: Markdown vira elementos React, sem HTML
bruto), e o comportamento é medido pelo Vitest com o corpus ``tests/fixtures/xss/``. O
servidor devolve título e texto como dado em JSON (``test_seg_web_csp.py``). Estes testes
travam as duas pontas: nenhum canal de HTML bruto no código do front e os casos do Vitest
que provam escape e ``rel`` nos links (rodados no job ``web`` do CI).
"""

import json
import re
from pathlib import Path

_RAIZ = Path(__file__).resolve().parents[2]
_FRONT = _RAIZ / "web" / "frontend"
_PAINEL = _FRONT / "src" / "components" / "PainelMarkdown.tsx"
_TESTE_PAINEL = _FRONT / "src" / "components" / "PainelMarkdown.test.tsx"
_CANAIS_DE_HTML = re.compile(
    r"dangerouslySetInnerHTML|\binnerHTML\b|\bouterHTML\b|insertAdjacentHTML|document\.write"
    r"|\bDOMParser\b|rehype-raw|\beval\s*\(|new Function\s*\("
)


def _fontes_do_front() -> list[Path]:
    return [
        p
        for p in (_FRONT / "src").rglob("*.ts*")
        if ".test." not in p.name and "test" not in p.parts
    ]


def test_front_nao_tem_canal_de_html_bruto() -> None:
    fontes = _fontes_do_front()
    assert _PAINEL in fontes
    achados = {
        p.relative_to(_RAIZ).as_posix(): sorted(set(_CANAIS_DE_HTML.findall(_sem_comentarios(p))))
        for p in fontes
    }
    assert {k: v for k, v in achados.items() if v} == {}


def test_front_nao_depende_de_biblioteca_de_html() -> None:
    pacote = json.loads((_FRONT / "package.json").read_text(encoding="utf-8"))
    dependencias = set(pacote["dependencies"])
    proibidas = {"rehype-raw", "marked", "markdown-it", "showdown", "dompurify", "react-markdown"}
    assert dependencias & proibidas == set()


def test_painel_so_aceita_http_https_e_caminho_interno_nos_links() -> None:
    codigo = _PAINEL.read_text(encoding="utf-8")
    assert 'target="_blank" rel="noopener noreferrer"' in codigo
    assert codigo.count("target=") == 1  # só o link externo abre outra aba
    assert re.search(r"https\?:", codigo)
    assert "javascript" not in _sem_comentarios(_PAINEL).lower()


def test_vitest_cobre_escape_e_rel_dos_links() -> None:
    teste = _TESTE_PAINEL.read_text(encoding="utf-8")
    for caso in (
        "exibe HTML do documento como texto escapado",
        "escapa o HTML de atributo de evento como texto",
        "o título é texto, nunca marcação",
        "link externo abre em outra aba com rel seguro",
        "link interno é preservado sem target nem rel",
        "esquema perigoso vira texto sem link",
    ):
        assert caso in teste, caso


def test_corpus_xss_cobre_os_vetores_principais() -> None:
    corpus = json.loads((_RAIZ / "tests" / "fixtures" / "xss" / "corpus.json").read_text("utf-8"))
    nomes = {p["nome"] for p in corpus["payloads"]}
    assert len(nomes) >= 10
    assert {"script", "img-onerror", "svg-onload", "iframe", "link-javascript"} <= nomes


def _sem_comentarios(caminho: Path) -> str:
    texto = caminho.read_text(encoding="utf-8")
    texto = re.sub(r"/\*.*?\*/", "", texto, flags=re.S)
    return re.sub(r"^\s*//.*$", "", texto, flags=re.M)
