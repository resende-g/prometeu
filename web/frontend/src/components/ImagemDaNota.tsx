import { useEffect, useRef, useState } from "react";
import { requisitarArquivo } from "../api/cliente";

const LARGURA_MAXIMA = 1600;

/**
 * Imagem extraída do documento, guardada em `prometeu/anexos/`. A rota pede o token no cabeçalho,
 * que um `<img src>` não envia; e a CSP recusa `blob:`. Por isso os bytes são pedidos aqui e
 * desenhados num canvas, sem abrir exceção na CSP.
 */
export function ImagemDaNota({ doc, nome, alt }: { doc: string; nome: string; alt: string }) {
  const tela = useRef<HTMLCanvasElement>(null);
  const [falhou, setFalhou] = useState(false);
  useEffect(() => {
    let vivo = true;
    const desenhar = async () => {
      const dados = await requisitarArquivo(`/api/anexo/${encodeURIComponent(doc)}/${encodeURIComponent(nome)}`);
      const imagem = await createImageBitmap(dados);
      const alvo = tela.current;
      if (vivo && alvo !== null) {
        const escala = Math.min(1, LARGURA_MAXIMA / imagem.width);
        alvo.width = Math.max(1, Math.round(imagem.width * escala));
        alvo.height = Math.max(1, Math.round(imagem.height * escala));
        alvo.getContext("2d")?.drawImage(imagem, 0, 0, alvo.width, alvo.height);
      }
      imagem.close();
    };
    desenhar().catch(() => {
      if (vivo) setFalhou(true);
    });
    return () => {
      vivo = false;
    };
  }, [doc, nome]);
  const texto = alt !== "" ? alt : "Imagem do documento";
  if (falhou) return <span className="anexo-ausente">Imagem não disponível: {texto}</span>;
  return <canvas ref={tela} className="imagem-da-nota" role="img" aria-label={texto} width={1} height={1} />;
}
