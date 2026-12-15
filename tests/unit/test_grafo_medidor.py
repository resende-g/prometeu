"""Testes do medidor de precisão/cobertura do grafo (G1).

Testa: TP/FP/FN, regra 'precisão não cai', validação do corpus, vault determinístico.
"""

import json
import tempfile
from pathlib import Path

import pytest
from tests.support.grafo_medidor import (
    ArestaChave,
    Baseline,
    Medida,
    MedidaRegra,
    carregar_baseline,
    carregar_corpus,
    extrair_arestas_do_corpus,
    gravar_baseline,
    medir,
    precisao_nao_cai,
)
from tests.support.vault import VaultConfig, gerar_vault_sintetico

# --- Fixtures de teste ---


@pytest.fixture
def arestas_exemplo() -> tuple[list[dict], list[dict]]:
    """Arestas esperadas e extraídas para teste básico."""
    esperadas = [
        {
            "regra": "normas",
            "tipo": "cita",
            "trecho": "p-0001",
            "inicio": 10,
            "fim": 30,
            "alvo": "norma-lei-13709-2018-art-7",
        },
        {
            "regra": "normas",
            "tipo": "cita",
            "trecho": "p-0002",
            "inicio": 5,
            "fim": 25,
            "alvo": "norma-cf88-art-5",
        },
        {
            "regra": "julgados",
            "tipo": "cita",
            "trecho": "p-0001",
            "inicio": 0,
            "fim": 15,
            "alvo": "julgado-stj-resp-1234567",
        },
        {
            "regra": "orgaos",
            "tipo": "emitida_por",
            "trecho": "p-0001",
            "inicio": 100,
            "fim": 103,
            "alvo": "orgao-stf",
        },
    ]
    extraidas = [
        {
            "regra": "normas",
            "tipo": "cita",
            "trecho": "p-0001",
            "inicio": 10,
            "fim": 30,
            "alvo": "norma-lei-13709-2018-art-7",
        },  # TP
        {
            "regra": "normas",
            "tipo": "cita",
            "trecho": "p-0003",
            "inicio": 0,
            "fim": 10,
            "alvo": "norma-inexistente",
        },  # FP
        {
            "regra": "julgados",
            "tipo": "cita",
            "trecho": "p-0001",
            "inicio": 0,
            "fim": 15,
            "alvo": "julgado-stj-resp-1234567",
        },  # TP
        # orgãos não extraído -> FN
    ]
    return esperadas, extraidas


@pytest.fixture
def baseline_temporario():
    """Cria baseline temporário para teste."""
    baseline = Baseline(
        versao_prometeu="0.2.0-test",
        regras={
            "normas": {"precisao": 0.98, "cobertura": 0.90, "tp": 98, "fp": 2, "fn": 10},
            "julgados": {"precisao": 0.95, "cobertura": 0.85, "tp": 95, "fp": 5, "fn": 15},
            "orgaos": {"precisao": 1.0, "cobertura": 1.0, "tp": 50, "fp": 0, "fn": 0},
        },
    )
    with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
        gravar_baseline(Path(f.name), baseline)
        yield baseline, Path(f.name)
    Path(f.name).unlink(missing_ok=True)


# --- Testes ---


def test_medidor_conta_tp_fp_fn(arestas_exemplo) -> None:
    """Testa que o medidor conta corretamente TP, FP, FN por regra."""
    esperadas, extraidas = arestas_exemplo
    m = medir(esperadas, extraidas)

    # Normas: 1 TP (p-0001), 1 FP (p-0003), 1 FN (p-0002)
    assert m.regras["normas"].tp == 1
    assert m.regras["normas"].fp == 1
    assert m.regras["normas"].fn == 1
    assert abs(m.regras["normas"].precisao - 0.5) < 1e-6
    assert abs(m.regras["normas"].cobertura - 0.5) < 1e-6

    # Julgados: 1 TP, 0 FP, 0 FN
    assert m.regras["julgados"].tp == 1
    assert m.regras["julgados"].fp == 0
    assert m.regras["julgados"].fn == 0
    assert m.regras["julgados"].precisao == 1.0
    assert m.regras["julgados"].cobertura == 1.0

    # Órgãos: 0 TP, 0 FP, 1 FN
    assert m.regras["orgaos"].tp == 0
    assert m.regras["orgaos"].fp == 0
    assert m.regras["orgaos"].fn == 1
    assert m.regras["orgaos"].precisao == 1.0  # 0/0 = 1 por convenção
    assert m.regras["orgaos"].cobertura == 0.0

    # Totais
    assert m.total_tp == 2
    assert m.total_fp == 1
    assert m.total_fn == 2


def test_medidor_sem_esperadas_nem_extraidas() -> None:
    """Testa medidor com listas vazias."""
    m = medir([], [])
    assert m.total_tp == 0
    assert m.total_fp == 0
    assert m.total_fn == 0
    assert m.precisao_global == 1.0
    assert m.cobertura_global == 1.0
    assert m.regras == {}


def test_medidor_apenas_fp() -> None:
    """Testa medidor com apenas falsos positivos."""
    extraidas = [
        {
            "regra": "normas",
            "tipo": "cita",
            "trecho": "p-0001",
            "inicio": 0,
            "fim": 10,
            "alvo": "norma-x",
        },
    ]
    m = medir([], extraidas)
    assert m.regras["normas"].tp == 0
    assert m.regras["normas"].fp == 1
    assert m.regras["normas"].fn == 0
    assert m.regras["normas"].precisao == 0.0
    assert m.regras["normas"].cobertura == 1.0


def test_medidor_apenas_fn() -> None:
    """Testa medidor com apenas falsos negativos."""
    esperadas = [
        {
            "regra": "normas",
            "tipo": "cita",
            "trecho": "p-0001",
            "inicio": 0,
            "fim": 10,
            "alvo": "norma-x",
        },
    ]
    m = medir(esperadas, [])
    assert m.regras["normas"].tp == 0
    assert m.regras["normas"].fp == 0
    assert m.regras["normas"].fn == 1
    assert m.regras["normas"].precisao == 1.0
    assert m.regras["normas"].cobertura == 0.0


def test_precisao_nao_cai_passa(baseline_temporario) -> None:
    """Testa que 'precisão não cai' passa quando precisão atual >= baseline."""
    baseline, _ = baseline_temporario
    # Atual com precisão igual ou maior
    atual = Medida(
        regras={
            "normas": MedidaRegra.from_contagens(tp=100, fp=1, fn=5),  # precisao ~0.99 > 0.98
            "julgados": MedidaRegra.from_contagens(tp=95, fp=5, fn=10),  # precisao ~0.95 == 0.95
            "orgaos": MedidaRegra.from_contagens(tp=50, fp=0, fn=0),  # precisao 1.0 == 1.0
        },
        total_tp=245,
        total_fp=6,
        total_fn=15,
    )
    caidas = precisao_nao_cai(baseline, atual)
    assert caidas == []


def test_precisao_nao_cai_falha(baseline_temporario) -> None:
    """Testa que 'precisão não cai' falha quando precisão atual < baseline."""
    baseline, _ = baseline_temporario
    # Atual com precisão menor em 'normas'
    atual = Medida(
        regras={
            "normas": MedidaRegra.from_contagens(tp=90, fp=10, fn=5),  # precisao 0.90 < 0.98
            "julgados": MedidaRegra.from_contagens(tp=95, fp=5, fn=10),
            "orgaos": MedidaRegra.from_contagens(tp=50, fp=0, fn=0),
        },
        total_tp=235,
        total_fp=15,
        total_fn=15,
    )
    caidas = precisao_nao_cai(baseline, atual)
    assert "normas" in caidas
    assert len(caidas) == 1


def test_precisao_nao_cai_regra_ausente() -> None:
    """Testa que regra ausente no atual não conta como queda."""
    baseline = Baseline(
        versao_prometeu="test", regras={"normas": {"precisao": 0.98, "tp": 98, "fp": 2, "fn": 10}}
    )
    atual = Medida(regras={}, total_tp=0, total_fp=0, total_fn=0)
    caidas = precisao_nao_cai(baseline, atual)
    assert caidas == []


def test_baseline_serializacao_canonica(baseline_temporario) -> None:
    """Testa que baseline serializa em JSON canônico (sort_keys, separators, LF)."""
    baseline, path = baseline_temporario
    texto = path.read_text(encoding="utf-8")
    # Verifica LF
    assert "\r" not in texto
    assert texto.endswith("\n")
    # Verifica sort_keys (chaves em ordem alfabética)
    data = json.loads(texto)
    chaves = list(data.keys())
    assert chaves == sorted(chaves)
    # Verifica separadores compactos
    assert " :" not in texto  # sem espaço após dois-pontos
    assert ", " not in texto  # sem espaço após vírgula


def test_carregar_gravar_baseline_roundtrip(baseline_temporario) -> None:
    """Testa roundtrip carregar -> gravar -> carregar."""
    baseline_orig, path = baseline_temporario
    baseline_carregado = carregar_baseline(path)
    assert baseline_carregado.versao_prometeu == baseline_orig.versao_prometeu
    assert baseline_carregado.regras == baseline_orig.regras


_PENDENTES_VALIDOS = ("Q2", "Q3", "revisar-offset")


def test_corpus_e_valido() -> None:
    """Todo registro do corpus carrega no LeitorMarkdown e as arestas batem com o texto plano.

    Fora dos pendentes, cada aresta guarda o ``texto`` anotado e
    ``Trecho.texto[inicio:fim] == texto`` com ``inicio < fim`` (``fim == 0`` não passa).
    Os mínimos por regra não contam pendentes; o corpus tem notas do usuário.
    """
    from prometeu.graph.modelo import LimitesIndice, Origem
    from prometeu.graph.parser import LeitorMarkdown

    corpus_path = Path(__file__).parent.parent / "fixtures" / "grafo" / "corpus.jsonl"
    if not corpus_path.exists():
        pytest.skip("corpus.jsonl não existe ainda")

    registros = carregar_corpus(corpus_path)
    assert len(registros) > 0, "Corpus vazio"

    leitor = LeitorMarkdown()
    limites = LimitesIndice()
    notas_do_usuario = 0

    # Contadores para validar mínimos G1 (sem pendentes)
    contagem_positiva: dict[str, int] = {
        "normas": 0,
        "julgados": 0,
        "orgaos": 0,
        "obras": 0,
        "pessoas": 0,
        "urls": 0,
        "tags": 0,
        "links": 0,
    }

    for reg in registros:
        assert "arquivo" in reg
        assert "markdown_completo" in reg
        assert "esperado" in reg

        try:
            nota = leitor.ler(reg["arquivo"], reg["markdown_completo"].encode("utf-8"), limites)
        except Exception as e:
            pytest.fail(f"Falha ao ler {reg['arquivo']}: {e}")
        if nota.origem is Origem.USUARIO:
            notas_do_usuario += 1

        # texto plano de cada trecho; as tags do frontmatter vão no pseudotrecho "@tags"
        textos = {t.ancora: t.texto for t in nota.trechos}
        textos["@tags"] = "\n".join(nota.tags)

        for lista, arestas in reg["esperado"].items():
            for aresta in arestas:
                onde = f"{reg['arquivo']} [{lista}] {aresta.get('alvo', '')!r}"
                pendente = aresta.get("pendente")
                assert pendente is None or pendente in _PENDENTES_VALIDOS, (
                    f"pendente inválido em {onde}: {pendente!r}"
                )
                trecho = aresta["trecho"]
                if pendente is None:
                    assert trecho in textos, f"Âncora {trecho} não encontrada em {onde}"
                    anotado = aresta.get("texto")
                    assert isinstance(anotado, str) and anotado, f"sem texto anotado em {onde}"
                    inicio, fim = aresta["inicio"], aresta["fim"]
                    plano = textos[trecho]
                    assert 0 <= inicio < fim <= len(plano), (
                        f"Posição inválida [{inicio}:{fim}] em {onde} (len={len(plano)})"
                    )
                    assert plano[inicio:fim] == anotado, (
                        f"Texto anotado difere do texto plano em {onde}: "
                        f"{plano[inicio:fim]!r} != {anotado!r}"
                    )
                # Conta arestas positivas (alvo não vazio) fora dos pendentes
                if aresta.get("alvo") and pendente is None and lista in contagem_positiva:
                    contagem_positiva[lista] += 1

    # Mínimos G1 por regra, sem contar pendentes
    minimos = {
        "normas": 40,
        "julgados": 30,
        "orgaos": 15,
        "links": 10,
        "urls": 8,
        "obras": 5,
        "pessoas": 5,
    }
    for regra, minimo in minimos.items():
        assert contagem_positiva[regra] >= minimo, f"{regra}: {contagem_positiva[regra]} < {minimo}"
    assert notas_do_usuario >= 10, f"notas do usuário: {notas_do_usuario} < 10"

    # Pendentes Q2/Q3 existem e são ignorados pelo medidor
    pendentes = [
        a.get("pendente")
        for reg in registros
        for arestas in reg["esperado"].values()
        for a in arestas
    ]
    assert pendentes.count("Q2") >= 2, (
        f"Pendentes Q2 esperados ≥ 2, achados {pendentes.count('Q2')}"
    )
    assert pendentes.count("Q3") >= 1, (
        f"Pendentes Q3 esperados ≥ 1, achados {pendentes.count('Q3')}"
    )


def test_vault_sintetico_e_deterministico() -> None:
    """Testa que mesma semente gera vault idêntico (mesmos bytes)."""
    with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
        gerar_vault_sintetico(Path(tmp1), VaultConfig(seed=42, n_documentos=5))
        gerar_vault_sintetico(Path(tmp2), VaultConfig(seed=42, n_documentos=5))

        # Comparar arquivos recursivamente
        def listar_arquivos(raiz: Path) -> list[Path]:
            return sorted(p.relative_to(raiz) for p in raiz.rglob("*") if p.is_file())

        arq1 = listar_arquivos(Path(tmp1))
        arq2 = listar_arquivos(Path(tmp2))
        assert arq1 == arq2, "Estrutura de arquivos difere"

        for rel in arq1:
            conteudo1 = (Path(tmp1) / rel).read_bytes()
            conteudo2 = (Path(tmp2) / rel).read_bytes()
            assert conteudo1 == conteudo2, f"Conteúdo difere em {rel}"


def test_vault_sementes_diferentes_geram_diferentes() -> None:
    """Testa que sementes diferentes geram vaults com documentos diferentes."""
    with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2:
        gerar_vault_sintetico(Path(tmp1), VaultConfig(seed=42, n_documentos=5))
        gerar_vault_sintetico(Path(tmp2), VaultConfig(seed=999, n_documentos=5))

        # Documentos devem ser diferentes (seleção aleatória da lista embaralhada)
        docs1 = {p.name for p in (Path(tmp1) / "prometeu" / "documentos").glob("*.md")}
        docs2 = {p.name for p in (Path(tmp2) / "prometeu" / "documentos").glob("*.md")}

        # Com seeds diferentes, a seleção de 5 documentos de 19 deve ser diferente
        # (probabilidade de colisão total é muito baixa)
        assert docs1 != docs2, "Documentos selecionados são idênticos com seeds diferentes"

        # Vaults determinísticos: mesma seed = mesmos bytes
        with tempfile.TemporaryDirectory() as tmp3:
            gerar_vault_sintetico(Path(tmp3), VaultConfig(seed=42, n_documentos=5))
            docs3 = {p.name for p in (Path(tmp3) / "prometeu" / "documentos").glob("*.md")}
            assert docs1 == docs3, "Mesma seed não produziu mesmos documentos"


def test_aresta_chave_ordenacao() -> None:
    """Testa que ArestaChave é ordenável para conjuntos."""
    a1 = ArestaChave("normas", "cita", "p-0001", 10, 20, "norma-a")
    a2 = ArestaChave("normas", "cita", "p-0001", 5, 15, "norma-b")
    a3 = ArestaChave("julgados", "cita", "p-0001", 0, 10, "julgado-a")

    assert a2 < a1  # inicio menor
    assert a3 < a1  # "julgados" < "normas" lexicograficamente


def test_extrair_arestas_do_corpus() -> None:
    """Testa extração de todas as arestas do corpus."""
    registros = [
        {
            "esperado": {
                "normas": [
                    {
                        "regra": "normas",
                        "tipo": "cita",
                        "trecho": "p-1",
                        "inicio": 0,
                        "fim": 1,
                        "alvo": "n1",
                    }
                ]
            }
        },
        {
            "esperado": {
                "julgados": [
                    {
                        "regra": "julgados",
                        "tipo": "cita",
                        "trecho": "p-2",
                        "inicio": 0,
                        "fim": 1,
                        "alvo": "j1",
                    }
                ]
            }
        },
    ]
    arestas = extrair_arestas_do_corpus(registros)
    assert len(arestas) == 2
    assert arestas[0]["regra"] == "normas"
    assert arestas[1]["regra"] == "julgados"


def _aresta(**extra: object) -> dict:
    base = {
        "regra": "normas",
        "tipo": "cita",
        "trecho": "p-1",
        "inicio": 0,
        "fim": 1,
        "alvo": "n1",
    }
    return {**base, **extra}


def test_extrair_arestas_ignora_pendentes() -> None:
    """Aresta com 'pendente' (Q2, Q3, revisar-offset) não entra no esperado do medidor."""
    registros = [
        {
            "esperado": {
                "normas": [
                    _aresta(),
                    _aresta(inicio=0, fim=0, alvo="n2", pendente="revisar-offset"),
                    _aresta(alvo="n3", pendente="Q2"),
                    _aresta(alvo="n4", pendente="Q3"),
                ]
            }
        },
        {"esperado": {"urls": [_aresta(regra="urls", alvo="u1", pendente="revisar-offset")]}},
    ]
    arestas = extrair_arestas_do_corpus(registros)
    assert [a["alvo"] for a in arestas] == ["n1"]


def test_extrair_arestas_ignora_negativas() -> None:
    """Negativa (alvo vazio, 'não liga') não é aresta esperada: vira FP se a regra ligar."""
    registros = [
        {"esperado": {"normas": [_aresta(), _aresta(alvo="", nota="Esta Lei sozinho não liga")]}}
    ]
    arestas = extrair_arestas_do_corpus(registros)
    assert [a["alvo"] for a in arestas] == ["n1"]


def test_medida_regra_from_contagens() -> None:
    """Testa criação de MedidaRegra a partir de contagens."""
    m = MedidaRegra.from_contagens(tp=10, fp=2, fn=3)
    assert m.tp == 10
    assert m.fp == 2
    assert m.fn == 3
    assert abs(m.precisao - 10 / 12) < 1e-6
    assert abs(m.cobertura - 10 / 13) < 1e-6

    # Caso borda: tp=fp=fn=0
    m0 = MedidaRegra.from_contagens(tp=0, fp=0, fn=0)
    assert m0.precisao == 1.0
    assert m0.cobertura == 1.0

    # Caso borda: tp=0, fp>0
    m_fp = MedidaRegra.from_contagens(tp=0, fp=5, fn=0)
    assert m_fp.precisao == 0.0
    assert m_fp.cobertura == 1.0

    # Caso borda: tp=0, fn>0
    m_fn = MedidaRegra.from_contagens(tp=0, fp=0, fn=5)
    assert m_fn.precisao == 1.0
    assert m_fn.cobertura == 0.0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
