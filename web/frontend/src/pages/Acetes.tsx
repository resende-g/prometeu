import { useEffect, useRef, useState } from "react";
import { Carregando, Erro } from "../components/Aviso";
import { Icone } from "../components/Icone";
import { LinkSpa } from "../components/LinkSpa";
import { Pagina } from "../components/Pagina";
import type { Acetes as Ponte, Coleta, Recebimento, Resultado } from "../hooks/useAcetes";
import { ROTAS } from "../rotas";
import { formatarBytes, plural } from "./estado";

/** O Acetes só lista as coletas mais recentes. */
const MAX_NA_LISTA = 50;

function data(iso: string | null): string | null {
  const d = iso === null ? null : new Date(iso);
  if (d === null || Number.isNaN(d.getTime())) return null;
  return d.toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "short" });
}

/** O que ainda falta receber desta coleta, ou o que esperar dela. */
function situacao(c: Coleta): string {
  const partes: string[] = [];
  if (c.recebida !== null) {
    const novos = c.registros - c.recebida.registros;
    const quando = data(c.recebida.em);
    partes.push(quando === null ? "Já recebida" : `Recebida em ${quando}`);
    if (novos > 0) partes.push(`${plural(novos, "registro novo", "registros novos")} desde então`);
  }
  if (c.coletando) partes.push("O Acetes ainda está coletando");
  if (c.por_baixar > 0) partes.push(`${plural(c.por_baixar, "documento", "documentos")} por baixar`);
  return partes.join(". ");
}

function LinhaColeta({ coleta, travado, aoReceber }: { coleta: Coleta; travado: boolean; aoReceber: () => void }) {
  const quando = data(coleta.criada_em);
  const agora = situacao(coleta);
  return (
    <li>
      <div>
        <h3>{coleta.rota}</h3>
        <p className="apoio">
          {[coleta.fonte, plural(coleta.registros, "registro", "registros"), quando && `coleta de ${quando}`]
            .filter(Boolean)
            .join(", ")}
        </p>
        {agora && <p className="apoio">{agora}.</p>}
      </div>
      <button
        type="button"
        className="painel__acao"
        aria-label={`${coleta.recebida ? "Receber de novo" : "Receber"}: ${coleta.rota}, coleta ${coleta.id}`}
        disabled={travado || coleta.registros === 0}
        onClick={aoReceber}
      >
        <Icone nome={coleta.recebida ? "atualizar" : "acetes"} size={18} />
        {coleta.recebida ? "Receber de novo" : "Receber"}
      </button>
    </li>
  );
}

function Andamento({ recebendo, aoParar }: { recebendo: Recebimento; aoParar: () => void }) {
  const { nome, vez, vezes, lidos, total, criadas } = recebendo;
  return (
    <section className="quadro" aria-label="Recebimento em andamento">
      <div role="status">
        <h2>
          Recebendo {nome}
          {vezes > 1 && ` (coleta ${vez} de ${vezes})`}
        </h2>
      </div>
      <progress aria-label={`Registros lidos de ${nome}`} value={Math.min(lidos, total)} max={Math.max(total, 1)} />
      <p>
        {lidos === 0
          ? "O Acetes está preparando os registros…"
          : `${lidos.toLocaleString("pt-BR")} de ${plural(total, "registro lido", "registros lidos")}, ${plural(criadas, "nota criada", "notas criadas")}`}
      </p>
      <button type="button" className="painel__acao" onClick={aoParar}>
        Parar
      </button>
    </section>
  );
}

function Fim({ ultimo }: { ultimo: Resultado }) {
  const numeros: [string, number, boolean][] = [
    ["Notas criadas", ultimo.criadas, true],
    ["Já existiam", ultimo.existentes, true],
    ["Ganharam o texto do documento", ultimo.completadas, ultimo.completadas > 0],
    ["Linhas ilegíveis", ultimo.invalidos, ultimo.invalidos > 0],
    ["Não couberam numa nota", ultimo.falhas, ultimo.falhas > 0],
  ];
  return (
    <section className="quadro" aria-label="Último recebimento">
      <div role="status">
        <h2>
          {ultimo.problema !== null
            ? "O recebimento não terminou"
            : ultimo.interrompido
              ? "Você parou o recebimento"
              : ultimo.ha_mais
                ? "Uma parte já virou nota"
                : ultimo.nome === null
                  ? "Coletas recebidas"
                  : `Coleta ${ultimo.nome} recebida`}
        </h2>
      </div>
      {ultimo.problema !== null && <Erro mensagem={ultimo.problema} />}
      <dl className="placar">
        {numeros
          .filter(([, , mostrar]) => mostrar)
          .map(([rotulo, n]) => (
            <div key={rotulo}>
              <dt>{rotulo}</dt>
              <dd>{n.toLocaleString("pt-BR")}</dd>
            </div>
          ))}
      </dl>
      {(ultimo.problema !== null || ultimo.interrompido) && (
        <p>Receba de novo para continuar: o que já virou nota não se repete.</p>
      )}
      {ultimo.ha_mais && <p>Este é o limite de notas por vez. Receba de novo para continuar.</p>}
      {ultimo.criadas + ultimo.existentes > 0 && (
        <p>
          As notas estão em <code>{ultimo.pasta}</code>. <LinkSpa para="inicio">Ver no Universo</LinkSpa>
        </p>
      )}
    </section>
  );
}

/** Receber de um arquivo: para quem tem o Acetes em outro computador. */
function DeArquivo({ travado, limiteBytes, aoEnviar }: { travado: boolean; limiteBytes: number; aoEnviar: (a: File) => void }) {
  const campo = useRef<HTMLInputElement>(null);
  const [recusa, setRecusa] = useState<string | null>(null);
  return (
    <section className="de-arquivo" aria-labelledby="acetes-arquivo">
      <h2 id="acetes-arquivo">O Acetes está em outro computador?</h2>
      <p className="apoio">
        Lá, baixe a coleta em JSON Lines. Aqui, escolha o arquivo <code>.jsonl</code> (até {formatarBytes(limiteBytes)}).
      </p>
      <button type="button" className="painel__acao" disabled={travado} onClick={() => campo.current?.click()}>
        <Icone nome="documento" size={18} /> Escolher arquivo
      </button>
      <input
        ref={campo}
        type="file"
        accept=".jsonl,.ndjson"
        className="visually-hidden"
        tabIndex={-1}
        aria-label="Arquivo JSON Lines do Acetes"
        onChange={(e) => {
          const arquivo = e.target.files?.[0];
          e.target.value = ""; // escolher o mesmo arquivo de novo volta a disparar
          if (arquivo === undefined) return;
          const grande = arquivo.size > limiteBytes;
          setRecusa(grande ? `${arquivo.name} passa de ${formatarBytes(limiteBytes)}. Conecte ao Acetes para receber coletas grandes.` : null);
          if (!grande) aoEnviar(arquivo);
        }}
      />
      {recusa !== null && <Erro mensagem={recusa} />}
    </section>
  );
}

/** Conecta ao Acetes deste computador e transforma as coletas dele em notas. */
export function Acetes({ ponte, limiteBytes }: { ponte: Ponte; limiteBytes: number }) {
  const { estado, erro, ocupado, carregar, agir, enviar } = ponte;
  useEffect(carregar, [carregar]);
  const conectado = estado?.conectado ?? false;
  const recebendo = estado?.recebendo ?? null;
  const travado = ocupado || recebendo !== null;
  const coletas = estado?.coletas ?? [];
  const semLista = estado?.problema ?? null;

  return (
    <Pagina
      titulo={ROTAS.acetes.rotulo}
      apoio="Cada registro coletado vira uma nota no seu vault."
      acoes={
        conectado && (
          <>
            {coletas.some((c) => c.registros > 0) && (
              <button type="button" disabled={travado} onClick={() => agir("receber/todas")}>
                <Icone nome="acetes" size={18} /> Receber todas
              </button>
            )}
            <button type="button" className="painel__acao" disabled={ocupado} onClick={() => agir("desconectar")}>
              Desconectar
            </button>
          </>
        )
      }
    >
      {estado === null && erro === null && <Carregando />}
      {erro !== null && <Erro mensagem={erro} />}

      {estado !== null && !conectado && (
        <section className="abertura">
          <Icone nome="conectar-ia" size={40} />
          <h2>Traga suas coletas para cá</h2>
          <p className="apoio">
            Abra o Acetes neste computador e clique em conectar. Você escolhe quais coletas viram notas, e tudo continua
            só nesta máquina.
          </p>
          <button type="button" disabled={travado} onClick={() => agir("conectar")}>
            <Icone nome="conectar-ia" size={18} /> Conectar ao Acetes
          </button>
        </section>
      )}

      {recebendo !== null && <Andamento recebendo={recebendo} aoParar={() => agir("parar")} />}
      {recebendo === null && estado?.ultimo != null && <Fim ultimo={estado.ultimo} />}

      {conectado && (
        <section className="coletas" aria-labelledby="acetes-coletas">
          <header>
            <h2 id="acetes-coletas">Coletas</h2>
            <button type="button" className="painel__link" disabled={travado} onClick={carregar}>
              <Icone nome="atualizar" size={16} /> Atualizar a lista
            </button>
          </header>
          {semLista !== null && <Erro mensagem={semLista} />}
          {semLista === null && recebendo === null && coletas.length === 0 && (
            <p>Nenhuma coleta ainda. Faça a primeira no Acetes e atualize a lista.</p>
          )}
          <ul>
            {coletas.map((c) => (
              <LinhaColeta key={c.id} coleta={c} travado={travado} aoReceber={() => agir(`receber/${c.id}`)} />
            ))}
          </ul>
          {coletas.length >= MAX_NA_LISTA && (
            <p className="apoio">O Acetes mostra aqui as {MAX_NA_LISTA} coletas mais recentes.</p>
          )}
        </section>
      )}

      {estado !== null && <DeArquivo travado={travado} limiteBytes={limiteBytes} aoEnviar={enviar} />}
    </Pagina>
  );
}
