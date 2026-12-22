import { useMemo, type ReactNode } from "react";
import { DesenhoDaNota } from "./DesenhoDaNota";
import { Icone } from "./Icone";
import { ImagemDaNota } from "./ImagemDaNota";

/**
 * Markdown de uma nota como elementos React (I9), para o leitor.
 *
 * Segurança: o texto do documento é só dado. Não há `dangerouslySetInnerHTML` nem biblioteca de
 * HTML: o Markdown vira elementos React (que escapam todo texto), então HTML bruto fica
 * desligado por construção — `<script>` aparece como texto. Em cima disso:
 *  - só links http/https (externos) e caminhos internos ("/x" e "#x") viram `<a>`; qualquer
 *    outro esquema (javascript:, data:, vbscript:…) vira texto sem link;
 *  - links externos abrem em outra aba com `rel="noopener noreferrer"`;
 *  - link entre notas só abre nota que o servidor já resolveu (`links`);
 *  - nenhuma imagem de fora é carregada; as do próprio Prometeu são desenhadas (ImagemDaNota);
 *  - controles bidi e caracteres invisíveis são removidos (evitam texto/URL disfarçado);
 *  - do HTML, só as marcas que o exportador do Prometeu escreve são reconhecidas (`<strong>`,
 *    `<em>`, `<br>`, `<sup>` e a tabela com mescla), sempre sem copiar atributo.
 */

const INVISIVEIS = /[\u202A-\u202E\u2066-\u2069\u200B-\u200F\u2060\u061C\uFEFF]/gu;
const MAX_ANINHAMENTO = 10;

export function limparTexto(texto: string): string {
  return texto.replace(INVISIVEIS, "");
}

export type DestinoLink = { tipo: "externo" | "interno"; href: string } | null;

/** Classifica um destino de link; `null` = não é seguro, vira texto. */
export function classificarLink(bruto: string): DestinoLink {
  const alvo = limparTexto(bruto).trim();
  // Aceita "url" ou `url "título"`; qualquer outro espaço/controle interno é suspeito.
  const m = /^(\S+)(?:\s+"(?:[^"\\]|\\.)*")?$/u.exec(alvo);
  const url = m?.[1];
  // eslint-disable-next-line no-control-regex
  if (!url || /[\u0000-\u001F\u007F\\<>"]/u.test(url)) return null;
  if (/^https?:\/\/[^/\s]+/iu.test(url)) return { tipo: "externo", href: url };
  if ((url.startsWith("/") && !url.startsWith("//")) || url.startsWith("#")) {
    return { tipo: "interno", href: url };
  }
  return null;
}

export interface LinkDaNota {
  /** Como está escrito na nota. */
  alvo: string;
  id: string;
  titulo: string;
}

export interface TituloDaNota {
  id: string;
  nivel: number;
  texto: string;
}

interface Contexto {
  links: Map<string, LinkDaNota>;
  aoAbrir?: (id: string, secao?: string) => void;
  titulos: TituloDaNota[];
  rodapes: { rotulo: string; texto: string }[];
}

// --- texto corrido -------------------------------------------------------------------------------

const PONTUACAO = /[!-/:-@[-`{-~]/u;
const PALAVRA = /[\p{L}\p{N}]/u;
const ETIQUETA = /#[\p{L}\p{N}_/-]*[\p{L}_][\p{L}\p{N}_/-]*/uy;
const URL_SOLTA = /https?:\/\/(?:(?!\[\^)[^\s<>"\\])+/iuy;
const ENTIDADE = /&(?:#(\d{1,7})|(amp|lt|gt|quot|nbsp));/uy;
const MARCA_HTML = /<(strong|em)>|<(br) ?\/?>|<sup>(\d{1,6})<\/sup>/uy;
const REF_RODAPE = /\[\^([^\]\s]{1,60})\]/uy;
const WIKI = /(!?)\[\[([^[\]\n]{1,800})\]\]/uy;
const NOMEADAS: Record<string, string> = { amp: "&", lt: "<", gt: ">", quot: '"', nbsp: "\u00A0" };
const ANEXO = /^prometeu\/anexos\/([^/]+)\/([^/]+\.(?:png|jpe?g|gif|webp))$/iu;

function casar(regra: RegExp, texto: string, i: number): RegExpExecArray | null {
  regra.lastIndex = i;
  return regra.exec(texto);
}

function decodificar(numero: string | undefined, nome: string | undefined): string {
  if (nome !== undefined) return NOMEADAS[nome] ?? "";
  const codigo = Number(numero);
  const valido = codigo >= 32 && codigo <= 0x10ffff && !(codigo >= 0xd800 && codigo <= 0xdfff);
  return valido ? limparTexto(String.fromCodePoint(codigo)) : "";
}

/** Procura `marca` a partir de `i`, pulando escapes. `faltas` evita procurar em vão de novo. */
function fechar(texto: string, marca: string, i: number, faltas: Set<string>): number {
  if (faltas.has(marca)) return -1;
  for (let j = texto.indexOf(marca, i); j >= 0; j = texto.indexOf(marca, j + 1)) {
    let barras = 0;
    while (texto[j - 1 - barras] === "\\") barras++;
    if (barras % 2 === 0) return j;
  }
  faltas.add(marca);
  return -1;
}

/** Fim de `[rótulo](destino)` a partir do `[`; colchetes e parênteses podem se aninhar. */
function lerLink(texto: string, i: number): { rotulo: string; destino: string; fim: number } | null {
  const par = (de: number, abre: string, fecha: string): number => {
    let fundo = 0;
    for (let j = de; j < texto.length && j - de < 4000; j++) {
      const c = texto[j];
      if (c === "\\") j++;
      else if (c === abre) fundo++;
      else if (c === fecha && --fundo === 0) return j;
    }
    return -1;
  };
  const meio = par(i, "[", "]");
  if (meio < 0 || texto[meio + 1] !== "(") return null;
  const fim = par(meio + 1, "(", ")");
  if (fim < 0) return null;
  return { rotulo: texto.slice(i + 1, meio), destino: texto.slice(meio + 2, fim), fim: fim + 1 };
}

/** Texto visível de um rótulo, sem as marcas: para o sumário e o nome acessível. */
export function textoVisivel(no: ReactNode): string {
  if (typeof no === "string" || typeof no === "number") return String(no);
  if (Array.isArray(no)) return (no as ReactNode[]).map(textoVisivel).join("");
  if (no !== null && typeof no === "object" && "props" in no) {
    return textoVisivel((no.props as { children?: ReactNode }).children);
  }
  return "";
}

function linkDeNota(alvo: string, rotulo: ReactNode, ctx: Contexto, k: string): ReactNode {
  const corte = alvo.search(/[#^]/u);
  const nome = (corte < 0 ? alvo : alvo.slice(0, corte)).trim();
  const secao = corte < 0 ? undefined : alvo.slice(corte + 1).split("#").at(-1)?.trim();
  if (nome === "") {
    return (
      <a key={k} className="elo" href={`#${encodeURIComponent(secao ?? "")}`}>
        {rotulo}
      </a>
    );
  }
  const achado = ctx.links.get(nome);
  const abrir = ctx.aoAbrir;
  if (achado === undefined || abrir === undefined) {
    return (
      <span key={k} className="elo elo--ausente">
        {rotulo}
      </span>
    );
  }
  return (
    <a
      key={k}
      className="elo"
      href={`#${encodeURIComponent(achado.id)}`}
      onClick={(e) => {
        e.preventDefault();
        abrir(achado.id, secao);
      }}
    >
      {rotulo}
    </a>
  );
}

function wiki(embutido: boolean, dentro: string, ctx: Contexto, k: string): ReactNode {
  // Dentro de tabela a barra do rótulo vem escapada: [[nota\|rótulo]].
  const [alvoBruto = "", ...resto] = dentro.replaceAll("\\|", "|").split("|");
  const alvo = alvoBruto.trim();
  const rotulo = resto.join("|").trim();
  if (embutido) {
    const anexo = ANEXO.exec(alvo);
    if (anexo) return <ImagemDaNota key={k} doc={anexo[1]!} nome={anexo[2]!} alt={rotulo} />;
    if (/\.(?:png|jpe?g|gif|webp|svg|bmp|avif|pdf|mp[34]|webm|wav)$/iu.test(alvo)) {
      return (
        <span key={k} className="anexo-ausente">
          Anexo: {rotulo !== "" && !/^\d+(x\d+)?$/u.test(rotulo) ? rotulo : alvo}
        </span>
      );
    }
  }
  const visivel = rotulo !== "" ? rotulo : alvo.replace(/^#+/u, "").replaceAll("#", " › ");
  // Nas listas geradas o rótulo é o id da nota de destino; o título diz mais a quem lê.
  const tecnico = /^(?:doc|nota)-[0-9a-f]{8,16}(?: \([a-z]-\d+\))?$/u.test(visivel);
  const titulo = tecnico ? ctx.links.get(alvo.replace(/[#^].*$/u, "").trim())?.titulo : undefined;
  return linkDeNota(alvo, titulo ?? visivel, ctx, k);
}

function link(rotulo: string, destino: string, ctx: Contexto, k: string, fundo: number): ReactNode {
  const filhos = inline(rotulo, ctx, k, fundo + 1, false);
  const nota = destino.trim().replace(/#.*$/u, "");
  if (ctx.links.has(nota)) return linkDeNota(destino.trim(), filhos, ctx, k);
  const alvo = classificarLink(destino);
  if (alvo?.tipo === "externo") {
    return (
      <a key={k} href={alvo.href} target="_blank" rel="noopener noreferrer">
        {filhos}
      </a>
    );
  }
  if (alvo?.tipo === "interno") {
    return (
      <a key={k} href={alvo.href}>
        {filhos}
      </a>
    );
  }
  return <span key={k}>{filhos}</span>;
}

const MARCAS = ["***", "**", "*", "___", "__", "_", "~~", "=="] as const;

function enfase(marca: string, filhos: ReactNode[], k: string): ReactNode {
  switch (marca) {
    case "***":
    case "___":
      return (
        <strong key={k}>
          <em>{filhos}</em>
        </strong>
      );
    case "**":
    case "__":
      return <strong key={k}>{filhos}</strong>;
    case "~~":
      return <del key={k}>{filhos}</del>;
    case "==":
      return <mark key={k}>{filhos}</mark>;
    default:
      return <em key={k}>{filhos}</em>;
  }
}

function inline(texto: string, ctx: Contexto, chave: string, fundo = 0, permitirLink = true): ReactNode[] {
  if (fundo > MAX_ANINHAMENTO) return [texto];
  const saida: ReactNode[] = [];
  const faltas = new Set<string>();
  let solto = "";
  let n = 0;
  let i = 0;
  const por = (no: ReactNode, fim: number) => {
    if (solto !== "") saida.push(solto);
    solto = "";
    saida.push(no);
    i = fim;
  };
  while (i < texto.length) {
    const c = texto[i]!;
    const k = `${chave}-${n++}`;
    if (c === "\\" && PONTUACAO.test(texto[i + 1] ?? "")) {
      solto += texto[i + 1]!;
      i += 2;
      continue;
    }
    if (c === "\n") {
      por(<br key={k} />, i + 1);
      continue;
    }
    if (c === "`") {
      const corrida = /^`+/u.exec(texto.slice(i, i + 64))![0];
      const fim = faltas.has(corrida) ? -1 : texto.indexOf(corrida, i + corrida.length);
      if (fim > 0) {
        por(<code key={k}>{texto.slice(i + corrida.length, fim).trim()}</code>, fim + corrida.length);
        continue;
      }
      faltas.add(corrida);
    }
    if (c === "!" || c === "[") {
      const w = casar(WIKI, texto, i);
      if (w) {
        por(wiki(w[1] === "!", w[2]!, permitirLink ? ctx : { ...ctx, aoAbrir: undefined }, k), i + w[0].length);
        continue;
      }
      const r = casar(REF_RODAPE, texto, i);
      if (r) {
        const indice = ctx.rodapes.findIndex((nota) => nota.rotulo === r[1]);
        if (indice >= 0) {
          por(
            <sup key={k}>
              <a href={`#rodape-${indice + 1}`} aria-label={`Nota de rodapé ${indice + 1}`}>
                {indice + 1}
              </a>
            </sup>,
            i + r[0].length,
          );
          continue;
        }
      }
      const imagem = c === "!" && texto[i + 1] === "[";
      const l = c === "[" || imagem ? lerLink(texto, imagem ? i + 1 : i) : null;
      if (l) {
        por(
          imagem ? (
            <span key={k}>{l.rotulo}</span>
          ) : permitirLink ? (
            link(l.rotulo, l.destino, ctx, k, fundo)
          ) : (
            <span key={k}>{l.rotulo}</span>
          ),
          l.fim,
        );
        continue;
      }
    }
    if (c === "*" || c === "_" || c === "~" || c === "=") {
      let achou = false;
      for (const marca of MARCAS) {
        if (!texto.startsWith(marca, i)) continue;
        const de = i + marca.length;
        if (/\s|^$/u.test(texto[de] ?? "") || (c === "_" && PALAVRA.test(texto[i - 1] ?? ""))) continue;
        let fim = fechar(texto, marca, de + 1, faltas);
        // "*" sozinho não fecha no meio de "**".
        while (fim > 0 && marca.length === 1 && texto[fim + 1] === marca) {
          fim = fechar(texto, marca, fim + 2, faltas);
        }
        if (fim < 0 || /\s/u.test(texto[fim - 1]!)) continue;
        if (c === "_" && PALAVRA.test(texto[fim + marca.length] ?? "")) continue;
        por(enfase(marca, inline(texto.slice(de, fim), ctx, k, fundo + 1, permitirLink), k), fim + marca.length);
        achou = true;
        break;
      }
      if (achou) continue;
    }
    if (c === "%" && texto[i + 1] === "%") {
      const fim = texto.indexOf("%%", i + 2);
      if (fim > 0) {
        i = fim + 2; // comentário: o autor pediu para não aparecer na leitura
        continue;
      }
    }
    if (c === "#" && !/\S/u.test(texto[i - 1] ?? " ")) {
      const t = casar(ETIQUETA, texto, i);
      if (t) {
        por(
          <span key={k} className="etiqueta">
            {t[0]}
          </span>,
          i + t[0].length,
        );
        continue;
      }
    }
    if ((c === "h" || c === "H") && permitirLink && !PALAVRA.test(texto[i - 1] ?? "")) {
      const url = casar(URL_SOLTA, texto, i)?.[0].replace(/[.,;:!?)\]*_~'’”]+$/u, "");
      const alvo = url === undefined ? null : classificarLink(url);
      if (url !== undefined && alvo !== null) {
        por(link(url.replace(/([\\`*_~=[\]<&#%!])/gu, "\\$1"), url, ctx, k, MAX_ANINHAMENTO - 1), i + url.length);
        continue;
      }
    }
    if (c === "&") {
      const e = casar(ENTIDADE, texto, i);
      if (e) {
        solto += decodificar(e[1], e[2]);
        i += e[0].length;
        continue;
      }
    }
    if (c === "<") {
      const m = casar(MARCA_HTML, texto, i);
      if (m?.[2] !== undefined) {
        por(<br key={k} />, i + m[0].length);
        continue;
      }
      if (m?.[3] !== undefined) {
        por(<sup key={k}>{m[3]}</sup>, i + m[0].length);
        continue;
      }
      if (m) {
        const de = i + m[0].length;
        const fecho = `</${m[1]}>`;
        const fim = fechar(texto, fecho, de, faltas);
        if (fim >= 0) {
          const filhos = inline(texto.slice(de, fim), ctx, k, fundo + 1, permitirLink);
          por(enfase(m[1] === "strong" ? "**" : "*", filhos, k), fim + fecho.length);
          continue;
        }
      }
    }
    solto += c;
    i++;
  }
  if (solto !== "") saida.push(solto);
  return saida;
}

// --- blocos --------------------------------------------------------------------------------------

const CERCA = /^ {0,3}(`{3,}|~{3,})/u;
const TITULO = /^ {0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$/u;
const REGUA = /^ {0,3}([-*_])(?:\s*\1){2,}\s*$/u;
const CITACAO = /^\s*>/u;
const ITEM = /^(\s*)([-*+]|\d{1,9}[.)])(?:\s+(.*))?$/u;
const SEPARADOR = /^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$/u;
const RODAPE = /^\[\^([^\]\s]{1,60})\]:\s*(.*)$/u;
const ANCORA = /(?:^|\s)\^[A-Za-z0-9-]{1,64}\s*$/u;
const TIPO_AVISO = /^\[!([A-Za-z-]{1,40})\][+-]?\s*(.*)$/u;

const recuo = (linha: string): number => /^\s*/u.exec(linha)![0].length;
const semAncora = (texto: string): string => texto.replace(ANCORA, "");

const TOM_DO_AVISO: Record<string, string> = {
  warning: "alerta", caution: "alerta", attention: "alerta", danger: "perigo", error: "perigo", bug: "perigo",
  failure: "perigo", fail: "perigo", missing: "perigo", success: "certo", check: "certo", done: "certo",
  quote: "citacao", cite: "citacao",
};
const NOME_DO_AVISO: Record<string, string> = {
  note: "Nota", info: "Informação", tip: "Dica", hint: "Dica", important: "Importante", warning: "Atenção",
  caution: "Cuidado", attention: "Atenção", danger: "Perigo", error: "Erro", bug: "Problema", failure: "Falha",
  fail: "Falha", missing: "Faltando", success: "Certo", check: "Certo", done: "Feito", question: "Pergunta",
  help: "Ajuda", faq: "Pergunta", example: "Exemplo", quote: "Citação", cite: "Citação", abstract: "Resumo",
  summary: "Resumo", tldr: "Resumo", todo: "A fazer",
};

function titulo(marcas: string, bruto: string, ctx: Contexto, k: string): ReactNode {
  // O leitor já tem <h2> com o título da nota; os títulos do texto começam em <h3>.
  const filhos = inline(semAncora(bruto), ctx, k);
  const id = `secao-${ctx.titulos.length + 1}`;
  ctx.titulos.push({ id, nivel: marcas.length, texto: textoVisivel(filhos) });
  const props = { id, className: `nivel-${marcas.length}` };
  if (marcas.length === 1) return <h3 key={k} {...props}>{filhos}</h3>;
  if (marcas.length === 2) return <h4 key={k} {...props}>{filhos}</h4>;
  if (marcas.length === 3) return <h5 key={k} {...props}>{filhos}</h5>;
  return <h6 key={k} {...props}>{filhos}</h6>;
}

function celulas(linha: string): string[] {
  const partes: string[] = [];
  let atual = "";
  const dentro = linha.trim().replace(/^\|/u, "");
  let wikilink = false;
  for (let i = 0; i < dentro.length; i++) {
    const c = dentro[i]!;
    if (c === "\\") {
      atual += c + (dentro[++i] ?? "");
      continue;
    }
    if (dentro.startsWith("[[", i)) wikilink = true;
    if (dentro.startsWith("]]", i)) wikilink = false;
    if (c === "|" && !wikilink) {
      partes.push(atual.trim());
      atual = "";
    } else atual += c;
  }
  if (atual.trim() !== "") partes.push(atual.trim());
  return partes;
}

function tabela(linhas: string[], ctx: Contexto, k: string): ReactNode {
  const cabeca = celulas(linhas[0]!);
  const lado = celulas(linhas[1]!).map((s) =>
    s.endsWith(":") ? (s.startsWith(":") ? "ao-centro" : "a-direita") : undefined,
  );
  return (
    <div key={k} className="tabela" role="group" aria-label="Tabela">
      <table>
        <thead>
          <tr>
            {cabeca.map((c, j) => (
              <th key={j} scope="col" className={lado[j]}>
                {inline(c, ctx, `${k}-c${j}`)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {linhas.slice(2).map((linha, i) => {
            const valores = celulas(linha);
            return (
              <tr key={i}>
                {cabeca.map((_, j) => (
                  <td key={j} className={lado[j]}>
                    {inline(valores[j] ?? "", ctx, `${k}-${i}-${j}`)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

const CELULA_HTML = /<(t[hd])(?: colspan="(\d{1,3})")?(?: rowspan="(\d{1,3})")?>(.*?)<\/\1>/gu;
const LINK_HTML = /<a href="([^"<>]*)"(?: title="[^"<>]*")?>(.*?)<\/a>/gu;

/** Texto de célula do exportador → Markdown: escapa o que não é marca e converte os links. */
function deHtml(celula: string): string {
  // O "#" de uma entidade (&#38;) fica como está: quem decodifica é a leitura do texto.
  const escapar = (t: string) => t.replace(/(?<!&)#|[\\`*_~=[\]%!]/gu, "\\$&");
  let saida = "";
  let fim = 0;
  for (const m of celula.matchAll(LINK_HTML)) {
    saida += `${escapar(celula.slice(fim, m.index))}[${escapar(m[2]!)}](${m[1]!.replaceAll("&amp;", "&")})`;
    fim = m.index + m[0].length;
  }
  return saida + escapar(celula.slice(fim));
}

/** Tabela com mescla, só no formato exato do exportador; outra coisa fica como texto. */
function tabelaHtml(linhas: string[], ctx: Contexto, k: string): ReactNode | null {
  const corpo = linhas.slice(1, -1);
  if (!corpo.every((l) => /^<\/?t(?:head|body)>$/u.test(l) || /^<tr>.*<\/tr>$/u.test(l))) return null;
  const partes = corpo.filter((l) => l.startsWith("<tr>"));
  return (
    <div key={k} className="tabela" role="group" aria-label="Tabela">
      <table>
        <tbody>
          {partes.map((linha, i) => (
            <tr key={i}>
              {[...linha.matchAll(CELULA_HTML)].map((m, j) => {
                const Celula = m[1] === "th" ? "th" : "td";
                return (
                  <Celula key={j} colSpan={m[2] ? Number(m[2]) : undefined} rowSpan={m[3] ? Number(m[3]) : undefined}>
                    {inline(deHtml(m[4]!), ctx, `${k}-${i}-${j}`)}
                  </Celula>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Lê a lista que começa em `de`; devolve o elemento e a primeira linha depois dela. */
function lista(linhas: string[], de: number, ctx: Contexto, k: string, fundo: number): [ReactNode, number] {
  const primeira = ITEM.exec(linhas[de]!)!;
  const base = primeira[1]!.length;
  const numerada = /\d/u.test(primeira[2]!);
  const itens: ReactNode[] = [];
  let i = de;
  let comTarefa = false;
  while (i < linhas.length) {
    const m = ITEM.exec(linhas[i]!);
    if (!m || m[1]!.length > base + 1 || m[1]!.length < base || /\d/u.test(m[2]!) !== numerada) break;
    if (REGUA.test(linhas[i]!)) break;
    const chave = `${k}-${i}`;
    let texto = m[3] ?? "";
    i++;
    // Continuação do texto do item, até uma linha em branco ou um bloco de outro tipo.
    while (i < linhas.length && linhas[i]!.trim() !== "" && !abreBloco(linhas, i)) {
      texto += `\n${linhas[i++]!.trim()}`;
    }
    const dentro: string[] = [];
    while (i < linhas.length) {
      if (linhas[i]!.trim() === "") {
        let j = i;
        while (j < linhas.length && linhas[j]!.trim() === "") j++;
        if (j >= linhas.length || recuo(linhas[j]!) <= base + 1) break;
        while (i < j) dentro.push(linhas[i++]!);
      }
      if (recuo(linhas[i]!) <= base + 1) break;
      dentro.push(linhas[i++]!);
    }
    const margem = Math.min(...dentro.filter((l) => l.trim() !== "").map(recuo));
    const filhos = dentro.length > 0 ? blocos(dentro.map((l) => l.slice(margem)), ctx, `${chave}f`, fundo + 1) : null;
    const tarefa = /^\[([ xX])\]\s+/u.exec(texto);
    if (tarefa) {
      comTarefa = true;
      texto = texto.slice(tarefa[0].length);
    }
    const feita = tarefa !== null && tarefa[1] !== " ";
    itens.push(
      <li key={chave} className={tarefa ? (feita ? "tarefa tarefa--feita" : "tarefa") : undefined}>
        {tarefa && (
          <span className="tarefa__caixa" role="img" aria-label={feita ? "Feito" : "A fazer"}>
            {feita && <Icone nome="confirmar" size={14} />}
          </span>
        )}
        {inline(semAncora(texto), ctx, chave)}
        {filhos}
      </li>,
    );
    let j = i;
    while (j < linhas.length && linhas[j]!.trim() === "") j++;
    if (j > i && j < linhas.length && ITEM.test(linhas[j]!) && recuo(linhas[j]!) === base) i = j;
  }
  const inicio = numerada ? Number.parseInt(primeira[2]!, 10) : 1;
  return [
    numerada ? (
      <ol key={k} start={inicio === 1 ? undefined : inicio}>
        {itens}
      </ol>
    ) : (
      <ul key={k} className={comTarefa ? "tarefas" : undefined}>
        {itens}
      </ul>
    ),
    i,
  ];
}

const ehTabela = (linhas: string[], i: number): boolean =>
  linhas[i]!.includes("|") && linhas[i + 1]?.includes("-") === true && SEPARADOR.test(linhas[i + 1]!) &&
  celulas(linhas[i]!).length === celulas(linhas[i + 1]!).length;

function abreBloco(linhas: string[], i: number): boolean {
  const l = linhas[i]!;
  return CERCA.test(l) || TITULO.test(l) || CITACAO.test(l) || ITEM.test(l) || REGUA.test(l) ||
    l === "<table>" || ehTabela(linhas, i);
}

function blocos(linhas: string[], ctx: Contexto, chave: string, fundo: number): ReactNode[] {
  if (fundo > MAX_ANINHAMENTO) return [<p key={chave}>{linhas.join("\n")}</p>];
  const saida: ReactNode[] = [];
  let i = 0;
  let n = 0;
  while (i < linhas.length) {
    const linha = linhas[i]!;
    const k = `${chave}.${n++}`;
    if (linha.trim() === "" || semAncora(linha).trim() === "") {
      i++;
      continue;
    }
    const cerca = CERCA.exec(linha);
    if (cerca) {
      const codigo: string[] = [];
      i++;
      while (i < linhas.length && !linhas[i]!.trimStart().startsWith(cerca[1]!)) codigo.push(linhas[i++]!);
      i++;
      if (/^\s*(?:`{3,}|~{3,})\s*excalidraw\s*$/u.test(linha)) {
        saida.push(<DesenhoDaNota key={k} json={codigo.join("\n")} />);
        continue;
      }
      saida.push(
        <pre key={k}>
          <code>{codigo.join("\n")}</code>
        </pre>,
      );
      continue;
    }
    if (linha.trimStart().startsWith("%%") && !linha.trimStart().slice(2).includes("%%")) {
      const fim = linhas.findIndex((l, j) => j > i && l.includes("%%"));
      if (fim > 0) {
        i = fim + 1;
        continue;
      }
    }
    const t = TITULO.exec(linha);
    if (t) {
      saida.push(titulo(t[1]!, t[2]!, ctx, k));
      i++;
      continue;
    }
    if (REGUA.test(linha)) {
      saida.push(<hr key={k} />);
      i++;
      continue;
    }
    if (CITACAO.test(linha)) {
      const citado: string[] = [];
      while (i < linhas.length && CITACAO.test(linhas[i]!)) citado.push(linhas[i++]!.replace(/^\s*>\s?/u, ""));
      const aviso = TIPO_AVISO.exec(citado[0]!);
      if (aviso) {
        const tipo = aviso[1]!.toLowerCase();
        saida.push(
          <div key={k} className={`destaque destaque--${TOM_DO_AVISO[tipo] ?? "nota"}`} role="note">
            <p className="destaque__titulo">
              {aviso[2] ? inline(aviso[2], ctx, `${k}t`) : (NOME_DO_AVISO[tipo] ?? aviso[1])}
            </p>
            {blocos(citado.slice(1), ctx, k, fundo + 1)}
          </div>,
        );
      } else {
        saida.push(<blockquote key={k}>{blocos(citado, ctx, k, fundo + 1)}</blockquote>);
      }
      continue;
    }
    if (linha === "<table>") {
      const fim = linhas.indexOf("</table>", i);
      const feita = fim > 0 ? tabelaHtml(linhas.slice(i, fim + 1), ctx, k) : null;
      if (feita !== null) {
        saida.push(feita);
        i = fim + 1;
        continue;
      }
    }
    if (ehTabela(linhas, i)) {
      const de = i;
      i += 2;
      while (i < linhas.length && linhas[i]!.includes("|") && linhas[i]!.trim() !== "") i++;
      saida.push(tabela(linhas.slice(de, i), ctx, k));
      continue;
    }
    if (ITEM.test(linha)) {
      const [feita, fim] = lista(linhas, i, ctx, k, fundo);
      saida.push(feita);
      i = fim;
      continue;
    }
    const paragrafo: string[] = [linha.trim()];
    i++;
    while (i < linhas.length && linhas[i]!.trim() !== "" && !abreBloco(linhas, i)) {
      paragrafo.push(linhas[i++]!.trim());
    }
    const filhos = inline(semAncora(paragrafo.join("\n")), ctx, k);
    if (filhos.length > 0) saida.push(<p key={k}>{filhos}</p>);
  }
  return saida;
}

// --- nota ----------------------------------------------------------------------------------------

/** Tira as definições de nota de rodapé do corpo; elas vão para o fim, numeradas. */
function separarRodapes(linhas: string[]): [string[], Contexto["rodapes"]] {
  const corpo: string[] = [];
  const rodapes: Contexto["rodapes"] = [];
  let cerca: string | null = null;
  for (let i = 0; i < linhas.length; i++) {
    const linha = linhas[i]!;
    const abre = CERCA.exec(linha)?.[1];
    if (cerca !== null) {
      if (linha.trimStart().startsWith(cerca)) cerca = null;
    } else if (abre !== undefined) cerca = abre;
    const m = cerca === null ? RODAPE.exec(linha) : null;
    if (!m) {
      corpo.push(linha);
      continue;
    }
    const texto = [m[2]!];
    while (/^(?: {4}|\t)\S/u.test(linhas[i + 1] ?? "") ||
      (linhas[i + 1]?.trim() === "" && /^(?: {4}|\t)\S/u.test(linhas[i + 2] ?? ""))) {
      texto.push(linhas[++i]!.trim());
    }
    rodapes.push({ rotulo: m[1]!, texto: texto.join("\n") });
  }
  return [corpo, rodapes];
}

const comparavel = (texto: string): string => texto.replace(/\s+/gu, " ").trim().toLowerCase();

interface OpcoesDoTexto {
  links?: readonly LinkDaNota[];
  aoAbrir?: (id: string, secao?: string) => void;
}

/** Lê o Markdown uma vez: os elementos do corpo e os títulos, para o sumário. */
export function lerMarkdown(
  tituloDaNota: string,
  texto: string,
  { links = [], aoAbrir }: OpcoesDoTexto = {},
): { corpo: ReactNode[]; titulos: TituloDaNota[] } {
  const linhas = limparTexto(texto)
    .split(/\r\n|\r|\n/u)
    .map((l) => l.replace(/^[\t ]+/u, (r) => r.replaceAll("\t", "    ")));
  const [principal, rodapes] = separarRodapes(linhas);
  // O título da nota já está no alto do leitor; repetido na primeira linha, sai do texto.
  const primeira = principal.findIndex((l) => l.trim() !== "");
  const abertura = primeira < 0 ? null : TITULO.exec(principal[primeira]!);
  const vazio: Contexto = { links: new Map(), titulos: [], rodapes: [] };
  if (
    abertura?.[1] === "#" &&
    comparavel(textoVisivel(inline(semAncora(abertura[2]!), vazio, "t"))) === comparavel(limparTexto(tituloDaNota))
  ) {
    principal.splice(0, primeira + 1);
  }
  const ctx: Contexto = {
    links: new Map(links.map((l) => [l.alvo, l])),
    aoAbrir,
    titulos: [],
    rodapes,
  };
  const corpo = blocos(principal, ctx, "b", 0);
  if (rodapes.length > 0) {
    corpo.push(
      <section key="rodapes" className="rodapes" aria-label="Notas de rodapé">
        <ol>
          {rodapes.map((r, i) => (
            <li key={i} id={`rodape-${i + 1}`}>
              {inline(r.texto, ctx, `r${i}`)}
            </li>
          ))}
        </ol>
      </section>,
    );
  }
  return { corpo, titulos: ctx.titulos };
}

export function PainelMarkdown({ titulo: nome, texto }: { titulo: string; texto: string }) {
  const { corpo } = useMemo(() => lerMarkdown(nome, texto), [nome, texto]);
  return (
    <article className="painel-md" aria-label="Nota">
      <h2>{limparTexto(nome)}</h2>
      <div className="painel-md__corpo">
        {corpo.length > 0 ? corpo : <p className="aviso">Nota sem conteúdo.</p>}
      </div>
    </article>
  );
}
