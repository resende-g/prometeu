import Foundation

/// O que o motor respondeu quando não deu certo, já em português e sem conteúdo das notas.
struct FalhaDoMotor: LocalizedError {
    let codigo: String
    let mensagem: String

    var errorDescription: String? { mensagem }
}

/// Fala com `prometeu.movel.chamar` (Python): JSON na ida, JSON na volta.
enum Motor {
    @discardableResult
    static func chamar(_ nome: String, _ argumento: [String: Any] = [:]) async throws -> [String: Any] {
        let ida = try JSONSerialization.data(withJSONObject: argumento)
        let texto = await PonteMotor.chamar(nome, argumento: String(decoding: ida, as: UTF8.self))
        let volta = try JSONSerialization.jsonObject(with: Data(texto.utf8)) as? [String: Any] ?? [:]
        guard volta["ok"] as? Bool == true else {
            throw FalhaDoMotor(
                codigo: volta["codigo"] as? String ?? "MOBILE_FAILED",
                mensagem: volta["mensagem"] as? String ?? "O motor do Prometeu não respondeu."
            )
        }
        return volta
    }

    /// Indexa a pasta e devolve o endereço da tela, em 127.0.0.1 e com o token no fragmento.
    static func abrir(_ pasta: URL, indices: URL) async throws -> URL {
        let resposta = try await chamar("abrir", [
            "vault": pasta.path,
            "indices": indices.path,
            "ao_pedir_pasta": NSNumber(value: PonteMotor.enderecoDoPedidoDePasta),
        ])
        guard let endereco = resposta["url"] as? String, let url = URL(string: endereco) else {
            throw FalhaDoMotor(codigo: "MOBILE_FAILED", mensagem: "O motor não disse onde a tela está.")
        }
        return url
    }

    /// Fora da pasta das notas, que pode estar no iCloud Drive. Se o iOS apagar, é refeito.
    static var indices: URL {
        FileManager.default.urls(for: .cachesDirectory, in: .userDomainMask)[0]
            .appendingPathComponent("indices", isDirectory: true)
    }
}
