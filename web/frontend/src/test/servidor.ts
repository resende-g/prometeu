import { setupServer } from "msw/node";

// Servidor MSW compartilhado: simula a API local nos testes de componente.
// Toda requisição sem handler (inclusive qualquer uma externa) derruba o teste.
export const servidor = setupServer();
