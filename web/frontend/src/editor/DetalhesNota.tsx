import { useEffect, useId, useState } from "react";
import { Icone } from "../components/Icone";
import { listarPastas, normalizarTag, type Cabecalho } from "./dados";

interface Props {
  cabecalho: Cabecalho;
  mantidas: readonly string[];
  ligacoes: readonly { alvo: string; nome: string }[];
  aoMudar: (parte: Partial<Cabecalho>) => void;
  aoLigar: () => void;
}

/** Metadados da nota: pasta, tags, propriedades livres e as notas ligadas. */
export function DetalhesNota({ cabecalho, mantidas, ligacoes, aoMudar, aoLigar }: Props) {
  const ids = useId();
  const [pastas, setPastas] = useState<readonly string[]>([]);
  const [pasta, setPasta] = useState(cabecalho.pasta);
  const [tag, setTag] = useState("");
  const [aviso, setAviso] = useState<string | null>(null);
  const [linhas, setLinhas] = useState(() => cabecalho.propriedades.map((p, i) => ({ ...p, k: i })));

  useEffect(() => {
    let vivo = true;
    listarPastas().then(
      (l) => vivo && setPastas(l),
      () => undefined, // sem a lista, o campo continua aceitando o que se digita
    );
    return () => {
      vivo = false;
    };
  }, []);

  const porTag = () => {
    const partes = tag.split(",").filter((t) => t.trim() !== "");
    if (partes.length === 0) return;
    const novas = partes.map(normalizarTag);
    if (novas.includes(null)) {
      setAviso("Tag precisa de uma letra e aceita números, hífen, sublinhado e barra.");
      return;
    }
    setAviso(null);
    setTag("");
    aoMudar({ tags: [...new Set([...cabecalho.tags, ...(novas as string[])])] });
  };
  const mudarLinhas = (novas: typeof linhas) => {
    setLinhas(novas);
    // Linha sem nome ainda está sendo escrita: não vai para o arquivo.
    aoMudar({ propriedades: novas.filter((l) => l.nome.trim() !== "").map(({ nome, valor }) => ({ nome: nome.trim(), valor })) });
  };
  const porPasta = () => {
    const limpa = pasta
      .split("/")
      .map((p) => p.trim())
      .filter((p) => p !== "")
      .join("/");
    setPasta(limpa);
    if (limpa !== cabecalho.pasta) aoMudar({ pasta: limpa });
  };

  return (
    <aside className="ed-detalhes" aria-label="Detalhes da nota">
      <section>
        <h3>
          <label htmlFor={`${ids}-pasta`}>Pasta</label>
        </h3>
        <input
          id={`${ids}-pasta`}
          type="text"
          list={`${ids}-pastas`}
          value={pasta}
          placeholder="Raiz de prometeu/notas"
          maxLength={300}
          onChange={(e) => setPasta(e.target.value)}
          onBlur={porPasta}
          onKeyDown={(e) => e.key === "Enter" && porPasta()}
        />
        <datalist id={`${ids}-pastas`}>
          {pastas.map((p) => (
            <option key={p} value={p} />
          ))}
        </datalist>
        <p className="painel__dica">Pasta nova é criada ao salvar. Use / para uma dentro da outra.</p>
      </section>

      <section>
        <h3>
          <label htmlFor={`${ids}-tag`}>Tags</label>
        </h3>
        {cabecalho.tags.length > 0 && (
          <ul className="ed-tags">
            {cabecalho.tags.map((t) => (
              <li key={t}>
                {t}
                <button
                  type="button"
                  aria-label={`Tirar a tag ${t}`}
                  onClick={() => aoMudar({ tags: cabecalho.tags.filter((x) => x !== t) })}
                >
                  <Icone nome="fechar" size={12} />
                </button>
              </li>
            ))}
          </ul>
        )}
        <input
          id={`${ids}-tag`}
          type="text"
          value={tag}
          placeholder="Escreva e tecle Enter"
          maxLength={200}
          onChange={(e) => setTag(e.target.value)}
          onBlur={porTag}
          onKeyDown={(e) => {
            if (e.key === "Enter" || e.key === ",") {
              e.preventDefault();
              porTag();
            }
          }}
        />
        {aviso && (
          <p role="alert" className="aviso-erro">
            {aviso}
          </p>
        )}
      </section>

      <section>
        <h3>Propriedades</h3>
        {linhas.map((l, i) => (
          <div key={l.k} className="ed-propriedade">
            <input
              type="text"
              aria-label={`Nome da propriedade ${i + 1}`}
              placeholder="autor"
              maxLength={60}
              value={l.nome}
              onChange={(e) => mudarLinhas(linhas.map((x) => (x.k === l.k ? { ...x, nome: e.target.value } : x)))}
            />
            <input
              type="text"
              aria-label={`Valor de ${l.nome || `propriedade ${i + 1}`}`}
              placeholder="valor"
              maxLength={1000}
              value={l.valor}
              onChange={(e) => mudarLinhas(linhas.map((x) => (x.k === l.k ? { ...x, valor: e.target.value } : x)))}
            />
            <button
              type="button"
              aria-label={`Tirar ${l.nome || `propriedade ${i + 1}`}`}
              onClick={() => mudarLinhas(linhas.filter((x) => x.k !== l.k))}
            >
              <Icone nome="lixeira" size={16} />
            </button>
          </div>
        ))}
        <button
          type="button"
          className="ed-secundario"
          onClick={() => setLinhas([...linhas, { nome: "", valor: "", k: Math.max(-1, ...linhas.map((l) => l.k)) + 1 }])}
        >
          <Icone nome="mais" size={16} /> Propriedade
        </button>
        {mantidas.length > 0 && (
          <p className="painel__dica">Guardadas como estão no arquivo: {mantidas.join(", ")}.</p>
        )}
      </section>

      <section>
        <h3>Ligações</h3>
        {ligacoes.length > 0 ? (
          <ul className="ed-ligacoes">
            {ligacoes.map((l) => (
              <li key={l.alvo} title={l.alvo}>
                <Icone nome="ligar" size={14} /> {l.nome}
              </li>
            ))}
          </ul>
        ) : (
          <p className="painel__dica">Nenhuma nota ligada ainda.</p>
        )}
        <button type="button" className="ed-secundario" onClick={aoLigar}>
          <Icone nome="ligar" size={16} /> Ligar a uma nota
        </button>
      </section>
    </aside>
  );
}
