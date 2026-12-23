// Markdown <-> documento do editor.
//
// Regra de ouro: nada do que está no arquivo se perde. Cada bloco lido é escrito de volta e
// comparado com o original, letra por letra e número por número; se algo faltar, o bloco entra no
// documento como `bruto`, em Markdown puro. O que muda é só o estilo das marcas (`*` vira `-`).

import type { Mark, MarkType, Node as No } from "prosemirror-model";
import { esquema } from "./esquema";

const N = esquema.nodes;
const M = esquema.marks;

// --- leitura: linha ------------------------------------------------------------------------------

const PONTUACAO = /[!-/:-@[-`{-~]/u;
const PALAVRA = /[\p{L}\p{N}]/u;
const WIKI = /\[\[([^[\]\n|]{1,400}?)(?:\\?\|([^[\]\n]{0,400}))?\]\]/uy;
const URL_SOLTA = /https?:\/\/[^\s<>"\\[\]|*`]+/iuy;
const QUEBRA_HTML = /<br ?\/?>/iuy;
/** Sintaxe que o editor guarda sem interpretar: imagem, nota embutida, rodapé, comentário, HTML, conta, entidade. */
const CRU = [
  /!\[\[[^[\]\n]{1,800}\]\]/uy,
  /!\[[^\]\n]{0,400}\]\([^)\n]{0,2000}\)/uy,
  /\[\^[^\]\s]{1,60}\](?!\()/uy,
  /%%.+?%%/uy,
  /<!--[\s\S]{0,4000}?-->/uy,
  /<\/?[A-Za-z][^<>\n]{0,1000}>/uy,
  /\$[^\s$\d](?:[^$\n]{0,1000}?[^\s$])?\$(?!\d)/uy,
  /&(?:#\d{1,7}|#x[0-9a-f]{1,6}|[a-z][a-z0-9]{1,30});/iuy,
];
const ANCORA_NO_FIM = /[ \t]\^[A-Za-z0-9-]{1,64}$/u;
function casar(regra: RegExp, texto: string, i: number): RegExpExecArray | null {
  regra.lastIndex = i;
  return regra.exec(texto);
}

const escapado = (texto: string, i: number): boolean => {
  let barras = 0;
  while (texto[i - 1 - barras] === "\\") barras++;
  return barras % 2 === 1;
};

/** Corrida de `*`, `_`, `~~` ou `==` à espera do par. */
interface Corrida {
  c: string;
  n: number;
  total: number;
  abre: boolean;
  fecha: boolean;
}

interface Item {
  no: No | null;
  corrida: Corrida | null;
  marcas: Mark[];
}

/** Casa aberturas e fechos de ênfase, como manda o CommonMark (a pilha de delimitadores). */
function casarEnfase(itens: Item[]): void {
  for (let k = 0; k < itens.length; k++) {
    const f = itens[k]!.corrida;
    while (f !== null && f.fecha && f.n > 0) {
      let j = k - 1;
      for (; j >= 0; j--) {
        const a = itens[j]!.corrida;
        if (a === null || a.n === 0 || a.c !== f.c || !a.abre) continue;
        const ambigua = (a.fecha || f.abre) && (a.total + f.total) % 3 === 0 && a.total % 3 !== 0;
        if (!ambigua || f.c === "~" || f.c === "=") break;
      }
      if (j < 0) break;
      const a = itens[j]!.corrida!;
      const usa = f.c === "~" || f.c === "=" ? 2 : Math.min(2, a.n, f.n);
      const tipo = f.c === "~" ? M.strike! : f.c === "=" ? M.marca! : usa === 2 ? M.strong! : M.em!;
      for (let i = j + 1; i < k; i++) {
        itens[i]!.marcas.push(tipo.create());
        const dentro = itens[i]!.corrida;
        if (dentro !== null) dentro.abre = dentro.fecha = false; // o que sobrou aqui é texto
      }
      a.n -= usa;
      f.n -= usa;
    }
  }
}

function lerLink(texto: string, i: number): { rotulo: string; href: string; titulo: string; fim: number } | null {
  let fundo = 0;
  let meio = -1;
  for (let j = i; j < texto.length && j - i < 4000; j++) {
    const c = texto[j];
    if (c === "\\") j++;
    else if (c === "`") {
      const corrida = /^`+/u.exec(texto.slice(j))![0];
      const fecho = texto.indexOf(corrida, j + corrida.length);
      j = (fecho > 0 ? fecho : j) + corrida.length - 1;
    } else if (c === "[") fundo++;
    else if (c === "]" && --fundo === 0) {
      meio = j;
      break;
    }
  }
  if (meio < 0 || texto[meio + 1] !== "(") return null;
  const destino = /^\(\s*(?:<([^<>\n]*)>|((?:[^\s()\\]|\\.|\([^\s()]*\))*))(?:\s+(?:"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'|\(((?:[^()\\]|\\.)*)\)))?\s*\)/u.exec(texto.slice(meio + 1));
  if (!destino) return null;
  const href = destino[1] ?? destino[2] ?? "";
  if (href === "") return null;
  // O título é gravado sempre entre aspas duplas; as que vierem de dentro de '...' ou (...) são escapadas.
  const titulo = destino[3] ?? (destino[4] ?? destino[5] ?? "").replace(/\\[\s\S]|"/gu, (c) => (c === '"' ? '\\"' : c));
  return { rotulo: texto.slice(i + 1, meio), href, titulo, fim: meio + 1 + destino[0].length };
}

interface ModoLinha {
  /** Dentro de célula: `<br>` é quebra e `\|` em código é barra. */
  celula?: boolean;
  emLink?: boolean;
}

export function lerLinha(texto: string, marcas: readonly Mark[] = [], modo: ModoLinha = {}, fundo = 0): No[] {
  const itens: Item[] = [];
  let solto = "";
  let i = 0;
  const soltar = () => {
    if (solto !== "") itens.push({ no: esquema.text(solto, marcas), corrida: null, marcas: [] });
    solto = "";
  };
  const por = (nos: No | readonly No[], fim: number) => {
    soltar();
    for (const no of Array.isArray(nos) ? (nos as No[]) : [nos as No]) itens.push({ no, corrida: null, marcas: [] });
    i = fim;
  };
  if (fundo > 12) return texto === "" ? [] : [esquema.text(texto, marcas)];
  while (i < texto.length) {
    const c = texto[i]!;
    if (c === "\\" && PONTUACAO.test(texto[i + 1] ?? "")) {
      solto += texto[i + 1]!;
      i += 2;
      continue;
    }
    if (c === "\n") {
      const dura = /(?: {2,}|\\)$/u.exec(solto);
      if (dura) solto = solto.slice(0, dura.index);
      solto = solto.trimEnd();
      por(N.hard_break!.create({ suave: dura === null }, null, marcas), i + 1);
      while (texto[i] === " ") i++;
      continue;
    }
    if (c === "`") {
      const corrida = /^`+/u.exec(texto.slice(i))![0];
      let fim = texto.indexOf(corrida, i + corrida.length);
      while (fim > 0 && texto[fim + corrida.length] === "`") {
        let depois = fim;
        while (texto[depois] === "`") depois++;
        fim = texto.indexOf(corrida, depois);
      }
      if (fim > i + corrida.length - 1 && fim > 0) {
        let codigo = texto.slice(i + corrida.length, fim).replaceAll("\n", " ");
        if (/^ .*[^ ].* $/u.test(codigo) || /^ `|` $/u.test(codigo)) codigo = codigo.replace(/^ | $/gu, "");
        if (modo.celula) codigo = codigo.replaceAll("\\|", "|");
        if (codigo !== "") {
          const fora = marcas.filter((m) => m.type === M.link);
          por(esquema.text(codigo, M.code!.create().addToSet(fora)), fim + corrida.length);
          continue;
        }
      }
      solto += corrida;
      i += corrida.length;
      continue;
    }
    if (c === "[") {
      const w = casar(WIKI, texto, i);
      if (w) {
        por(N.nota_link!.create({ alvo: w[1]!.trim(), rotulo: (w[2] ?? "").trim() }, null, marcas), i + w[0].length);
        continue;
      }
    }
    const br = c === "<" && modo.celula ? casar(QUEBRA_HTML, texto, i) : null;
    if (br) {
      por(N.hard_break!.create(null, null, marcas), i + br[0].length);
      continue;
    }
    if ("![%<$&".includes(c)) {
      let achado: RegExpExecArray | null = null;
      for (const regra of CRU) if ((achado = casar(regra, texto, i))) break;
      if (achado) {
        por(N.cru!.create({ texto: achado[0] }, null, marcas), i + achado[0].length);
        continue;
      }
    }
    if (c === "[" && !modo.emLink) {
      const l = lerLink(texto, i);
      if (l) {
        const m = M.link!.create({ href: l.href, titulo: l.titulo });
        const dentro = lerLinha(l.rotulo, m.addToSet(marcas), { ...modo, emLink: true }, fundo + 1);
        if (dentro.length > 0) {
          por(dentro, l.fim);
          continue;
        }
      }
    }
    if (c === "*" || c === "_" || c === "~" || c === "=") {
      let fim = i;
      while (texto[fim] === c) fim++;
      const n = fim - i;
      const antes = texto[i - 1] ?? " ";
      const depois = texto[fim] ?? " ";
      const abre = !/\s/u.test(depois) && (c !== "_" || !PALAVRA.test(antes));
      const fecha = !/\s/u.test(antes) && (c !== "_" || !PALAVRA.test(depois));
      if ((abre || fecha) && (n === 2 || c === "*" || c === "_")) {
        soltar();
        itens.push({ no: null, corrida: { c, n, total: n, abre, fecha }, marcas: [] });
      } else solto += texto.slice(i, fim);
      i = fim;
      continue;
    }
    if ((c === "h" || c === "H") && !modo.emLink && !PALAVRA.test(texto[i - 1] ?? "")) {
      const url = casar(URL_SOLTA, texto, i)?.[0].replace(/[.,;:!?)\]*_~='’”]+$/u, "");
      if (url !== undefined && /^https?:\/\/[^/]/iu.test(url)) {
        por(esquema.text(url, M.link!.create({ href: url, titulo: "" }).addToSet(marcas)), i + url.length);
        continue;
      }
    }
    solto += c;
    i++;
  }
  soltar();
  casarEnfase(itens);
  const saida: No[] = [];
  for (const { no, corrida, marcas: novas } of itens) {
    const base = no ?? (corrida!.n > 0 ? esquema.text(corrida!.c.repeat(corrida!.n), marcas) : null);
    if (base === null) continue;
    const pronto = base.mark(novas.reduce<readonly Mark[]>((t, m) => m.addToSet(t), base.marks));
    const ultimo = saida.at(-1);
    if (pronto.isText && ultimo?.isText && ultimo.sameMarkup(pronto)) {
      saida[saida.length - 1] = esquema.text(ultimo.text! + pronto.text!, pronto.marks);
    } else saida.push(pronto);
  }
  return saida;
}

/** Texto de um bloco; a âncora do fim (` ^abc`) é guardada como está. */
function conteudo(texto: string, modo: ModoLinha = {}): No[] {
  const ancora = ANCORA_NO_FIM.exec(texto);
  if (!ancora || escapado(texto, ancora.index + 1)) return lerLinha(texto, [], modo);
  return [
    ...lerLinha(texto.slice(0, ancora.index).trimEnd() + " ", [], modo),
    N.cru!.create({ texto: ancora[0].trim() }),
  ];
}

// --- leitura: blocos -----------------------------------------------------------------------------

const CERCA = /^ {0,3}(`{3,}|~{3,})[ \t]*([^`]*)$/u;
const TITULO = /^ {0,3}(#{1,6})(?:[ \t]+(.*?))?(?:[ \t]+#+)?[ \t]*$/u;
const REGUA = /^ {0,3}([-*_])(?:[ \t]*\1){2,}[ \t]*$/u;
const CITACAO = /^ {0,3}>/u;
const ITEM = /^( *)([-*+]|\d{1,9}[.)])(?:( +)(.*))?$/u;
const SEPARADOR = /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$/u;
const SUBLINHADO = /^ {0,3}(?:=+|-+)[ \t]*$/u;
const BLOCO_CRU = /^(?: {0,3}(?:<[A-Za-z/!?]|\[\^[^\]\s]{1,60}\]:|%%|\$\$)| {4}|\^[A-Za-z0-9-]{1,64}\s*$)/u;

const recuo = (linha: string): number => /^ */u.exec(linha)![0].length;
const vazia = (linha: string | undefined): boolean => linha === undefined || linha.trim() === "";

function celulas(linha: string): string[] {
  const partes: string[] = [];
  let atual = "";
  const dentro = linha.trim().replace(/^\|/u, "");
  for (let i = 0; i < dentro.length; i++) {
    const c = dentro[i]!;
    if (c === "\\") {
      atual += c + (dentro[++i] ?? "");
      continue;
    }
    if (c === "|") {
      partes.push(atual.trim());
      atual = "";
    } else atual += c;
  }
  if (atual.trim() !== "") partes.push(atual.trim());
  return partes;
}

function ehTabela(linhas: readonly string[], i: number): boolean {
  const [cabeca, traco] = [linhas[i], linhas[i + 1]];
  return (
    cabeca !== undefined && traco !== undefined && cabeca.includes("|") && traco.includes("-") &&
    SEPARADOR.test(traco) && celulas(cabeca).length === celulas(traco).length
  );
}

function abreBloco(linhas: readonly string[], i: number): boolean {
  const l = linhas[i]!;
  return CERCA.test(l) || TITULO.test(l) || REGUA.test(l) || CITACAO.test(l) || ITEM.test(l) || ehTabela(linhas, i);
}

const bruto = (linhas: readonly string[]): No => N.bruto!.create(null, esquema.text(linhas.join("\n")));

/** Só letras e números: o que tem de sobreviver à ida e à volta, seja qual for a marca usada. */
const essencia = (texto: string): string => (texto.match(/[\p{L}\p{N}]+/gu) ?? []).join("");

/** Lê o bloco que começa em `de`: o nó e a primeira linha depois dele. */
function lerBloco(linhas: readonly string[], de: number, fundo: number): [No, number] {
  const linha = linhas[de]!;
  let i = de + 1;
  const ateVazia = () => {
    while (!vazia(linhas[i])) i++;
    return bruto(linhas.slice(de, i));
  };
  if (fundo > 8) return [ateVazia(), i];
  const cerca = CERCA.exec(linha);
  if (cerca) {
    const fecho = new RegExp(`^ {0,3}${cerca[1]![0]!}{${cerca[1]!.length},}[ \\t]*$`, "u");
    while (i < linhas.length && !fecho.test(linhas[i]!)) i++;
    const codigo = linhas.slice(de + 1, i).join("\n");
    if (i >= linhas.length) return [bruto(linhas.slice(de)), linhas.length];
    const no = N.code_block!.create({ linguagem: cerca[2]!.trim() }, codigo === "" ? null : esquema.text(codigo));
    return [no, i + 1];
  }
  if (BLOCO_CRU.test(linha)) {
    for (const marca of ["%%", "$$"]) {
      if (linha.trimStart().startsWith(marca) && linha.trim().slice(2).includes(marca) === false) {
        const fim = linhas.findIndex((l, j) => j > de && l.includes(marca));
        if (fim > 0) return [bruto(linhas.slice(de, fim + 1)), fim + 1];
      }
    }
    // Comentário ou conta no começo de um parágrafo: o parágrafo é que manda.
    if (!/^ {0,3}(?:%%.*%%|\$\$.*\$\$|<(?:br|strong|em|sup|sub|u|kbd|span)\b).*\S/iu.test(linha) || /^ {4}/u.test(linha)) {
      ateVazia();
      // Continuação recuada da nota de rodapé.
      while (/^ {0,3}\[\^/u.test(linha) && vazia(linhas[i]) && /^ {4}\S/u.test(linhas[i + 1] ?? "")) {
        i++;
        while (!vazia(linhas[i])) i++;
      }
      return [bruto(linhas.slice(de, i)), i];
    }
  }
  const t = TITULO.exec(linha);
  if (t) return [N.heading!.create({ nivel: t[1]!.length }, conteudo(t[2] ?? "")), i];
  if (REGUA.test(linha)) return [N.horizontal_rule!.create(), i];
  if (CITACAO.test(linha)) {
    while (i < linhas.length && CITACAO.test(linhas[i]!)) i++;
    const dentro = linhas.slice(de, i).map((l) => l.replace(/^ {0,3}> ?/u, ""));
    // Destaques ([!note]) têm cabeçalho próprio, que o editor não desenha.
    if (/^\s*\[![A-Za-z-]+\]/u.test(dentro[0]!)) return [bruto(linhas.slice(de, i)), i];
    const nos = lerBlocos(dentro, fundo + 1);
    return [N.blockquote!.create(null, nos.length > 0 ? nos : [N.paragraph!.create()]), i];
  }
  if (ehTabela(linhas, de)) {
    i = de + 2;
    while (!vazia(linhas[i]) && linhas[i]!.includes("|")) i++;
    return [lerTabela(linhas.slice(de, i)), i];
  }
  if (ITEM.test(linha)) return lerLista(linhas, de, fundo);
  while (!vazia(linhas[i]) && !abreBloco(linhas, i)) i++;
  if (SUBLINHADO.test(linhas[i - 1]!) || (!vazia(linhas[i]) && SUBLINHADO.test(linhas[i]!))) {
    if (!vazia(linhas[i]) && SUBLINHADO.test(linhas[i]!)) i++; // título sublinhado com === ou ---
    return [bruto(linhas.slice(de, i)), i];
  }
  const texto = linhas
    .slice(de, i)
    .map((l, k) => (k === 0 ? l.trimStart() : l))
    .join("\n")
    .trimEnd();
  return [N.paragraph!.create(null, conteudo(texto)), i];
}

function lerTabela(linhas: readonly string[]): No {
  // O alinhamento das colunas não tem lugar no editor: a tabela que o usa fica em Markdown puro.
  if (celulas(linhas[1]!).some((s) => s.includes(":"))) return bruto(linhas);
  const cabeca = celulas(linhas[0]!);
  const linhaDe = (valores: readonly string[], tipo: "table_header" | "table_cell") =>
    N.table_row!.create(
      null,
      cabeca.map((_, j) => N[tipo]!.create(null, N.paragraph!.create(null, lerLinha(valores[j] ?? "", [], { celula: true })))),
    );
  return N.table!.create(null, [
    linhaDe(cabeca, "table_header"),
    ...linhas.slice(2).map((l) => linhaDe(celulas(l), "table_cell")),
  ]);
}

function lerLista(linhas: readonly string[], de: number, fundo: number): [No, number] {
  const primeira = ITEM.exec(linhas[de]!)!;
  const base = primeira[1]!.length;
  const numerada = /\d/u.test(primeira[2]!);
  const itens: No[] = [];
  let i = de;
  while (i < linhas.length) {
    const m = ITEM.exec(linhas[i]!);
    if (!m || m[1]!.length < base || m[1]!.length > base + 1 || /\d/u.test(m[2]!) !== numerada || REGUA.test(linhas[i]!)) break;
    const dentroDe = m[1]!.length + 2; // o recuo mínimo de quem está dentro do item
    let texto = m[4] ?? "";
    i++;
    const filhas: string[] = [];
    let comFilhas = false;
    while (i < linhas.length) {
      const l = linhas[i]!;
      if (vazia(l)) {
        let j = i;
        while (j < linhas.length && vazia(linhas[j])) j++;
        if (j >= linhas.length || recuo(linhas[j]!) < dentroDe) break;
        comFilhas = true;
        filhas.push(l);
        i++;
        continue;
      }
      if (!comFilhas && !abreBloco(linhas, i)) {
        texto += `\n${l.trimStart()}`;
        i++;
        continue;
      }
      if (recuo(l) < dentroDe) break;
      comFilhas = true;
      filhas.push(l);
      i++;
    }
    const tarefa = /^\[([ xX])\](?:[ \t]+|$)/u.exec(texto);
    if (tarefa) texto = texto.slice(tarefa[0].length);
    const margem = Math.min(...filhas.filter((l) => !vazia(l)).map(recuo));
    const nos = comFilhas ? lerBlocos(filhas.map((l) => l.slice(margem)), fundo + 1) : [];
    itens.push(
      N.list_item!.create({ feito: tarefa ? tarefa[1] !== " " : null }, [
        N.paragraph!.create(null, conteudo(texto.trimEnd())),
        ...nos,
      ]),
    );
    let j = i;
    while (j < linhas.length && vazia(linhas[j])) j++;
    const proxima = j > i && j < linhas.length ? ITEM.exec(linhas[j]!) : null;
    if (proxima && proxima[1]!.length === base && /\d/u.test(proxima[2]!) === numerada) i = j;
  }
  if (itens.length === 0) return [N.paragraph!.create(null, conteudo(linhas[de]!.trim())), de + 1];
  return [
    numerada
      ? N.ordered_list!.create({ inicio: Number.parseInt(primeira[2]!, 10) }, itens)
      : N.bullet_list!.create(null, itens),
    i,
  ];
}

function lerBlocos(linhas: readonly string[], fundo: number): No[] {
  const saida: No[] = [];
  let i = 0;
  while (i < linhas.length) {
    if (vazia(linhas[i])) {
      i++;
      continue;
    }
    const [no, fim] = lerBloco(linhas, i, fundo);
    const origem = linhas.slice(i, fim);
    const fiel = no.type === N.bruto || essencia(escreverBlocos([no])) === essencia(origem.join("\n"));
    saida.push(fiel ? no : bruto(origem));
    i = fim;
  }
  return saida;
}

export function lerMarkdown(texto: string): No {
  const linhas = texto
    .replace(/\r\n?/gu, "\n")
    .split("\n")
    .map((l) => l.replace(/^[ \t]+/u, (r) => r.replaceAll("\t", "    ")));
  const nos = lerBlocos(linhas, 0);
  return N.doc!.create(null, nos.length > 0 ? nos : [N.paragraph!.create()]);
}

// --- escrita: linha ------------------------------------------------------------------------------

interface Pedaco {
  texto: string;
  marcas: readonly Mark[];
  /** Já pronto: não leva escape. */
  pronto: boolean;
}

function escapar(texto: string, antes: string, depois: string, cifraoAdiante: boolean): string {
  let saida = "";
  for (let i = 0; i < texto.length; i++) {
    const c = texto[i]!;
    const a = texto[i - 1] ?? antes;
    const d = texto[i + 1] ?? depois;
    // Na borda do pedaço, o vizinho de verdade pode ser a marca da ênfase ao lado.
    const borda = i === 0 || i === texto.length - 1;
    const especial =
      c === "\\" ||
      c === "`" ||
      c === "[" ||
      c === "]" ||
      (c === "!" && d === "[") ||
      (c === "*" && !(/\s/u.test(a) && /\s/u.test(d))) ||
      (c === "_" && !(PALAVRA.test(a) && PALAVRA.test(d))) ||
      ((c === "~" || c === "=" || c === "%") && (borda || a === c || d === c)) ||
      (c === "<" && /[A-Za-z/!?]/u.test(d)) ||
      (c === "&" && /^&(?:#\w{1,8}|[a-z][a-z0-9]{1,30});/iu.test(texto.slice(i))) ||
      (c === "$" && (borda || /[^\s$\d]/u.test(d)) && (cifraoAdiante || texto.indexOf("$", i + 1) > 0));
    saida += especial ? `\\${c}` : c;
  }
  return saida;
}

/** O que, no começo de uma linha, viraria outro bloco. */
function escaparInicio(linha: string): string {
  return linha
    .replace(/^(#{1,6})(?=\s|$)/u, "\\$1")
    .replace(/^([-+*>])(?=\s|$|>)/u, "\\$1")
    .replace(/^>/u, "\\>")
    .replace(/^(\d{1,9})([.)])(?=\s|$)/u, "$1\\$2")
    .replace(/^([-=~])(?=\s*\1|\s*$)/u, "\\$1")
    .replace(/^\^(?=[A-Za-z0-9-]+\s*$)/u, "\\^");
}

const fim = (m: Mark): string =>
  m.type === M.strong ? "**" : m.type === M.strike ? "~~" : m.type === M.marca ? "==" : "";

function escreverCodigo(texto: string, celula: boolean): string {
  const maior = Math.max(0, ...(texto.match(/`+/gu) ?? []).map((c) => c.length));
  const cerca = "`".repeat(maior + 1);
  const folga = /^`|`$|^ .*[^ ].* $/u.test(texto) ? " " : "";
  return cerca + folga + (celula ? texto.replaceAll("|", "\\|") : texto) + folga + cerca;
}

function linkFecho(m: Mark): string {
  const href = String(m.attrs.href).replace(/[\s()<>]/gu, (c) => (c === "(" ? "%28" : c === ")" ? "%29" : encodeURIComponent(c)));
  return `](${href}${m.attrs.titulo ? ` "${String(m.attrs.titulo)}"` : ""})`;
}

const abreLink = (este: Pedaco, seguinte: Pedaco | undefined): boolean =>
  seguinte?.marcas.some((m) => m.type === M.link && !m.isInSet(este.marcas)) ?? false;

/**
 * Uma linha em Markdown. Ênfases que se cruzam em certas ordens não têm escrita sem ambiguidade;
 * o que foi escrito é lido de novo e, se o texto não voltar igual, cede a formatação, nunca o texto.
 */
export function escreverLinha(no: No, celula = false): string {
  const inteiro = escreverMarcas(no, celula, []);
  const nu = (nos: readonly No[]) => nos.map((n) => n.textContent || JSON.stringify(n.attrs)).join("").replace(/\s+/gu, "");
  const alvo = nu(filhos(no));
  for (const sem of [[], [M.em!], [M.strike!, M.marca!], [M.em!, M.strong!, M.strike!, M.marca!]]) {
    const texto = sem.length === 0 ? inteiro : escreverMarcas(no, celula, sem);
    if (nu(lerLinha(texto.trim(), [], { celula })) === alvo) return texto;
  }
  return inteiro;
}

function escreverMarcas(no: No, celula: boolean, sem: readonly MarkType[]): string {
  const pedacos: Pedaco[] = [];
  no.forEach((original) => {
    const f = original.mark(original.marks.filter((m) => !sem.includes(m.type)));
    if (f.isText) {
      const codigo = f.marks.some((m) => m.type === M.code);
      const texto = f.text!.replace(/[\n\t]/gu, " ");
      if (codigo) {
        const fora = f.marks.filter((m) => m.type === M.link);
        pedacos.push({ texto: escreverCodigo(texto, celula), marcas: fora, pronto: true });
        return;
      }
      // Espaço na borda da ênfase fica do lado de fora: `**a **` não é negrito em Markdown.
      const partes = /^(\s*)([\s\S]*?)(\s*)$/u.exec(texto)!;
      const link = f.marks.filter((m) => m.type === M.link);
      if (partes[1]) pedacos.push({ texto: partes[1], marcas: link, pronto: true });
      if (partes[2]) pedacos.push({ texto: partes[2], marcas: f.marks, pronto: false });
      if (partes[3]) pedacos.push({ texto: partes[3], marcas: link, pronto: true });
    } else if (f.type === N.hard_break) {
      pedacos.push({ texto: celula ? "<br>" : f.attrs.suave ? "\n" : "  \n", marcas: [], pronto: true });
    } else if (f.type === N.nota_link) {
      const rotulo = f.attrs.rotulo ? `${celula ? "\\|" : "|"}${String(f.attrs.rotulo)}` : "";
      pedacos.push({ texto: `[[${String(f.attrs.alvo)}${rotulo}]]`, marcas: f.marks.filter((m) => m.type !== M.link), pronto: true });
    } else if (f.type === N.cru) {
      pedacos.push({ texto: String(f.attrs.texto), marcas: f.marks, pronto: true });
    }
  });
  // Espaço entre dois pedaços com a mesma ênfase continua dentro dela.
  for (let i = 1; i < pedacos.length - 1; i++) {
    const p = pedacos[i]!;
    if (!p.pronto || p.texto.trim() !== "" || p.texto.includes("\n")) continue;
    const [a, d] = [pedacos[i - 1]!, pedacos[i + 1]!];
    pedacos[i] = { ...p, marcas: a.marcas.filter((m) => m.isInSet(d.marcas)) };
  }

  let saida = "";
  const abertas: { marca: Mark; fecho: string }[] = [];
  const fecharAte = (quantas: number) => {
    while (abertas.length > quantas) saida += abertas.pop()!.fecho;
  };
  const dura = (m: Mark, i: number): number => {
    let j = i;
    while (j < pedacos.length && m.isInSet(pedacos[j]!.marcas)) j++;
    return j;
  };
  pedacos.forEach((p, i) => {
    const manter = abertas.findIndex((a) => !a.marca.isInSet(p.marcas));
    fecharAte(manter < 0 ? abertas.length : manter);
    // Espaço nunca abre ênfase: ela abre no pedaço seguinte.
    const novas = (p.texto.trim() === "" ? [] : p.marcas)
      .filter((m) => !abertas.some((a) => a.marca.eq(m)))
      // O link por fora; depois, quem vai mais longe abre primeiro.
      .sort((a, b) => Number(b.type === M.link) - Number(a.type === M.link) || dura(b, i) - dura(a, i));
    for (const m of novas) {
      if (m.type === M.link) {
        const unico = dura(m, i) === i + 1 && !p.pronto;
        if (unico && p.texto === m.attrs.href && !m.attrs.titulo && /^https?:\/\/[^\s<>"\\[\]|*`]+[^\s<>"\\[\]|*`.,;:!?)_~='’”]$/iu.test(p.texto)) {
          abertas.push({ marca: m, fecho: "" });
        } else {
          saida += "[";
          abertas.push({ marca: m, fecho: linkFecho(m) });
        }
      } else if (m.type === M.em) {
        // `_` não se confunde com o `**` vizinho, mas não funciona colado em letra.
        const seguinte = pedacos[dura(m, i)];
        const livre = !PALAVRA.test(saida.at(-1) ?? "") && !(seguinte && !seguinte.pronto && PALAVRA.test(seguinte.texto[0]!));
        const sinal = livre ? "_" : "*";
        saida += sinal;
        abertas.push({ marca: m, fecho: sinal });
      } else {
        saida += fim(m);
        abertas.push({ marca: m, fecho: fim(m) });
      }
    }
    const solta = abertas.some((a) => a.marca.type === M.link && a.fecho === "");
    const escrito = p.pronto || solta ? p.texto : escapar(p.texto, saida.at(-1) ?? "", abreLink(p, pedacos[i + 1]) ? "[" : (pedacos[i + 1]?.texto[0] ?? ""), pedacos.slice(i + 1).some((x) => x.texto.includes("$")));
    saida += celula && !p.pronto ? escrito.replaceAll("|", "\\|") : escrito;
  });
  fecharAte(0);
  return saida;
}

// --- escrita: blocos -----------------------------------------------------------------------------

function escreverParagrafo(no: No): string {
  const linhas = escreverLinha(no).split("\n");
  const primeiro = no.firstChild;
  const fora = (l: string, i: number) => {
    const semRecuo = i === 0 ? l.trimStart() : l.replace(/^\s+/u, "");
    // Só o texto precisa de escape; `**negrito**`, `==marca==` e links já abrem com a própria marca.
    const marcado = i === 0 && primeiro !== null && (!primeiro.isText || primeiro.marks.length > 0);
    return marcado ? semRecuo : escaparInicio(semRecuo);
  };
  const texto = linhas.map(fora).join("\n").trimEnd();
  // ` ^abc` no fim seria lido como âncora; se é texto da pessoa, leva escape.
  return no.lastChild?.isText ? texto.replace(/([ \t])\^([A-Za-z0-9-]{1,64})$/u, "$1\\^$2") : texto;
}

const recuar = (texto: string, com: string): string => texto.replace(/\n(?!\n|$)/gu, `\n${com}`);

function escreverItem(item: No, marca: string): string {
  const feito = item.attrs.feito as boolean | null;
  const caixa = feito === null ? "" : feito ? "[x] " : "[ ] ";
  let texto = caixa + escreverParagrafo(item.firstChild!);
  // Um item comum que começa por "[ ]" não é tarefa: o escape de "[" já cuida disso.
  let anterior: No = item.firstChild!;
  item.forEach((filho, _, i) => {
    if (i === 0) return;
    const lista = filho.type === N.bullet_list || filho.type === N.ordered_list;
    const escrito = escreverBloco(filho);
    if (escrito === "") return;
    texto += (lista && anterior.type === N.paragraph ? "\n" : "\n\n") + escrito;
    anterior = filho;
  });
  return `${marca}${recuar(texto, " ".repeat(marca.length))}`.trimEnd();
}

function escreverBloco(no: No): string {
  switch (no.type) {
    case N.heading:
      return `${"#".repeat(no.attrs.nivel as number)} ${escreverLinha(no).replace(/\s*\n\s*/gu, " ").trim().replace(/(\s)(#+)$/u, "$1\\$2")}`.trimEnd();
    case N.blockquote:
      return escreverBlocos(filhos(no))
        .split("\n")
        .map((l) => (l === "" ? ">" : `> ${l}`))
        .join("\n");
    case N.bullet_list:
      return filhos(no).map((i) => escreverItem(i, "- ")).join("\n");
    case N.ordered_list:
      return filhos(no).map((i, k) => escreverItem(i, `${(no.attrs.inicio as number) + k}. `)).join("\n");
    case N.code_block: {
      const maior = Math.max(2, ...(no.textContent.match(/`+/gu) ?? []).map((c) => c.length));
      const cerca = "`".repeat(maior + 1);
      return `${cerca}${String(no.attrs.linguagem).replaceAll("`", "")}\n${no.textContent}${no.textContent === "" ? "" : "\n"}${cerca}`;
    }
    case N.bruto:
      return no.textContent.replace(/^\n+|\s+$/gu, "");
    case N.horizontal_rule:
      return "---";
    case N.table: {
      const linhas = filhos(no).map((l) => filhos(l).map((c) => escreverLinha(c.firstChild!, true).trim() || " "));
      const largura = Math.max(...linhas.map((l) => l.length));
      const linha = (l: readonly string[]) => `| ${Array.from({ length: largura }, (_, j) => l[j] ?? " ").join(" | ")} |`;
      const [cabeca = [], ...resto] = linhas;
      return [linha(cabeca), `|${" --- |".repeat(largura)}`, ...resto.map(linha)].join("\n");
    }
    default:
      return escreverParagrafo(no);
  }
}

const filhos = (no: No): No[] => {
  const saida: No[] = [];
  no.forEach((f) => saida.push(f));
  return saida;
};

function escreverBlocos(nos: readonly No[]): string {
  return nos.map(escreverBloco).filter((b) => b !== "").join("\n\n");
}

export function escreverMarkdown(doc: No): string {
  const texto = escreverBlocos(filhos(doc));
  return texto === "" ? "" : `${texto}\n`;
}

/** Notas citadas no documento, na ordem, sem repetir. */
export function linksDoDocumento(doc: No): { alvo: string; nome: string }[] {
  const achados = new Map<string, { alvo: string; nome: string }>();
  doc.descendants((no) => {
    if (no.type !== N.nota_link) return;
    const alvo = String(no.attrs.alvo).split("#")[0]!;
    if (alvo !== "" && !achados.has(alvo)) achados.set(alvo, { alvo, nome: alvo.split("/").at(-1) ?? alvo });
  });
  return [...achados.values()];
}
