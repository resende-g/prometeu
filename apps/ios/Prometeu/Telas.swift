import SwiftUI

struct Raiz: View {
    @ObservedObject var estado: Estado

    var body: some View {
        ZStack {
            Color("Fundo").ignoresSafeArea()
            switch estado.tela {
            case .inicio:
                Aviso(
                    titulo: "Escolha a pasta das suas notas",
                    texto: "O Prometeu lê e grava notas Markdown numa pasta sua: neste iPhone, no iCloud Drive ou em outro aplicativo de arquivos. Ele não envia nada pela internet.",
                    principal: ("Escolher pasta", estado.escolherPasta)
                )
            case let .abrindo(nome):
                Abrindo(nome: nome)
            case let .aberta(url):
                TelaWeb(url: url, aoFalhar: estado.telaNaoCarregou)
                    .id(url)
                    .ignoresSafeArea(.container) // o teclado continua empurrando a página
            case let .falha(mensagem):
                Aviso(
                    titulo: "Não deu para abrir",
                    texto: mensagem,
                    principal: ("Tentar de novo", { Task { await estado.tentarDeNovo() } }),
                    secundario: ("Escolher outra pasta", estado.escolherPasta)
                )
            }
        }
    }
}

private struct Abrindo: View {
    let nome: String

    var body: some View {
        VStack(spacing: 20) {
            Image("Busto").resizable().scaledToFit().frame(height: 132).accessibilityHidden(true)
            ProgressView()
            Text(nome.isEmpty ? "Abrindo o Prometeu…" : "Lendo as notas de “\(nome)”…")
                .font(.body)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
        }
        .padding(32)
    }
}

private struct Aviso: View {
    typealias Acao = (nome: String, fazer: () -> Void)

    let titulo: String
    let texto: String
    let principal: Acao
    var secundario: Acao?

    var body: some View {
        GeometryReader { espaco in
            ScrollView { // com letra grande, o texto rola em vez de ser cortado
                VStack(spacing: 18) {
                    Image("Busto").resizable().scaledToFit().frame(height: 168).accessibilityHidden(true)
                    Text("Prometeu")
                        .font(.system(.largeTitle, design: .serif).italic())
                        .accessibilityAddTraits(.isHeader)
                    Text(titulo).font(.title3.weight(.semibold))
                    Text(texto).font(.body).foregroundStyle(.secondary)
                    Button(action: principal.fazer) {
                        Text(principal.nome).font(.headline).frame(maxWidth: .infinity, minHeight: 34)
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(Color(red: 0.93, green: 0.85, blue: 0.72))
                    .foregroundStyle(.black)
                    .padding(.top, 10)
                    if let secundario {
                        Button(secundario.nome, action: secundario.fazer)
                            .foregroundStyle(.primary)
                            .frame(minHeight: 44)
                    }
                }
                .multilineTextAlignment(.center)
                .padding(28)
                .frame(maxWidth: 460)
                .frame(maxWidth: .infinity, minHeight: espaco.size.height)
            }
            .scrollBounceBehavior(.basedOnSize)
        }
    }
}
