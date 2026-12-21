import { mudarAjustes, useAjustes, type Passeio, type Vista } from "../../universo/estado";

const VISTAS: readonly [Vista, string, string][] = [
  ["universo", "Universo", "Cada nota é uma estrela em órbita."],
  ["neural", "Neural", "As notas desenham um cérebro de pontos."],
];

const PASSEIOS: readonly [Passeio, string][] = [
  ["desligado", "Desligado"],
  ["1", "Depois de 1 minuto"],
  ["5", "Depois de 5 minutos"],
];

/** Painel do botão Universo: a vista do cosmos e os ajustes do céu. */
export function PainelUniverso() {
  const ajustes = useAjustes();
  return (
    <div className="painel">
      <fieldset className="painel__vistas">
        <legend>Vista</legend>
        {VISTAS.map(([valor, rotulo, descricao]) => (
          <label key={valor} className="painel__vista">
            <input
              type="radio"
              name="vista"
              checked={ajustes.vista === valor}
              onChange={() => mudarAjustes({ vista: valor })}
            />
            <span>
              <strong>{rotulo}</strong>
              <small>{descricao}</small>
            </span>
          </label>
        ))}
      </fieldset>
      <fieldset>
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
      </fieldset>
      <fieldset>
        <legend>Mostrar</legend>
        <label>
          <input
            type="checkbox"
            checked={ajustes.nomesOrbitas}
            onChange={(e) => mudarAjustes({ nomesOrbitas: e.target.checked })}
          />
          Nomes das órbitas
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
      <p className="painel__dica">Segure uma nota com o mouse para movê-la; ao soltar, ela volta.</p>
    </div>
  );
}
