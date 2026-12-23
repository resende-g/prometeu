import UIKit
import UniformTypeIdentifiers

/// O seletor de pastas do iOS (aplicativo Arquivos).
@MainActor
final class SeletorDePasta: NSObject, UIDocumentPickerDelegate {
    private var responder: ((URL?) -> Void)?

    /// `nil` se a pessoa cancelou.
    func escolher(_ resposta: @escaping (URL?) -> Void) {
        guard responder == nil else { return } // já está na tela
        guard let tela = Self.telaDaFrente() else { return resposta(nil) }
        responder = resposta
        let seletor = UIDocumentPickerViewController(forOpeningContentTypes: [.folder])
        seletor.delegate = self
        tela.present(seletor, animated: true)
    }

    func documentPicker(_: UIDocumentPickerViewController, didPickDocumentsAt urls: [URL]) {
        terminar(urls.first)
    }

    func documentPickerWasCancelled(_: UIDocumentPickerViewController) {
        terminar(nil)
    }

    private func terminar(_ pasta: URL?) {
        let resposta = responder
        responder = nil
        resposta?(pasta)
    }

    private static func telaDaFrente() -> UIViewController? {
        let janelas = UIApplication.shared.connectedScenes
            .compactMap { $0 as? UIWindowScene }
            .flatMap(\.windows)
        var tela = (janelas.first(where: \.isKeyWindow) ?? janelas.first)?.rootViewController
        while let proxima = tela?.presentedViewController { tela = proxima }
        return tela
    }
}
