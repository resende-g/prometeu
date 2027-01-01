import type { EntradaAutomatica } from "../../hooks/useEntradaAutomatica";
import { motivoDaFalha } from "../../hooks/useFilaEnvio";
import { Icone } from "../Icone";

/** Configurações: liga a leitura automática da pasta de entrada e mostra o que aconteceu nela. */
export function SecaoEntrada({ entrada }: { entrada: EntradaAutomatica }) {
  const { estado, erro, ocupada, agir } = entrada;
  return (
    <section aria-labelledby="cfg-entrada">
      <h2 id="cfg-entrada">
        <Icone nome="documento" size={18} /> Pasta de entrada
      </h2>
      <p className="painel__dica">
        Com a opção ligada e o Prometeu aberto, todo PDF, EPUB, DOCX ou Markdown novo em{" "}
        <code>prometeu/_entrada</code> vira nota sozinho. O que já estava na pasta fica como está, e o arquivo original não é alterado.
      </p>
      <label>
        <input
          type="checkbox"
          checked={estado?.ligada ?? false}
          disabled={estado === null || ocupada}
          onChange={(e) => agir(e.target.checked ? "ligar" : "desligar")}
        />
        Ler automaticamente a pasta de entrada
      </label>
      {erro && (
        <p role="alert" className="aviso-erro">
          {erro}
        </p>
      )}
      {estado?.ligada && (
        <div className="envio">
          <p role="status" className="envio__resumo">
            {estado.processando ? (
              <>
                <Icone nome="carregando" size={16} className="girar" /> Lendo {estado.processando}…
              </>
            ) : (
              "Esperando arquivos novos."
            )}
          </p>
          {(estado.recentes.length > 0 || estado.falhas.length > 0) && (
            <ul className="envio__lista" aria-label="Arquivos da pasta de entrada" tabIndex={0}>
              {estado.falhas.map(({ nome, codigo }) => (
                <li key={`f-${nome}`} className="envio__item envio__item--erro">
                  <Icone nome="erro" size={18} />
                  <span className="envio__nome" title={nome}>
                    {nome}
                  </span>
                  <small>{motivoDaFalha(codigo)}</small>
                </li>
              ))}
              {estado.recentes.map(({ nome, nota }, i) => (
                <li key={`r-${i}-${nome}`} className="envio__item envio__item--concluida">
                  <Icone nome="confirmar" size={18} />
                  <span className="envio__nome" title={nome}>
                    {nome}
                  </span>
                  <small>{nota ? `Virou nota: ${nota}` : "Virou nota"}</small>
                </li>
              ))}
            </ul>
          )}
          {estado.total_falhas > 0 && (
            <div className="painel__linha">
              <button type="button" className="painel__acao" disabled={ocupada} onClick={() => agir("tentar")}>
                <Icone nome="atualizar" size={16} /> Tentar de novo
              </button>
              {estado.total_falhas > estado.falhas.length && (
                <small>
                  Mostrando {estado.falhas.length} de {estado.total_falhas} falhas.
                </small>
              )}
            </div>
          )}
        </div>
      )}
    </section>
  );
}
