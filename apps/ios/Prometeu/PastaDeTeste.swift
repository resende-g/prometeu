#if DEBUG
import Foundation

/// Pasta com notas inventadas, para os testes de tela: o seletor do iOS não se automatiza bem.
enum PastaDeTeste {
    /// Só com o argumento de abertura `-pastaDeTeste YES`.
    static func pedida() -> URL? {
        guard UserDefaults.standard.bool(forKey: "pastaDeTeste") else { return nil }
        return try? criar(em: FileManager.default.temporaryDirectory)
    }

    static func criar(em lugar: URL) throws -> URL {
        let pasta = lugar.appendingPathComponent("Notas de teste", isDirectory: true)
        try? FileManager.default.removeItem(at: pasta)
        try FileManager.default.createDirectory(at: pasta, withIntermediateDirectories: true)
        let notas = [
            "Consentimento": "Ver [[Contrato]] e [[Leituras]]. Art. 7º da Lei 13.709/2018. #privacidade",
            "Contrato": "Prazo de trinta dias. Ver [[Consentimento]] e o art. 421 da Lei 10.406/2002.",
            "Leituras": "Lista de leituras do mês, com [[Consentimento]]. #leituras",
            "Oficina": "Roteiro da oficina de escrita. Ver [[Leituras]]. #ideias",
        ]
        for (nome, texto) in notas {
            let arquivo = pasta.appendingPathComponent("\(nome).md")
            try "# \(nome)\n\n\(texto)\n".write(to: arquivo, atomically: true, encoding: .utf8)
        }
        return pasta
    }
}
#endif
