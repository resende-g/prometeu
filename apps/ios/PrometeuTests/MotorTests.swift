@testable import Prometeu
import XCTest

/// O Python embutido de verdade, no iOS: abre uma pasta, grava, busca e volta da pausa.
final class MotorTests: XCTestCase {
    private var lugar: URL!

    override func setUpWithError() throws {
        lugar = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: lugar, withIntermediateDirectories: true)
    }

    override func tearDown() async throws {
        try await Motor.chamar("parar")
        try? FileManager.default.removeItem(at: lugar)
    }

    private func abrir() async throws -> (pasta: URL, url: URL) {
        let pasta = try PastaDeTeste.criar(em: lugar)
        let url = try await Motor.abrir(pasta, indices: lugar.appendingPathComponent("indices"))
        return (pasta, url)
    }

    private func pedir(_ url: URL, _ rota: String, corpo: [String: Any]? = nil) async throws -> [String: Any] {
        let partes = url.absoluteString.components(separatedBy: "/#t=")
        var pedido = URLRequest(url: try XCTUnwrap(URL(string: partes[0] + rota)))
        pedido.setValue(partes[1], forHTTPHeaderField: "X-Prometeu-Token")
        if let corpo {
            pedido.httpMethod = "POST"
            pedido.setValue("application/json", forHTTPHeaderField: "Content-Type")
            pedido.httpBody = try JSONSerialization.data(withJSONObject: corpo)
        }
        let (dados, resposta) = try await URLSession.shared.data(for: pedido)
        XCTAssertEqual((resposta as? HTTPURLResponse)?.statusCode, 200, String(decoding: dados, as: UTF8.self))
        return try XCTUnwrap(JSONSerialization.jsonObject(with: dados) as? [String: Any])
    }

    func testAbreAPastaEscolhidaSemDeixarOIndiceNela() async throws {
        let (pasta, url) = try await abrir()
        XCTAssertEqual(url.host, "127.0.0.1")
        let config = try await pedir(url, "/api/config")
        XCTAssertEqual(config["movel"] as? Bool, true)
        XCTAssertEqual(config["pode_trocar_vault"] as? Bool, true)
        let grafo = try await pedir(url, "/api/grafo")
        let titulos = Set((grafo["nos"] as? [[String: Any]] ?? []).compactMap { $0["titulo"] as? String })
        XCTAssertTrue(titulos.isSuperset(of: ["Consentimento", "Contrato", "Leituras", "Oficina"]), "\(titulos)")
        let naPasta = try FileManager.default.subpathsOfDirectory(atPath: pasta.path)
        XCTAssertFalse(naPasta.contains { $0.contains(".sqlite") || $0.contains(".db") }, "\(naPasta)")
        let indices = try FileManager.default.subpathsOfDirectory(atPath: lugar.path + "/indices")
        XCTAssertFalse(indices.isEmpty)
    }

    func testBuscaGravaERegravaUmaNota() async throws {
        let (pasta, url) = try await abrir()
        let achados = try await pedir(url, "/api/buscar?q=oficina")
        XCTAssertTrue("\(achados)".contains("Oficina"), "\(achados)")

        var nota: [String: Any] = [
            "titulo": "Escrita no iPhone", "pasta": "", "tags": [], "propriedades": [], "texto": "Primeira.",
        ]
        let criada = try await pedir(url, "/api/editor", corpo: nota)
        let caminho = try XCTUnwrap(criada["caminho"] as? String)
        nota["caminho"] = caminho
        nota["versao"] = criada["versao"]
        nota["texto"] = "Segunda."
        _ = try await pedir(url, "/api/editor", corpo: nota)
        let gravada = try String(contentsOf: pasta.appendingPathComponent(caminho), encoding: .utf8)
        XCTAssertTrue(gravada.contains("Segunda."), gravada)
    }

    func testVoltaDaPausaNoMesmoEndereco() async throws {
        let (_, url) = try await abrir()
        let resposta = try await Motor.chamar("retomar")
        XCTAssertEqual(resposta["url"] as? String, url.absoluteString)
        XCTAssertEqual(resposta["recarregar"] as? Bool, false)
    }

    func testPastaQueSumiuExplicaOErro() async throws {
        do {
            _ = try await Motor.abrir(lugar.appendingPathComponent("nada"), indices: lugar)
            XCTFail("deveria falhar")
        } catch let falha as FalhaDoMotor {
            XCTAssertFalse(falha.mensagem.isEmpty)
            XCTAssertFalse(falha.mensagem.contains(lugar.path))
        }
    }
}
