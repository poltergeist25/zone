import Foundation
import CoreGraphics

/// Top-down image positions; transient live geometry never leaves this Mac.
struct FaceHeightLandmarks:Codable,Equatable {
    var eyesY:Double
    var noseY:Double
    var chinY:Double
    var valid:Bool {
        [eyesY,noseY,chinY].allSatisfy{$0.isFinite && (0...1).contains($0)} &&
        noseY-eyesY>0.003 && chinY>noseY
    }
}

/// Frozen during Set height. At the default levels, nose/eye crossings of
/// referenceLineY are exactly the yellow/red boundaries, including head tilt.
struct LandmarkHeightCalibration:Codable,Equatable {
    var landmarks:FaceHeightLandmarks
    var referenceLineY:Double
    var valid:Bool {landmarks.valid && referenceLineY.isFinite && referenceLineY>landmarks.noseY && referenceLineY<=1}
    static func capture(_ landmarks:FaceHeightLandmarks)->Self? {
        guard landmarks.valid else{return nil}
        // Place the fixed line one-third of the way from nose to chin.
        // This personal green buffer is independent of the eye-to-nose gap.
        let line=landmarks.noseY+(landmarks.chinY-landmarks.noseY)/3
        let calibration=Self(landmarks:landmarks,referenceLineY:line)
        return calibration.valid ? calibration:nil
    }
    /// Leaning back/forward rescales the whole face about the image centre.
    /// Only eye-nose and eye-chin spans changing together count as depth;
    /// the smaller estimate wins and fades out as their proportions differ,
    /// so a nod or jaw change is not. Bounded camera projection, not spine
    /// or posture ground truth.
    func depthScale(_ live:FaceHeightLandmarks,reliability:DepthReliability?=nil)->Double {
        let a=(landmarks.noseY-landmarks.eyesY)/(live.noseY-live.eyesY)
        let b=(landmarks.chinY-landmarks.eyesY)/(live.chinY-live.eyesY)
        guard a.isFinite,b.isFinite,a>0,b>0,(a-1)*(b-1)>0 else{return 1}
        let rigid=min(1,max(0,(0.15-abs(log(a/b)))/0.10))
        let k=abs(log(a))<=abs(log(b)) ? a:b
        // Passive-learning candidate: a bounded blend toward a noise-weighted
        // estimate. Off unless PostureEngine.candidateQualified; same rigid gate.
        // Without reliability this is byte-for-byte the baseline expression.
        guard let reliability,reliability.valid else{return min(1.5,max(1/1.5,pow(k,rigid)))}
        let weighted=(1-reliability.chinWeight)*log(a)+reliability.chinWeight*log(b)
        let logK=(1-reliability.influence)*log(k)+reliability.influence*weighted
        return min(1.5,max(1/1.5,exp(logK*rigid)))
    }
    func deviation(_ live:FaceHeightLandmarks,reliability:DepthReliability?=nil)->Double? {
        signedDeviation(live,reliability:reliability).map{max(0,$0)}
    }
    /// The same measurement before the zero floor; negative above the captured
    /// height. Movement learning fits this, never the clipped score.
    func signedDeviation(_ live:FaceHeightLandmarks,reliability:DepthReliability?=nil)->Double? {
        guard valid,live.valid else{return nil}
        // Compare at the calibrated distance; height changes still cross the
        // fixed line exactly as before, and an unchanged scale is a no-op.
        let k=depthScale(live,reliability:reliability)
        let noseY=0.5+(live.noseY-0.5)*k,eyesY=0.5+(live.eyesY-0.5)*k
        let position=(noseY-referenceLineY)/(noseY-eyesY)
        let neutral=(landmarks.noseY-referenceLineY)/(landmarks.noseY-landmarks.eyesY)
        // Below nose crossing, interpolate from the captured comfortable pose.
        // Between nose and eyes, interpolate their actual crossings of the line.
        let value=position<0 ? PostureEngine.defaultYellow*(position-neutral)/(-neutral):
            PostureEngine.defaultYellow+position*(PostureEngine.defaultRed-PostureEngine.defaultYellow)
        return value.isFinite ? value:nil
    }
}

/// Movement-aware learning. A personal, per-camera/calibration coupling between
/// head pose (u: eye-nose vs eye-chin span change, a nod) or distance (v: shared
/// span change) and apparent height, fitted only from settled green frames.
/// Within-session covariance slopes only: the intercept is discarded, so a steady
/// slouch never becomes normal. A pure vertical drop (u=v=0) is never corrected.
/// Mirrors windows/zone/core.py MovementCorrection.
enum MovementLearning {
    static let version=1
    static let statCount=9                  // [w, Σu, Σv, Σs, Σuu, Σuv, Σvv, Σus, Σvs], dt-weighted
    static let minSeconds=900.0, priorSeconds=600.0, refreshInterval=30.0
    static let maxU=0.25, maxV=0.30, ridge=0.0004, minVariance=0.0001
    static let maxBetaU=1.5, maxBetaV=1.0, cap=0.12, oodSigma=3.5, oodMargin=0.01
    static let trainYellowFraction=0.9
    /// Cap and dead zone relative to the chosen yellow (absolute cap still applies).
    static let capFraction=0.2, deadZoneFraction=0.08
    /// The estimate is refined only within this many seconds of the last raw
    /// frame below quietFraction*yellow: a fast excursion, never a held one.
    static let quietFraction=0.5, excursionSeconds=1.5
    @inline(__always)
    static func features(_ base:FaceHeightLandmarks,_ live:FaceHeightLandmarks)->(u:Double,v:Double)? {
        let la=log((base.noseY-base.eyesY)/(live.noseY-live.eyesY)),lb=log((base.chinY-base.eyesY)/(live.chinY-live.eyesY))
        guard la.isFinite,lb.isFinite else{return nil}
        return (la-lb,(la+lb)/2)
    }
    static func validStats(_ s:[Double])->Bool {
        s.count==statCount && s.allSatisfy(\.isFinite) && s[0]>=0 && s[4]>=0 && s[6]>=0
    }
    /// Bounded ridge slopes; nil (existing behavior) until evidence and variation suffice.
    static func solve(_ s:[Double]?,calibration:LandmarkHeightCalibration?)->MovementCorrection? {
        guard let s,validStats(s),let calibration,calibration.valid,s[0]>=minSeconds else{return nil}
        let w=s[0],mu=s[1]/w,mv=s[2]/w,ms=s[3]/w
        let cuu=max(0,s[4]/w-mu*mu),cuv=s[5]/w-mu*mv,cvv=max(0,s[6]/w-mv*mv)
        let cus=s[7]/w-mu*ms,cvs=s[8]/w-mv*ms
        let useU=cuu>=minVariance,useV=cvv>=minVariance
        var bu=0.0,bv=0.0
        if useU && useV {
            let a=cuu+ridge,d=cvv+ridge,det=a*d-cuv*cuv
            guard det>0 else{return nil}
            bu=(d*cus-cuv*cvs)/det;bv=(a*cvs-cuv*cus)/det
        } else if useU {bu=cus/(cuu+ridge)} else if useV {bv=cvs/(cvv+ridge)} else {return nil}
        let shrink=w/(w+priorSeconds)
        bu=min(maxBetaU,max(-maxBetaU,bu*shrink));bv=min(maxBetaV,max(-maxBetaV,bv*shrink))
        guard bu.isFinite,bv.isFinite,bu != 0 || bv != 0 else{return nil}
        return MovementCorrection(calibration:calibration,betaU:bu,betaV:bv,meanU:mu,meanV:mv,
                                  sdU:sqrt(cuu),sdV:sqrt(cvv))
    }
}

/// Immutable coefficient snapshot consumed by PostureEngine. Lowers a score below
/// red by at most the level-scaled cap, never raises it, tapering to zero at red;
/// out-of-range pose gives 0. PostureEngine uses it only for the live estimate;
/// zone, red timer and alert always read the uncorrected score.
struct MovementCorrection:Equatable {
    var calibration:LandmarkHeightCalibration
    var betaU:Double,betaV:Double,meanU:Double,meanV:Double,sdU:Double,sdV:Double
    @inline(__always)
    func adjust(_ raw:Double,live:FaceHeightLandmarks,yellow:Double,red:Double)->Double {
        raw-correction(raw,live:live,yellow:yellow,red:red)
    }
    /// Non-negative amount to subtract from `raw`; 0 when not applicable.
    @inline(__always)
    func correction(_ raw:Double,live:FaceHeightLandmarks,yellow:Double,red:Double)->Double {
        typealias M=MovementLearning
        guard raw>0,raw<red,red>yellow,let f=M.features(calibration.landmarks,live),
              abs(f.u)<=M.maxU,abs(f.v)<=M.maxV,
              betaU==0 || abs(f.u-meanU)<=M.oodSigma*sdU+M.oodMargin,
              betaV==0 || abs(f.v-meanV)<=M.oodSigma*sdV+M.oodMargin else{return 0}
        let predicted=betaU*f.u+betaV*f.v
        let c=min(min(M.cap,M.capFraction*yellow),max(0,predicted-M.deadZoneFraction*yellow))
        return min(raw,c*min(1,(red-raw)/(red-yellow)))
    }
}

/// Learned depth-estimate weighting; bounded and never self-certified.
struct DepthReliability:Equatable {
    var chinWeight:Double
    var influence:Double
    var valid:Bool {chinWeight.isFinite && (0...1).contains(chinWeight) && influence.isFinite && (0...0.25).contains(influence)}
}

struct PoseFeatures {
    var headX: Double, headY: Double, slope: Double, scale: Double, centerX: Double, centerY: Double
    var heightLandmarks:FaceHeightLandmarks?
    var landmarkHeight:LandmarkHeightCalibration?
    var values: [Double] { [headX, headY, slope, scale, centerX, centerY] }
    var valid: Bool { values.allSatisfy(\.isFinite) && scale > 0.08 && (heightLandmarks?.valid ?? true) && (landmarkHeight?.valid ?? true) }
    init(_ values: [Double]) {
        headX = values[0]; headY = values[1]; slope = values[2]; scale = values[3]; centerX = values[4]; centerY = values[5]
    }
    static func extract(nose: CGPoint, left: CGPoint, right: CGPoint, confidence: Double, aspect: Double) -> PoseFeatures? {
        guard confidence >= 0.4, aspect.isFinite, aspect > 0,
              [nose, left, right].allSatisfy({ $0.x.isFinite && $0.y.isFinite && (0...1).contains($0.x) && (0...1).contains($0.y) }) else { return nil }
        // Vision coordinates start at the bottom left; use top-down image geometry.
        let cx = Double(left.x + right.x) / 2 * aspect, cy = 1 - Double(left.y + right.y) / 2
        let dx = Double(left.x - right.x) * aspect, dy = Double(right.y - left.y)
        let width = hypot(dx, dy)
        guard width > 0.08, abs(dx) > 0.06 else { return nil }
        return PoseFeatures([(Double(nose.x) * aspect - cx) / width, (1 - Double(nose.y) - cy) / width, dy / abs(dx), width, cx, cy])
    }
}

struct ZoneResult {
    var state: String
    var score: Double? = nil
    /// Uncorrected filtered score that chose `state`; cadence and timing read this,
    /// never the learned live estimate in `score`.
    var rawScore: Double? = nil
    var progress: Double = 0
    var alert: Bool = false
    var calibrated: Bool = false
    var unstable: Bool = false
    var haloSeverity: Double = 0
    var alertProgress: Double = 0
}

// The focus card follows the latched alert; smoke color/depth follows continuous severity.
enum ZoneAppearance:Equatable {
    case hidden,greenHalo,yellowHalo,redFocus
    static func resolve(_ result:ZoneResult,monitoring:Bool,paused:Bool,tracking:Bool)->ZoneAppearance {
        guard monitoring,!paused,tracking,result.score?.isFinite == true,
              ["inside","yellow","outside","alert"].contains(result.state) else{return .hidden}
        if result.state == "inside" {return .hidden}
        if result.alert{return .redFocus}
        return .yellowHalo
    }
}

final class PostureEngine {
    /// Controlled-fixture evidence did not qualify the passive candidate (see
    /// PASSIVE-LEARNING-IMPLEMENTATION.md), so learned weights never reach decisions.
    static let candidateQualified=false
    /// Set only by the owner on the main thread; ignored unless qualified.
    var reliability:DepthReliability?
    /// Learned movement coupling, set by the owner on the main thread. Ignored
    /// unless it was fitted for exactly the current calibration.
    var movement:MovementCorrection?
    static let defaultYellow=0.45
    static let defaultRed=0.85
    var delay: Double = 2
    var sensitivity: Double = 1
    var yellowThreshold: Double = 0.6
    var redThreshold: Double = 1
    static func validThresholds(yellow: Double, red: Double) -> Bool {
        yellow.isFinite && red.isFinite && yellow >= 0.15 && red >= yellow * 1.25 && red >= yellow + 0.15
    }
    private(set) var baseline: PoseFeatures?
    private(set) var calibrating = false
    private(set) var paused = false
    private(set) var alert = false
    private var samples: [(Double, PoseFeatures)] = []
    /// Start of the current stable capture window; it moves only when movement or a lost face restarts the three seconds.
    var calibrationWindowStart: Double? { calibrating ? samples.first?.0 : nil }
    /// Three seconds at the 3 Hz tracking cadence (t=0...3); the 9 fps burst supplies about 28.
    static let minimumCalibrationSamples = 10
    private var lastTime: Double?
    private var score: Double?
    private var outSince: Double?
    /// Last raw frame in the movement quiet band (fast-excursion gate).
    private var quietAt: Double?
    func clearTiming() { outSince = nil; alert = false; score = nil; quietAt = nil }
    func reset() { baseline = nil; calibrating = false; paused = false; samples = []; lastTime = nil; movement = nil; clearTiming() }
    func calibrate() { reset(); calibrating = true }
    func pause() { paused = true; lastTime = nil; clearTiming() }
    func resume() { paused = false; lastTime = nil; clearTiming() }
    @discardableResult
    func restoreValidated(baseline:PoseFeatures,yellow:Double,red:Double,delay:Double)->Bool {
        guard baseline.valid,Self.validThresholds(yellow:yellow,red:red),delay.isFinite,(1...5).contains(delay)else{return false}
        reset();self.baseline=baseline;yellowThreshold=yellow;redThreshold=red;self.delay=delay;sensitivity=1
        return true
    }
    static func haloSeverity(score: Double, yellow: Double, red: Double) -> Double {
        guard score.isFinite, validThresholds(yellow: yellow, red: red) else { return 0 }
        let value = max(0, score)
        if value <= yellow { return value / yellow }
        return min(3, 1 + (value - yellow) / (red - yellow))
    }
    func update(_ pose: PoseFeatures?, at now: Double) -> ZoneResult {
        if paused { return ZoneResult(state: "paused") }
        guard now.isFinite else { clearTiming(); samples = []; return ZoneResult(state: "lost") }
        let dt = lastTime.map { now - $0 } ?? 0
        if dt > 0.65 || dt < 0 { clearTiming(); samples = [] }
        lastTime = now
        guard let pose, pose.valid else { clearTiming(); samples = []; return ZoneResult(state: "lost") }
        if calibrating {
            samples.append((now, pose))
            let means = (0..<6).map { index in samples.reduce(0) { $0 + $1.1.values[index] } / Double(samples.count) }
            let limits = [0.025, 0.025, 0.025, means[3] * 0.025, means[3] * 0.025, means[3] * 0.025]
            let unstable = [3, 5].contains { index in sqrt(samples.reduce(0) { $0 + pow($1.1.values[index] - means[index], 2) } / Double(samples.count)) > limits[index] }
            let observedLandmarks=samples.compactMap{$0.1.heightLandmarks}
            let anatomicalUnstable:Bool
            if observedLandmarks.isEmpty {anatomicalUnstable=false}
            else if observedLandmarks.count != samples.count {anatomicalUnstable=true}
            else {
                let coordinates:[KeyPath<FaceHeightLandmarks,Double>]=[\.eyesY,\.noseY,\.chinY]
                anatomicalUnstable=coordinates.contains {coordinate in
                    let mean=observedLandmarks.reduce(0){$0+$1[keyPath:coordinate]}/Double(observedLandmarks.count)
                    let variance=observedLandmarks.reduce(0){$0+pow($1[keyPath:coordinate]-mean,2)}/Double(observedLandmarks.count)
                    return sqrt(variance)>means[3]*0.025
                }
            }
            if unstable || anatomicalUnstable { samples = [(now, pose)]; return ZoneResult(state: "calibrating", unstable: true) }
            let elapsed = now - samples[0].0
            if elapsed >= 3 && samples.count >= Self.minimumCalibrationSamples {
                var captured=PoseFeatures(means)
                let landmarks=samples.compactMap{$0.1.heightLandmarks}
                if landmarks.count==samples.count {
                    let count=Double(landmarks.count)
                    let averaged=FaceHeightLandmarks(eyesY:landmarks.reduce(0){$0+$1.eyesY}/count,
                        noseY:landmarks.reduce(0){$0+$1.noseY}/count,chinY:landmarks.reduce(0){$0+$1.chinY}/count)
                    guard let personal=LandmarkHeightCalibration.capture(averaged) else {
                        samples=[];return ZoneResult(state:"calibrating",unstable:true)
                    }
                    captured.landmarkHeight=personal
                }
                baseline=captured;calibrating=false;samples=[];score=0
                return ZoneResult(state: "inside", score: 0, calibrated: true)
            }
            return ZoneResult(state: "calibrating", progress: min(0.99, elapsed / 3))
        }
        guard let baseline else { return ZoneResult(state: "ready") }
        let raw = Self.deviation(pose, from: baseline, reliability: Self.candidateQualified ? reliability : nil) * sensitivity
        guard raw.isFinite else{clearTiming();return ZoneResult(state:"lost")}
        let alpha = dt <= 0 || dt > 0.65 ? 1 : 1 - exp(-dt / 0.2)
        // Improvement reaches the renderer on this frame. Only worsening is filtered;
        // otherwise an old high score can keep smoke advancing after recovery.
        score = score.map { raw < $0 ? raw : $0 + alpha * (raw - $0) } ?? raw
        // A valid recovered frame clears immediately, without smoothing lag or a hold timer.
        if raw < redThreshold {
            outSince = nil
            if alert { alert = false; score = raw }
        } else if !alert {
            if score! >= redThreshold {
                if outSince == nil { outSince = now }
                if now - outSince! >= delay { alert = true }
            } else { outSince = nil }
        }
        let state = alert ? "alert" : score! >= redThreshold ? "outside" : score! >= yellowThreshold ? "yellow" : "inside"
        // State, red timer and alert above are the uncorrected path. Learned
        // movement coupling (exactly this calibration, fast excursions only)
        // refines the live estimate within the band that state chose.
        var estimate = score!
        if raw < MovementLearning.quietFraction*yellowThreshold { quietAt = now }
        if let movement,let live=pose.heightLandmarks,movement.calibration==baseline.landmarkHeight,
           let quietAt,now-quietAt >= 0,now-quietAt <= MovementLearning.excursionSeconds {
            estimate = max(state=="inside" ? 0:yellowThreshold,
                           estimate-movement.correction(estimate,live:live,yellow:yellowThreshold,red:redThreshold))
        }
        return ZoneResult(state: state, score: estimate, rawScore: score, alert: alert, haloSeverity: Self.haloSeverity(score: estimate, yellow: yellowThreshold, red: redThreshold), alertProgress: alert ? 1 : outSince.map { min(1,max(0,(now-$0)/max(0.01,delay))) } ?? 0)
    }
    /// Only a positively observed bottom exit may continue an already-red timer.
    /// This is reminder continuity, never a measured posture sample.
    func holdBottomExit(at now:Double)->ZoneResult? {
        guard !paused,baseline != nil,now.isFinite,let previous=lastTime,
              now >= previous,now-previous <= 0.65,let score,score >= redThreshold,
              let outSince else{return nil}
        lastTime=now
        if now-outSince >= delay {alert=true}
        return ZoneResult(state:alert ? "alert":"outside",score:score,rawScore:score,alert:alert,
                          haloSeverity:Self.haloSeverity(score:score,yellow:yellowThreshold,red:redThreshold),
                          alertProgress:alert ? 1:min(1,max(0,(now-outSince)/max(0.01,delay))))
    }
    static func deviation(_ p: PoseFeatures, from b: PoseFeatures, reliability: DepthReliability? = nil) -> Double {
        if let calibration=b.landmarkHeight {
            guard let live=p.heightLandmarks,let value=calibration.deviation(live,reliability:reliability) else{return .nan}
            return value
        }
        // A vertical thermometer: only downward image movement counts. The
        // baseline face width stays fixed, so moving closer cannot rescale a score.
        return max(0, (p.centerY - b.centerY) / (b.scale * 0.22))
    }
}

final class BoundarySampler {
    private var samples: [(Double, PoseFeatures)] = []
    func reset() { samples=[] }
    func add(_ pose: PoseFeatures?, at now: Double, baseline: PoseFeatures) -> (progress: Double, value: Double?) {
        guard let pose, pose.valid else { reset(); return (0,nil) }
        if let last=samples.last, now-last.0 > 0.65 || now < last.0 { reset() }
        samples.append((now,pose))
        let means=(0..<6).map { index in samples.reduce(0) { $0+$1.1.values[index] }/Double(samples.count) }
        let limits=[0.04,0.04,0.04,means[3]*0.04,means[3]*0.04,means[3]*0.04]
        let unstable=[3,5].contains { index in sqrt(samples.reduce(0) { $0+pow($1.1.values[index]-means[index],2) }/Double(samples.count)) > limits[index] }
        if unstable { samples=[(now,pose)]; return (0,nil) }
        let elapsed=now-samples[0].0
        if elapsed >= 2 && samples.count >= 12 { let value=PostureEngine.deviation(PoseFeatures(means),from:baseline); reset(); return (1,value) }
        return (min(0.99,elapsed/2),nil)
    }
}
