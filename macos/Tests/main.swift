import Foundation
import CoreGraphics
let neutral = PoseFeatures([0,-0.6,0,0.4,0.5,0.5])
let bent = PoseFeatures([0,-0.6,0,0.4,0.5,0.7])
var checks = 0
func check(_ condition: @autoclosure () -> Bool, _ name: String) { guard condition() else { fatalError("FAIL: \(name)") }; checks += 1; print("PASS: \(name)") }
func feed(_ e: PostureEngine, _ pose: PoseFeatures?, _ start: Int, _ end: Int) -> ZoneResult {
    var result = ZoneResult(state: "ready")
    for t in start...end { result = e.update(pose,at:Double(t)/10) }; return result
}
func calibrated() -> PostureEngine { let e=PostureEngine(); e.calibrate(); _=feed(e,neutral,0,30); return e }
let extracted=PoseFeatures.extract(nose:CGPoint(x:0.5,y:0.75),left:CGPoint(x:0.3,y:0.5),right:CGPoint(x:0.7,y:0.5),confidence:1,aspect:1)
check(extracted != nil && extracted!.headY < 0,"Vision coordinates convert to top-down geometry")
check(PoseFeatures.extract(nose:.zero,left:.zero,right:.zero,confidence:0.1,aspect:1) == nil,"Low confidence rejected")
check(PoseFeatures.extract(nose:CGPoint(x:Double.nan,y:0),left:.zero,right:.zero,confidence:1,aspect:1) == nil,"Nonfinite rejected")
let e=PostureEngine(); e.calibrate(); _=feed(e,neutral,0,29); check(e.baseline == nil,"Three seconds required"); _=e.update(neutral,at:3); check(e.baseline != nil,"Stable calibration completes")
check(!feed(e,bent,31,40).alert,"Brief drift tolerated"); check(feed(e,bent,41,60).alert,"Sustained drift alerts")
let near=PoseFeatures([0,-0.6,0,0.4,0.5,0.5748]); check(!e.update(near,at:6.1).alert,"First recovered yellow frame clears reminder")
check(!feed(e,neutral,91,110).alert,"Recovered position remains clear")
_=feed(e,bent,111,140); check(e.update(nil,at:14.1).state == "lost" && !e.alert,"Missing pose clears alert")
check(!e.update(bent,at:14.2).alert,"Tracking return requires fresh delay")
_=feed(e,bent,143,155); check(!e.update(bent,at:30).alert,"Long gap cannot trigger instant alert")
e.pause(); check(e.update(bent,at:31).state == "paused","Pause suspends tracking"); e.resume(); check(!e.update(bent,at:32).alert,"Resume resets delay"); e.reset(); check(e.baseline == nil,"Reset removes calibration")
let u=PostureEngine(); u.calibrate(); for t in 0...50 { _=u.update(t%2 == 0 ? neutral:bent,at:Double(t)/10) }; check(u.baseline == nil,"Unstable calibration rejected")
let shifted=PoseFeatures([0,-0.6,0,0.4,0.65,0.5]); check(PostureEngine.deviation(shifted,from:neutral)==0,"Horizontal translation ignored")
check(!PostureEngine.validThresholds(yellow:0.1,red:1),"Yellow must differ from neutral")
check(!PostureEngine.validThresholds(yellow:0.8,red:0.9),"Overlapping boundaries rejected")
check(PostureEngine.validThresholds(yellow:0.8,red:1.2),"Ordered personal zones accepted")
let personal=calibrated();personal.yellowThreshold=0.6;personal.redThreshold=1.5
let yellowPose=PoseFeatures([0,-0.6,0,0.4,0.5,0.588]);let yellowResult=feed(personal,yellowPose,31,100)
check(yellowResult.state=="yellow" && !yellowResult.alert,"Sustained yellow never alerts")
check(feed(personal,bent,101,140).alert,"Sustained personalized red alerts")
let immediate=calibrated();check(feed(immediate,bent,31,60).alert,"Immediate-clear fixture reaches red reminder")
let recovered=immediate.update(near,at:6.1)
check(!recovered.alert && recovered.state == "yellow" && abs((recovered.score ?? 0)-0.85)<0.001,"Yellow clears on first frame despite previous smoothed red score")
check(!feed(immediate,bent,62,75).alert,"New red excursion must wait full reminder delay")
check(feed(immediate,bent,76,90).alert,"New sustained red still alerts after delay")
let greenReturn=immediate.update(neutral,at:9.1)
check(!greenReturn.alert && greenReturn.state == "inside","Green clears on first valid frame")
let sampler=BoundarySampler();var captured:Double?
for t in 0...21{captured=sampler.add(bent,at:Double(t)/10,baseline:neutral).value ?? captured}
check(captured != nil && captured!>1,"Stable boundary captured after two seconds")
func appearance(_ result:ZoneResult,monitoring:Bool=true,paused:Bool=false,tracking:Bool=true)->ZoneAppearance {
    ZoneAppearance.resolve(result,monitoring:monitoring,paused:paused,tracking:tracking)
}
check(appearance(ZoneResult(state:"inside",score:0.2)) == .hidden,"Green leaves the desktop clear")
check(appearance(ZoneResult(state:"yellow",score:0.8)) == .yellowHalo,"Yellow shows quiet warning halo")
check(appearance(ZoneResult(state:"outside",score:2,alert:false)) == .yellowHalo,"Red grace period does not show focus card")
check(appearance(ZoneResult(state:"alert",score:2,alert:true)) == .redFocus,"Latched red shows focus card")
check(appearance(ZoneResult(state:"alert",score:0.5,alert:true)) == .redFocus,"Focus card follows engine alert flag")
check(appearance(ZoneResult(state:"inside",score:0.2),monitoring:false) == .hidden,"Calibration/review never shows live overlay")
check(appearance(ZoneResult(state:"alert",score:2,alert:true),paused:true) == .hidden,"Pause clears live appearance")
check(appearance(ZoneResult(state:"alert",score:2,alert:true),tracking:false) == .hidden,"Tracking loss clears live appearance")
check(appearance(ZoneResult(state:"lost",score:nil)) == .hidden,"Missing pose has no halo")
check(appearance(ZoneResult(state:"inside",score:Double.nan)) == .hidden,"Invalid measurement cannot show green")
let retreat=calibrated()
_=feed(retreat,bent,31,40)
let beforeRetreat=retreat.update(bent,at:4.1)
let firstRetreat=retreat.update(near,at:4.2)
check(!beforeRetreat.alert && firstRetreat.score! < beforeRetreat.score!,"Smoke retreats before the reminder has latched")
check(abs(firstRetreat.score!-0.85)<0.001,"Improvement bypasses stale worsening smoothing on first frame")
check(firstRetreat.haloSeverity < beforeRetreat.haloSeverity,"Visual severity retreats on first improved reading")
let settled=retreat.update(neutral,at:4.3)
check(settled.haloSeverity < 1e-10,"Return to baseline retracts smoke immediately")
check(PostureEngine.haloSeverity(score:0.8,yellow:0.8,red:1.8)==1,"Personal yellow boundary maps to yellow smoke")
check(PostureEngine.haloSeverity(score:1.8,yellow:0.8,red:1.8)==2,"Personal red boundary maps to red smoke")
check(PostureEngine.haloSeverity(score:99,yellow:0.8,red:1.8)==3,"Extreme deviation caps visual severity")
check(PostureEngine.haloSeverity(score:.nan,yellow:0.8,red:1.8)==0,"Nonfinite score cannot expand smoke")
let pressure=calibrated()
_=feed(pressure,bent,31,40)
let warning=pressure.update(bent,at:4.1)
check(warning.alertProgress>0 && warning.alertProgress<1 && !warning.alert,"Icon urgency tracks existing warning delay before card")
let warningCleared=pressure.update(neutral,at:4.2)
check(warningCleared.alertProgress==0 && !warningCleared.alert,"Recovery immediately clears icon urgency")
check(pressure.update(nil,at:4.3).alertProgress==0,"Tracking loss resets urgency")
let ignored=PoseFeatures([0.9,0.8,0.7,0.7,0.8,0.5])
check(PostureEngine.deviation(ignored,from:neutral)==0,"Feature offsets, tilt, current scale and lateral position do not penalize")
let down=PoseFeatures([0,-0.6,0,0.4,0.5,0.55])
check(PostureEngine.deviation(down,from:neutral)>0 && PostureEngine.deviation(down,from:neutral)<PostureEngine.deviation(bent,from:neutral),"Downward height is monotonic")
var downScaled=down;downScaled.scale=0.8
check(PostureEngine.deviation(downScaled,from:neutral)==PostureEngine.deviation(down,from:neutral),"Deviation normalizes with fixed baseline width")
let raised=PoseFeatures([0,-0.6,0,0.4,0.5,0.35])
let raisedEngine=calibrated();_=feed(raisedEngine,bent,31,65)
check(raisedEngine.alert,"Raised recovery fixture reaches red")
let raisedResult=raisedEngine.update(raised,at:6.6)
check(raisedResult.state=="inside" && !raisedResult.alert && raisedResult.score==0,"Raising above baseline clears red immediately")
let lateralCalibration=PostureEngine();lateralCalibration.calibrate()
for t in 0...30 {var p=neutral;p.centerX=t%2==0 ? 0.3:0.7;p.slope=t%2==0 ? -0.5:0.5;p.headX=Double(t%3);_=lateralCalibration.update(p,at:Double(t)/10)}
check(lateralCalibration.baseline != nil,"Calibration ignores horizontal and roll changes")
// Movement-aware learning must never change when the next measurement happens.
// A brief nod right after quiet green lowers the learned live estimate below the
// deep-green cadence line while the uncorrected score sits above it; the
// production decision (AnalysisCadence.monitoringInterval, as CameraModel calls it)
// must keep the original one-third-second cadence on exactly that frame.
func nodLandmarks(p:Double,d:Double=0)->FaceHeightLandmarks {
    let eyes=0.42+d+0.25*p
    return FaceHeightLandmarks(eyesY:eyes,noseY:eyes+0.07*(1-p),chinY:eyes+0.16*(1-0.6*p))
}
func landmarkPose(_ landmarks:FaceHeightLandmarks)->PoseFeatures {
    var pose=PoseFeatures([0,0,0,0.2,0.5,(landmarks.eyesY+landmarks.chinY)/2]);pose.heightLandmarks=landmarks;return pose
}
let nodCalibration=LandmarkHeightCalibration.capture(nodLandmarks(p:0))!
var nodBaseline=PoseFeatures([0,0,0,0.2,0.5,0.5]);nodBaseline.landmarkHeight=nodCalibration
let nodYellow=PostureEngine.defaultYellow,nodRed=PostureEngine.defaultRed
let nodModel=MovementCorrection(calibration:nodCalibration,betaU:MovementLearning.maxBetaU,betaV:0,meanU:0,meanV:0,sdU:0.1,sdV:0.1)
func nodEngine(_ model:MovementCorrection?)->PostureEngine {
    let engine=PostureEngine();check(engine.restoreValidated(baseline:nodBaseline,yellow:nodYellow,red:nodRed,delay:2),"Nod fixture restores");engine.movement=model;return engine
}
func cadence(_ result:ZoneResult)->Double {AnalysisCadence.monitoringInterval(state:result.state,rawScore:result.rawScore,yellow:nodYellow)}
var divergent:ZoneResult?
for step in 5...30 where divergent == nil {
    let engine=nodEngine(nodModel)
    _=engine.update(landmarkPose(nodLandmarks(p:0)),at:0)   // quiet green frame
    let result=engine.update(landmarkPose(nodLandmarks(p:Double(step)/100)),at:1.0/3)
    if result.state=="inside",let raw=result.rawScore,let estimate=result.score,raw>=nodYellow*0.65,estimate<nodYellow*0.65 {divergent=result}
}
check(divergent != nil,"Fixture: brief nod after quiet green lowers the learned estimate across the deep-green cadence line")
check(cadence(divergent!)==1.0/3,"Learned estimate below the deep-green line never slows the next measurement")
check(AnalysisCadence.monitoringInterval(state:"inside",rawScore:divergent!.score,yellow:nodYellow)==0.4,"Fixture: the pre-fix decision from the live estimate would have chosen0.4s")
check(cadence(nodEngine(nil).update(landmarkPose(nodLandmarks(p:0)),at:0))==0.4,"Deep green without a model still relaxes to0.4s")
check(cadence(nodEngine(nil).update(landmarkPose(nodLandmarks(p:0,d:0.08)),at:0))==1.0/3,"Yellow keeps the fast cadence")
// Frame-exact parity: with and without the learned model, every monitoring frame of a
// quiet/nod/drop/recovery sequence chooses the identical cadence and identical zone.
var withModel:[Double]=[],without:[Double]=[],estimateChanged=false,zoneParity=true
let modelEngine=nodEngine(nodModel),plainEngine=nodEngine(nil)
for frame in 0..<90 {
    let now=Double(frame)/3
    let phase=frame%30
    let landmarks=phase<10 ? nodLandmarks(p:0):phase<14 ? nodLandmarks(p:0.15):phase<22 ? nodLandmarks(p:0,d:0.02*Double(phase-13)):nodLandmarks(p:0)
    let pose=landmarkPose(landmarks)
    let a=modelEngine.update(pose,at:now),b=plainEngine.update(pose,at:now)
    if a.state != b.state || a.rawScore != b.rawScore || a.alert != b.alert || a.alertProgress != b.alertProgress {zoneParity=false}
    if a.score != b.score {estimateChanged=true}
    withModel.append(cadence(a));without.append(cadence(b))
}
check(zoneParity,"Zone, red timer and alert ignore the learned model on every frame")
check(estimateChanged,"Fixture: the learned model refines the live estimate on at least one frame")
check(withModel==without,"Learned model never changes which frame is measured next")
check(withModel.contains(0.4) && withModel.contains(1.0/3),"Parity sequence exercises both cadences")
print("\(checks) checks passed")
