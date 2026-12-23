import SwiftUI

@main
struct PrometeuApp: App {
    @StateObject private var estado = Estado()
    @Environment(\.scenePhase) private var fase

    var body: some Scene {
        WindowGroup {
            Raiz(estado: estado)
                .preferredColorScheme(.dark)
                .task { await estado.comecar() }
                .onChange(of: fase) { _, nova in
                    switch nova {
                    case .background: estado.foiParaSegundoPlano()
                    case .active: Task { await estado.voltou() }
                    default: break
                    }
                }
        }
    }
}
