import Foundation

// Synthetic arithmetic benchmark for the learning hook. This bounds per-sample work;
// it is not a live CPU measurement (the green 2–3% target needs paired real runs).
@main
enum PassiveLearningPerformance {
    static func main() {
        let cal=LandmarkHeightCalibration.capture(FaceHeightLandmarks(eyesY:0.40,noseY:0.50,chinY:0.62))!
        let learner=PassiveLearner(store:nil)
        learner.attach(compat:String(repeating:"c",count:64),calibration:cal,yellow:0.45,wall:1.8e9)
        let count=300_000
        var samples:[PassiveSample]=[];samples.reserveCapacity(count)
        for i in 0..<count {
            let jitter=Double((i*7919)%13)*0.0002
            samples.append(PassiveSample(mono:Double(i)/3,wall:1.8e9+Double(i)/3,hour:(i/10800)%24,dayID:"2027-01-01",
                category:i%97==0 ? .noFace:.eligible,band:i%311<20 ? 1:0,singleFaceFresh:true,
                landmarks:FaceHeightLandmarks(eyesY:0.40+jitter,noseY:0.50+jitter,chinY:0.62+jitter),deviation:0.05))
        }
        let start=DispatchTime.now().uptimeNanoseconds
        for sample in samples {learner.observe(sample)}
        let perSample=Double(DispatchTime.now().uptimeNanoseconds-start)/Double(count)
        // 3 Hz tracking: per-sample time × 3 / 1e9 = fraction of one core.
        let coreFraction=perSample*3/1e9
        print(String(format:"swift observe per sample: %.1f ns; at 3 Hz %.6f%% of one core (synthetic)",perSample,coreFraction*100))
        guard perSample<20_000,learner.samplesObserved==count else {print("FAIL: learning hook exceeded bound");exit(1)}
        print("PASS: learning hook is bounded arithmetic")
        #if POSTURE_LEARNING_INTEGRATION
        integration()
        #endif
    }
    #if POSTURE_LEARNING_INTEGRATION
    /// Real CameraModel path: saved calibration → update-handoff resume → receive() → learner.
    static func integration() {
        let root=URL(fileURLWithPath:ProcessInfo.processInfo.environment["TMPDIR"] ?? NSTemporaryDirectory()).appendingPathComponent("zone-learning-integration-\(UUID().uuidString)")
        try! FileManager.default.createDirectory(at:root,withIntermediateDirectories:true)
        defer {try? FileManager.default.removeItem(at:root)}
        let landmarks=FaceHeightLandmarks(eyesY:0.35,noseY:0.42,chinY:0.60)
        var prefs=PosturePreferences();prefs.selectedCameraID="synthetic-learning"
        var baseline=PoseFeatures([0,0.4,0,0.3,0.6,0.5]);baseline.landmarkHeight=LandmarkHeightCalibration.capture(landmarks)
        prefs.calibrations["synthetic-learning"]=SavedCalibration(cameraID:"synthetic-learning",baseline:baseline.values,yellow:0.45,red:0.85,landmarkHeight:baseline.landmarkHeight)
        // Plain write: some sandboxes block Foundation's atomic temporary location.
        try! JSONEncoder().encode(prefs).write(to:root.appendingPathComponent("preferences.json"))
        let store=PreferencesStore(url:root.appendingPathComponent("preferences.json"))
        let m=CameraModel(store:store,observesLifecycle:false,presentsVisuals:false)
        let handoff=UpdateSessionState(mode:.paused,cameraID:"synthetic-learning",pauseUntilUnix:nil,page:"Posture",controlsVisible:true,preferencesDigest:try! m.updateResumeStore.currentDigest())
        m.resumeAfterUpdate(handoff)
        guard m.learner.active != nil,m.engine.baseline?.landmarkHeight==baseline.landmarkHeight else {print("FAIL: resume did not attach learning");exit(1)}
        let epoch=m.learner.active!.epochID
        // Resume the restored session the way the capture path does, without opening a camera.
        m.active=true;m.paused=false;m.stage="monitoring";m.engine.resume()
        var pose=PoseFeatures([0,0.4,0,0.3,0.6,0.5]);pose.heightLandmarks=landmarks
        var decisions:[String]=[]
        for i in 0..<60 {m.receive(pose,at:100+Double(i)/3);decisions.append(m.state)}
        let observed=m.learner.samplesObserved
        guard observed>=50,m.learner.active!.observed[0]>10,m.learner.active!.epochID==epoch,
              m.engine.yellowThreshold==0.45,m.engine.redThreshold==0.85,m.engine.delay==m.delay,m.engine.reliability==nil else {
            print("FAIL: CameraModel learning hook did not run or changed decisions (\(observed))");exit(1)
        }
        m.stop()
        let reloaded=PassiveLearner(store:PassiveLearningStore(url:root.appendingPathComponent("learning.json")))
        guard reloaded.active?.epochID==epoch else {print("FAIL: stop did not flush the learning checkpoint");exit(1)}
        print("PASS: CameraModel resume/receive/stop drives the learner (\(observed) samples, \(decisions.last ?? "")), thresholds/delay unchanged, checkpoint flushed")
    }
    #endif
}
