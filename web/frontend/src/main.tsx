import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import App from "./App";
import "./styles/reset.css";
import "./styles/tokens.css";
import "./styles/fontes.css";
import "./styles/chapa.css";
import "./styles/grafo.css";
import "./styles/paginas.css";
import "./styles/universo.css";
import "./styles/navegacao.css";
import "./styles/leitor.css";
import "./styles/editor.css";

const raiz = document.getElementById("raiz");
if (!raiz) throw new Error("elemento #raiz ausente");
createRoot(raiz).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
