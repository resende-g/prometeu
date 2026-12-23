import SwiftUI
import WebKit

/// A interface do Prometeu, servida pelo próprio aplicativo em 127.0.0.1.
struct TelaWeb: UIViewRepresentable {
    let url: URL
    let aoFalhar: () -> Void

    func makeCoordinator() -> Coordenador { Coordenador(url: url, aoFalhar: aoFalhar) }

    func makeUIView(context: Context) -> WKWebView {
        let web = WKWebView(frame: .zero)
        web.navigationDelegate = context.coordinator
        web.uiDelegate = context.coordinator
        web.isOpaque = false // sem o clarão branco enquanto a página carrega
        web.backgroundColor = .black
        web.scrollView.backgroundColor = .black
        web.scrollView.bounces = false
        web.scrollView.contentInsetAdjustmentBehavior = .never
        web.allowsLinkPreview = false
        #if DEBUG
        web.isInspectable = true
        #endif
        web.load(URLRequest(url: url))
        return web
    }

    func updateUIView(_: WKWebView, context _: Context) {}

    final class Coordenador: NSObject, WKNavigationDelegate, WKUIDelegate {
        private let url: URL
        private let aoFalhar: () -> Void

        init(url: URL, aoFalhar: @escaping () -> Void) {
            self.url = url
            self.aoFalhar = aoFalhar
        }

        /// Só o servidor do aplicativo abre aqui dentro; o resto vai para o Safari.
        static func ehDaCasa(_ destino: URL, _ casa: URL) -> Bool {
            destino.scheme == casa.scheme && destino.host == casa.host && destino.port == casa.port
        }

        func webView(
            _: WKWebView,
            decidePolicyFor acao: WKNavigationAction,
            decisionHandler: @escaping (WKNavigationActionPolicy) -> Void
        ) {
            guard let destino = acao.request.url, acao.targetFrame != nil else { return decisionHandler(.allow) }
            if Self.ehDaCasa(destino, url) || destino.scheme == "about" || destino.scheme == "blob" {
                return decisionHandler(.allow)
            }
            if acao.navigationType == .linkActivated { abrirFora(destino) }
            decisionHandler(.cancel)
        }

        /// `target="_blank"`: nunca abre outra janela aqui.
        func webView(
            _: WKWebView,
            createWebViewWith _: WKWebViewConfiguration,
            for acao: WKNavigationAction,
            windowFeatures _: WKWindowFeatures
        ) -> WKWebView? {
            if let destino = acao.request.url { abrirFora(destino) }
            return nil
        }

        /// O iOS encerra a página para liberar memória: recomeça do zero.
        func webViewWebContentProcessDidTerminate(_ web: WKWebView) {
            web.load(URLRequest(url: url))
        }

        func webView(_: WKWebView, didFailProvisionalNavigation _: WKNavigation!, withError erro: Error) {
            if (erro as NSError).code != NSURLErrorCancelled { aoFalhar() }
        }

        private func abrirFora(_ destino: URL) {
            guard ["http", "https", "mailto"].contains(destino.scheme?.lowercased() ?? ""),
                  !Self.ehDaCasa(destino, url) else { return }
            UIApplication.shared.open(destino)
        }
    }
}
