// Liga a página: o céu da abertura, o céu da seção Interface e o botão de pausa.
// Sem JavaScript o texto, as capturas e os comandos continuam todos na página.

import { geometria } from "../../web/frontend/src/universo/cena";
import { type Cosmos, type Vista, montarCosmos, resumoDaEstrela } from "./cosmos";
import { enquadrarAbertura } from "./enquadramento";

const pegar = <T extends HTMLElement>(id: string): T => {
  const elemento = document.getElementById(id);
  if (elemento === null) throw new Error(`Falta #${id} na página.`);
  return elemento as T;
};

const abertura = montarCosmos(pegar<HTMLCanvasElement>("ceu-abertura"), {
  enquadrar: enquadrarAbertura,
  nomes: false,
  penumbra: 0.6,
  alvoDoMouse: pegar("inicio"),
});

const cartao = pegar("cartao");
const ceu = pegar("ceu");
ceu.hidden = false;
let noCartao: string | null = null;
const interfaceDoCeu = montarCosmos(pegar<HTMLCanvasElement>("ceu-interface"), {
  enquadrar: geometria,
  nomes: true,
  aoFocar: (estrela, onde) => {
    cartao.classList.toggle("ceu__cartao--visivel", estrela !== null && onde !== null);
    if (estrela === null || onde === null) return;
    if (noCartao !== estrela.id) {
      noCartao = estrela.id;
      const nome = document.createElement("strong");
      nome.textContent = estrela.titulo;
      cartao.replaceChildren(nome, resumoDaEstrela(estrela));
    }
    // Perto da borda direita o cartão abre para a esquerda, para não sair da tela.
    const largura = cartao.offsetWidth;
    const espaco = cartao.parentElement?.clientWidth ?? 0;
    const x = onde.x + 14 + largura > espaco ? Math.max(8, onde.x - 14 - largura) : onde.x + 14;
    cartao.style.transform = `translate(${x}px, ${onde.y + 14}px)`;
  },
});
if (interfaceDoCeu === null) ceu.hidden = true;

const vistas = ceu.querySelectorAll<HTMLButtonElement>("[data-vista]");
for (const botao of vistas) {
  botao.addEventListener("click", () => {
    interfaceDoCeu?.mudarVista(botao.dataset.vista as Vista);
    for (const b of vistas) b.setAttribute("aria-pressed", String(b === botao));
  });
}

// Movimento: parado se o sistema pede; senão, a pessoa pausa quando quiser.
const reduzido = window.matchMedia("(prefers-reduced-motion: reduce)");
const botaoMovimento = pegar<HTMLButtonElement>("movimento");
const ceus = [abertura, interfaceDoCeu].filter((c): c is Cosmos => c !== null);
let pausado = false;
const acertarMovimento = () => {
  botaoMovimento.hidden = reduzido.matches || ceus.length === 0;
  botaoMovimento.textContent = pausado ? "Retomar movimento" : "Pausar movimento";
  for (const c of ceus) c.mover(!reduzido.matches && !pausado);
};
botaoMovimento.addEventListener("click", () => {
  pausado = !pausado;
  acertarMovimento();
});
reduzido.addEventListener("change", acertarMovimento);
acertarMovimento();
