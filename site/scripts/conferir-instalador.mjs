// O site diz "Baixar para Windows" e "Baixar para Linux": só publica se a release mais recente tiver
// mesmo os dois arquivos. Usa GH_TOKEN, se houver, só para o limite de consultas da API pública.

const API = "https://api.github.com/repos/resende-g/prometeu/releases/latest";
const PEDIDOS = [
  ["Prometeu-Setup-<versão>.exe", /^Prometeu-Setup-[\d.]+\.exe$/],
  ["prometeu_<versão>_amd64.deb", /^prometeu_[\d.]+_amd64\.deb$/],
];

const resposta = await fetch(API, {
  headers: {
    Accept: "application/vnd.github+json",
    ...(process.env.GH_TOKEN ? { Authorization: `Bearer ${process.env.GH_TOKEN}` } : {}),
  },
});
if (!resposta.ok) throw new Error(`A lista de versões respondeu ${resposta.status}.`);
const { tag_name: versao, assets: arquivos } = await resposta.json();
for (const [nome, formato] of PEDIDOS) {
  const achado = arquivos.find((a) => formato.test(a.name));
  if (achado === undefined) {
    console.error(`::error::A release ${versao} não tem o ${nome}. Publique a versão antes do site.`);
    process.exit(1);
  }
  console.log(`${achado.name} está na release ${versao}.`);
}
