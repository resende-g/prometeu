import { mudarAjustes, useAjustes, type Passeio, type Vista } from "../../universo/estado";

const PASSEIOS: readonly [Passeio, string][] = [
  ["desligado", "Desligado"],
  ["1", "Depois de 1 minuto"],
  ["5", "Depois de 5 minutos"],
];

const VISTAS: readonly [Vista, string][] = [
  ["universo", "Universo"],
  ["neural", "Cérebro"],
  ["arvore", "Árvore"],
];

/** Painel Ajustes do céu: valem para as três vistas, universo, cérebro e árvore. */
export function PainelAjustes() {
  const ajustes = useAjustes();
  return (
    <div className="painel">
      <fieldset>
        <legend>Ver como</legend>
        {VISTAS.map(([valor, rotulo]) => (
          <label key={valor}>
            <input
              type="radio"
              name="vista"
              checked={ajustes.vista === valor}
              onChange={() => mudarAjustes({ vista: valor })}
            />
            {rotulo}
          </label>
        ))}
      </fieldset>
      <fieldset disabled={ajustes.vista === "arvore"}>
        <legend>Agrupar por</legend>
        <label>
          <input
            type="radio"
            name="agrupamento"
            checked={ajustes.agrupamento === "tipo"}
            onChange={() => mudarAjustes({ agrupamento: "tipo" })}
          />
          Tipo de nota
        </label>
        <label>
          <input
            type="radio"
            name="agrupamento"
            checked={ajustes.agrupamento === "pasta"}
            onChange={() => mudarAjustes({ agrupamento: "pasta" })}
          />
          Pasta do vault
        </label>
        {ajustes.vista === "arvore" && <p className="painel__dica">A árvore é sempre feita das pastas do vault.</p>}
      </fieldset>
      <fieldset>
        <legend>Mostrar</legend>
        <label>
          <input
            type="checkbox"
            checked={ajustes.nomesOrbitas}
            onChange={(e) => mudarAjustes({ nomesOrbitas: e.target.checked })}
          />
          {ajustes.vista === "arvore" ? "Nomes das pastas nos galhos" : "Nomes das órbitas"}
        </label>
        <label>
          <input
            type="checkbox"
            checked={ajustes.nomesEstrelas}
            onChange={(e) => mudarAjustes({ nomesEstrelas: e.target.checked })}
          />
          Nomes das notas mais ligadas
        </label>
        <label>
          <input
            type="checkbox"
            checked={ajustes.girar}
            onChange={(e) => mudarAjustes({ girar: e.target.checked })}
          />
          Girar
        </label>
      </fieldset>
      <fieldset>
        <legend>Passeio quando ninguém mexe</legend>
        {PASSEIOS.map(([valor, rotulo]) => (
          <label key={valor}>
            <input
              type="radio"
              name="passeio"
              checked={ajustes.passeio === valor}
              onChange={() => mudarAjustes({ passeio: valor })}
            />
            {rotulo}
          </label>
        ))}
      </fieldset>
      <p className="painel__dica">Segure uma nota com o mouse para movê-la; ao soltar, ela volta. Arraste o fundo para passear e use a roda do mouse, + ou − para o zoom.</p>
    </div>
  );
}
