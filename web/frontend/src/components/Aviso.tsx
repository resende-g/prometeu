import { Icone } from "./Icone";

export function Carregando() {
  return (
    <p role="status" className="aviso">
      <Icone nome="carregando" className="girar" /> Carregando…
    </p>
  );
}

export function Erro({ mensagem }: { mensagem: string }) {
  return (
    <p role="alert" className="aviso aviso-erro">
      <Icone nome="erro" /> {mensagem}
    </p>
  );
}
