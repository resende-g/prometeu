import type { ReactNode } from "react";

/**
 * Painel lateral que exibe o Markdown de uma nota (I9).
 *
 * Segurança: o texto do documento é só dado. Não há `dangerouslySetInnerHTML` nem biblioteca de
 * HTML: o Markdown vira elementos React (que escapam todo texto), então HTML bruto fica
 * desligado por construção — `<script>` aparece como texto. Em cima disso:
 *  - só links http/https (externos) e caminhos internos ("/x" e "#x") viram `<a>`; qualquer
 *    outro esquema (javascript:, data:, vbscript:…) vira texto sem link;
 *  - links externos abrem em outra aba com `rel="noopener noreferrer"`;
 *  - imagens não são carregadas (nenhuma rede em tempo de execução): só o texto alternativo;
 *  - controles bidi e caracteres invisíveis são removidos (evitam texto/URL disfarçado).
 */

const INVISIVEIS = /[\u202A-\u202E\u2066-\u2069\u200B-\u200F\u2060\u061C\uFEFF]/gu;

export function limparTexto(texto: string): string {
  return texto.replace(INVISIVEIS, "");
}

export type DestinoLink = { tipo: "externo" | "interno"; href: string } | null;

/** Classifica um destino de link; `null` = não é seguro, vira texto. */
export function classificarLink(bruto: string): DestinoLink {
  const alvo = limparTexto(bruto).trim();
  // Aceita "url" ou `url "título"`; qualquer outro espaço/controle interno é suspeito.
  const m = /^(\S+)(?:\s+"[^"]*")?$/u.exec(alvo);
  const url = m?.[1];
  // eslint-disable-next-line no-control-regex
  if (!url || /[\u0000-\u001F\u007F\\<>"]/u.test(url)) return null;
  if (/^https?:\/\/[^/\s]+/iu.test(url)) return { tipo: "externo", href: url };
  if ((url.startsWith("/") && !url.startsWith("//")) || url.startsWith("#")) {
    return { tipo: "interno", href: url };
  }
  return null;
}

const INLINE =
  /`([^`]+)`|(!?)\[([^\]]*)\]\(([^)]*)\)|\*\*(.+?)\*\*|(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])/u;

function inline(texto: string, permitirLink: boolean, chave: string): ReactNode[] {
  const saida: ReactNode[] = [];
  let resto = texto;
  let n = 0;
  while (resto.length > 0) {
    const m = INLINE.exec(resto);
    if (!m) {
      saida.push(resto);
      break;
    }
    if (m.index > 0) saida.push(resto.slice(0, m.index));
    const k = `${chave}-${n++}`;
    if (m[1] !== undefined) {
      saida.push(<code key={k}>{m[1]}</code>);
    } else if (m[3] !== undefined) {
      const rotulo = m[3];
      const destino = m[2] === "!" || !permitirLink ? null : classificarLink(m[4] ?? "");
      if (destino?.tipo === "externo") {
        saida.push(
          <a key={k} href={destino.href} target="_blank" rel="noopener noreferrer">
            {inline(rotulo, false, k)}
          </a>,
        );
      } else if (destino?.tipo === "interno") {
        saida.push(
          <a key={k} href={destino.href}>
            {inline(rotulo, false, k)}
          </a>,
        );
      } else {
        saida.push(<span key={k}>{rotulo}</span>);
      }
    } else if (m[5] !== undefined) {
      saida.push(<strong key={k}>{inline(m[5], permitirLink, k)}</strong>);
    } else if (m[6] !== undefined) {
      saida.push(<em key={k}>{inline(m[6], permitirLink, k)}</em>);
    }
    resto = resto.slice(m.index + m[0].length);
  }
  return saida;
}

const ITEM_LISTA = /^\s*([-*+]|\d+[.)])\s+(.*)$/u;

function blocos(texto: string): ReactNode[] {
  const linhas = texto.split(/\r\n|\r|\n/u);
  const saida: ReactNode[] = [];
  let i = 0;
  let n = 0;
  const proxima = (): string => `b${n++}`;
  while (i < linhas.length) {
    const linha = linhas[i] ?? "";
    if (linha.trim() === "") {
      i++;
      continue;
    }
    if (/^\s*```/u.test(linha)) {
      const codigo: string[] = [];
      i++;
      while (i < linhas.length && !/^\s*```/u.test(linhas[i] ?? "")) codigo.push(linhas[i++] ?? "");
      i++;
      saida.push(
        <pre key={proxima()}>
          <code>{codigo.join("\n")}</code>
        </pre>,
      );
      continue;
    }
    const t = /^(#{1,6})\s+(.*?)\s*#*\s*$/u.exec(linha);
    if (t) {
      // O painel já tem <h2> com o título da nota; os títulos do texto começam em <h3>.
      const nivel = Math.min(t[1]!.length + 2, 6);
      const k = proxima();
      const filhos = inline(t[2]!, true, k);
      saida.push(
        nivel === 3 ? (
          <h3 key={k}>{filhos}</h3>
        ) : nivel === 4 ? (
          <h4 key={k}>{filhos}</h4>
        ) : nivel === 5 ? (
          <h5 key={k}>{filhos}</h5>
        ) : (
          <h6 key={k}>{filhos}</h6>
        ),
      );
      i++;
      continue;
    }
    if (/^\s*([-*_])(\s*\1){2,}\s*$/u.test(linha)) {
      saida.push(<hr key={proxima()} />);
      i++;
      continue;
    }
    if (/^\s*>/u.test(linha)) {
      const citado: string[] = [];
      while (i < linhas.length && /^\s*>/u.test(linhas[i] ?? "")) {
        citado.push((linhas[i++] ?? "").replace(/^\s*>\s?/u, ""));
      }
      const k = proxima();
      saida.push(<blockquote key={k}>{blocos(citado.join("\n"))}</blockquote>);
      continue;
    }
    const item = ITEM_LISTA.exec(linha);
    if (item) {
      const ordenada = /\d/u.test(item[1]!);
      const itens: ReactNode[] = [];
      const k = proxima();
      while (i < linhas.length) {
        const m = ITEM_LISTA.exec(linhas[i] ?? "");
        if (!m || /\d/u.test(m[1]!) !== ordenada) break;
        itens.push(<li key={`${k}-${i}`}>{inline(m[2]!, true, `${k}-${i}`)}</li>);
        i++;
      }
      saida.push(ordenada ? <ol key={k}>{itens}</ol> : <ul key={k}>{itens}</ul>);
      continue;
    }
    const paragrafo: string[] = [];
    while (
      i < linhas.length &&
      (linhas[i] ?? "").trim() !== "" &&
      !/^\s*(```|#{1,6}\s|>)/u.test(linhas[i] ?? "") &&
      !ITEM_LISTA.test(linhas[i] ?? "")
    ) {
      paragrafo.push((linhas[i++] ?? "").trim());
    }
    const k = proxima();
    saida.push(<p key={k}>{inline(paragrafo.join(" "), true, k)}</p>);
  }
  return saida;
}

export function PainelMarkdown({ titulo, texto }: { titulo: string; texto: string }) {
  const corpo = blocos(limparTexto(texto));
  return (
    <aside className="painel-md glass" aria-label="Nota selecionada">
      <header className="painel-md__cabecalho">
        <h2>{limparTexto(titulo)}</h2>
      </header>
      <div className="painel-md__corpo">
        {corpo.length > 0 ? corpo : <p className="aviso">Nota sem conteúdo.</p>}
      </div>
    </aside>
  );
}
