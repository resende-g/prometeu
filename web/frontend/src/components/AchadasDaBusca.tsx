import { normalizar, ROTULO_TIPO } from "../grafo/modelo";
import type { AchadaNoTexto, EstadoDaBusca } from "../hooks/useBuscaNoTexto";
import type { Estrela } from "../universo/cena";

const PALAVRA = /([\p{L}\p{N}]+)/u;
const palavras = (texto: string): string[] => normalizar(texto).split(PALAVRA).filter((_, i) => i % 2 === 1);

/** O trecho com as palavras da busca marcadas; a última vale também como começo de palavra. */
function Realcado({ texto, busca }: { texto: string; busca: string }) {
  const termos = palavras(busca);
  const ultimo = termos.at(-1);
  return texto.split(PALAVRA).map((parte, i) => {
    const limpa = i % 2 === 1 ? normalizar(parte) : "";
    const marcada = limpa !== "" && (termos.includes(limpa) || (ultimo !== undefined && limpa.startsWith(ultimo)));
    return marcada ? <mark key={i}>{parte}</mark> : parte;
  });
}

interface Props {
  busca: string;
  /** A lista e o aviso saem quando a pessoa escolhe uma nota: cobririam o painel dela. */
  aberta: boolean;
  porTitulo: readonly Estrela[];
  noTexto: EstadoDaBusca;
  /** As do texto que ainda não estão em `porTitulo`. */
  achadasNoTexto: readonly AchadaNoTexto[];
  aoEscolher: (id: string) => void;
}

function avisoDe(noTexto: EstadoDaBusca, nada: boolean): string | null {
  if (noTexto.tipo === "erro") return `A busca no texto falhou. ${noTexto.mensagem}`;
  if (!nada) return null;
  if (noTexto.tipo === "buscando") return "Procurando no texto das notas…";
  if (noTexto.tipo === "pronta") return "Nada no título nem no texto das notas. Tente outra palavra.";
  return "Nenhuma nota com esse nome. Tente outra palavra.";
}

/** O que a busca do cosmos achou: primeiro pelo título, depois pelo texto, com o trecho. */
export function AchadasDaBusca({ busca, aberta, porTitulo, noTexto, achadasNoTexto, aoEscolher }: Props) {
  const nada = porTitulo.length === 0 && achadasNoTexto.length === 0;
  const aviso = !aberta || busca.trim() === "" ? null : avisoDe(noTexto, nada);
  if (!aberta || (nada && aviso === null)) return null;
  return (
    <div id="universo-achadas" className="universo__achadas chapa">
      {porTitulo.length > 0 && (
        <ul aria-label="Notas encontradas">
          {porTitulo.map((e) => (
            <li key={e.id}>
              <button type="button" onClick={() => aoEscolher(e.id)}>
                <span>{e.titulo}</span>
                <small>{ROTULO_TIPO[e.tipo]}</small>
              </button>
            </li>
          ))}
        </ul>
      )}
      {achadasNoTexto.length > 0 && (
        <>
          <h2 id="t-no-texto">No texto das notas</h2>
          <ul aria-labelledby="t-no-texto">
            {achadasNoTexto.map((a) => (
              <li key={a.id}>
                <button type="button" className="universo__trecho" onClick={() => aoEscolher(a.id)}>
                  <span>{a.titulo}</span>
                  <small>
                    <Realcado texto={a.trecho} busca={busca} />
                  </small>
                </button>
              </li>
            ))}
          </ul>
        </>
      )}
      {aviso !== null && (
        <p role="status" className="universo__nada">
          {aviso}
        </p>
      )}
    </div>
  );
}
