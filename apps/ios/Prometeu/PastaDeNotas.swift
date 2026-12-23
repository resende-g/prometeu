import Foundation

/// A pasta que a pessoa escolheu. O iOS só devolve o acesso a ela por um marcador ("bookmark").
struct PastaDeNotas {
    private static let chave = "pasta-de-notas"
    var guardados = UserDefaults.standard

    var temEscolhida: Bool { guardados.data(forKey: Self.chave) != nil }

    func guardar(_ pasta: URL) throws {
        guardados.set(try pasta.bookmarkData(), forKey: Self.chave)
    }

    /// `nil` se nada foi escolhido ainda; erro se a pasta foi apagada ou saiu do alcance.
    func lembrada() throws -> URL? {
        guard let marcador = guardados.data(forKey: Self.chave) else { return nil }
        var velho = false
        return try URL(resolvingBookmarkData: marcador, bookmarkDataIsStale: &velho)
    }
}

/// Notas do iCloud Drive podem estar só na nuvem. Pede as que faltam; o motor as vê ao chegarem.
enum ICloud {
    static func baixarNotas(de pasta: URL) {
        DispatchQueue.global(qos: .utility).async {
            let arquivos = FileManager.default
            guard arquivos.isUbiquitousItem(at: pasta) else { return }
            let chaves: [URLResourceKey] = [.isDirectoryKey, .ubiquitousItemDownloadingStatusKey]
            guard let itens = arquivos.enumerator(at: pasta, includingPropertiesForKeys: chaves) else { return }
            for case let item as URL in itens {
                let valores = try? item.resourceValues(forKeys: Set(chaves))
                let nome = item.lastPathComponent
                if valores?.isDirectory == true {
                    if nome.hasPrefix(".") { itens.skipDescendants() }
                } else if let nota = notaNaNuvem(nome),
                          valores?.ubiquitousItemDownloadingStatus != .current {
                    try? arquivos.startDownloadingUbiquitousItem(
                        at: item.deletingLastPathComponent().appendingPathComponent(nota)
                    )
                }
            }
        }
    }

    /// `a.md` e `.a.md.icloud` (como o iOS mostra o que ainda não baixou) dão `a.md`.
    static func notaNaNuvem(_ nome: String) -> String? {
        var nota = nome
        if nome.hasPrefix("."), nome.hasSuffix(".icloud") {
            nota = String(nome.dropFirst().dropLast(".icloud".count))
        }
        guard !nota.hasPrefix("."), nota.lowercased().hasSuffix(".md") else { return nil }
        return nota
    }
}
