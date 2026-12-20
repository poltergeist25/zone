import Foundation
import AppKit

/// Set/Reset height capture timing on synthetic frame clocks. No camera, window or user profile.
@main struct CaptureCountdownChecks {
    static func main() throws {
        setvbuf(stdout,nil,_IONBF,0)
        _=NSApplication.shared
        var checks=0
        func check(_ condition:Bool,_ name:String){precondition(condition,"FAIL: \(name)");checks+=1;print("PASS: \(name)")}
        let root=FileManager.default.temporaryDirectory.appendingPathComponent("zone-countdown-\(UUID().uuidString)")
        defer{try? FileManager.default.removeItem(at:root)}
        // Strict by default. ZONE_TEST_NO_PERSIST=1 is only for sandboxes that block atomic
        // writes: completion is then the visible save-failure review, and stored-byte checks are skipped.
        let persists=ProcessInfo.processInfo.environment["ZONE_TEST_NO_PERSIST"] == nil
        func completed(_ m:CameraModel)->Bool {
            persists ? m.monitoring:(m.stage=="review" && m.persistenceMessage != nil && m.engine.baseline?.landmarkHeight != nil)
        }
        func saved(_ store:PreferencesStore,_ id:String)->SavedCalibration? {(try? store.load())??.calibration(for:id)}
        func pose(_ drop:Double=0)->PoseFeatures {
            var p=PoseFeatures([0,0.4,0,0.3,0.6,0.5+drop])
            p.heightLandmarks=FaceHeightLandmarks(eyesY:0.35+drop,noseY:0.42+drop,chinY:0.60+drop);return p
        }
        func model(_ name:String)->(CameraModel,PreferencesStore) {
            let store=PreferencesStore(url:root.appendingPathComponent("\(name)/preferences.json"))
            let m=CameraModel(store:store,observesLifecycle:false,presentsVisuals:false)
            m.select("synthetic-\(name)");return (m,store)
        }
        /// Feeds frames every `step` seconds from `start`; returns the time capture completed.
        func run(_ m:CameraModel,from start:Double,step:Double,until end:Double,_ frame:(Double)->PoseFeatures?)->Double? {
            var t=start
            while t<=end {m.receive(frame(t),at:t);if !m.capturing {return t};t+=step}
            return nil
        }

        let (fresh,_)=model("launch")
        check(!fresh.active && !fresh.capturing && fresh.stage=="idle","Ordinary launch opens no camera and starts no capture")

        // Good stable samples at the 3 Hz tracking cadence and the 9 fps burst both finish about 3 s after the first reading.
        for (label,step) in [("3 Hz",1.0/3),("9 fps",1.0/9)] {
            let (m,store)=model("good-\(label.prefix(1))")
            m.active=true;m.stage="green"
            m.receive(pose(),at:0);m.capture()
            check(m.capturing,"\(label): Set my height starts the countdown immediately")
            let done=run(m,from:step,step:step,until:20){_ in pose()}
            let elapsed=(done ?? 99)-step
            print("  \(label) capture finished \(String(format:"%.2f",elapsed)) s after the first reading")
            check(done != nil && elapsed>=3 && elapsed<=3+step+1e-9,"\(label): stable capture finishes at 3 s, not later")
            let stored=saved(store,m.selectedID)
            check(completed(m) && (!persists || (stored?.landmarkHeight != nil && stored?.baseline==m.engine.baseline?.values)),
                  "\(label): valid native height saves and monitoring starts without another click")
        }

        // The countdown is wall-clock seconds between inference ticks, monotonic, and never hangs on 1.
        do {
            let (m,_)=model("countdown");m.active=true;m.stage="green"
            m.receive(pose(),at:0);m.capture();m.receive(pose(),at:0.5)
            var last=(progress:-1.0,seconds:4),labels:[Int]=[]
            var t=0.5,nextFrame=0.5+1.0/3
            while t<=3.9 {
                if t>=nextFrame-1e-9 {m.receive(pose(),at:t);nextFrame+=1.0/3}   // frames only every 1/3 s
                if !m.capturing {break}
                let c=m.captureCountdown(at:t)
                precondition(c.progress>=last.progress && c.seconds<=last.seconds,"FAIL: countdown went backwards at \(t)")
                if labels.last != c.seconds {labels.append(c.seconds)}
                last=c;t+=0.05
            }
            check(labels==[3,2,1],"Countdown shows 3, 2, 1 from wall time (\(labels))")
            check(!m.capturing && completed(m),"Countdown ends by completing, not by holding on 1")
        }

        // Reset height and Set my height again go straight into the countdown and finish on their own.
        do {
            let (m,store)=model("reset");m.active=true;m.stage="green"
            m.receive(pose(),at:0);m.capture();_=run(m,from:0.1,step:0.1,until:5){_ in pose()}
            let before=saved(store,m.selectedID)
            m.restartSetup()
            check(m.capturing && m.stage=="green" && (!persists || m.canUndoHeightReset),"Reset height starts the countdown immediately and keeps Go back")
            let done=run(m,from:10,step:1.0/3,until:20){_ in pose(0.02)}
            check(done != nil && done!-10<=3.34 && completed(m),"Reset height completes about 3 s after the face is seen")
            check(!persists || saved(store,m.selectedID)?.baseline != before?.baseline,"Reset height saves the new chosen height")
            m.stage="review";m.back()
            check(m.capturing && m.stage=="green","Set my height again also starts the countdown immediately")
        }

        // No usable reading: no face, constant movement or too few samples recover explicitly and keep the prior height.
        let retry=L(LM("Camera analysis interrupted. Keep your face visible and try again."))
        for (label,step,frame) in [("no face",0.3,{(_:Double) in nil as PoseFeatures?}),
                                   ("constant movement",1.0/9,{(t:Double) in pose(Int(t*9)%2==0 ? 0:0.05)}),
                                   ("too few samples",0.6,{(_:Double) in pose()})] as [(String,Double,(Double)->PoseFeatures?)] {
            let (m,store)=model("fail-\(label.prefix(3))");m.active=true;m.stage="green"
            m.receive(pose(),at:0);m.capture();_=run(m,from:0.1,step:0.1,until:5){_ in pose()}
            let prior=saved(store,m.selectedID)
            m.restartSetup()
            let ended=run(m,from:20,step:step,until:40,frame)
            check(ended != nil && ended!-20<=CameraModel.captureAttemptLimit+step,"\(label): capture ends within the bound (\(String(format:"%.1f",(ended ?? 99)-20)) s)")
            check(!m.capturing && m.engine.baseline==nil && m.message==retry,"\(label): explicit retry message; no height fabricated")
            m.receive(pose(),at:41)
            check(m.message==retry && m.stage=="green" && !m.capturing,"\(label): later frames keep the retry instruction")
            check(!persists || (saved(store,m.selectedID)?.baseline==prior?.baseline && m.canUndoHeightReset),"\(label): prior height kept with Go back")
            if label=="no face" && persists {
                m.undoHeightReset()
                check(m.monitoring && m.engine.baseline?.values==prior?.baseline,"Go back restores the prior height after a failed capture")
            } else {
                m.receive(pose(),at:41.2);m.receive(pose(),at:41.4)   // the existing 0.35 s reacquisition enables the button
                check(m.hasPose,"\(label): face is ready again before retry")
                m.capture()
                let done=run(m,from:42,step:1.0/3,until:50){_ in pose()}
                check(done != nil && completed(m),"\(label): Set my height retries and completes")
            }
        }
        print("PASS: \(checks) capture countdown checks\(persists ? "":" (ZONE_TEST_NO_PERSIST: stored-byte checks skipped)")")
    }
}
