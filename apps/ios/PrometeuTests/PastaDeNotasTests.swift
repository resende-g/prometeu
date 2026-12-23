@testable import Prometeu
import XCTest

final class PastaDeNotasTests: XCTestCase {
    func testLembraAPastaMesmoSeElaMudarDeNome() throws {
        let nome = "teste-\(UUID().uuidString)"
        let guardados = try XCTUnwrap(UserDefaults(suiteName: nome))
        defer { guardados.removePersistentDomain(forName: nome) }
        let lembranca = PastaDeNotas(guardados: guardados)
        XCTAssertNil(try lembranca.lembrada())

        let lugar = FileManager.default.temporaryDirectory.appendingPathComponent(nome)
        try FileManager.default.createDirectory(at: lugar, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: lugar) }
        let pasta = try PastaDeTeste.criar(em: lugar)
        try lembranca.guardar(pasta)
        let nova = lugar.appendingPathComponent("Outro nome")
        try FileManager.default.moveItem(at: pasta, to: nova)
        XCTAssertEqual(try lembranca.lembrada()?.lastPathComponent, "Outro nome")

        try FileManager.default.removeItem(at: nova)
        XCTAssertThrowsError(try lembranca.lembrada())
    }

    func testSoPedeNotasAoICloud() {
        XCTAssertEqual(ICloud.notaNaNuvem("a.md"), "a.md")
        XCTAssertEqual(ICloud.notaNaNuvem(".Minha nota.md.icloud"), "Minha nota.md")
        XCTAssertNil(ICloud.notaNaNuvem(".foto.png.icloud"))
        XCTAssertNil(ICloud.notaNaNuvem(".escondida.md"))
        XCTAssertNil(ICloud.notaNaNuvem("livro.pdf"))
    }

    func testSoOServidorDoAplicativoAbreNaTela() throws {
        let casa = try XCTUnwrap(URL(string: "http://127.0.0.1:47683/#t=abc"))
        for (endereco, daCasa) in [
            ("http://127.0.0.1:47683/", true),
            ("http://127.0.0.1:47684/", false),
            ("https://127.0.0.1:47683/", false),
            ("https://resende-g.github.io/", false),
        ] {
            let destino = try XCTUnwrap(URL(string: endereco))
            XCTAssertEqual(TelaWeb.Coordenador.ehDaCasa(destino, casa), daCasa, endereco)
        }
    }
}
