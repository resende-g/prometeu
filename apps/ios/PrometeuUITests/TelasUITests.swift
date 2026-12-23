import XCTest

/// O aplicativo inteiro no simulador: primeira abertura, universo, ida ao segundo plano e troca.
final class TelasUITests: XCTestCase {
    private let app = XCUIApplication()

    override func setUp() {
        continueAfterFailure = false
        app.launchArguments = ["-AppleLanguages", "(pt-BR)", "-AppleLocale", "pt_BR"]
    }

    private func foto(_ nome: String) {
        let anexo = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        anexo.name = nome
        anexo.lifetime = .keepAlways
        add(anexo)
    }

    func testPrimeiraAberturaPedeAPasta() {
        app.launch()
        let escolher = app.buttons["Escolher pasta"]
        XCTAssertTrue(escolher.waitForExistence(timeout: 60))
        foto("1-primeira-abertura")
        escolher.tap()
        sleep(8)
        foto("2-seletor-de-pasta")
        XCTAssertFalse(escolher.exists && escolher.isHittable, "o seletor do iOS não apareceu")
    }

    func testMostraAsNotasEVoltaDoSegundoPlano() {
        app.launchArguments += ["-pastaDeTeste", "YES"]
        app.launch()
        let ajustes = app.webViews.buttons["Configurações"]
        XCTAssertTrue(ajustes.waitForExistence(timeout: 180))
        sleep(4)
        foto("3-universo")

        XCUIDevice.shared.press(.home)
        sleep(8)
        app.activate()
        XCTAssertTrue(ajustes.waitForExistence(timeout: 60))
        ajustes.tap()
        XCTAssertTrue(app.webViews.staticTexts["Notas de teste"].waitForExistence(timeout: 30))
        XCTAssertFalse(app.webViews.staticTexts["Atualizações"].exists)
        foto("4-configuracoes")

        app.webViews.buttons["Mudar de vault"].tap()
        sleep(5)
        foto("5-mudar-de-pasta")
    }

    func testEscreveUmaNotaComOTeclado() {
        app.launchArguments += ["-pastaDeTeste", "YES"]
        app.launch()
        let criar = app.webViews.buttons["Criar nota"]
        XCTAssertTrue(criar.waitForExistence(timeout: 180))
        criar.tap()
        let texto = app.webViews.descendants(matching: .any)
            .matching(NSPredicate(format: "label BEGINSWITH 'Nota de texto'")).firstMatch
        XCTAssertTrue(texto.waitForExistence(timeout: 10))
        texto.tap()
        let titulo = app.webViews.textFields.firstMatch
        XCTAssertTrue(titulo.waitForExistence(timeout: 30))
        titulo.tap()
        titulo.typeText("Nota do iPhone")
        foto("6-editor-com-teclado")
        app.webViews.buttons["Salvar"].tap()
        let salva = app.webViews.staticTexts.matching(NSPredicate(format: "label CONTAINS 'Salvo em Markdown'"))
        XCTAssertTrue(salva.firstMatch.waitForExistence(timeout: 30))
        foto("7-nota-salva")
    }
}
