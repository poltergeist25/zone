import AppKit
import AVFoundation

/// Reset height from a paused update session (camera not running) continues into the
/// three-second capture once the camera is ready. Synthetic closures replace the camera.
@main struct ColdPathCaptureChecks {
    static func main() throws {
        setvbuf(stdout,nil,_IONBF,0)
        _=NSApplication.shared
        var checks=0
        func check(_ condition:Bool,_ name:String){precondition(condition,"FAIL: \(name)");checks+=1;print("PASS: \(name)")}
        let base=ProcessInfo.processInfo.environment["ZONE_TEST_ROOT"].map{URL(fileURLWithPath:$0)} ?? FileManager.default.temporaryDirectory
        let root=base.appendingPathComponent("zone-cold-path-\(UUID().uuidString)")
        defer{try? FileManager.default.removeItem(at:root)}
        var pose=PoseFeatures([0,0.4,0,0.3,0.6,0.52])
        pose.heightLandmarks=FaceHeightLandmarks(eyesY:0.37,noseY:0.44,chinY:0.62)
        let old=PoseFeatures([0,0.4,0,0.3,0.6,0.5])
        // Strict by default. ZONE_TEST_NO_PERSIST=1 is only for sandboxes that block atomic
        // writes: seed with a plain write, completion is then the visible save-failure review,
        // and stored-byte checks are skipped.
        let persists=ProcessInfo.processInfo.environment["ZONE_TEST_NO_PERSIST"] == nil
        func model(_ name:String)throws->(CameraModel,PreferencesStore) {
            let store=PreferencesStore(url:root.appendingPathComponent(name+"/preferences.json"))
            var prefs=PosturePreferences();prefs.selectedCameraID="synthetic"
            prefs.calibrations["synthetic"]=SavedCalibration(cameraID:"synthetic",baseline:old.values,yellow:0.45,red:0.85)
            if persists {try store.save(prefs)} else {
                try FileManager.default.createDirectory(at:store.url.deletingLastPathComponent(),withIntermediateDirectories:true)
                try JSONEncoder().encode(prefs).write(to:store.url)
            }
            return (CameraModel(store:store,observesLifecycle:false,presentsVisuals:false,updateBuild:"50"),store)
        }
        func pausedUpdate(_ m:CameraModel,_ starter:@escaping ()->Void)throws {
            let state=UpdateSessionState(mode:.paused,cameraID:"synthetic",pauseUntilUnix:nil,page:"Posture",controlsVisible:true,preferencesDigest:try m.updateResumeStore.currentDigest())
            m.resumeAfterUpdate(state,cameraAuthorized:true,cameraAvailable:true,startCameraAction:starter)
        }
        /// The production camera-ready transition (startCamera's main-queue completion) in miniature.
        func cameraReady(_ m:CameraModel){m.active=true;m.stage="green"}

        // Reachable gap: after a paused update the Controls show Reset height (active && monitoring).
        let (m,store)=try model("reset")
        var starts=0
        try pausedUpdate(m){starts += 1}
        check(m.active && m.monitoring && m.paused,"Paused update shows the Reset height gate (active && monitoring) with the camera not running")
        m.restartSetup()
        check(starts==1 && !m.active && !m.capturing,"Reset height starts the camera; capture waits for it to be ready")
        cameraReady(m)
        var t=100.0
        m.receive(pose,at:t)
        check(m.capturing,"First observation after the camera is ready starts the countdown with no second click")
        while m.capturing && t<120 {t+=1.0/3;m.receive(pose,at:t)}
        let done=persists ? m.monitoring:(m.stage=="review" && m.persistenceMessage != nil)
        print("  completed at +\(t-100) s: stage=\(m.stage) persists=\(persists) saveError=\(m.persistenceMessage != nil) native=\(m.engine.baseline?.landmarkHeight != nil)")
        check(t-100>=3.0-1e-9 && t-100<=3.0+1.0/3+1e-9 && done && m.engine.baseline?.landmarkHeight != nil,"Capture completes at the first frame after 3 s with a valid native height")
        // The calibrated baseline is the mean of the 3 s samples, so it may differ from the raw
        // frame in the last bit; it must be the new height (not the seeded one) to well within 1e-9.
        let calibrated=m.engine.baseline
        check(calibrated.map{b in zip(b.values,pose.values).allSatisfy{abs($0-$1)<1e-9}} == true && calibrated?.values != old.values,
              "The calibrated height is the new pose, not the prior one")
        if persists {
            // Storage contract: exactly the engine's calibrated baseline, native height and thresholds.
            let saved=try store.load()!.calibration(for:"synthetic")!
            check(m.monitoring && saved.valid && saved.baseline==calibrated?.values && saved.landmarkHeight != nil &&
                  saved.landmarkHeight==calibrated?.landmarkHeight && saved.yellow==m.yellow && saved.red==m.red,
                  "The new height is saved and monitoring starts")
        }
        t+=1;m.receive(pose,at:t)
        check(!m.capturing,"The one-shot intent does not start another capture")

        // Stale intent is cleared by Camera off, Go back and an explicit Set my height.
        for exit in ["camera off","go back","explicit set height"] {
            let (s,_)=try model("stale-\(exit.prefix(4))")
            try pausedUpdate(s){}
            s.restartSetup()
            switch exit {
            case "camera off":s.stop()
            case "go back":s.undoHeightReset()
            default:cameraReady(s);s.receive(pose,at:200);s.receive(pose,at:200.4)
                check(s.capturing,"explicit set height: pending capture already began on the ready camera")
                s.restartSetup();s.stage="green";s.active=true
                s.capture()
            }
            if exit != "explicit set height" {
                cameraReady(s);s.receive(pose,at:300)
                check(!s.capturing,"\(exit): a later camera start does not begin a stale capture")
            } else {
                check(s.capturing,"explicit set height: capture() consumes the intent once")
            }
        }

        // Ordinary launch and an ordinary camera start never begin a capture.
        let (launch,_)=try model("launch")
        check(!launch.active && !launch.capturing,"Ordinary launch keeps the camera off")
        cameraReady(launch);launch.receive(pose,at:400)
        check(!launch.capturing,"An ordinary camera start at the Set height stage waits for Set my height")
        print("PASS: \(checks) cold-path capture checks\(persists ? "":" (ZONE_TEST_NO_PERSIST: stored-byte checks skipped)")")
    }
}
