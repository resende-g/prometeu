import { Erro } from "../components/Aviso";

export function ErroAuth({ aoFechar }: { aoFechar: () => void }) {
  return (
    <section className="glass pagina" aria-labelledby="t-auth">
      <h1 id="t-auth">Acesso negado</h1>
      <Erro mensagem="Esta janela não tem permissão. Abra o endereço completo mostrado no terminal." />
      <button type="button" onClick={aoFechar}>
        Fechar janela
      </button>
    </section>
  );
}
