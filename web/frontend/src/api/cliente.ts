// Cliente da API local. O token vem do fragmento da URL (nunca vai ao servidor nem a logs),
// fica só em memória e nunca é exibido na interface.

export class ErroApi extends Error {
  readonly status: number;
  readonly codigo: string;
  constructor(status: number, codigo: string, mensagem: string) {
    super(mensagem);
    this.name = "ErroApi";
    this.status = status;
    this.codigo = codigo;
  }
}

export function extrairToken(fragmento: string): string | null {
  const m = /^#t=([^&]+)$/.exec(fragmento);
  return m?.[1] ?? null;
}

let tokenAtual: string | null = null;

/** Lê o token do fragmento e o apaga da barra de endereço. */
export function capturarToken(janela: Window = window): string | null {
  const t = extrairToken(janela.location.hash);
  if (t !== null) {
    tokenAtual = t;
    janela.history.replaceState({}, "", janela.location.pathname + janela.location.search);
  }
  return tokenAtual;
}

export function temToken(): boolean {
  return tokenAtual !== null;
}

type Buscar = (entrada: string, init?: RequestInit) => Promise<Response>;

export interface OpcoesRequisicao {
  token?: string | null;
  buscar?: Buscar;
  metodo?: string;
  corpo?: BodyInit;
  cabecalhos?: Record<string, string>;
  /** Consulta de fundo, que se repete sozinha: não acende o aviso de carregando. */
  silenciosa?: boolean;
}

// --- atividade: quantos pedidos estão no ar -----------------------------------------------------

let noAr = 0;
const ouvintes = new Set<() => void>();

function contar(quanto: 1 | -1): void {
  noAr += quanto;
  for (const ouvir of ouvintes) ouvir();
}

export function assinarAtividade(ouvir: () => void): () => void {
  ouvintes.add(ouvir);
  return () => ouvintes.delete(ouvir);
}

export function obterAtividade(): number {
  return noAr;
}

async function pedir<T>(
  caminho: string,
  opcoes: OpcoesRequisicao,
  ler: (resposta: Response) => Promise<T>,
): Promise<T> {
  if (opcoes.silenciosa) return ler(await buscarResposta(caminho, opcoes));
  contar(1);
  try {
    return await ler(await buscarResposta(caminho, opcoes));
  } finally {
    contar(-1);
  }
}

async function buscarResposta(caminho: string, opcoes: OpcoesRequisicao): Promise<Response> {
  const token = opcoes.token === undefined ? tokenAtual : opcoes.token;
  const buscar: Buscar = opcoes.buscar ?? ((e, i) => fetch(e, i));
  const cabecalhos: Record<string, string> = { ...(opcoes.cabecalhos ?? {}) };
  if (token) cabecalhos["X-Prometeu-Token"] = token;
  let resposta: Response;
  try {
    resposta = await buscar(caminho, {
      method: opcoes.metodo ?? "GET",
      headers: cabecalhos,
      body: opcoes.corpo,
    });
  } catch {
    throw new ErroApi(0, "WEB_UNREACHABLE", "Não foi possível falar com o servidor local.");
  }
  if (resposta.ok) return resposta;
  const e = ((await resposta.json().catch(() => null)) ?? {}) as { codigo?: string; mensagem?: string };
  throw new ErroApi(
    resposta.status,
    e.codigo ?? "WEB_ERROR",
    e.mensagem ?? "O servidor recusou a requisição.",
  );
}

export async function requisitar(caminho: string, opcoes: OpcoesRequisicao = {}): Promise<unknown> {
  return pedir(caminho, opcoes, (resposta) => resposta.json().catch(() => null) as Promise<unknown>);
}

/** Bytes de um arquivo servido pela API (as imagens das notas). */
export async function requisitarArquivo(caminho: string, opcoes: OpcoesRequisicao = {}): Promise<Blob> {
  return pedir(caminho, opcoes, (resposta) => resposta.blob());
}

/** POST sem corpo: as ações de um clique (conectar, instalar, ligar, procurar). */
export function acionar(caminho: string, opcoes: Pick<OpcoesRequisicao, "silenciosa"> = {}): Promise<unknown> {
  return requisitar(caminho, { ...opcoes, metodo: "POST", corpo: "", cabecalhos: { "Content-Type": "text/plain" } });
}
