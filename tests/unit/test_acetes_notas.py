"""Registros do Acetes em notas: o que cada campo vira, repetição, documento e limites."""

import json
import sys
from pathlib import Path
from typing import Any

import pytest
from tests.support.acetes_falso import registro

from prometeu.application import acetes_notas
from prometeu.application.acetes import ler_registro
from prometeu.application.acetes_notas import ESPERA_PELO_TEXTO, Andamento, escrever_notas
from prometeu.graph.modelo import LimitesIndice, Origem
from prometeu.graph.parser import LeitorMarkdown
from prometeu.vault.escritas import NotasEscritas

MARKDOWN = "vaults/leis/prometeu/documentos/lei-1.md"
NOTA_CONVERTIDA = """---
prometeu: 1
tipo: documento
id: doc-7f782ace
titulo: Lei
tags: []
---

# Lei nº 1

Art. 1º Fica criada a biblioteca. ^p-0001

![[prometeu/anexos/lei-1/brasao.png|brasão]]

## Capítulo

- item ^i-0002

```
# fica como está ^p-0001
```

%% prometeu:usuario %%
## Notas

anotação pessoal no Acetes
"""


@pytest.fixture
def notas(tmp_path: Path) -> NotasEscritas:
    (tmp_path / "vault").mkdir()
    return NotasEscritas(tmp_path / "vault", max_bytes=4 * 1024 * 1024)


def _escrever(
    notas: NotasEscritas, *registros: Any, rota: str = "leis", **opcoes: Any
) -> Andamento:
    andamento = Andamento()
    linhas = [r if isinstance(r, bytes) else json.dumps(r).encode() for r in registros]
    escrever_notas(linhas, rota, notas, andamento, **opcoes)
    return andamento


def _texto(notas: NotasEscritas, nome: str, pasta: str = "Acetes/leis") -> str:
    return notas.ler(f"prometeu/notas/{pasta}/{nome}.md").dados.decode("utf-8")


def _montar(**mudancas: Any) -> tuple[str, str]:
    lido = ler_registro(json.dumps(registro(1, **mudancas)).encode())
    assert lido is not None
    return acetes_notas.montar_nota(lido, "leis", None)


# --- conteúdo ----------------------------------------------------------------------------------


def test_campo_curto_e_propriedade_longo_e_secao_e_endereco_e_link(notas: NotasEscritas) -> None:
    feito = _escrever(notas, registro(7))
    assert (feito.criadas, feito.lidos, feito.terminou) == (1, 1, True)
    texto = _texto(notas, "Processo 7")
    assert texto.startswith("---\ntags: [acetes/leis]\n")
    assert '\nrelator: "Des. Fictício"\n' in texto
    assert "\nbusca: lgpd\n" in texto and "\ncoletado em: 2026-12-01\n" in texto
    assert "\n## Ementa\n\nTexto da ementa." in texto
    assert "- [Página de onde veio](https://tribunal.example/busca?p=7)" in texto
    assert "processo:" not in texto  # já é o nome da nota


def test_o_titulo_que_nao_cabe_no_nome_fica_inteiro_na_propriedade() -> None:
    nome, texto = _montar(dados={"numero": "REsp 1.234/SP: súmula #7"})
    assert nome == "REsp 1.234 SP súmula 7"
    assert 'numero: "REsp 1.234/SP: súmula #7"' in texto


@pytest.mark.parametrize(
    ("dados", "nome"),
    [
        ({"orgao": "TJ", "titulo_do_ato": "Portaria 5"}, "Portaria 5"),
        ({"link": "https://a.example", "autor": "Fulana"}, "Fulana"),
        ({"ementa": "palavra " * 30}, ("palavra " * 12).strip()),
        ({"titulo": "Edital… de ２０２６"}, "Edital de 2026"),
        ({"titulo": "CON"}, "Nota CON"),
        ({"titulo": "漢" * 200}, "漢" * 33),
    ],
)
def test_nome_da_nota(dados: dict[str, str], nome: str) -> None:
    assert _montar(dados=dados)[0] == nome


def test_sem_titulo_usa_a_coleta_e_a_identidade() -> None:
    nome, texto = _montar(dados={"link": "https://a.example/x"})
    assert nome.startswith("leis ") and len(nome) == len("leis ") + 8
    assert "- [Link](https://a.example/x)" in texto


def test_nome_reservado_ou_repetido_nao_forja_o_cabecalho() -> None:
    _, texto = _montar(
        dados={
            "nome": "A",
            "prometeu": "1",
            "tipo": "documento",
            "id": "doc-7f782ace",
            "tags": "falsa",
            "acetes": "0" * 32,
            "data_a": "x",
            "data-a": "y",
            "data a": "z",
            "1º campo": "w",
        }
    )
    lida = LeitorMarkdown().ler("prometeu/notas/A.md", texto.encode(), LimitesIndice())
    assert lida.origem is Origem.USUARIO and lida.tags == ("acetes/leis",)
    assert "id no site: doc-7f782ace" in texto and "acetes no site: " in texto
    assert "\ndata a: x\n" in texto and "\ndata a 2: z\n" in texto and "campo 1" in texto


def test_texto_hostil_do_site_sai_escapado() -> None:
    hostil = (
        "[[Nota secreta]] ![x](http://evil.example/p.png) <img src=x onerror=1> #tag %%oculto%%\n"
        "# Título falso\n---\n- [ ] item\n```\ncerca\n" + "enche " * 40
    )
    _, texto = _montar(
        dados={"nome": "A\n---\nprometeu: 1", "relator": "[[x]] <b>", "ementa": hostil},
        pagina_url="javascript:alert(1)",
        documento={"documento_url": "https://a.example/x)[[y]] z", "markdown": None},
    )
    lida = LeitorMarkdown().ler("prometeu/notas/A.md", texto.encode(), LimitesIndice())
    assert lida.origem is Origem.USUARIO
    assert not [li for li in lida.links if "://" not in li.alvo]
    assert [s.titulo for s in lida.secoes] == ["Ementa", "Texto do documento"]
    corpo = texto.split("\n---\n", 1)[1]
    assert "\\[\\[Nota secreta\\]\\]" in corpo and "\\<img" in corpo and "[[" not in corpo
    assert "\n\\# Título falso\n" in corpo and "\n```" not in corpo and "javascript" not in corpo
    assert "evil.example/p.png)" in corpo and "](http://evil" not in corpo


# --- repetição ---------------------------------------------------------------------------------


def test_receber_de_novo_nao_repete_nem_reescreve(notas: NotasEscritas) -> None:
    _escrever(notas, registro(1), registro(2))
    antiga = notas.ler("prometeu/notas/Acetes/leis/Processo 1.md")
    editada = antiga.dados + "\nMinha anotação.\n".encode()
    notas.salvar(antiga.caminho, antiga.versao, editada, pasta="Estudo", titulo="Outro nome")
    feito = _escrever(notas, registro(1), registro(2), registro(3), registro(3))
    assert (feito.criadas, feito.existentes) == (1, 3)
    assert notas.ler("prometeu/notas/Estudo/Outro nome.md").dados == editada
    assert len(notas.caminhos()) == 3


def test_titulos_iguais_ganham_numero_e_depois_a_identidade(notas: NotasEscritas) -> None:
    iguais = [registro(1, dados={"titulo": "Despacho", "n": n}) for n in range(1, 206)]
    feito = _escrever(notas, *iguais)
    assert (feito.criadas, feito.falhas) == (205, 0)
    assert "n: 2\n" in _texto(notas, "Despacho 2")


def test_teto_por_vez_e_continuacao(notas: NotasEscritas) -> None:
    registros = list(map(registro, range(5)))
    primeira = _escrever(notas, *registros, max_notas=3)
    assert (primeira.criadas, primeira.terminou) == (3, False)
    segunda = _escrever(notas, *registros, max_notas=3)
    assert (segunda.criadas, segunda.existentes, segunda.terminou) == (2, 3, True)


def test_linha_invalida_e_contada_e_parar_interrompe(notas: NotasEscritas) -> None:
    feito = _escrever(notas, b"lixo", b"", registro(1))
    assert (feito.invalidos, feito.criadas) == (2, 1)
    parado = _escrever(notas, registro(8), parar=lambda: True)
    assert (parado.criadas, parado.terminou) == (0, False)


# --- documento ---------------------------------------------------------------------------------


def _com_documento(markdown: str | None = MARKDOWN) -> dict[str, Any]:
    documento = {
        "documento_url": "https://a.example/lei.pdf",
        "markdown": markdown,
        "original": "x",
    }
    return registro(1, documento=documento)


def _acervo(tmp_path: Path, conteudo: str = NOTA_CONVERTIDA) -> Path:
    arquivo = tmp_path / "acervo" / MARKDOWN
    arquivo.parent.mkdir(parents=True)
    arquivo.write_text(conteudo, "utf-8")
    return tmp_path / "acervo"


def test_o_texto_convertido_entra_na_nota(tmp_path: Path, notas: NotasEscritas) -> None:
    _escrever(notas, _com_documento(), acervo=_acervo(tmp_path))
    texto = _texto(notas, "Processo 1")
    assert "## Texto do documento\n\n### Lei nº 1\n\nArt. 1º Fica criada a biblioteca.\n" in texto
    assert "#### Capítulo\n\n- item\n" in texto and "# fica como está ^p-0001" in texto
    assert "brasao" not in texto and "anotação pessoal" not in texto and "%%" not in texto
    assert "- [Documento original](https://a.example/lei.pdf)" in texto


def test_o_titulo_generico_do_conversor_nao_entra_na_nota(
    tmp_path: Path, notas: NotasEscritas
) -> None:
    sem_titulo = NOTA_CONVERTIDA.replace("# Lei nº 1\n", "# Documento sem título\n")
    assert sem_titulo != NOTA_CONVERTIDA
    _escrever(notas, _com_documento(), acervo=_acervo(tmp_path, sem_titulo))
    assert "## Texto do documento\n\nArt. 1º Fica criada" in _texto(notas, "Processo 1")


def test_o_texto_que_chega_depois_completa_a_nota_sem_apagar_o_que_foi_escrito(
    tmp_path: Path, notas: NotasEscritas
) -> None:
    acervo = tmp_path / "acervo"
    acervo.mkdir()
    _escrever(notas, _com_documento(None), acervo=acervo)
    nota = notas.ler("prometeu/notas/Acetes/leis/Processo 1.md")
    assert f"\n{ESPERA_PELO_TEXTO}\n".encode() in nota.dados
    editada = nota.dados + "\nMinha anotação.\n".encode()
    notas.salvar(nota.caminho, nota.versao, editada, pasta="Acetes/leis", titulo="Processo 1")
    _acervo(tmp_path)
    feito = _escrever(notas, _com_documento(), acervo=acervo)
    assert (feito.criadas, feito.existentes, feito.completadas) == (0, 1, 1)
    texto = _texto(notas, "Processo 1")
    assert "Fica criada a biblioteca" in texto and ESPERA_PELO_TEXTO not in texto
    assert texto.endswith("\nMinha anotação.\n")
    assert _escrever(notas, _com_documento(), acervo=acervo).completadas == 0


@pytest.mark.parametrize(
    "caminho",
    [
        "vaults/../../segredo.md",
        "/etc/passwd.md",
        "outra/leis/x.md",
        "vaults/leis/prometeu\\documentos\\lei-1.md",
        "vaults//lei-1.md",
        "vaults/leis/pasta.md",
        "vaults/leis/C:x.md",
    ],
)
def test_caminho_de_documento_fora_do_acervo_nao_e_lido(
    tmp_path: Path, notas: NotasEscritas, caminho: str
) -> None:
    acervo = _acervo(tmp_path)
    (tmp_path / "segredo.md").write_text(NOTA_CONVERTIDA, "utf-8")
    (acervo / "vaults/leis/pasta.md").mkdir()
    _escrever(notas, _com_documento(caminho), acervo=acervo)
    texto = _texto(notas, "Processo 1")
    assert "biblioteca" not in texto and ESPERA_PELO_TEXTO in texto


@pytest.mark.skipif(sys.platform == "win32", reason="symlink exige privilégio")
def test_link_dentro_do_acervo_nao_e_seguido(tmp_path: Path, notas: NotasEscritas) -> None:
    acervo = _acervo(tmp_path)
    (tmp_path / "segredo.md").write_text(NOTA_CONVERTIDA, "utf-8")
    (acervo / "vaults/leis/link.md").symlink_to(tmp_path / "segredo.md")
    (acervo / "vaults/pasta").symlink_to(tmp_path, target_is_directory=True)
    _escrever(notas, _com_documento("vaults/leis/link.md"), acervo=acervo)
    _escrever(
        notas,
        {**_com_documento("vaults/pasta/segredo.md"), "dados": {"nome": "B"}},
        acervo=acervo,
    )
    assert "biblioteca" not in _texto(notas, "Processo 1") + _texto(notas, "B")


def test_documento_grande_demais_ou_ilegivel(tmp_path: Path, notas: NotasEscritas) -> None:
    acervo = _acervo(tmp_path, NOTA_CONVERTIDA + "x" * acetes_notas.MAX_TEXTO_BYTES)
    _escrever(notas, _com_documento(), acervo=acervo)
    assert acetes_notas.TEXTO_GRANDE in _texto(notas, "Processo 1")
    (acervo / MARKDOWN).write_bytes(b"\xff\xfe nada de utf-8")
    _escrever(notas, {**_com_documento(), "dados": {"nome": "B"}}, acervo=acervo)
    assert ESPERA_PELO_TEXTO in _texto(notas, "B")


def test_registro_que_nao_cabe_numa_nota_conta_como_falha(
    notas: NotasEscritas, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(acetes_notas, "MAX_NOTA_BYTES", 300)
    feito = _escrever(notas, registro(1), registro(2, dados={"nome": "curta"}, pagina_url=""))
    assert (feito.falhas, feito.criadas) == (1, 1)


@pytest.mark.parametrize(
    ("arquivo", "nome"),
    [("stj-juris.jsonl", "stj-juris"), ("coleta-12.JSONL", "coleta-12"), ("..jsonl", "coleta")],
)
def test_nome_da_coleta_vinda_de_arquivo(arquivo: str, nome: str) -> None:
    assert acetes_notas.nome_do_arquivo(arquivo) == nome
