import Foundation

/// Compile-time distribution channel. The direct (website/installer) build is the
/// default; `build-store.sh` compiles with `-DZONE_APP_STORE`.
///
/// The Mac App Store build is sandboxed into its own container and updated by the
/// App Store, so the direct installer's update-resume handoff and the local QA
/// diagnostics request file are compiled out. Tracking, cadence, height choice and
/// on-device storage are otherwise identical; fresh containers start empty.
enum DistributionChannel:String {
    case direct,appStore
    #if ZONE_APP_STORE
    static let current:DistributionChannel = .appStore
    #else
    static let current:DistributionChannel = .direct
    #endif
    /// External installer writes update-request.json and waits for an app-authored
    /// receipt. The App Store updates the app itself; no handoff exists there.
    var supportsInstallerHandoff:Bool {self == .direct}
    /// Opt-in local performance-request.json lease polled every 5 s for QA.
    var supportsLocalDiagnostics:Bool {self == .direct}
}
