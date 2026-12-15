"""Regra de URLs (G3): ``menciona`` para URL solta; nó ``url``; **nunca acessa a rede** (T14).

Só Markdown sintético escrito aqui (domínios ``.invalid``); nenhuma fixture do corpus anotado.
"""

import ast
import dataclasses
import hashlib
import socket
import time
from collections.abc import Callable
from pathlib import Path
from typing import NoReturn

import pytest

import prometeu
from prometeu.document.contracts import Severity
from prometeu.graph.modelo import LimitesIndice, NotaLida, TipoAresta, TipoNo
from prometeu.graph.parser import LeitorMarkdown
from prometeu.graph.regras import Extracao, RegraLinks, RegraUrls
from prometeu.markdown.exporter import escape_text

CAB = "---\nprometeu: 1\ntipo: documento\nid: doc-3f2a1c9e\ntitulo: LGPD comentada\n---\n"
DOC = "doc-3f2a1c9e"
CANARIO = "CANARIO_SECRETO_G3"


def ler(texto: str, caminho: str = "nota.md", limites: LimitesIndice | None = None) -> NotaLida:
    return LeitorMarkdown().ler(caminho, texto.encode("utf-8"), limites or LimitesIndice())


def id_url(normalizada: str) -> str:
    return "url-" + hashlib.sha256(normalizada.encode("utf-8")).hexdigest()[:16]


def destinos(extracao: Extracao) -> list[str]:
    return [a.destino for a in extracao.arestas]


@pytest.fixture
def sem_rede(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Troca todo caminho de conexão por erro e registra cada tentativa (T14)."""
    tentativas: list[str] = []

    def bloquear(nome: str) -> Callable[..., NoReturn]:
        def falhar(*_args: object, **_kwargs: object) -> NoReturn:
            tentativas.append(nome)
            raise OSError("Acesso à rede bloqueado pelo teste (T14)")

        return falhar

    for alvo, nome in (
        (socket.socket, "connect"),
        (socket.socket, "connect_ex"),
        (socket, "create_connection"),
        (socket, "getaddrinfo"),
        (socket, "gethostbyname"),
    ):
        monkeypatch.setattr(alvo, nome, bloquear(nome))
    return tentativas


# --- teste que falha primeiro (plano G3, T14) -----------------------------------------------


def test_url_nunca_acessada(sem_rede: list[str]) -> None:
    nota = ler("Veja http://exemplo.invalid/pagina e https://outro.invalid:8443/x?q=1#f agora.\n")

    extracao = RegraUrls().extrair(nota)

    assert sem_rede == []  # nem DNS, nem conexão
    assert isinstance(extracao, Extracao)
    assert [n.tipo for n in extracao.nos] == [TipoNo.URL, TipoNo.URL]
    assert destinos(extracao) == [
        id_url("http://exemplo.invalid/pagina"),
        id_url("https://outro.invalid:8443/x?q=1#f"),
    ]
    assert all(a.tipo is TipoAresta.MENCIONA for a in extracao.arestas)


def test_o_bloqueio_de_rede_do_teste_realmente_bloqueia(sem_rede: list[str]) -> None:
    with pytest.raises(OSError):
        socket.getaddrinfo("exemplo.invalid", 80)

    assert sem_rede == ["getaddrinfo"]


def test_o_modulo_da_regra_nao_importa_nada_de_rede() -> None:
    import prometeu.graph.regras._comum as comum
    import prometeu.graph.regras.urls as urls

    proibidos = {
        "socket",
        "ssl",
        "http",
        "urllib",
        "ftplib",
        "smtplib",
        "requests",
        "httpx",
        "asyncio",
    }
    for modulo in (urls, comum):
        arvore = ast.parse(Path(modulo.__file__ or "").read_text(encoding="utf-8"))
        importados = {
            nome.split(".")[0]
            for no in ast.walk(arvore)
            if isinstance(no, ast.Import)
            for nome in (alias.name for alias in no.names)
        } | {
            (no.module or "").split(".")[0]
            for no in ast.walk(arvore)
            if isinstance(no, ast.ImportFrom)
        }
        assert not importados & proibidos, modulo.__name__


# --- nó url, id e normalização ---------------------------------------------------------------


def test_no_url_e_entidade_compartilhada_com_id_do_hash_da_url_normalizada() -> None:
    nota = ler("Fonte: https://exemplo.invalid/Caminho/Maiusculo?Q=1\n")

    (no,) = RegraUrls().extrair(nota).nos

    normalizada = "https://exemplo.invalid/Caminho/Maiusculo?Q=1"
    assert (no.id, no.tipo, no.titulo) == (id_url(normalizada), TipoNo.URL, normalizada)
    assert no.arquivo is None and no.ancora is None
    assert dict(no.atributos) == {"host": "exemplo.invalid"}


def test_esquema_e_host_ficam_minusculos_e_o_resto_e_preservado() -> None:
    a = RegraUrls().extrair(ler("HTTPS://EXEMPLO.Invalid/Caminho\n"))
    b = RegraUrls().extrair(ler("https://exemplo.invalid/Caminho\n"))
    c = RegraUrls().extrair(ler("https://exemplo.invalid/caminho\n"))

    assert a.nos == b.nos
    assert a.nos[0].id != c.nos[0].id  # o caminho distingue maiúsculas


def test_credenciais_da_url_nao_entram_no_grafo() -> None:
    nota = ler(f"http://usuario:{CANARIO}@exemplo.invalid/x\n")

    extracao = RegraUrls().extrair(nota)

    (no,) = extracao.nos
    assert no.titulo == "http://exemplo.invalid/x"
    assert no.id == id_url("http://exemplo.invalid/x")
    assert CANARIO not in repr(extracao.nos) + repr(extracao.diagnosticos)


def test_url_repetida_gera_um_no_e_uma_ocorrencia_por_aparicao() -> None:
    nota = ler("http://a.invalid/x e de novo http://A.invalid/x\n\n- http://a.invalid/x\n")

    extracao = RegraUrls().extrair(nota)

    assert len(extracao.nos) == 1
    assert len(extracao.arestas) == 3
    assert len({(a.evidencia.trecho, a.evidencia.inicio) for a in extracao.arestas}) == 3


def test_url_com_porta_e_ipv4_e_valida() -> None:
    extracao = RegraUrls().extrair(ler("http://127.0.0.1:8080/ok e http://host:/x\n"))

    assert [n.titulo for n in extracao.nos] == ["http://127.0.0.1:8080/ok", "http://host:/x"]


# --- offsets ----------------------------------------------------------------------------------


def test_evidencia_cobre_exatamente_a_url_no_texto_plano_do_trecho() -> None:
    nota = ler(CAB + "# A\n\nAção: veja http://exemplo.invalid/p, depois fim. ^p-0001\n")

    (aresta,) = RegraUrls().extrair(nota).arestas

    texto = "Ação: veja http://exemplo.invalid/p, depois fim."
    evidencia = aresta.evidencia
    assert texto[evidencia.inicio : evidencia.fim] == "http://exemplo.invalid/p"
    assert aresta.origem == f"{DOC}#^p-0001"
    assert dataclasses.astuple(evidencia) == (
        "nota.md",
        f"{DOC}#^p-0001",
        evidencia.inicio,
        evidencia.fim,
        "urls",
        RegraUrls.versao,
        prometeu.__version__,
    )


@pytest.mark.parametrize(
    ("texto", "url"),
    [
        ("Veja http://a.invalid/x.", "http://a.invalid/x"),
        ("Veja http://a.invalid/x, e mais", "http://a.invalid/x"),
        ("(ver http://a.invalid/x)", "http://a.invalid/x"),
        ("(ver http://a.invalid/x-(y))", "http://a.invalid/x-(y)"),
        ('disse "http://a.invalid/x".', "http://a.invalid/x"),
        ("http://a.invalid/x?a=1&b=2;", "http://a.invalid/x?a=1&b=2"),
        ("é http://a.invalid/x!!", "http://a.invalid/x"),
        ("http://a.invalid/ã", "http://a.invalid/ã"),
    ],
)
def test_pontuacao_final_nao_faz_parte_da_url(texto: str, url: str) -> None:
    nota = ler(texto + "\n")

    (aresta,) = RegraUrls().extrair(nota).arestas

    assert nota.trechos[0].texto[aresta.evidencia.inicio : aresta.evidencia.fim] == url


def test_posicoes_em_code_points_depois_de_emoji_e_acentos() -> None:
    nota = ler("😀 ação http://a.invalid/x\n")

    (aresta,) = RegraUrls().extrair(nota).arestas

    assert (aresta.evidencia.inicio, aresta.evidencia.fim) == (7, 7 + len("http://a.invalid/x"))


# --- URL em link Markdown é linka, não menciona ---------------------------------------------


def test_url_dentro_de_link_markdown_nao_e_mencao_mas_e_linka() -> None:
    nota = ler("Veja [o site](https://exemplo.invalid/a) e [[Outra]].\n")

    urls = RegraUrls().extrair(nota)
    links = RegraLinks().extrair(nota)

    assert urls == Extracao((), (), ())
    assert destinos(links) == ["https://exemplo.invalid/a", "Outra"]
    assert all(a.tipo is TipoAresta.LINKA for a in links.arestas)


def test_texto_visivel_do_link_que_parece_url_tambem_nao_e_mencao() -> None:
    nota = ler(
        "[https://exemplo.invalid/a](https://exemplo.invalid/a) "
        "e [veja http://b.invalid/x aqui](c.md)\n"
    )

    assert RegraUrls().extrair(nota).arestas == ()
    assert destinos(RegraLinks().extrair(nota)) == ["https://exemplo.invalid/a", "c.md"]


def test_link_sem_apelido_e_imagem_com_url_nao_sao_mencoes() -> None:
    nota = ler("[](https://a.invalid/x) e ![](https://b.invalid/i.png)\n")

    assert RegraUrls().extrair(nota).arestas == ()


def test_url_solta_ao_lado_de_link_continua_mencao() -> None:
    nota = ler("[x](https://dentro.invalid/a) fora http://fora.invalid/b\n")

    (aresta,) = RegraUrls().extrair(nota).arestas

    assert aresta.destino == id_url("http://fora.invalid/b")


def test_autolink_entre_sinais_e_url_escapada_pelo_exportador_sao_mencoes() -> None:
    escapada = escape_text("http://exemplo.invalid/p")
    assert "\\" in escapada  # o exportador escapa `http\://`
    nota = ler(f"<https://auto.invalid/a> e {escapada}\n")

    extracao = RegraUrls().extrair(nota)

    assert [n.titulo for n in extracao.nos] == [
        "https://auto.invalid/a",
        "http://exemplo.invalid/p",
    ]


def test_url_em_tabela_e_em_item_e_mencao_e_a_ordem_e_a_do_texto() -> None:
    nota = ler(
        "| a | b |\n| - | - |\n| http://t.invalid/1 | x |\n\n- http://i.invalid/2 e http://i.invalid/3\n"
    )

    extracao = RegraUrls().extrair(nota)

    chaves = [(a.evidencia.trecho, a.evidencia.inicio) for a in extracao.arestas]
    ordem = {f"{nota.id}#{t.ancora}": i for i, t in enumerate(nota.trechos)}
    assert chaves == sorted(chaves, key=lambda c: (ordem[c[0]], c[1]))
    assert [n.titulo for n in extracao.nos] == [
        "http://t.invalid/1",
        "http://i.invalid/2",
        "http://i.invalid/3",
    ]


# --- o que não é URL solta -----------------------------------------------------------------------


@pytest.mark.parametrize(
    "texto",
    [
        "ftp://a.invalid/x mailto:fulano@a.invalid file:///etc/passwd javascript:alert(1)",
        "http:// sozinho e https:///sem-host e http://:80/x e http://@/x",
        "xhttp://a.invalid/x",  # esquema colado em palavra
        "www.exemplo.invalid sem esquema",
        "http//a.invalid/x e http:/a.invalid/x",
        "http://exemplo invalid",
    ],
)
def test_so_http_e_https_com_host_viram_mencao(texto: str) -> None:
    extracao = RegraUrls().extrair(ler(texto + "\n"))

    assert [n.titulo for n in extracao.nos] in ([], ["http://exemplo"])


def test_url_longa_demais_e_ignorada_sem_cortar_pela_metade() -> None:
    longa = "http://a.invalid/" + "x" * 3000

    extracao = RegraUrls().extrair(ler(f"{longa} e http://b.invalid/ok\n"))

    assert [n.titulo for n in extracao.nos] == ["http://b.invalid/ok"]


def test_titulo_do_no_respeita_max_titulo_e_o_id_usa_a_url_inteira() -> None:
    url = "http://a.invalid/" + "y" * 100
    nota = ler(f"{url}\n")

    (no,) = RegraUrls(LimitesIndice(max_titulo=20)).extrair(nota).nos

    assert no.id == id_url(url)
    assert len(no.titulo) == 20 and no.titulo.endswith("…")


# --- pureza, determinismo, limites (T19) --------------------------------------------------------


def test_saida_deterministica_e_independente_de_outras_notas() -> None:
    nota = ler("http://b.invalid/1 http://a.invalid/2\n")
    regra = RegraUrls()

    primeira = regra.extrair(nota)
    regra.extrair(ler("http://z.invalid/9\n", caminho="z.md"))

    assert regra.extrair(nota) == primeira == RegraUrls().extrair(nota)
    assert [n.titulo for n in primeira.nos] == ["http://b.invalid/1", "http://a.invalid/2"]


def test_nota_sem_url_nao_gera_nada() -> None:
    assert RegraUrls().extrair(ler("só texto e [[link]]\n")) == Extracao((), (), ())


def test_max_ocorrencias_mantem_as_primeiras_e_avisa_sem_texto() -> None:
    nota = ler(" ".join(f"http://{CANARIO.lower()}{i}.invalid/x" for i in range(10)) + "\n")

    extracao = RegraUrls(LimitesIndice(max_ocorrencias=3)).extrair(nota)

    assert len(extracao.arestas) == 3 and len(extracao.nos) == 3
    (aviso,) = extracao.diagnosticos
    assert (aviso.code, aviso.severity, aviso.count) == ("INDEX_LIMIT", Severity.WARNING, 7)
    assert CANARIO.lower() not in aviso.message.lower()


@pytest.mark.parametrize(
    "texto",
    [
        "http://" * 20000,
        "https://a.invalid/" * 5000,
        "http://a.invalid/" + "(" * 50000,
        "http://a.invalid/" + ")" * 50000,
        "http://a.invalid/x" + "." * 50000,
        "http://" + "@" * 50000,
        "(http://" * 10000,
    ],
    # ids curtos: o id do teste não pode carregar o payload (conftest descarta ids enormes)
    ids=[
        "esquemas",
        "urls_coladas",
        "abre_parenteses",
        "fecha_parenteses",
        "pontos",
        "arrobas",
        "mix",
    ],
)
def test_texto_repetitivo_termina_depressa_e_com_evidencia_valida(texto: str) -> None:
    nota = ler(texto + "\n")

    inicio = time.monotonic()
    extracao = RegraUrls().extrair(nota)
    duracao = time.monotonic() - inicio

    assert duracao < 0.5
    tamanho = len(nota.trechos[0].texto)
    assert all(0 <= a.evidencia.inicio < a.evidencia.fim <= tamanho for a in extracao.arestas)
    ids = {n.id for n in extracao.nos}
    assert {a.destino for a in extracao.arestas} <= ids
