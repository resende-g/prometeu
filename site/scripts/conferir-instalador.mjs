// O site diz "Baixar para Windows": só publica se a release mais recente tiver mesmo o instalador.
// Usa GH_TOKEN, se houver, só para o limite de consultas da API pública.

const API = "https://api.github.com/repos/resende-g/prometeu/releases/latest";

const resposta = await fetch(API, {
  headers: {
    Accept: "application/vnd.github+json",
    ...(process.env.GH_TOKEN ? { Authorization: `Bearer ${process.env.GH_TOKEN}` } : {}),
  },
});
if (!resposta.ok) throw new Error(`A lista de versões respondeu ${resposta.status}.`);
const { tag_name: versao, assets: arquivos } = await resposta.json();
const instalador = arquivos.find((a) => /^Prometeu-Setup-[\d.]+\.exe$/.test(a.name));
if (instalador === undefined) {
  console.error(`::error::A release ${versao} não tem o Prometeu-Setup. Publique o instalador antes do site.`);
  process.exit(1);
}
console.log(`${instalador.name} está na release ${versao}.`);
