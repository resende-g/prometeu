"""Fechamento do gate G (G14): ingestão → índice → consultas, ponta a ponta, pela CLI de verdade.

Tudo sintético e gerado aqui: PDF, EPUB e DOCX saem dos geradores de ``tests/support`` com
citações inventadas (lei com artigo, REsp, súmula com tribunal, órgão, obra com ISBN válido e
autor), mais duas notas do usuário (wikilink e tag no frontmatter) e uma URL. ``prometeu ingest``
e ``prometeu index`` rodam em **subprocessos** (``python -m prometeu``) com a rede bloqueada por
um ``sitecustomize`` (também no filho do filho) e prazo em cada chamada. As consultas leem o
índice criado por esses processos, pela API pública (``ConsultasSQLite``).

Cada documento leva uma palavra-canário: ela prova que texto de documento nunca aparece em
``stdout``/``stderr`` além do previsto (nomes de arquivo e de nota, contagens e códigos).
"""

import json
import os
import re
import sqlite3
import subprocess
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

import pytest
from tests.support.docx import paragraph, write_docx
from tests.support.epub import EpubChapter, write_epub
from tests.support.grafo_dump import dump_canonico
from tests.support.pdf import TextLine, write_pdf

from prometeu.graph.consultas import ConsultasSQLite
from prometeu.graph.modelo import TipoAresta, TipoNo
from prometeu.markdown.frontmatter import parse

RAIZ = Path(__file__).resolve().parents[2]
DB = Path(".prometeu") / "indice.sqlite"
PASTAS_DE_ENTIDADE = ("normas", "julgados", "orgaos", "obras", "pessoas")

CANARIO_PDF = "canariopdfg14"
CANARIO_EPUB = "canarioepubg14"
CANARIO_DOCX = "canariodocxg14"
CANARIO_NOTA = "canarionotag14"
CANARIOS = (CANARIO_PDF, CANARIO_EPUB, CANARIO_DOCX, CANARIO_NOTA)

ART7 = "norma-lei-13709-2018-art-7"
LEI = "norma-lei-13709-2018"
RESP = "julgado-stj-resp-1234567"
SUMULA = "julgado-stj-sumula-123"
ANPD = "orgao-anpd"
STJ = "orgao-stj"
OBRA = "obra-isbn-9788547201234"
TAG = "tag-lgpd"

_SITECUSTOMIZE = textwrap.dedent(
    """\
    import os
    import socket

    _LOG = os.environ["PROMETEU_TESTE_REDE_LOG"]


    def _bloquear(operacao, destino):
        with open(_LOG, "a", encoding="utf-8") as arquivo:
            arquivo.write(f"{operacao} {destino!r}\\n")
        raise OSError("Acesso à rede bloqueado pelo teste G14")


    def _connect(self, address):
        _bloquear("connect", address)


    def _connect_ex(self, address):
        _bloquear("connect_ex", address)


    def _create_connection(address, *args, **kwargs):
        _bloquear("create_connection", address)


    def _getaddrinfo(host, *args, **kwargs):
        _bloquear("getaddrinfo", host)


    socket.socket.connect = _connect
    socket.socket.connect_ex = _connect_ex
    socket.create_connection = _create_connection
    socket.getaddrinfo = _getaddrinfo
    """
)


@dataclass(frozen=True)
class Cenario:
    """Um vault ingerido e indexado pela CLI, com a saída de cada passo."""

    vault: Path
    ambiente: dict[str, str]
    log_rede: Path
    ingest: subprocess.CompletedProcess[str]
    index: subprocess.CompletedProcess[str]
    arquivos_antes_do_index: frozenset[str]

    @property
    def db(self) -> Path:
        return self.vault / DB


def _ambiente_sem_rede(pasta: Path) -> tuple[dict[str, str], Path]:
    pasta.mkdir(parents=True)
    (pasta / "sitecustomize.py").write_text(_SITECUSTOMIZE, encoding="utf-8", newline="\n")
    log = pasta / "tentativas_rede.log"
    log.write_text("", encoding="utf-8")
    ambiente = dict(os.environ)
    ambiente["PYTHONPATH"] = os.pathsep.join(
        [str(pasta), str(RAIZ / "src"), *filter(None, [os.environ.get("PYTHONPATH")])]
    )
    ambiente["PROMETEU_TESTE_REDE_LOG"] = str(log)
    ambiente["PYTHONUTF8"] = "1"
    return ambiente, log


def _prometeu(
    argumentos: list[str | Path], ambiente: dict[str, str]
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "prometeu", *map(str, argumentos)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=300,
        env=ambiente,
        cwd=RAIZ,
        check=False,
    )


def _gerar_documentos(pasta: Path) -> list[Path]:
    pasta.mkdir(parents=True)
    pdf = write_pdf(
        pasta / "protecao.pdf",
        [
            [
                TextLine("Proteção de dados", 72, 770, 20, bold=True),
                TextLine(
                    f"O tratamento segue o art. 7º da Lei 13.709/2018 ({CANARIO_PDF}).", 72, 730
                ),
                TextLine("O REsp 1.234.567/SP firmou tese sobre o tema.", 72, 690),
            ]
        ],
        metadata={"Title": "Proteção de dados"},
    )
    epub = write_epub(
        pasta / "consumo.epub",
        [
            EpubChapter(
                "c1.xhtml",
                "<h1>Consumo e privacidade</h1>"
                f"<p>A Súmula 123 do STJ foi aplicada pela ANPD ({CANARIO_EPUB}).</p>"
                "<p>Fonte: https://exemplo.invalid/fonte e o art. 7º da Lei 13.709/2018.</p>"
                "<h2>Referências</h2>"
                "<p>DINIZ, Maria Helena. Direito Civil. São Paulo: Saraiva, 2020. "
                "ISBN 978-85-472-0123-4.</p>",
            )
        ],
        title="Consumo e privacidade",
    )
    docx = write_docx(
        pasta / "fundamentos.docx",
        paragraph("Fundamentos", style="Heading1")
        + paragraph(f"O art. 7º da Lei 13.709/2018 e a ANPD ({CANARIO_DOCX})."),
    )
    return [pdf, epub, docx]


def _montar(base: Path) -> Cenario:
    """Gera os documentos, escreve as notas do usuário, roda ``ingest`` e depois ``index``."""
    ambiente, log = _ambiente_sem_rede(base / "rede")
    entradas = _gerar_documentos(base / "entrada")
    vault = base / "vault"
    vault.mkdir()
    (vault / "Minhas ideias.md").write_text(
        "---\ntags: [lgpd]\n---\n# Minhas ideias\n\nVeja [[Outra nota]] depois.\n",
        encoding="utf-8",
        newline="\n",
    )
    (vault / "Outra nota.md").write_text(
        f"# Outra nota\n\nRascunho de {CANARIO_NOTA}.\n", encoding="utf-8", newline="\n"
    )
    ingest = _prometeu(["ingest", *entradas, "--vault", vault], ambiente)
    antes = frozenset(_arquivos(vault))
    index = _prometeu(["index", "--vault", vault], ambiente)
    return Cenario(vault, ambiente, log, ingest, index, antes)


def _arquivos(vault: Path) -> dict[str, int]:
    """Todo arquivo do vault fora de ``.prometeu/``: caminho relativo → mtime_ns."""
    return {
        p.relative_to(vault).as_posix(): p.stat().st_mtime_ns
        for p in sorted(vault.rglob("*"))
        if p.is_file() and ".prometeu" not in p.relative_to(vault).parts
    }


def _ids_dos_documentos(vault: Path) -> dict[str, str]:
    """Título → id (``doc-…``) lidos do frontmatter das notas geradas pela ingestão.

    A ingestão organiza por assunto (gate J): as notas podem estar em ``documentos/<assunto>/``.
    """
    ids: dict[str, str] = {}
    for nota in sorted((vault / "prometeu" / "documentos").rglob("*.md")):
        dados, _ = parse(nota.read_text(encoding="utf-8"))
        ids[str(dados["titulo"])] = str(dados["id"])
    return ids


def _id_da_nota(consultas: ConsultasSQLite, titulo: str) -> str:
    achados = consultas.buscar(titulo, tipos=frozenset({TipoNo.DOCUMENTO})).itens
    (achado,) = [a for a in achados if a.titulo == titulo]
    return achado.id


def _sem_texto_de_documento(*saidas: subprocess.CompletedProcess[str]) -> None:
    for saida in saidas:
        tudo = saida.stdout + saida.stderr
        assert not [c for c in CANARIOS if c in tudo], "texto de documento na saída"
        assert "Lei 13.709" not in tudo or "->" in tudo  # só o nome de nota previsto
        assert "REsp 1.234.567/SP firmou" not in tudo
        assert "tratamento segue" not in tudo


@pytest.fixture(scope="module")
def cenario(tmp_path_factory: pytest.TempPathFactory) -> Cenario:
    return _montar(tmp_path_factory.mktemp("g14"))


# --- o teste que falha primeiro (tdd.md, G14) ----------------------------------------------------


def test_ingestao_indice_consultas(cenario: Cenario) -> None:
    # 1. códigos de saída e saída sem texto de documento
    assert cenario.ingest.returncode == 0, cenario.ingest.stdout + cenario.ingest.stderr
    assert cenario.index.returncode == 0, cenario.index.stdout + cenario.index.stderr
    assert "3 arquivo(s): 3 sem falha, 0 com falha." in cenario.ingest.stdout
    assert "Indexação concluída: " in cenario.index.stdout
    assert cenario.ingest.stderr == "" and cenario.index.stderr == ""
    _sem_texto_de_documento(cenario.ingest, cenario.index)
    assert str(cenario.vault.parent) not in cenario.index.stdout + cenario.index.stderr
    assert cenario.log_rede.read_text(encoding="utf-8") == ""  # nenhuma tentativa de rede

    # 2. o índice nasce em .prometeu/ e nada mais é criado fora do layout
    assert cenario.db.is_file()
    assert not [p for p in cenario.vault.rglob("*.sqlite") if p != cenario.db]

    # 3. as notas de entidade: só nas 5 pastas, uma por entidade citada; tag e URL não têm nota
    depois = set(_arquivos(cenario.vault))
    criados = sorted(depois - cenario.arquivos_antes_do_index)
    assert criados, "o indexador não criou nenhuma nota de entidade"
    for caminho in criados:
        partes = caminho.split("/")
        assert partes[0] == "prometeu" and partes[1] in PASTAS_DE_ENTIDADE and len(partes) == 3, (
            caminho
        )
    esperadas = {
        "prometeu/normas/lei-13709-2018.md",
        "prometeu/normas/lei-13709-2018-art-7.md",
        "prometeu/julgados/stj-resp-1234567.md",
        "prometeu/julgados/stj-sumula-123.md",
        "prometeu/orgaos/anpd.md",
        "prometeu/orgaos/stj.md",
        "prometeu/obras/isbn-9788547201234.md",
    }
    assert esperadas <= set(criados)
    assert {c.split("/")[1] for c in criados} == set(PASTAS_DE_ENTIDADE)
    assert len([c for c in criados if c.startswith("prometeu/pessoas/")]) == 2

    ids = _ids_dos_documentos(cenario.vault)
    # gate J: os documentos sobre LGPD foram para a pasta do assunto
    assert any((cenario.vault / "prometeu" / "documentos" / "Proteção de dados").glob("*.md"))
    assert set(ids) == {"Proteção de dados", "Consumo e privacidade", "Fundamentos"}
    pdf, epub, docx = ids["Proteção de dados"], ids["Consumo e privacidade"], ids["Fundamentos"]
    nota_art7 = (cenario.vault / "prometeu/normas/lei-13709-2018-art-7.md").read_text("utf-8")
    assert "Citado em" in nota_art7
    assert all(f"[[{doc}" in nota_art7 or doc in nota_art7 for doc in (pdf, epub, docx))

    with ConsultasSQLite(cenario.db) as consultas:
        # 4. buscar: o texto dos três documentos e da nota do usuário está no FTS
        for canario, doc in [(CANARIO_PDF, pdf), (CANARIO_EPUB, epub), (CANARIO_DOCX, docx)]:
            achados = consultas.buscar(canario).itens
            assert [a.id.split("#")[0] for a in achados] == [doc]
            assert canario in consultas.ler_nota(achados[0].id).texto
        (na_nota,) = consultas.buscar(CANARIO_NOTA).itens
        assert na_nota.nota == "Outra nota.md"
        trechos = frozenset({TipoNo.TRECHO})
        sumula = consultas.buscar("Súmula 123 STJ", tipos=trechos).itens
        assert [a.id.split("#")[0] for a in sumula] == [epub]

        # 5. ler_nota: texto da nota e o que foi citado
        pagina = consultas.ler_nota(pdf)
        assert pagina.titulo == "Proteção de dados" and pagina.tipo is TipoNo.DOCUMENTO
        assert pagina.caminho is not None and pagina.caminho.startswith("prometeu/documentos/")
        assert "art. 7º da Lei 13.709/2018" in pagina.texto and "REsp 1.234.567/SP" in pagina.texto
        minhas = _id_da_nota(consultas, "Minhas ideias")
        assert consultas.ler_nota(minhas).tags == ("lgpd",)

        # 6. listar_entidades: cada tipo traz o que foi citado, com o número de documentos
        def por_tipo(tipo: TipoNo) -> dict[str, tuple[int, int]]:
            itens = consultas.listar_entidades(tipo).itens
            return {i.id: (i.documentos, i.ocorrencias) for i in itens}

        normas = por_tipo(TipoNo.NORMA)
        assert set(normas) == {ART7, LEI} and normas[ART7][0] == 3
        assert set(por_tipo(TipoNo.JULGADO)) == {RESP, SUMULA}
        assert set(por_tipo(TipoNo.ORGAO)) == {ANPD, STJ}
        assert por_tipo(TipoNo.ORGAO)[ANPD][0] == 2
        assert set(por_tipo(TipoNo.OBRA)) == {OBRA}
        assert len(por_tipo(TipoNo.PESSOA)) == 2
        (url,) = consultas.listar_entidades(TipoNo.URL).itens
        assert url.titulo == "https://exemplo.invalid/fonte"
        assert [(t.id, t.tag, t.documentos) for t in consultas.listar_tags().itens] == [
            (TAG, "lgpd", 1)
        ]
        nomes = consultas.listar_entidades(TipoNo.NORMA, prefixo="Lei 13.709/2018, art")
        assert [i.id for i in nomes.itens] == [ART7]

        # 7. vizinhança: a norma citada liga os três documentos, a um salto
        viz = consultas.vizinhanca(ART7, saltos=1)
        distancias = {n.id: n.distancia for n in viz.nos}
        assert distancias[ART7] == 0
        assert all(distancias[doc] == 1 for doc in (pdf, epub, docx))
        assert distancias[LEI] == 1
        assert {(a.origem, a.destino, a.tipo) for a in viz.arestas} >= {
            (pdf, ART7, TipoAresta.CITA),
            (epub, ART7, TipoAresta.CITA),
            (docx, ART7, TipoAresta.CITA),
            (ART7, LEI, TipoAresta.PARTE_DE),
        }

        # 8. caminho: do PDF ao EPUB, passando pela norma, com evidência em cada passo
        caminho = consultas.caminho(pdf, epub)
        assert caminho is not None and len(caminho.passos) == 2
        assert {(p.origem, p.destino) for p in caminho.passos} == {(pdf, ART7), (epub, ART7)}
        notas_dos_documentos = {
            pdf: consultas.ler_nota(pdf).caminho,
            epub: consultas.ler_nota(epub).caminho,
        }
        for passo in caminho.passos:
            assert passo.tipo is TipoAresta.CITA and passo.evidencia is not None
            assert passo.evidencia.regra == "normas" and passo.evidencia.regra_versao >= 1
            assert passo.evidencia.nota == notas_dos_documentos[passo.origem]
            assert passo.evidencia.inicio < passo.evidencia.fim
        # ... e entre as notas do usuário, pelo wikilink
        outra = _id_da_nota(consultas, "Outra nota")
        elo = consultas.caminho(minhas, outra)
        assert elo is not None and len(elo.passos) == 1
        assert elo.passos[0].tipo is TipoAresta.LINKA and elo.passos[0].evidencia is not None
        assert elo.passos[0].evidencia.nota == "Minhas ideias.md"
        assert elo.passos[0].evidencia.regra == "links"
        assert consultas.caminho(pdf, outra) is None  # sem ponte: grafos separados

        # 9. relacionados: quem compartilha entidades com o PDF
        relacionados = {r.id: r for r in consultas.relacionados(pdf)}
        assert set(relacionados) == {epub, docx}
        assert all(r.compartilhadas == 1 and 0 < r.jaccard <= 1 for r in relacionados.values())

        # 10. estatísticas
        estat = consultas.estatisticas()
        for tipo, quantos in {
            "norma": 2,
            "julgado": 2,
            "orgao": 2,
            "obra": 1,
            "pessoa": 2,
            "tag": 1,
            "url": 1,
        }.items():
            assert estat.nos_por_tipo[tipo] == quantos, tipo
        assert estat.nos_por_tipo["documento"] >= 5
        assert estat.arestas_por_tipo["cita"] == 6
        assert estat.arestas_por_tipo["linka"] == 1
        assert estat.avisos_por_codigo == {}
        assert estat.indice.geracao >= 1

        # 11. toda aresta tem evidência: arquivo, trecho com posição e regra; o trecho confere
        arestas = _arestas_com_evidencia(cenario.db)
        assert len(arestas) >= 19
        for a in arestas:
            assert a.arquivo is not None and a.trecho and a.regra and a.regra_versao >= 1, a
            assert 0 <= a.inicio < a.fim, a
            assert (cenario.vault / a.arquivo).is_file(), a
        esperado_do_trecho = {
            ART7: "art. 7º da Lei 13.709/2018",
            RESP: "REsp 1.234.567/SP",
            SUMULA: "Súmula 123 do STJ",
            OBRA: "ISBN 978-85-472-0123-4",
        }
        conferidas = 0
        for a in arestas:
            if a.tipo == "cita" and a.destino in esperado_do_trecho:
                texto = consultas.ler_nota(a.trecho).texto
                assert texto[a.inicio : a.fim] == esperado_do_trecho[a.destino], a
                conferidas += 1
        assert conferidas == 6  # a norma em 3 documentos, o REsp, a súmula e a obra
        regras = {a.regra for a in arestas}
        assert {"normas", "julgados", "orgaos", "obras", "pessoas", "urls", "tags", "links"} <= (
            regras
        )


@dataclass(frozen=True)
class ArestaComEvidencia:
    origem: str
    destino: str
    tipo: str
    arquivo: str | None
    trecho: str
    inicio: int
    fim: int
    regra: str
    regra_versao: int


def _arestas_com_evidencia(db: Path) -> list[ArestaComEvidencia]:
    conexao = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
    try:
        linhas = conexao.execute(
            "SELECT a.origem, a.destino, a.tipo, f.caminho, a.trecho_origem, a.inicio, a.fim, "
            "a.regra, a.regra_versao FROM arestas AS a LEFT JOIN arquivos AS f "
            "ON f.id = a.arquivo_id WHERE a.tipo <> 'contem' ORDER BY 1, 2, 3, 6"
        ).fetchall()
    finally:
        conexao.close()
    return [ArestaComEvidencia(*linha) for linha in linhas]


# --- incremental: nada é reescrito sem mudança; editar uma nota atualiza só ela; rebuild igual ---


def _contagens(saida: str) -> dict[str, int]:
    linha = next(x for x in saida.splitlines() if x.startswith("Indexação concluída"))
    return {nome: int(n) for n, nome in re.findall(r"(\d+) (\w+)\(s\)", linha)}


def test_reindexar_sem_mudanca_edicao_pontual_e_rebuild_equivalente(tmp_path: Path) -> None:
    c = _montar(tmp_path)
    assert c.ingest.returncode == 0 and c.index.returncode == 0
    vault = c.vault

    # a primeira indexação cria as notas de entidade; a seguinte as indexa e converge
    convergencia = _prometeu(["index", "--vault", vault], c.ambiente)
    assert convergencia.returncode == 0, convergencia.stdout + convergencia.stderr
    base_arquivos = _arquivos(vault)
    base_dump = dump_canonico(c.db)

    # sem mudança: nada é reescrito (mtime igual), nada é novo, nada é alterado
    parada = _prometeu(["index", "--vault", vault], c.ambiente)
    assert parada.returncode == 0 and parada.stderr == ""
    contagens = _contagens(parada.stdout)
    assert (contagens["novo"], contagens["alterado"], contagens["removido"]) == (0, 0, 0)
    assert contagens["inalterado"] == len(base_arquivos)
    assert _arquivos(vault) == base_arquivos
    assert dump_canonico(c.db) == base_dump

    # editar uma nota do usuário reindexa só ela
    alvo = vault / "Outra nota.md"
    alvo.write_text(
        f"# Outra nota\n\nRascunho de {CANARIO_NOTA}. Acrescentei novidadeg14.\n",
        encoding="utf-8",
        newline="\n",
    )
    editada = _prometeu(["index", "--vault", vault], c.ambiente)
    assert editada.returncode == 0 and editada.stderr == ""
    contagens = _contagens(editada.stdout)
    assert (contagens["novo"], contagens["alterado"], contagens["removido"]) == (0, 1, 0)
    assert contagens["inalterado"] == len(base_arquivos) - 1
    depois = _arquivos(vault)
    mudaram = {k for k in depois if depois[k] != base_arquivos[k]}
    assert mudaram == {"Outra nota.md"}  # nenhuma outra nota foi tocada (nem as de entidade)
    novo_dump = json.loads(dump_canonico(c.db))
    antigo_dump = json.loads(base_dump)
    sha_antigo = {linha[0]: linha[3] for linha in antigo_dump["arquivos"]}
    sha_novo = {linha[0]: linha[3] for linha in novo_dump["arquivos"]}
    assert {k for k in sha_novo if sha_novo[k] != sha_antigo[k]} == {"Outra nota.md"}
    with ConsultasSQLite(c.db) as consultas:
        assert [a.nota for a in consultas.buscar("novidadeg14").itens] == ["Outra nota.md"]
    _sem_texto_de_documento(editada, parada, convergencia)

    # --rebuild dá exatamente o mesmo dump canônico (incremental == do zero)
    incremental = dump_canonico(c.db)
    reconstruido = _prometeu(["index", "--vault", vault, "--rebuild"], c.ambiente)
    assert reconstruido.returncode == 0, reconstruido.stdout + reconstruido.stderr
    assert "INDEX_SCHEMA_REBUILT" in reconstruido.stdout
    assert dump_canonico(c.db) == incremental
    assert _arquivos(vault) == depois  # reconstruir o índice não toca nas notas
    _sem_texto_de_documento(reconstruido)
    assert c.log_rede.read_text(encoding="utf-8") == ""


def test_vault_so_com_notas_do_usuario_ganha_as_notas_de_entidade(tmp_path: Path) -> None:
    # Vault em que o Prometeu nunca ingeriu nada: sem ``prometeu/``. As notas de entidade das
    # normas e dos julgados citados pelo usuário precisam ser criadas mesmo assim.
    vault = tmp_path / "vault"
    (vault / "notas").mkdir(parents=True)
    (vault / "notas" / "a.md").write_text(
        "# Estudo\n\nO STF julgou a ADPF 130. Art. 7º da Lei 13.709/2018.\n", "utf-8"
    )
    from prometeu.graph.indexer import indexar_vault

    resultado = indexar_vault(vault)
    assert not [a for a in resultado.avisos if a.code == "INDEX_NOTE_SKIPPED"]
    assert (vault / "prometeu" / "julgados" / "stf-adpf-130.md").is_file()
    assert (vault / "prometeu" / "normas" / "lei-13709-2018.md").is_file()
