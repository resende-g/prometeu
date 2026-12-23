import { useEffect, useId, useRef, useState } from "react";
import { Icone } from "../components/Icone";
import { mensagemDeErro } from "../hooks/useApi";
import { buscarNotas, type NotaLigavel } from "./dados";

interface Props {
  aoEscolher: (alvo: string, titulo: string) => void;
  aoFechar: () => void;
}

const ATRASO_MS = 160;
/** Caracteres que não cabem dentro de `[[...]]`. */
const PROIBIDOS = /[[\]|#^\\\n]/u;

/** Busca de uma nota para ligar, por título ou pasta; setas e Enter escolhem. */
export function EscolherNota({ aoEscolher, aoFechar }: Props) {
  const lista = useId();
  const campo = useRef<HTMLInputElement>(null);
  const [busca, setBusca] = useState("");
  const [resposta, setResposta] = useState<{ busca: string; notas: NotaLigavel[]; erro: string | null } | null>(null);
  const [marcada, setMarcada] = useState(0);

  useEffect(() => campo.current?.focus(), []);
  useEffect(() => {
    let vivo = true;
    const t = window.setTimeout(
      () => {
        buscarNotas(busca.trim()).then(
          (notas) => vivo && setResposta({ busca, notas, erro: null }),
          (e: unknown) => vivo && setResposta({ busca, notas: [], erro: mensagemDeErro(e) }),
        );
      },
      busca === "" ? 0 : ATRASO_MS,
    );
    return () => {
      vivo = false;
      window.clearTimeout(t);
    };
  }, [busca]);

  const nome = busca.trim();
  const notas = resposta?.notas ?? [];
  const existe = notas.some((n) => n.titulo.localeCompare(nome, "pt-BR", { sensitivity: "base" }) === 0);
  const opcoes: (NotaLigavel & { nova?: boolean })[] = [
    ...notas,
    ...(nome !== "" && !existe && !PROIBIDOS.test(nome) && resposta?.busca === busca
      ? [{ alvo: nome, titulo: nome, pasta: "", nova: true }]
      : []),
  ];
  const atual = Math.min(marcada, Math.max(0, opcoes.length - 1));

  return (
    <div className="ed-janela" onPointerDown={(e) => e.target === e.currentTarget && aoFechar()}>
      <div
        className="ed-caixa-dialogo"
        role="dialog"
        aria-modal="true"
        aria-label="Ligar a uma nota"
        onKeyDown={(e) => {
          e.stopPropagation();
          if (e.key === "Escape") aoFechar();
          else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
            e.preventDefault();
            const n = Math.max(1, opcoes.length);
            setMarcada((atual + (e.key === "ArrowDown" ? 1 : n - 1)) % n);
          } else if (e.key === "Enter") {
            e.preventDefault();
            const o = opcoes[atual];
            if (o) aoEscolher(o.alvo, o.titulo);
          }
        }}
      >
        <label className="ed-busca">
          <Icone nome="buscar" size={18} />
          <span className="visually-hidden">Buscar nota para ligar</span>
          <input
            ref={campo}
            type="text"
            role="combobox"
            aria-expanded="true"
            aria-controls={lista}
            aria-activedescendant={opcoes.length > 0 ? `${lista}-${atual}` : undefined}
            placeholder="Nome da nota"
            autoComplete="off"
            maxLength={200}
            value={busca}
            onChange={(e) => {
              setBusca(e.target.value);
              setMarcada(0);
            }}
          />
          {resposta?.busca !== busca && <Icone nome="carregando" size={16} className="girar" />}
        </label>
        {resposta?.erro && (
          <p role="alert" className="aviso-erro">
            <Icone nome="erro" size={16} /> {resposta.erro}
          </p>
        )}
        <ul id={lista} role="listbox" aria-label="Notas" className="ed-opcoes">
          {opcoes.map((o, i) => (
            <li
              key={`${o.alvo}-${o.nova ? "nova" : ""}`}
              id={`${lista}-${i}`}
              role="option"
              aria-selected={i === atual}
              onPointerMove={() => setMarcada(i)}
              onClick={() => aoEscolher(o.alvo, o.titulo)}
            >
              <Icone nome={o.nova ? "mais" : "documento"} size={16} />
              <span>
                {o.nova ? `Ligar a “${o.titulo}”` : o.titulo}
                <small>{o.nova ? "Esta nota ainda não existe" : o.pasta || "Raiz do vault"}</small>
              </span>
            </li>
          ))}
        </ul>
        {resposta !== null && !resposta.erro && opcoes.length === 0 && (
          <p className="painel__dica">Nenhuma nota encontrada.</p>
        )}
      </div>
    </div>
  );
}
