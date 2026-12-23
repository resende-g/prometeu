"""``/api/editor``: o caminho inteiro, do JSON ao arquivo e ao índice."""

import json
from pathlib import Path
from typing import Any

import pytest
from tests.security.seg_apoio import Resposta, requisitar, servidor_web

from prometeu.graph.indexer import indexar_vault

JSON = {"Content-Type": "application/json"}


def _salvar(servidor: Any, **campos: Any) -> Resposta:
    pedido = {"titulo": "Nota", "pasta": "", "tags": [], "propriedades": [], "texto": "", **campos}
    return requisitar(
        servidor, "POST", "/api/editor", cabecalhos=JSON, corpo=json.dumps(pedido).encode()
    )


def _abrir(servidor: Any, caminho: str) -> Resposta:
    from urllib.parse import quote

    return requisitar(servidor, "GET", f"/api/editor?caminho={quote(caminho)}")


def test_criar_abrir_e_indexar(tmp_path: Path) -> None:
    with servidor_web(tmp_path, indexar=True) as servidor:
        feita = _salvar(
            servidor,
            titulo="Consentimento",
            pasta="LGPD",
            tags=["lgpd", "bases-legais", "ação"],
            propriedades=[
                {"nome": "status", "valor": "em revisão: falta ler"},
                {"nome": "data", "valor": "2026-12-22"},
                {"nome": "tipo", "valor": "ideia"},
            ],
            texto="# Título\n\nVer [[Minha nota]].\n",
        )
        assert feita.status == 200
        corpo = feita.json()
        assert corpo["caminho"] == "prometeu/notas/LGPD/Consentimento.md"
        arquivo = servidor.vault / corpo["caminho"]
        assert arquivo.read_text("utf-8") == (
            '---\ntags: [lgpd, bases-legais, "ação"]\nstatus: "em revisão: falta ler"\n'
            "data: 2026-12-22\ntipo: ideia\n---\n\n# Título\n\nVer [[Minha nota]].\n"
        )
        aberta = _abrir(servidor, corpo["caminho"]).json()
        assert aberta["titulo"] == "Consentimento" and aberta["pasta"] == "LGPD"
        assert aberta["tags"] == ["lgpd", "bases-legais", "ação"]
        assert aberta["propriedades"][0] == {"nome": "status", "valor": "em revisão: falta ler"}
        assert aberta["texto"] == "# Título\n\nVer [[Minha nota]].\n"
        assert aberta["versao"] == corpo["versao"] and aberta["canvas"] is False
        indexar_vault(servidor.vault)
        nota = requisitar(servidor, "GET", f"/api/nota/{corpo['id']}").json()
        assert nota["titulo"] == "Consentimento" and set(nota["tags"]) >= {"lgpd", "ação"}
        assert [link["alvo"] for link in nota["links"]] == ["Minha nota"]
        assert {"nome": "Tipo", "valor": "ideia"} in nota["propriedades"]
        assert requisitar(servidor, "GET", "/api/editor/pastas").json() == {"pastas": ["LGPD"]}


def test_salvar_sem_mudar_nada_devolve_os_mesmos_bytes(tmp_path: Path) -> None:
    original = (
        "---\n# comentário\naliases:\n  - outra\ntags:\n  - a\n  - b\nstatus: 'ok'\n"
        "mapa:\n  x: 1\nlista: [a, b]\ndata: 2026-01-02\n---\n\nTexto\n"
    )
    original = original.replace("# comentário\n", "")
    with servidor_web(tmp_path) as servidor:
        arquivo = servidor.vault / "prometeu" / "notas" / "Antiga.md"
        arquivo.write_text(original, "utf-8", newline="\n")
        aberta = _abrir(servidor, "prometeu/notas/Antiga.md").json()
        assert aberta["mantidas"] == ["aliases", "mapa", "lista"]
        assert [p["nome"] for p in aberta["propriedades"]] == ["status", "data"]
        envio = {k: v for k, v in aberta.items() if k != "mantidas"}
        assert _salvar(servidor, **envio).status == 200
        assert arquivo.read_text("utf-8") == original
        envio["propriedades"] = [{"nome": "status", "valor": "pronto"}]
        envio["tags"] = ["a", "c"]
        assert _salvar(servidor, **envio).status == 200
        novo = arquivo.read_text("utf-8")
        assert "aliases:\n  - outra\ntags: [a, c]\nstatus: pronto\nmapa:\n  x: 1\n" in novo
        assert "data:" not in novo


def test_versao_velha_e_409_e_forcar_guarda_copia(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        nota = _salvar(servidor, titulo="A", texto="um").json()
        (servidor.vault / nota["caminho"]).write_text("fora\n", "utf-8")
        campos = {"caminho": nota["caminho"], "versao": nota["versao"], "titulo": "A"}
        recusada = _salvar(servidor, **campos, texto="dois")
        assert (recusada.status, recusada.json()["codigo"]) == (409, "NOTE_CHANGED")
        feita = _salvar(servidor, **campos, texto="dois", forcar=True).json()
        assert (servidor.vault / feita["copia"]).read_text("utf-8") == "fora\n"


def test_mudar_o_titulo_atualiza_os_links_das_outras_notas(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        velha = _salvar(servidor, titulo="Velha", texto="eu").json()
        outra = _salvar(
            servidor,
            titulo="Outra",
            texto="[[Velha]] [[velha|rótulo]] [[Velha#parte]] [[Velha nota]]\n\n"
            '```\n[[Velha]]\n```\n\n```excalidraw\n{"link":"[[Velha]]"}\n```',
        ).json()
        fora = servidor.vault / "Minha nota.md"
        fora.write_text("[[Velha]]", "utf-8")
        nova = _salvar(
            servidor,
            caminho=velha["caminho"],
            versao=velha["versao"],
            titulo="Nova",
            pasta="Temas",
            texto="eu",
        ).json()
        assert nova["links_atualizados"] == 1
        assert (servidor.vault / outra["caminho"]).read_text("utf-8") == (
            "[[Nova]] [[Nova|rótulo]] [[Nova#parte]] [[Velha nota]]\n\n"
            '```\n[[Velha]]\n```\n\n```excalidraw\n{"link":"[[Nova]]"}\n```\n'
        )
        assert fora.read_text("utf-8") == "[[Velha]]"  # fora de prometeu/notas nada muda


def test_sugestoes_de_link(tmp_path: Path) -> None:
    with servidor_web(tmp_path, indexar=True) as servidor:
        _salvar(servidor, titulo="Ação rescisória", pasta="A")
        _salvar(servidor, titulo="Ação rescisória", pasta="B")
        notas = requisitar(servidor, "GET", "/api/editor/ligar?q=acao").json()["notas"]
        assert {n["alvo"] for n in notas} == {"A/Ação rescisória", "B/Ação rescisória"}
        minha = requisitar(servidor, "GET", "/api/editor/ligar?q=minha").json()["notas"]
        assert minha == [{"alvo": "Minha nota", "titulo": "Minha nota", "pasta": ""}]


def test_canvas_guarda_o_desenho_e_indexa_so_os_textos(tmp_path: Path) -> None:
    desenho = json.dumps({"type": "excalidraw", "elements": [{"id": "coordenadaunica"}]})
    with servidor_web(tmp_path, indexar=True) as servidor:
        nota = _salvar(
            servidor,
            titulo="Mapa",
            canvas=True,
            texto=f"```excalidraw\n{desenho}\n```\n\nHipótese central\n\n- [[Minha nota]]\n",
        ).json()
        assert (
            (servidor.vault / nota["caminho"])
            .read_text("utf-8")
            .startswith("---\ncanvas: true\n---\n\n```excalidraw\n")
        )
        assert _abrir(servidor, nota["caminho"]).json()["canvas"] is True
        indexar_vault(servidor.vault)
        achar = lambda q: requisitar(servidor, "GET", f"/api/buscar?q={q}").json()  # noqa: E731
        assert "coordenadaunica" not in json.dumps(achar("coordenadaunica").get("resultados", []))
        assert nota["id"] in json.dumps(achar("central"))


@pytest.mark.parametrize(
    "campos",
    [
        {"tags": ["com espaço"]},
        {"tags": ["x"] * 51},
        {"tags": "x"},
        {"propriedades": [{"nome": "id", "valor": "1"}]},
        {"propriedades": [{"nome": "a: b", "valor": "1"}]},
        {"propriedades": [{"nome": "a", "valor": "1"}, {"nome": "a", "valor": "2"}]},
        {"pasta": "../fora"},
        {"pasta": ".prometeu"},
        {"texto": "a\x00b"},
        {"texto": 3},
        {"canvas": "sim"},
        {"caminho": "Minha nota.md", "versao": "0"},
        {"caminho": "prometeu/notas/../documentos/doc-11111111.md", "versao": "0"},
    ],
)
def test_pedido_hostil_e_400_e_nada_e_escrito(tmp_path: Path, campos: dict[str, Any]) -> None:
    with servidor_web(tmp_path) as servidor:
        antes = sorted(p for p in servidor.vault.rglob("*"))
        assert _salvar(servidor, **campos).status == 400
        assert sorted(p for p in servidor.vault.rglob("*")) == antes


def test_valor_com_quebra_de_linha_nao_injeta_chave(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        nota = _salvar(
            servidor, propriedades=[{"nome": "a", "valor": "x\nprometeu: 1\n---\n# fora"}]
        ).json()
        aberta = _abrir(servidor, nota["caminho"]).json()
        assert aberta["propriedades"] == [{"nome": "a", "valor": "x prometeu: 1 --- # fora"}]


def test_corpo_que_comeca_com_regua_nao_vira_cabecalho(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        nota = _salvar(servidor, texto="---\n\nid: x\n\n---\n").json()
        assert _abrir(servidor, nota["caminho"]).json()["texto"] == "---\n\nid: x\n\n---\n"
        assert _abrir(servidor, nota["caminho"]).json()["propriedades"] == []


def test_cabecalho_ilegivel_e_422_sem_tocar_no_arquivo(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        arquivo = servidor.vault / "prometeu" / "notas" / "Torta.md"
        arquivo.write_text("---\nsem fim\n", "utf-8")
        resposta = _abrir(servidor, "prometeu/notas/Torta.md")
        assert (resposta.status, resposta.json()["codigo"]) == (422, "NOTE_HEADER_INVALID")


def test_metodos_tipos_e_tamanho(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        assert requisitar(servidor, "PUT", "/api/editor").status == 405
        assert requisitar(servidor, "POST", "/api/editor/pastas", corpo=b"").status == 405
        assert requisitar(servidor, "POST", "/api/editor", corpo=b"{}").status == 415
        assert requisitar(servidor, "GET", "/api/editor/nada").status == 404
        lixo = requisitar(servidor, "POST", "/api/editor", cabecalhos=JSON, corpo=b"[1")
        assert lixo.status == 400
        grande = {**JSON, "Content-Length": "99999999"}
        assert requisitar(servidor, "POST", "/api/editor", cabecalhos=grande).status == 413
        sem_token = requisitar(
            servidor, "POST", "/api/editor", token=False, cabecalhos=JSON, corpo=b"{}"
        )
        assert sem_token.status == 401
        outra = {**JSON, "Origin": "http://exemplo.test"}
        assert requisitar(servidor, "POST", "/api/editor", cabecalhos=outra).status == 403


def test_trocar_vault_so_com_o_aplicativo(tmp_path: Path) -> None:
    with servidor_web(tmp_path) as servidor:
        assert requisitar(servidor, "GET", "/api/config").json()["pode_trocar_vault"] is False
        recusa = requisitar(servidor, "POST", "/api/vault/trocar")
        assert (recusa.status, recusa.json()["codigo"]) == (409, "VAULT_SWITCH_NOT_SUPPORTED")
        assert requisitar(servidor, "GET", "/api/vault/trocar").status == 405


def test_trocar_vault_cancelado_libera_a_vaga_e_ocupado_e_429(tmp_path: Path) -> None:
    pedidos: list[int] = []

    def cancelar() -> bool:
        pedidos.append(1)
        return False

    with servidor_web(tmp_path, trocar_vault=cancelar) as servidor:
        assert requisitar(servidor, "GET", "/api/config").json()["pode_trocar_vault"] is True
        for _ in range(2):
            resposta = requisitar(servidor, "POST", "/api/vault/trocar")
            assert (resposta.status, resposta.json()) == (200, {"trocou": False})
        servidor.upload.ingestoes.iniciar("x")
        assert requisitar(servidor, "POST", "/api/vault/trocar").status == 429
        assert len(pedidos) == 2
