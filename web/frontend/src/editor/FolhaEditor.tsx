import { lazy, Suspense, useCallback, useEffect, useEffectEvent, useRef, useState } from "react";
import { ErroApi } from "../api/cliente";
import type { TipoNovo } from "../components/BotaoCriar";
import { Icone } from "../components/Icone";
import { mensagemDeErro } from "../hooks/useApi";
import { abrirNota, salvarNota, tituloDoTexto, type Cabecalho, type CorpoDaNota, type NotaAberta } from "./dados";
import { DetalhesNota } from "./DetalhesNota";
import { EscolherNota } from "./EscolherNota";

const EditorTexto = lazy(() => import("./EditorTexto").then((m) => ({ default: m.EditorTexto })));
const EditorCanvas = lazy(() => import("../desenho/EditorCanvas").then((m) => ({ default: m.EditorCanvas })));

export type AlvoEditor = { tipo: "nova"; formato: TipoNovo } | { tipo: "existente"; caminho: string };

interface Props {
  alvo: AlvoEditor;
  aoFechar: () => void;
  /** Uma gravação chegou ao disco: o cosmos precisa se atualizar. */
  aoSalvar: () => void;
}

const AUTOSALVAR_MS = 1500;
const FOCAVEIS =
  "button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea, [contenteditable='true'], [tabindex='0']";

const nova = (canvas: boolean): NotaAberta => ({
  caminho: "",
  versao: "",
  titulo: "",
  pasta: "",
  tags: [],
  propriedades: [],
  mantidas: [],
  canvas,
  texto: "",
});

/** Abre a nota (ou uma folha em branco) e mostra o editor certo para ela. */
export default function FolhaEditor({ alvo, aoFechar, aoSalvar }: Props) {
  // `vez` muda para abrir de novo a versão do arquivo depois de um conflito.
  const [vez, setVez] = useState(0);
  const [aberta, setAberta] = useState<{ vez: number; nota: NotaAberta | null; erro: string } | null>(() =>
    alvo.tipo === "nova" ? { vez: 0, nota: nova(alvo.formato === "canvas"), erro: "" } : null,
  );
  const [caminho, setCaminho] = useState(alvo.tipo === "existente" ? alvo.caminho : null);

  useEffect(() => {
    if (caminho === null || (alvo.tipo === "nova" && vez === 0)) return;
    let vivo = true;
    abrirNota(caminho).then(
      (nota) => vivo && setAberta({ vez, nota, erro: "" }),
      (e: unknown) => vivo && setAberta({ vez, nota: null, erro: mensagemDeErro(e) }),
    );
    return () => {
      vivo = false;
    };
  }, [caminho, vez, alvo.tipo]);

  const pronta = aberta?.vez === vez ? aberta : null;
  if (pronta?.nota) {
    return (
      <Folha
        key={vez}
        nota={pronta.nota}
        aoFechar={aoFechar}
        aoSalvar={aoSalvar}
        aoReabrir={(c) => {
          setCaminho(c);
          setVez((v) => v + 1);
        }}
      />
    );
  }
  return (
    <div className="ed" role="dialog" aria-modal="true" aria-label="Editor de notas">
      <header className="ed-barra">
        <span className="ed-espaco" />
        <button type="button" aria-label="Fechar o editor" onClick={aoFechar}>
          <Icone nome="fechar" size={20} />
        </button>
      </header>
      {pronta === null ? (
        <p role="status" className="ed-espera">
          <Icone nome="carregando" size={20} className="girar" /> Abrindo a nota…
        </p>
      ) : (
        <p role="alert" className="aviso-erro ed-espera">
          <Icone nome="erro" /> {pronta.erro}
        </p>
      )}
    </div>
  );
}

type Situacao =
  | { tipo: "nova" | "sujo" | "salvando" }
  | { tipo: "salvo"; links: number }
  | { tipo: "erro"; mensagem: string }
  | { tipo: "conflito"; sumiu: boolean };

function Folha({
  nota,
  aoFechar,
  aoSalvar,
  aoReabrir,
}: {
  nota: NotaAberta;
  aoFechar: () => void;
  aoSalvar: () => void;
  aoReabrir: (caminho: string) => void;
}) {
  const [cabecalho, setCabecalho] = useState<Cabecalho>({
    titulo: nota.titulo,
    pasta: nota.pasta,
    tags: nota.tags,
    propriedades: nota.propriedades,
  });
  const [situacao, setSituacao] = useState<Situacao>(
    nota.caminho === "" ? { tipo: "nova" } : { tipo: "salvo", links: 0 },
  );
  const [ligacoes, setLigacoes] = useState<readonly { alvo: string; nome: string }[]>([]);
  const [detalhes, setDetalhes] = useState(() => !nota.canvas && window.innerWidth > 1100);
  const [escolhendo, setEscolhendo] = useState(false);
  const [saindo, setSaindo] = useState(false);

  const caixa = useRef<HTMLDivElement>(null);
  const campoTitulo = useRef<HTMLInputElement>(null);
  const corpo = useRef<CorpoDaNota | null>(null);
  const disco = useRef({ caminho: nota.caminho === "" ? null : nota.caminho, versao: nota.versao });
  /** Sobe a cada mudança; o que foi salvo é a revisão `salva`. */
  const revisao = useRef({ atual: 0, salva: 0 });
  const emCurso = useRef<Promise<boolean> | null>(null);
  const [mudancas, setMudancas] = useState(0);

  const mudar = useCallback(() => {
    revisao.current.atual++;
    setMudancas(revisao.current.atual);
    setSituacao((s) => (s.tipo === "conflito" ? s : { tipo: "sujo" }));
  }, []);
  /** O mesmo do estado, à mão de uma gravação que ficou esperando a vez. */
  const escrito = useRef(cabecalho);
  const guardarCabecalho = (c: Cabecalho) => {
    escrito.current = c;
    setCabecalho(c);
  };
  const mudarCabecalho = (parte: Partial<Cabecalho>) => {
    guardarCabecalho({ ...escrito.current, ...parte });
    mudar();
  };

  const gravar = async (forcar: boolean): Promise<boolean> => {
    if (corpo.current === null) return false;
    const enviada = revisao.current.atual;
    const enviado = escrito.current;
    const titulo =
      enviado.titulo.trim() || tituloDoTexto(corpo.current.obterInicio()) || (nota.canvas ? "Canvas" : "Nota sem título");
    setSituacao({ tipo: "salvando" });
    try {
      const r = await salvarNota({
        ...enviado,
        titulo,
        caminho: disco.current.caminho,
        versao: disco.current.versao,
        texto: corpo.current.obterTexto(),
        canvas: nota.canvas,
        forcar,
      });
      disco.current = { caminho: r.caminho, versao: r.versao };
      revisao.current.salva = enviada;
      // O servidor ajusta o que não cabe em nome de arquivo e desempata nomes iguais.
      if (escrito.current.titulo === enviado.titulo) guardarCabecalho({ ...escrito.current, titulo: r.titulo });
      setSituacao(revisao.current.atual === enviada ? { tipo: "salvo", links: r.links_atualizados } : { tipo: "sujo" });
      aoSalvar();
      return true;
    } catch (e) {
      const codigo = e instanceof ErroApi ? e.codigo : "";
      const sumiu = codigo === "NOTE_UNAVAILABLE";
      setSituacao(
        sumiu || codigo === "NOTE_CHANGED" ? { tipo: "conflito", sumiu } : { tipo: "erro", mensagem: mensagemDeErro(e) },
      );
      return false;
    }
  };
  /** Uma gravação de cada vez: a segunda espera a primeira e leva o texto mais novo. */
  const salvar = async (forcar = false): Promise<boolean> => {
    while (emCurso.current !== null) await emCurso.current;
    const p = gravar(forcar);
    emCurso.current = p;
    const certo = await p;
    emCurso.current = null;
    return certo;
  };
  const autosalvar = useEffectEvent(() => {
    // Enquanto o título está sendo digitado, o arquivo não troca de nome a cada pausa.
    if (document.activeElement !== campoTitulo.current) void salvar();
  });

  // Grava sozinho um pouco depois da última mudança; nota nova espera ter título.
  const temNome = cabecalho.titulo.trim() !== "" || nota.caminho !== "";
  const sujo = situacao.tipo === "sujo";
  useEffect(() => {
    if (!sujo || !temNome) return;
    const t = window.setTimeout(autosalvar, AUTOSALVAR_MS);
    return () => window.clearTimeout(t);
  }, [mudancas, sujo, temNome]);

  const pendente = () => revisao.current.atual !== revisao.current.salva;
  const fechar = async () => {
    if (saindo) return;
    const nadaEscrito =
      disco.current.caminho === null &&
      (corpo.current?.vazio() ?? true) &&
      cabecalho.titulo.trim() === "";
    if (!pendente() || nadaEscrito) {
      aoFechar();
      return;
    }
    setSaindo(true);
    while (emCurso.current !== null) await emCurso.current;
    if (!pendente() || (await salvar())) aoFechar();
    else setSaindo(false);
  };

  useEffect(() => {
    const avisar = (e: BeforeUnloadEvent) => {
      if (revisao.current.atual !== revisao.current.salva) e.preventDefault();
    };
    window.addEventListener("beforeunload", avisar);
    return () => window.removeEventListener("beforeunload", avisar);
  }, []);
  useEffect(() => {
    const antes = document.activeElement as HTMLElement | null;
    if (nota.caminho === "" && !nota.canvas) campoTitulo.current?.focus();
    return () => antes?.focus();
  }, [nota]);

  const aoTeclar = useEffectEvent((e: KeyboardEvent) => {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && e.key.toLowerCase() === "s") {
      e.preventDefault();
      void salvar();
      return;
    }
    if (e.key !== "Tab" || escolhendo) return;
    // O foco dá a volta dentro da folha; o cosmos atrás dela não recebe teclado.
    const todos = [...(caixa.current?.querySelectorAll<HTMLElement>(FOCAVEIS) ?? [])];
    const [primeiro, ultimo] = [todos[0], todos.at(-1)];
    if (e.shiftKey && document.activeElement === primeiro) {
      e.preventDefault();
      ultimo?.focus();
    } else if (!e.shiftKey && document.activeElement === ultimo) {
      e.preventDefault();
      primeiro?.focus();
    }
  });
  useEffect(() => {
    const ouvir = (e: KeyboardEvent) => aoTeclar(e);
    window.addEventListener("keydown", ouvir);
    return () => window.removeEventListener("keydown", ouvir);
  }, []);

  const pedirNota = useCallback(() => setEscolhendo(true), []);
  const receberLigacoes = useCallback((l: { alvo: string; nome: string }[]) => {
    setLigacoes((a) => (a.length === l.length && a.every((x, i) => x.alvo === l[i]!.alvo) ? a : l));
  }, []);
  const Corpo = nota.canvas ? EditorCanvas : EditorTexto;

  return (
    <div
      ref={caixa}
      className={`ed${nota.canvas ? " ed--canvas" : ""}`}
      role="dialog"
      aria-modal="true"
      aria-label={nota.canvas ? "Editor de canvas" : "Editor de nota"}
    >
      <header className="ed-barra">
        <Icone nome={nota.canvas ? "canvas" : "documento"} size={22} />
        <input
          ref={campoTitulo}
          className="ed-titulo"
          type="text"
          aria-label="Título da nota"
          placeholder={nota.canvas ? "Canvas sem título" : "Nota sem título"}
          maxLength={120}
          value={cabecalho.titulo}
          onChange={(e) => mudarCabecalho({ titulo: e.target.value })}
          onBlur={() => sujo && cabecalho.titulo.trim() !== "" && void salvar()}
          onKeyDown={(e) => {
            if (e.key !== "Enter") return;
            e.preventDefault();
            caixa.current?.querySelector<HTMLElement>("[contenteditable='true'], .cv-superficie")?.focus();
          }}
        />
        <p role="status" className="ed-situacao" data-tipo={situacao.tipo}>
          {situacao.tipo === "salvando" && (
            <>
              <Icone nome="carregando" size={16} className="girar" /> Salvando…
            </>
          )}
          {situacao.tipo === "salvo" && (
            <>
              <Icone nome="confirmar" size={16} />
              {situacao.links > 0
                ? `Salvo; ${situacao.links} ${situacao.links === 1 ? "nota passou" : "notas passaram"} a apontar para o nome novo`
                : "Salvo em Markdown"}
            </>
          )}
          {situacao.tipo === "sujo" && (temNome ? "Mudanças por salvar" : "Dê um título para salvar sozinho")}
          {situacao.tipo === "nova" && "Nota nova"}
          {situacao.tipo === "conflito" && "Não salvo"}
          {situacao.tipo === "erro" && (
            <span role="alert">
              <Icone nome="erro" size={16} /> {situacao.mensagem}
            </span>
          )}
        </p>
        <button type="button" className="ed-principal" onClick={() => void salvar()} disabled={situacao.tipo === "salvando"}>
          Salvar
        </button>
        <button type="button" aria-label="Detalhes da nota" title="Pasta, tags, propriedades e ligações" aria-expanded={detalhes} onClick={() => setDetalhes((d) => !d)}>
          <Icone nome="painel" size={20} />
        </button>
        <button type="button" aria-label="Fechar o editor" title="Salvar e fechar" onClick={() => void fechar()}>
          <Icone nome="fechar" size={20} />
        </button>
      </header>
      {situacao.tipo === "conflito" && (
        <div role="alert" className="ed-conflito">
          <p>
            <Icone nome="info" size={18} />{" "}
            {situacao.sumiu
              ? "O arquivo desta nota mudou de lugar ou foi apagado."
              : "Este arquivo mudou em outro programa."}{" "}
            Seu texto continua aberto, sem salvar.
          </p>
          <button
            type="button"
            onClick={() => {
              if (situacao.sumiu) disco.current = { caminho: null, versao: "" };
              void salvar(true);
            }}
          >
            {situacao.sumiu ? "Salvar como nota nova" : "Salvar a minha versão"}
          </button>
          {situacao.sumiu ? (
            <button type="button" className="ed-secundario" onClick={aoFechar}>
              Fechar sem salvar
            </button>
          ) : (
            <button
              type="button"
              className="ed-secundario"
              onClick={() => disco.current.caminho !== null && aoReabrir(disco.current.caminho)}
            >
              Abrir a versão do arquivo
            </button>
          )}
        </div>
      )}
      {situacao.tipo === "erro" && (
        <div className="ed-conflito">
          <p>Nada foi perdido: o texto continua aberto.</p>
          <button type="button" onClick={() => void salvar()}>
            Tentar de novo
          </button>
          <button type="button" className="ed-secundario" onClick={aoFechar}>
            Fechar sem salvar
          </button>
        </div>
      )}
      <div className="ed-corpo">
        <Suspense
          fallback={
            <p role="status" className="ed-espera">
              <Icone nome="carregando" size={20} className="girar" /> Abrindo o editor…
            </p>
          }
        >
          <Corpo
            texto={nota.texto}
            ref={corpo}
            aoMudar={mudar}
            aoMudarLigacoes={receberLigacoes}
            aoPedirNota={pedirNota}
          />
        </Suspense>
        {detalhes && (
          <DetalhesNota
            cabecalho={cabecalho}
            mantidas={nota.mantidas}
            ligacoes={ligacoes}
            aoMudar={mudarCabecalho}
            aoLigar={pedirNota}
          />
        )}
      </div>
      {escolhendo && (
        <EscolherNota
          aoFechar={() => setEscolhendo(false)}
          aoEscolher={(alvo, titulo) => {
            setEscolhendo(false);
            corpo.current?.ligar(alvo, titulo);
          }}
        />
      )}
    </div>
  );
}
