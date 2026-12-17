// Gerador determinístico de um grafo sintético no formato de /api/grafo (sem aleatório do sistema).

const TIPOS = ["documento", "secao", "trecho", "norma", "julgado", "orgao", "obra", "pessoa", "tag", "url"];
const ARESTAS = ["contem", "cita", "linka", "menciona", "autor_de", "marcado_com"];

/** Congruencial linear (Numerical Recipes): mesma semente, mesmo grafo. */
function gerador(semente) {
  let s = semente >>> 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

export function gerarGrafo(totalNos = 10_000, arestasPorNo = 2, semente = 42) {
  const sorteio = gerador(semente);
  const grau = new Array(totalNos).fill(0);
  const arestas = [];
  for (let i = 1; i < totalNos; i++) {
    for (let k = 0; k < arestasPorNo; k++) {
      // Ligação preferencial leve: alvos anteriores, enviesados para os primeiros.
      const j = Math.floor(sorteio() ** 2 * i);
      arestas.push({
        origem: `n${i}`,
        destino: `n${j}`,
        tipo: ARESTAS[Math.floor(sorteio() * ARESTAS.length)],
        ocorrencias: 1,
        intensidade: Math.round(sorteio() * 100) / 100,
      });
      grau[i] += 1;
      grau[j] += 1;
    }
  }
  const nos = grau.map((g, i) => ({
    id: `n${i}`,
    tipo: TIPOS[i % TIPOS.length],
    titulo: `Nó ${i}`,
    distancia: 0,
    grau: g,
    peso: 1 + (g % 7),
    tags: [`tag${i % 25}`],
  }));
  return {
    centro: null,
    nos,
    arestas,
    truncado: false,
    total_nos: totalNos,
    total_arestas: arestas.length,
    geracao: 1,
    limite_aplicado: totalNos,
  };
}
