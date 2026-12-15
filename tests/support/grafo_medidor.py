"""Medidor de precisão e cobertura do grafo (G1).

Compara listas de arestas esperadas (do corpus anotado) com listas extraídas
pelas regras. Calcula TP, FP, FN, precisão e cobertura por regra.
Baseline versionado em JSON canônico (LF, sort_keys).
Regra \"precisão não cai\": falha CI se qualquer regra cair abaixo do baseline.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True, slots=True)
class ArestaChave:
    """Chave de comparação de aresta: (regra, tipo, trecho, inicio, fim, alvo)."""

    regra: str
    tipo: str
    trecho: str
    inicio: int
    fim: int
    alvo: str

    def __lt__(self, other: "ArestaChave") -> bool:
        return (self.regra, self.tipo, self.trecho, self.inicio, self.fim, self.alvo) < (
            other.regra,
            other.tipo,
            other.trecho,
            other.inicio,
            other.fim,
            other.alvo,
        )


@dataclass(frozen=True, slots=True)
class MedidaRegra:
    """Métricas por regra."""

    tp: int = 0
    fp: int = 0
    fn: int = 0
    precisao: float = 0.0
    cobertura: float = 0.0

    @classmethod
    def from_contagens(cls, tp: int, fp: int, fn: int) -> "MedidaRegra":
        precisao = tp / (tp + fp) if (tp + fp) > 0 else 1.0
        cobertura = tp / (tp + fn) if (tp + fn) > 0 else 1.0
        return cls(tp=tp, fp=fp, fn=fn, precisao=precisao, cobertura=cobertura)


@dataclass(frozen=True, slots=True)
class Medida:
    """Resultado completo da medição."""

    regras: dict[str, MedidaRegra]
    total_tp: int
    total_fp: int
    total_fn: int

    @property
    def precisao_global(self) -> float:
        return (
            self.total_tp / (self.total_tp + self.total_fp)
            if (self.total_tp + self.total_fp) > 0
            else 1.0
        )

    @property
    def cobertura_global(self) -> float:
        return (
            self.total_tp / (self.total_tp + self.total_fn)
            if (self.total_tp + self.total_fn) > 0
            else 1.0
        )


@dataclass(frozen=True, slots=True)
class Baseline:
    """Baseline versionado de precisão/cobertura por regra."""

    versao_prometeu: str
    regras: dict[str, dict[str, float | int]]  # regra -> {precisao, cobertura, tp, fp, fn}

    def to_json(self) -> str:
        return (
            json.dumps(
                {"versao_prometeu": self.versao_prometeu, "regras": self.regras},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            )
            + "\n"
        )

    @classmethod
    def from_json(cls, texto: str) -> "Baseline":
        data = json.loads(texto)
        return cls(versao_prometeu=data["versao_prometeu"], regras=data["regras"])

    def get_medida_regra(self, regra: str) -> MedidaRegra:
        d = self.regras.get(regra, {})
        return MedidaRegra.from_contagens(
            tp=int(d.get("tp", 0)),
            fp=int(d.get("fp", 0)),
            fn=int(d.get("fn", 0)),
        )


def _chave_aresta(aresta: dict[str, Any]) -> ArestaChave:
    """Converte dict de aresta do corpus em ArestaChave para comparação."""
    return ArestaChave(
        regra=aresta["regra"],
        tipo=aresta["tipo"],
        trecho=aresta["trecho"],
        inicio=int(aresta["inicio"]),
        fim=int(aresta["fim"]),
        alvo=aresta["alvo"],
    )


def medir(esperadas: list[dict[str, Any]], extraidas: list[dict[str, Any]]) -> Medida:
    """Compara arestas esperadas com extraídas e calcula métricas por regra.

    Args:
        esperadas: Lista de arestas do corpus anotado (dicts com regra,
            tipo, trecho, inicio, fim, alvo).
        extraidas: Lista de arestas extraídas pelas regras (mesmo formato).

    Returns:
        Medida com TP, FP, FN, precisão e cobertura por regra.
    """
    esp_set = {_chave_aresta(a) for a in esperadas}
    ext_set = {_chave_aresta(a) for a in extraidas}

    todas_regras = {a.regra for a in esp_set} | {a.regra for a in ext_set}
    regras: dict[str, MedidaRegra] = {}
    total_tp = total_fp = total_fn = 0

    for regra in sorted(todas_regras):
        esp_regra = {a for a in esp_set if a.regra == regra}
        ext_regra = {a for a in ext_set if a.regra == regra}

        tp = len(esp_regra & ext_regra)
        fp = len(ext_regra - esp_regra)
        fn = len(esp_regra - ext_regra)

        regras[regra] = MedidaRegra.from_contagens(tp, fp, fn)
        total_tp += tp
        total_fp += fp
        total_fn += fn

    return Medida(regras=regras, total_tp=total_tp, total_fp=total_fp, total_fn=total_fn)


def carregar_corpus(caminho: Path) -> list[dict[str, Any]]:
    """Carrega corpus anotado (JSON Lines) e retorna lista de registros."""
    registros = []
    with caminho.open("r", encoding="utf-8") as f:
        for linha in f:
            linha = linha.strip()
            if not linha:
                continue
            registros.append(json.loads(linha))
    return registros


def carregar_baseline(caminho: Path) -> Baseline:
    """Carrega baseline versionado."""
    with caminho.open("r", encoding="utf-8") as f:
        return Baseline.from_json(f.read())


def gravar_baseline(caminho: Path, baseline: Baseline) -> None:
    """Grava baseline versionado (JSON canônico, LF, sort_keys)."""
    caminho.write_text(baseline.to_json(), encoding="utf-8", newline="\n")


def precisao_nao_cai(baseline: Baseline, atual: Medida) -> list[str]:
    """Verifica regra 'precisão não cai' por regra.

    Returns:
        Lista de nomes de regras onde a precisão caiu (vazia se nenhuma caiu).
    """
    caidas = []
    for regra, b in baseline.regras.items():
        if regra not in atual.regras:
            continue
        a = atual.regras[regra]
        b_prec = float(b.get("precisao", 1.0))
        if a.precisao < b_prec - 1e-6:
            caidas.append(regra)
    return caidas


def extrair_arestas_do_corpus(registros: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Extrai as arestas esperadas de uma lista de registros do corpus.

    Ficam de fora as arestas com ``pendente`` (``Q2``, ``Q3``, ``revisar-offset``) e as
    negativas (``alvo`` vazio, a armadilha "não liga"): negativa não é aresta esperada; se a
    regra ligar ali, a aresta extraída não está no esperado e conta como falso positivo.
    """
    arestas = []
    for reg in registros:
        for _regra, lista in reg.get("esperado", {}).items():
            for aresta in lista:
                if aresta.get("pendente") or not aresta.get("alvo"):
                    continue
                arestas.append(aresta)
    return arestas


def gerar_baseline_do_corpus(
    corpus_path: Path, versao: str, extraidas_por_regra: dict[str, list[dict[str, Any]]]
) -> Baseline:
    """Gera baseline a partir do corpus e das extrações atuais (para primeira medição)."""
    registros = carregar_corpus(corpus_path)
    todas_esperadas = extrair_arestas_do_corpus(registros)

    regras: dict[str, dict[str, float | int]] = {}
    for regra, extraidas in extraidas_por_regra.items():
        esperadas_regra = [a for a in todas_esperadas if a["regra"] == regra]
        m = medir(esperadas_regra, extraidas)
        mr = m.regras.get(regra, MedidaRegra())
        regras[regra] = {
            "precisao": mr.precisao,
            "cobertura": mr.cobertura,
            "tp": mr.tp,
            "fp": mr.fp,
            "fn": mr.fn,
        }

    return Baseline(versao_prometeu=versao, regras=regras)
