import { Fragment, useCallback, useEffect, useEffectEvent, useMemo, useRef, useState, type MouseEvent } from "react";
import { Icone } from "./Icone";
import { lerMarkdown, limparTexto, type LinkDaNota, type TituloDaNota } from "./PainelMarkdown";

/** Resposta de `GET /api/nota/<id>`. */
export interface NotaLida {
  titulo: string;
  texto: string;
  tipo: string;
  caminho: string | null;
  tags: string[];
  propriedades: { nome: string; valor: string }[];
  links: LinkDaNota[];
  /** A nota passa do limite do leitor e veio só o começo. */
  cortada: boolean;
}

export interface Ligacao {
  id: string;
  titulo: string;
  tipo: string;
}

interface Props {
  id: string;
  lerNota: (id: string) => Promise<NotaLida>;
  ligacoesDe: (id: string) => Ligacao[];
  /** Outra nota foi aberta de dentro do leitor. */
  aoTrocar: (id: string) => void;
  aoFechar: () => void;
  /** Só as notas escritas no Prometeu (`prometeu/notas/`) se editam aqui. */
  aoEditar?: (caminho: string) => void;
}

interface Passo {
  id: string;
  secao?: string;
}

const FOCAVEIS = "button:not(:disabled), a[href], [tabindex='0']";
const comparavel = (t: string): string => t.normalize("NFC").replace(/\s+/gu, " ").trim().toLowerCase();

function Sumario({ titulos, ir }: { titulos: TituloDaNota[]; ir: (id: string) => void }) {
  const raso = Math.min(...titulos.map((t) => t.nivel));
  return (
    <nav className="leitor__sumario" aria-label="Nesta nota">
      <h3>Nesta nota</h3>
      <ul>
        {titulos.map((t) => (
          <li key={t.id} className={`recuo-${Math.min(t.nivel - raso, 3)}`}>
            <button type="button" onClick={() => ir(t.id)}>
              {t.texto}
            </button>
          </li>
        ))}
      </ul>
    </nav>
  );
}

/** Leitor em tela cheia: a nota inteira, com sumário, links entre notas e volta. */
export function LeitorNota({ id, lerNota, ligacoesDe, aoTrocar, aoFechar, aoEditar }: Props) {
  const [trilha, setTrilha] = useState<{ passos: Passo[]; atual: number }>({ passos: [{ id }], atual: 0 });
  const passo = trilha.passos[trilha.atual]!;
  const [lida, setLida] = useState<{ passo: Passo; nota: NotaLida | null } | null>(null);
  const caixa = useRef<HTMLDivElement>(null);
  const folha = useRef<HTMLDivElement>(null);

  const abrir = useCallback(
    (destino: string, secao?: string) => {
      setTrilha((t) => {
        const passos = [...t.passos.slice(0, t.atual + 1), { id: destino, secao }];
        return { passos, atual: passos.length - 1 };
      });
      aoTrocar(destino);
    },
    [aoTrocar],
  );
  const mover = (para: number) => {
    const destino = trilha.passos[para];
    if (destino === undefined) return;
    setTrilha({ ...trilha, atual: para });
    aoTrocar(destino.id);
  };

  useEffect(() => {
    let vivo = true;
    lerNota(passo.id).then(
      (nota) => vivo && setLida({ passo, nota }),
      () => vivo && setLida({ passo, nota: null }),
    );
    return () => {
      vivo = false;
    };
  }, [passo, lerNota]);

  const pronta = lida?.passo === passo ? lida : null;
  const nota = pronta?.nota ?? null;
  const lido = useMemo(
    () => (nota === null ? null : lerMarkdown(nota.titulo, nota.texto, { links: nota.links, aoAbrir: abrir })),
    [nota, abrir],
  );

  const ir = useCallback((alvo: string) => {
    folha.current?.querySelector(`[id="${CSS.escape(alvo)}"]`)?.scrollIntoView({ block: "start" });
  }, []);
  const irParaSecao = useCallback(
    (nome: string) => {
      const achado = lido?.titulos.find((t) => comparavel(t.texto) === comparavel(nome));
      if (achado) ir(achado.id);
    },
    [lido, ir],
  );

  // Nota nova começa do alto, ou da seção que o link pediu.
  useEffect(() => {
    if (lido === null) return;
    if (folha.current !== null) {
      folha.current.scrollTop = 0;
      folha.current.focus();
    }
    if (passo.secao !== undefined) irParaSecao(passo.secao);
  }, [lido, passo, irParaSecao]);

  // O foco entra na folha (as setas já rolam a nota) e volta a quem abriu o leitor.
  useEffect(() => {
    const antes = document.activeElement as HTMLElement | null;
    folha.current?.focus();
    return () => antes?.focus();
  }, []);

  const aoTeclar = useEffectEvent((e: KeyboardEvent) => {
    // Os atalhos do cosmos ("/" e Esc, que solta a estrela) ficam parados com o leitor aberto.
    e.stopImmediatePropagation();
    if (e.key === "Escape") {
      aoFechar();
    } else if (e.altKey && e.key === "ArrowLeft") {
      e.preventDefault();
      mover(trilha.atual - 1);
    } else if (e.altKey && e.key === "ArrowRight") {
      e.preventDefault();
      mover(trilha.atual + 1);
    } else if (e.key === "Tab") {
      const todos = [...(caixa.current?.querySelectorAll<HTMLElement>(FOCAVEIS) ?? [])];
      const [primeiro, ultimo] = [todos[0], todos.at(-1)];
      if (e.shiftKey && document.activeElement === primeiro) {
        e.preventDefault();
        ultimo?.focus();
      } else if (!e.shiftKey && document.activeElement === ultimo) {
        e.preventDefault();
        primeiro?.focus();
      }
    }
  });
  // Na janela, antes de todos: o teclado vale mesmo se o foco se perder (botão que se desativa).
  useEffect(() => {
    const ouvir = (e: KeyboardEvent) => aoTeclar(e);
    window.addEventListener("keydown", ouvir, true);
    return () => window.removeEventListener("keydown", ouvir, true);
  }, []);

  // Âncoras da própria nota rolam aqui dentro; nenhum link interno troca a página do app.
  const aoClicar = (e: MouseEvent<HTMLDivElement>) => {
    const href = (e.target as Element).closest("a:not([target])")?.getAttribute("href");
    if (href == null || e.defaultPrevented) return;
    e.preventDefault();
    if (!href.startsWith("#")) return;
    const alvo = decodeURIComponent(href.slice(1));
    if (/^(?:secao|rodape)-\d+$/u.test(alvo)) ir(alvo);
    else irParaSecao(alvo);
  };

  const ligacoes = ligacoesDe(passo.id);
  const titulo = limparTexto(nota?.titulo ?? "");
  const pastas = nota?.caminho?.replace(/\.md$/iu, "").split("/") ?? [];
  const temSumario = lido !== null && lido.titulos.length > 1;

  return (
    <div
      ref={caixa}
      className="leitor"
      role="dialog"
      aria-modal="true"
      aria-label={titulo === "" ? "Leitor de notas" : titulo}
      onPointerDown={(e) => e.stopPropagation()}
    >
      <header className="leitor__barra">
        <div className="leitor__passos">
          <button type="button" aria-label="Nota anterior" disabled={trilha.atual === 0} onClick={() => mover(trilha.atual - 1)}>
            <Icone nome="voltar" size={20} />
          </button>
          <button
            type="button"
            aria-label="Próxima nota"
            disabled={trilha.atual === trilha.passos.length - 1}
            onClick={() => mover(trilha.atual + 1)}
          >
            <Icone nome="avancar" size={20} />
          </button>
        </div>
        <p className="leitor__caminho">
          {pastas.map((p, i) => (
            <Fragment key={i}>
              {i > 0 && <span aria-hidden="true"> / </span>}
              <span>{limparTexto(p)}</span>
            </Fragment>
          ))}
        </p>
        {aoEditar !== undefined && nota?.caminho?.startsWith("prometeu/notas/") && (
          <button type="button" aria-label="Editar esta nota" title="Editar" onClick={() => aoEditar(nota.caminho!)}>
            <Icone nome="lapis" size={20} />
          </button>
        )}
        <button type="button" aria-label="Fechar o leitor" onClick={aoFechar}>
          <Icone nome="fechar" size={20} />
        </button>
      </header>
      <div ref={folha} className="leitor__folha" tabIndex={0} role="document" onClick={aoClicar}>
        {pronta === null && (
          <p role="status" className="leitor__espera">
            <Icone nome="carregando" size={18} className="girar" /> Abrindo a nota…
          </p>
        )}
        {pronta !== null && nota === null && (
          <p role="alert" className="aviso-erro leitor__espera">
            <Icone nome="erro" /> Não foi possível ler a nota. Confira se o arquivo ainda está na pasta de notas e
            se o índice está atualizado.
          </p>
        )}
        {nota !== null && lido !== null && (
          <div className={`leitor__pagina${temSumario ? " leitor__pagina--com-sumario" : ""}`}>
            <article className="painel-md">
              <h2>{titulo}</h2>
              {(nota.tags.length > 0 || nota.propriedades.length > 0) && (
                <dl className="leitor__propriedades" aria-label="Propriedades">
                  {nota.propriedades.map((p) => (
                    <Fragment key={p.nome}>
                      <dt>{limparTexto(p.nome)}</dt>
                      <dd>{limparTexto(p.valor)}</dd>
                    </Fragment>
                  ))}
                  {nota.tags.length > 0 && (
                    <>
                      <dt>Tags</dt>
                      <dd>
                        {nota.tags.map((t) => (
                          <span key={t} className="etiqueta">
                            {limparTexto(t)}
                          </span>
                        ))}
                      </dd>
                    </>
                  )}
                </dl>
              )}
              <div className="painel-md__corpo">
                {lido.corpo.length > 0 ? (
                  lido.corpo
                ) : (
                  <p className="aviso">
                    {ligacoes.length > 0 ? "Esta nota não tem texto próprio. Veja abaixo onde ela aparece." : "Nota sem conteúdo."}
                  </p>
                )}
              </div>
              {nota.cortada && (
                <p role="status" className="aviso">
                  Esta nota é muito longa e o leitor mostra só o começo. O arquivo tem o texto inteiro.
                </p>
              )}
              {ligacoes.length > 0 && (
                <section className="leitor__ligacoes" aria-label="Ligações">
                  <h3>{ligacoes.length === 1 ? "1 ligação" : `${ligacoes.length.toLocaleString("pt-BR")} ligações`}</h3>
                  <ul>
                    {ligacoes.map((l) => (
                      <li key={l.id}>
                        <button type="button" onClick={() => abrir(l.id)}>
                          <span>{limparTexto(l.titulo)}</span>
                          <small>{l.tipo}</small>
                        </button>
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </article>
            {temSumario && <Sumario titulos={lido.titulos} ir={ir} />}
          </div>
        )}
      </div>
    </div>
  );
}
