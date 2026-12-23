import SwiftUI

/// O que o aplicativo está mostrando e a pasta aberta.
@MainActor
final class Estado: ObservableObject {
    enum Tela: Equatable {
        case inicio
        case abrindo(String)
        case aberta(URL)
        case falha(String)
    }

    @Published private(set) var tela: Tela = .abrindo("")

    private let lembranca = PastaDeNotas()
    private let seletor = SeletorDePasta()
    private var comecou = false
    private var emSegundoPlano = false
    private var gravacao = UIBackgroundTaskIdentifier.invalid
    /// Pasta com o acesso do iOS ligado; e a última que se tentou abrir, para tentar de novo.
    private var comAcesso: URL?
    private var pretendida: URL?

    func comecar() async {
        guard !comecou else { return }
        comecou = true
        PonteMotor.aoPedirPasta { [weak self] in
            MainActor.assumeIsolated { self?.escolherPasta() }
        }
        #if DEBUG
        if let teste = PastaDeTeste.pedida() { return await abrir(teste) }
        #endif
        await abrirLembrada()
    }

    func escolherPasta() {
        seletor.escolher { [weak self] pasta in
            Task {
                if let pasta {
                    await self?.abrir(pasta)
                } else {
                    _ = try? await Motor.chamar("cancelar_troca") // a interface pode estar esperando
                }
            }
        }
    }

    func tentarDeNovo() async {
        if let pretendida { await abrir(pretendida) } else { await abrirLembrada() }
    }

    func telaNaoCarregou() {
        tela = .falha("A tela do Prometeu não carregou.")
    }

    /// Dá alguns segundos para a gravação automática terminar antes de o iOS pausar o aplicativo.
    func foiParaSegundoPlano() {
        emSegundoPlano = true
        terminarGravacao()
        gravacao = UIApplication.shared.beginBackgroundTask(withName: "gravar") { [weak self] in
            MainActor.assumeIsolated { self?.terminarGravacao() }
        }
        Task {
            try? await Task.sleep(for: .seconds(5))
            terminarGravacao()
        }
    }

    private func terminarGravacao() {
        guard gravacao != .invalid else { return }
        UIApplication.shared.endBackgroundTask(gravacao)
        gravacao = .invalid
    }

    /// O iOS pode ter fechado o servidor local enquanto o aplicativo estava pausado.
    func voltou() async {
        guard emSegundoPlano else { return }
        emSegundoPlano = false
        guard case .aberta = tela else { return }
        if let comAcesso { ICloud.baixarNotas(de: comAcesso) }
        do {
            let resposta = try await Motor.chamar("retomar")
            guard resposta["recarregar"] as? Bool == true, case .aberta = tela,
                  let url = (resposta["url"] as? String).flatMap(URL.init(string:)) else { return }
            tela = .aberta(url)
        } catch {
            tela = .falha(error.localizedDescription)
        }
    }

    private func abrirLembrada() async {
        do {
            if let pasta = try lembranca.lembrada() { await abrir(pasta) } else { tela = .inicio }
        } catch {
            tela = .falha("Não encontrei a pasta das suas notas. Ela pode ter sido movida ou apagada.")
        }
    }

    private func abrir(_ pasta: URL) async {
        pretendida = pasta
        tela = .abrindo(pasta.lastPathComponent)
        let liberada = pasta.startAccessingSecurityScopedResource()
        ICloud.baixarNotas(de: pasta)
        do {
            let url = try await Motor.abrir(pasta, indices: Motor.indices)
            // Só a pasta que abriu é lembrada: uma escolha errada não prende o aplicativo nela.
            try? lembranca.guardar(pasta)
            comAcesso?.stopAccessingSecurityScopedResource()
            comAcesso = liberada ? pasta : nil
            tela = .aberta(url)
        } catch {
            if liberada { pasta.stopAccessingSecurityScopedResource() }
            tela = .falha(error.localizedDescription)
        }
    }
}
