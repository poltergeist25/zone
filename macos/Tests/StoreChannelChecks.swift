import Foundation

// Compiled twice by build-store.sh: once plain (direct channel) and once with
// -DZONE_APP_STORE. Synthetic temporary directories only; no real profile.
@main struct StoreChannelChecks {
    static func main() throws {
        #if ZONE_APP_STORE
        let expectStore=true
        #else
        let expectStore=false
        #endif
        precondition(DistributionChannel.current == (expectStore ? .appStore:.direct),"Channel follows the compile flag")
        precondition(DistributionChannel.current.supportsInstallerHandoff == !expectStore)
        precondition(DistributionChannel.current.supportsLocalDiagnostics == !expectStore)

        let root=FileManager.default.temporaryDirectory.appendingPathComponent("zone-store-channel-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at:root,withIntermediateDirectories:true)
        defer{try? FileManager.default.removeItem(at:root)}

        // Update-resume handoff: a valid installer request must be inert in the Store build.
        let time=2_000_000_000.0
        let old=UpdateResumeStore(directory:root,build:"95",processID:1111,now:{Date(timeIntervalSince1970:time)})
        let next=UpdateResumeStore(directory:root,build:"96",processID:2222,now:{Date(timeIntervalSince1970:time+5)})
        precondition(old.enabled == !expectStore,"Default handoff state follows the channel")
        let request=UpdateResumeRequest(operationID:UUID().uuidString,fromBuild:"95",toBuild:"96",sourcePID:1111,createdAt:time,expiresAt:time+120)
        let requestData=try JSONEncoder().encode(request)
        try requestData.write(to:old.requestURL)
        let state=UpdateSessionState(mode:.tracking,cameraID:"synthetic-camera",pauseUntilUnix:nil,page:"Posture",controlsVisible:true,preferencesDigest:"absent")
        let armed=try old.prepareForTermination(state)
        if expectStore {
            precondition(!armed,"Store build never arms an installer resume")
            precondition(!FileManager.default.fileExists(atPath:old.receiptURL.path),"Store build writes no receipt")
            precondition((try? Data(contentsOf:old.requestURL))==requestData,"Store build leaves foreign files untouched")
            // Even a planted receipt cannot start the camera on launch.
            try JSONEncoder().encode(UpdateResumeReceipt(request:request,state:state)).write(to:old.receiptURL)
            let launched=try next.consume();precondition(launched==nil && next.rejection==nil,"Store launch never consumes a handoff")
            precondition(FileManager.default.fileExists(atPath:old.receiptURL.path),"Store launch performs no handoff IO")
            old.cancel()
            precondition(FileManager.default.fileExists(atPath:old.requestURL.path),"Store quit performs no handoff IO")
        } else {
            precondition(armed,"Direct build keeps the installer handoff")
            let resumed=try next.consume();precondition(resumed?.state==state,"Direct build resumes the exact session once")
            let replay=try next.consume();precondition(replay==nil,"Direct handoff cannot replay")
        }
        // Explicit override remains available to both channels for tests.
        let disabled=UpdateResumeStore(directory:root,build:"95",enabled:false)
        let none=try disabled.consume();precondition(none==nil)

        // Local QA diagnostics lease: a valid request must not change Store tracking.
        let diagnostics=root.appendingPathComponent("diag",isDirectory:true)
        try FileManager.default.createDirectory(at:diagnostics,withIntermediateDirectories:true)
        let lease:[String:Any]=["expires":Date().timeIntervalSince1970+120,"visual_mode":"none","tracker_mode":"full"]
        try JSONSerialization.data(withJSONObject:lease).write(to:diagnostics.appendingPathComponent("performance-request.json"))
        let performance=TrackingPerformance(directory:diagnostics) // configures the shared policy on the main thread
        let policy=DiagnosticVisualPolicy.shared
        if expectStore {
            precondition(!policy.isEnabled && policy.mode == .full && !policy.forcesFullTracker,"Store build ignores QA leases; visuals and tracker stay normal")
            performance.record(valid:true,band:"green",at:1)
            performance.report(active:true,paused:false,valid:true)
            precondition(!FileManager.default.fileExists(atPath:diagnostics.appendingPathComponent("performance-samples.json").path),"Store build writes no diagnostics samples")
        } else {
            precondition(policy.isEnabled && policy.forcesFullTracker,"Direct build keeps the opt-in QA lease")
        }
        print("PASS: \(DistributionChannel.current.rawValue) channel — installer handoff \(expectStore ? "inert":"one-shot"), QA diagnostics \(expectStore ? "compiled out":"opt-in")")
    }
}
