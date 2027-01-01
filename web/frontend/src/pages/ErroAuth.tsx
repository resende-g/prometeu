import { Erro } from "../components/Aviso";
import { Pagina } from "../components/Pagina";

export function ErroAuth({ aoFechar }: { aoFechar: () => void }) {
  return (
    <Pagina titulo="Acesso negado">
      <Erro mensagem="Esta janela não tem permissão. Abra o endereço completo mostrado no terminal." />
      <button type="button" onClick={aoFechar}>
        Fechar janela
      </button>
    </Pagina>
  );
}
