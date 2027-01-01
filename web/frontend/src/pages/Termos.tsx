import { Pagina } from "../components/Pagina";
import { ROTAS } from "../rotas";

export function Termos({ movel = false }: { movel?: boolean }) {
  return (
    <Pagina titulo={ROTAS.termos.rotulo}>
      <ul>
        <li>O Prometeu é local: suas notas e o grafo ficam no seu {movel ? "aparelho" : "computador"}.</li>
        {movel && (
          <li>
            Se você escolher uma pasta do iCloud Drive ou de outro serviço, quem a sincroniza é esse
            serviço, pelas regras dele.
          </li>
        )}
        <li>Não há conta, login nem serviço remoto.</li>
        {movel ? (
          <li>O aplicativo não usa a internet. As atualizações chegam pela loja.</li>
        ) : (
          <>
            <li>
              O Prometeu só usa a internet em dois botões, e só quando você clica: Procurar
              atualizações lê a lista de versões no GitHub, e Atualizar agora baixa de lá o
              instalador. Nenhum envia dados seus.
            </li>
            <li>
              O Acetes só é procurado depois que você clica em Conectar ao Acetes, e só neste
              computador. As coletas viram notas aqui mesmo.
            </li>
            <li>
              Conectar com IA grava a configuração da IA escolhida no seu computador, com uma cópia
              de segurança do arquivo antes.
            </li>
          </>
        )}
        <li>Não há telemetria nem rastreamento de uso.</li>
        <li>Não usamos cookies; o acesso é por um token temporário desta execução.</li>
        <li>
          Os dados pessoais que estiverem nos seus documentos continuam sob o seu controle, como
          prevê a LGPD. O Prometeu não os envia a ninguém.
        </li>
        {!movel && (
          <li>
            Um cliente de IA que você conectar decide, por conta própria, o que envia ao provedor
            dele.
          </li>
        )}
        <li>
          O Prometeu não alega conformidade com normas de certificação (como a ISO); os testes
          não provam ausência de vulnerabilidades.
        </li>
      </ul>
    </Pagina>
  );
}
