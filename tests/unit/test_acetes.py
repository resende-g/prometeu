"""Leitura do painel do Acetes: onde ele está, o que ele tem e cada linha do JSON Lines."""

import json
import sys
from pathlib import Path

import pytest
from tests.support.acetes_falso import CHAVE, jsonl, painel_falso, registro

from prometeu.application import acetes


def _linha(**mudancas: object) -> bytes:
    return json.dumps(registro(1, **mudancas)).encode()


# --- endereço ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "conteudo",
    [
        "",
        "http://localhost:8733/entrar?chave=" + CHAVE,
        "http://192.168.0.2:8733/entrar?chave=" + CHAVE,
        "https://127.0.0.1:8733/entrar?chave=" + CHAVE,
        "http://127.0.0.1:99999/entrar?chave=" + CHAVE,
        "http://127.0.0.1:8733/entrar?chave=curta",
        f"http://127.0.0.1:8733/entrar?chave={CHAVE}\r\nX-Outro: 1",
        f"http://127.0.0.1:8733@evil.example/entrar?chave={CHAVE}",
        "http://127.0.0.1:8733/entrar?chave=" + "a" * 2000,
    ],
)
def test_endereco_fora_do_formato_vale_como_fechado(tmp_path: Path, conteudo: str) -> None:
    (tmp_path / "painel.txt").write_text(conteudo, "ascii")
    with pytest.raises(acetes.AcetesIndisponivel) as erro:
        acetes.achar_painel(tmp_path)
    assert erro.value.codigo == "ACETES_CLOSED"


def test_sem_arquivo_vale_como_fechado(tmp_path: Path) -> None:
    with pytest.raises(acetes.AcetesIndisponivel):
        acetes.achar_painel(tmp_path)


@pytest.mark.skipif(sys.platform == "win32", reason="symlink exige privilégio")
def test_link_no_lugar_do_endereco_nao_e_seguido(tmp_path: Path) -> None:
    (tmp_path / "fora.txt").write_text(f"http://127.0.0.1:8733/entrar?chave={CHAVE}", "ascii")
    (tmp_path / "painel.txt").symlink_to(tmp_path / "fora.txt")
    with pytest.raises(acetes.AcetesIndisponivel):
        acetes.achar_painel(tmp_path)


def test_a_chave_nao_aparece_no_repr(tmp_path: Path) -> None:
    (tmp_path / "painel.txt").write_text(f"http://127.0.0.1:8733/entrar?chave={CHAVE}\n", "ascii")
    painel = acetes.achar_painel(tmp_path)
    assert (painel.porta, painel.chave) == (8733, CHAVE)
    assert CHAVE not in repr(painel)


def test_a_pasta_segue_a_variavel_do_acetes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ACETES_HOME", str(tmp_path / "outra"))
    assert acetes.pasta_do_acetes() == tmp_path / "outra"
    monkeypatch.delenv("ACETES_HOME")
    assert acetes.pasta_do_acetes() == Path.home() / ".acetes"


# --- painel ------------------------------------------------------------------------------------


def test_le_as_coletas_com_o_nome_do_site(tmp_path: Path) -> None:
    with painel_falso(tmp_path) as painel:
        painel.coletas[3] = ("julgados", jsonl(registro(1), registro(2)))
        acervo = acetes.ler_acervo(acetes.achar_painel(tmp_path))
    assert acervo.versao == "0.0.11" and acervo.pasta == tmp_path / "acervo"
    (coleta,) = acervo.coletas
    assert (coleta.id, coleta.rota, coleta.fonte, coleta.registros) == (
        3,
        "julgados",
        "Tribunal",
        2,
    )
    assert coleta.coletando is False


@pytest.mark.parametrize(
    ("campo", "valor", "codigo"),
    [
        ("banco", "fora", "ACETES_ERROR"),
        ("servidor", "nginx", "ACETES_CLOSED"),  # outro programa ficou com a porta
    ],
)
def test_painel_que_nao_serve(tmp_path: Path, campo: str, valor: str, codigo: str) -> None:
    with painel_falso(tmp_path) as painel:
        setattr(painel, campo, valor)
        with pytest.raises(acetes.AcetesIndisponivel) as erro:
            acetes.ler_acervo(acetes.achar_painel(tmp_path))
    assert erro.value.codigo == codigo


def test_painel_fechado_e_chave_velha(tmp_path: Path) -> None:
    with painel_falso(tmp_path) as painel:
        aberto = acetes.achar_painel(tmp_path)
        with pytest.raises(acetes.AcetesIndisponivel) as erro:
            acetes.ler_acervo(acetes.Painel(painel.porta, "outra-chave-qualquer"))
        assert erro.value.codigo == "ACETES_CLOSED"
    with pytest.raises(acetes.AcetesIndisponivel) as erro:
        acetes.ler_acervo(aberto)
    assert erro.value.codigo == "ACETES_CLOSED" and CHAVE not in str(erro.value)


def test_coleta_com_rota_estranha_e_ignorada(tmp_path: Path) -> None:
    with painel_falso(tmp_path) as painel:
        painel.coletas = {1: ("../fora", b""), 2: ("Com Espaço", b""), 3: ("leis", b"")}
        acervo = acetes.ler_acervo(acetes.achar_painel(tmp_path))
    assert [c.rota for c in acervo.coletas] == ["leis"]


def test_linhas_chegam_uma_a_uma_e_a_grande_demais_vem_vazia(tmp_path: Path) -> None:
    grande = b'{"dados": "' + b"x" * (acetes.MAX_LINHA_BYTES * 2 + 5) + b'"}\n'
    with painel_falso(tmp_path) as painel:
        painel.coletas[1] = ("leis", b"a\n\n" + grande + b"b\nc")
        linhas = list(acetes.linhas_da_coleta(acetes.achar_painel(tmp_path), 1))
    assert linhas == [b"a\n", b"", b"b\n", b"c"]
    assert list(acetes.linhas_do_arquivo(b"\xef\xbb\xbfa\n\n" + grande + b"b\nc")) == linhas


def test_painel_que_cai_no_meio_e_coleta_apagada(tmp_path: Path) -> None:
    with painel_falso(tmp_path) as painel:
        painel.coletas[1] = ("leis", jsonl(*map(registro, range(50))))
        painel.cortar_em = 3000
        aberto, lidas = acetes.achar_painel(tmp_path), []
        with pytest.raises(acetes.AcetesIndisponivel) as erro:
            lidas.extend(acetes.linhas_da_coleta(aberto, 1))
        assert erro.value.codigo == "ACETES_CLOSED"
        with pytest.raises(acetes.AcetesIndisponivel) as erro:
            list(acetes.linhas_da_coleta(aberto, 99))
        assert "se ela ainda existe" in str(erro.value)


def test_parar_enquanto_o_acetes_monta_o_arquivo(tmp_path: Path) -> None:
    with painel_falso(tmp_path) as painel:
        painel.coletas[1] = ("leis", jsonl(registro(1)))
        painel.demora_s = 2.0
        aberto = acetes.achar_painel(tmp_path)
        assert list(acetes.linhas_da_coleta(aberto, 1, parar=lambda: True)) == []


# --- linha -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "linha",
    [
        b"",
        b"isto nao e json",
        b"[1, 2]",
        b"\xff\xfe",
        b'{"outra": "coisa"}',
        b'{"dados": {"a": ["lista"]}}',
        b'{"dados": {"a": null, "b": "  "}}',
        b'{"dados": {"a": "x"}, "documento": "texto"}',
        b"[" * 100_000,
    ],
)
def test_linha_fora_do_formato_nao_vira_registro(linha: bytes) -> None:
    assert acetes.ler_registro(linha) is None


def test_a_identidade_nao_depende_da_coleta_nem_da_data() -> None:
    base = acetes.ler_registro(_linha())
    outra = acetes.ler_registro(
        _linha(coletado_em="2027-01-01T00:00:00Z", parametros={"termo": "x"}, pagina_url="")
    )
    mudada = acetes.ler_registro(_linha(dados={"processo": "Processo 2"}))
    assert base is not None and outra is not None and mudada is not None
    assert base.chave == outra.chave != mudada.chave
    assert len(base.chave) == 32


def test_documento_vazio_nao_conta_e_numero_vira_texto() -> None:
    vazio = {"documento_url": None, "markdown": None, "original": None}
    lido = acetes.ler_registro(_linha(dados={"numero": 7, "vazio": None}, documento=vazio))
    assert lido is not None and lido.dados == (("numero", "7"),) and lido.tem_documento is False
