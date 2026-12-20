import Foundation

/// Silent, local learning sidecar. Fixed-size decayed aggregates only: no images,
/// landmark sequences, event logs or identity data. It never changes calibration,
/// levels or delay; decisions stay with PostureEngine. Mirrors windows/zone/learning.py.
enum PassiveCategory:Int,Codable,CaseIterable {case eligible,noFace,bottom,side,ambiguous,stale,unknown}

struct PassiveSample {
    var mono:Double          // monotonic seconds (systemUptime)
    var wall:Double          // unix seconds, only for cross-launch decay and expiry
    var hour:Int             // Daily Progress local hour, 0...23
    var dayID:String
    var category:PassiveCategory
    var band:Int             // baseline result: 0 green, 1 yellow, 2 outside, 3 alert
    var singleFaceFresh:Bool // last full pass saw exactly one face recently
    var landmarks:FaceHeightLandmarks?
    var deviation:Double?    // baseline raw deviation, used only for the stationary gate
}

enum PassiveInsight:Equatable {
    case insufficientEvidence(sessions:Double,days:Double,eligibleHours:Double)
    /// Descriptive, recent-weighted head-height reminder pattern with its denominators.
    case summary(alertsPerEligibleHour:Double,eligibleHours:Double,alertsWithOutcome:Double,
                 greenWithin30sFraction:Double?,untrackedFraction:Double,peakHour:Int?)
}

struct PassiveRecord:Codable,Equatable {
    static let schema=1
    var schema=Self.schema
    var epochID:String
    var compat:String
    var supersededByReset=false
    var createdWall:Double
    var lastTrustedWall:Double=0
    var decayWall:Double
    var observed=[Double](repeating:0,count:PassiveCategory.allCases.count)
    var trustedSeconds=0.0
    var noiseEyes=[0.0,0.0],noiseNose=[0.0,0.0],noiseChin=[0.0,0.0]   // [weight, weighted mean-square step]
    var logA=[0.0,0.0,0.0],logB=[0.0,0.0,0.0]                          // [weight, Σw·x, Σw·x²]
    var yellowStarts=0.0,redStarts=0.0,alerts=0.0,endedByLoss=0.0
    var alertOutcomes=0.0,greenWithin30s=0.0
    var redDurationHist=[Double](repeating:0,count:8)
    var greenReturnHist=[Double](repeating:0,count:8)
    var hourEligible=[Double](repeating:0,count:24)
    var hourAlerts=[Double](repeating:0,count:24)
    // Absent in legacy records, whose hourly buckets used America/New_York.
    var hourTimeZone:String?
    var qualifiedSessions=0.0,qualifiedDays=0.0
    var lastQualifiedDay=""
    /// Optional movement-learning sums (absent in older files: untrained).
    var movement:MovementStats?
    var valid:Bool {
        // Check shapes before indexing: a decoded file is untrusted input.
        let shapes:[([Double],Int)]=[(observed,PassiveCategory.allCases.count),(noiseEyes,2),(noiseNose,2),(noiseChin,2),
                                     (logA,3),(logB,3),(redDurationHist,8),(greenReturnHist,8),(hourEligible,24),(hourAlerts,24)]
        guard schema==Self.schema,UUID(uuidString:epochID) != nil,compat.count==64,lastQualifiedDay.count<=10,
              hourTimeZone.map({!$0.isEmpty && $0.count<=128}) ?? true,
              shapes.allSatisfy({$0.0.count==$0.1}) else{return false}
        var nonnegative:[Double]=observed+noiseEyes+noiseNose+noiseChin
        nonnegative+=[logA[0],logA[2],logB[0],logB[2]]
        nonnegative+=redDurationHist+greenReturnHist+hourEligible+hourAlerts
        let scalars:[Double]=[trustedSeconds,yellowStarts,redStarts,alerts,endedByLoss,alertOutcomes,greenWithin30s,
                              qualifiedSessions,qualifiedDays,createdWall,lastTrustedWall,decayWall]
        nonnegative+=scalars
        return nonnegative.allSatisfy{$0.isFinite && $0 >= 0} && logA[1].isFinite && logB[1].isFinite &&
            (movement?.valid ?? true)
    }
}

/// Versioned, fixed-size movement sums; an unknown version or shape is dropped on load.
struct MovementStats:Codable,Equatable {
    var version=MovementLearning.version
    var stats=[Double](repeating:0,count:MovementLearning.statCount)
    var valid:Bool {version==MovementLearning.version && MovementLearning.validStats(stats)}
    init() {}
    /// Lenient: any structurally different payload decodes as invalid (dropped
    /// on load) instead of failing the record and its timing evidence.
    init(from decoder:Decoder) throws {
        let c=try? decoder.container(keyedBy:CodingKeys.self)
        version=(try? c?.decode(Int.self,forKey:.version)) ?? -1
        stats=(try? c?.decode([Double].self,forKey:.stats)) ?? []
    }
}

struct PassiveFile:Codable,Equatable {
    var schema=PassiveRecord.schema
    var active:PassiveRecord?
    var previous:PassiveRecord?
}

enum PassiveLearningConstants {
    static let halfLife=14.0*86400          // decay of every counter
    static let expiry=60.0*86400            // no trusted data → fresh epoch
    static let minObservedStep=0.0, maxObservedStep=0.75
    static let minTrustedStep=0.2, maxTrustedStep=0.75
    static let maxUnknownStep=3600.0
    static let settle=2.0                   // after reacquisition, resume, level change
    static let faceFreshness=3.0
    static let qualifiedSession=600.0       // eligible seconds for an independent session
    static let checkpointInterval=30.0
    static let histogramEdges=[5.0,10,30,60,120,300,900]
    // Candidate evidence (never applied unless PostureEngine.candidateQualified).
    static let candidateMinTrustedSeconds=4*3600.0, candidateMinSessions=3.0
    static let candidatePriorSeconds=4*3600.0, candidateMaxInfluence=0.25, candidateStale=1800.0
    // Insight evidence.
    static let insightSessions=5.0, insightDays=3.0, insightEligibleSeconds=2*3600.0, insightHourSeconds=3600.0
}

enum PassiveMath {
    static func bin(_ value:Double)->Int {PassiveLearningConstants.histogramEdges.firstIndex{value<$0} ?? 7}
    static func compat(cameraID:String,calibration:SavedCalibration)->String {
        var parts=[cameraID,calibration.featureSchema]+calibration.baseline.map{String(format:"%.17g",$0)}
        if let h=calibration.landmarkHeight {
            parts += [h.landmarks.eyesY,h.landmarks.noseY,h.landmarks.chinY,h.referenceLineY].map{String(format:"%.17g",$0)}
        }
        return SHA256Hex.digest(Data(parts.joined(separator:"|").utf8))
    }
}

/// Minimal SHA-256 so the core stays Foundation-only and testable without CryptoKit linkage.
enum SHA256Hex {
    static func digest(_ data:Data)->String {
        var h:[UInt32]=[0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19]
        let k:[UInt32]=[0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2]
        var bytes=[UInt8](data);let length=UInt64(bytes.count)*8
        bytes.append(0x80);while bytes.count%64 != 56 {bytes.append(0)}
        for i in (0..<8).reversed() {bytes.append(UInt8((length>>(UInt64(i)*8))&0xff))}
        func r(_ x:UInt32,_ n:UInt32)->UInt32 {(x>>n)|(x<<(32-n))}
        for chunk in stride(from:0,to:bytes.count,by:64) {
            var w=[UInt32](repeating:0,count:64)
            for i in 0..<16 {w[i]=bytes[chunk+i*4..<chunk+i*4+4].reduce(0){$0<<8|UInt32($1)}}
            for i in 16..<64 {
                let s0=r(w[i-15],7)^r(w[i-15],18)^(w[i-15]>>3),s1=r(w[i-2],17)^r(w[i-2],19)^(w[i-2]>>10)
                w[i]=w[i-16]&+s0&+w[i-7]&+s1
            }
            var a=h[0],b=h[1],c=h[2],d=h[3],e=h[4],f=h[5],g=h[6],hh=h[7]
            for i in 0..<64 {
                let t1=hh&+(r(e,6)^r(e,11)^r(e,25))&+((e&f)^(~e&g))&+k[i]&+w[i]
                let t2=(r(a,2)^r(a,13)^r(a,22))&+((a&b)^(a&c)^(b&c))
                hh=g;g=f;f=e;e=d&+t1;d=c;c=b;b=a;a=t1&+t2
            }
            h=zip(h,[a,b,c,d,e,f,g,hh]).map{$0&+$1}
        }
        return h.map{String(format:"%08x",$0)}.joined()
    }
}

/// Atomic, coalesced, versioned persistence beside preferences.json. Writes happen on
/// a private serial queue; a sequence number drops any snapshot older than one
/// already written, so a slow old-epoch write can never overwrite a newer epoch.
final class PassiveLearningStore {
    let url:URL
    private let queue=DispatchQueue(label:"PostureZone.learning",qos:.utility)
    private let lock=NSLock()
    private var nextSequence=0
    private var writtenSequence = -1
    private(set) var writes=0
    init(url:URL) {self.url=url}
    static var defaultURL:URL {PreferencesStore.defaultURL.deletingLastPathComponent().appendingPathComponent("learning.json")}
    static let maxBytes=16*1024

    func load()->PassiveFile {
        guard let data=try? Data(contentsOf:url) else{return PassiveFile()}
        if data.count<=Self.maxBytes,var file=try? JSONDecoder().decode(PassiveFile.self,from:data),file.schema==PassiveRecord.schema {
            // Unusable movement sums fall back to untrained without discarding timing evidence.
            if file.active?.movement?.valid==false {file.active!.movement=nil}
            if file.previous?.movement?.valid==false {file.previous!.movement=nil}
            if file.active?.valid ?? true,file.previous?.valid ?? true {return file}
        }
        // One bounded quarantine slot replaces any earlier one; never accumulates files.
        let quarantine=url.deletingPathExtension().appendingPathExtension("unreadable.json")
        try? FileManager.default.removeItem(at:quarantine)
        try? FileManager.default.moveItem(at:url,to:quarantine)
        return PassiveFile()
    }
    /// The 16 KB cap covers active+previous together; if it were ever exceeded the
    /// previous (restorable) epoch is dropped first, and nothing is written otherwise.
    static func encode(_ file:PassiveFile)->Data? {
        let encoder=JSONEncoder();encoder.outputFormatting=[.sortedKeys]
        if let data=try? encoder.encode(file),data.count<=maxBytes {return data}
        guard file.previous != nil else{return nil}
        var trimmed=file;trimmed.previous=nil
        guard let data=try? encoder.encode(trimmed),data.count<=maxBytes else{return nil}
        return data
    }
    /// The caller hands over a value snapshot; encoding and the write both run on the
    /// private queue, off the decision loop. Queued snapshots superseded by a newer
    /// request are skipped (coalesced), and an older one never lands after a newer one.
    func save(_ file:PassiveFile,synchronously:Bool=false) {
        lock.lock();let sequence=nextSequence;nextSequence += 1;lock.unlock()
        let work={ [self] in
            lock.lock();let stale=sequence<=writtenSequence || sequence<nextSequence-1;lock.unlock()
            guard !stale,let data=Self.encode(file) else{return}
            do {
                try FileManager.default.createDirectory(at:url.deletingLastPathComponent(),withIntermediateDirectories:true,attributes:[.posixPermissions:0o700])
                // Same-directory temporary file plus rename(2): atomic, and one fixed temp name.
                let temporary=url.deletingLastPathComponent().appendingPathComponent(".learning.json.tmp")
                try data.write(to:temporary)
                try? FileManager.default.setAttributes([.posixPermissions:0o600],ofItemAtPath:temporary.path)
                guard rename(temporary.path,url.path)==0 else {try? FileManager.default.removeItem(at:temporary);return}
                lock.lock();writtenSequence=sequence;writes += 1;lock.unlock()
            } catch {}
        }
        if synchronously {queue.sync(execute:work)} else {queue.async(execute:work)}
    }
    func drain() {queue.sync{}}
}

final class PassiveLearner {
    typealias C=PassiveLearningConstants
    private(set) var file:PassiveFile
    private let store:PassiveLearningStore?
    private var calibration:LandmarkHeightCalibration?
    private var yellow=PostureEngine.defaultYellow
    // RAM-only scratch for the current session (one previous sample, no history).
    private var last:PassiveSample?
    private var settledSince:Double?
    private var lastTrusted:(mono:Double,landmarks:FaceHeightLandmarks)?
    private var redSince:Double?,alertSince:Double?,previousBand=0
    private var sessionEligible=0.0,sessionQualified=false
    private var lastCheckpoint:Double?
    private var dirty=false
    private(set) var samplesObserved=0
    /// Current coefficient snapshot for the active epoch's calibration (nil: untrained).
    private(set) var movement:MovementCorrection?
    private var movementRefreshed:Double?

    init(store:PassiveLearningStore?) {
        self.store=store
        file=store?.load() ?? PassiveFile()
    }
    var active:PassiveRecord? {file.active}

    private static func fresh(compat:String,wall:Double)->PassiveRecord {
        PassiveRecord(epochID:UUID().uuidString,compat:compat,createdWall:wall,decayWall:wall)
    }
    private func expired(_ record:PassiveRecord,wall:Double)->Bool {
        wall-max(record.lastTrustedWall,record.createdWall)>C.expiry
    }
    /// Normal start/resume with a saved calibration. Never revives a reset-superseded epoch.
    func attach(compat:String,calibration:LandmarkHeightCalibration?,yellow:Double,wall:Double) {
        endSessionState()
        self.calibration=calibration;self.yellow=yellow
        if file.active?.compat==compat {
        } else if let previous=file.previous,previous.compat==compat,!previous.supersededByReset {
            file.previous=file.active;file.active=previous
        } else {
            if file.active != nil {file.previous=file.active}
            file.active=Self.fresh(compat:compat,wall:wall)
        }
        if let record=file.active,expired(record,wall:wall) {file.active=Self.fresh(compat:compat,wall:wall)}
        crossLaunchDecay(wall:wall)
        dirty=true;checkpoint(force:true);refreshMovement(at:nil)
    }
    /// A completed ordinary Reset height: a new random epoch, always cold, even for identical values.
    func beginNewEpoch(compat:String,calibration:LandmarkHeightCalibration?,yellow:Double,wall:Double) {
        endSessionState()
        self.calibration=calibration;self.yellow=yellow
        if var old=file.active {old.supersededByReset=true;file.previous=old}
        file.active=Self.fresh(compat:compat,wall:wall)
        dirty=true;checkpoint(force:true);refreshMovement(at:nil)
    }
    /// Undo restores exactly the epoch that the reset replaced, or starts cold.
    func undoReset(compat:String,calibration:LandmarkHeightCalibration?,yellow:Double,wall:Double) {
        endSessionState()
        self.calibration=calibration;self.yellow=yellow
        if var previous=file.previous,previous.compat==compat,previous.supersededByReset,!expired(previous,wall:wall) {
            previous.supersededByReset=false;file.active=previous;file.previous=nil
        } else {file.active=Self.fresh(compat:compat,wall:wall);file.previous=nil}
        crossLaunchDecay(wall:wall)
        dirty=true;checkpoint(force:true);refreshMovement(at:nil)
    }
    func updateLevels(yellow:Double) {self.yellow=yellow;interrupt()}
    /// Only hourly summaries restart in a new time zone. Movement learning,
    /// calibration and the other accumulated evidence remain this user's own.
    func setHourTimeZone(_ identifier:String) {
        guard !identifier.isEmpty,identifier.count<=128,var record=file.active else{return}
        guard record.hourTimeZone != identifier else{return}
        if (record.hourTimeZone ?? "America/New_York") != identifier {
            record.hourEligible=Array(repeating:0,count:24)
            record.hourAlerts=Array(repeating:0,count:24)
            record.lastQualifiedDay=""
            sessionEligible=0;sessionQualified=false
            interrupt()
        }
        record.hourTimeZone=identifier;file.active=record;dirty=true
    }
    /// Context change (resume, level change, camera hiccup): restart settling, no samples dropped from accounting.
    func interrupt() {last=nil;settledSince=nil;lastTrusted=nil}
    /// Camera stop, sleep, quit or update handoff. Flushes the snapshot synchronously.
    func endSession() {endSessionState();checkpoint(force:true,synchronously:true)}
    private func endSessionState() {
        if redSince != nil,file.active != nil {file.active!.endedByLoss += 1;dirty=true}
        last=nil;settledSince=nil;lastTrusted=nil;redSince=nil;alertSince=nil;previousBand=0
        sessionEligible=0;sessionQualified=false
    }
    private func crossLaunchDecay(wall:Double) {
        guard var record=file.active else{return}
        let delta=wall-record.decayWall
        if delta>0 && delta.isFinite {Self.decay(&record,by:min(delta,C.expiry))}
        record.decayWall=max(record.decayWall,wall.isFinite ? wall:record.decayWall)
        file.active=record
    }
    static func decay(_ r:inout PassiveRecord,by seconds:Double) {
        guard seconds>0 else{return}
        let f=pow(0.5,seconds/C.halfLife)
        func s(_ v:inout [Double]) {for i in v.indices {v[i]*=f}}
        s(&r.observed);s(&r.logA);s(&r.logB)
        s(&r.redDurationHist);s(&r.greenReturnHist);s(&r.hourEligible);s(&r.hourAlerts)
        if r.movement != nil {s(&r.movement!.stats)}
        // Mean-square columns are ratios; only their weights decay.
        r.noiseEyes[0]*=f;r.noiseNose[0]*=f;r.noiseChin[0]*=f
        r.trustedSeconds*=f;r.yellowStarts*=f;r.redStarts*=f;r.alerts*=f;r.endedByLoss*=f
        r.alertOutcomes*=f;r.greenWithin30s*=f;r.qualifiedSessions*=f;r.qualifiedDays*=f
        r.decayWall+=seconds
    }

    func observe(_ s:PassiveSample) {
        guard var r=file.active,s.mono.isFinite,s.wall.isFinite,(0..<24).contains(s.hour) else{return}
        samplesObserved += 1
        guard let previous=last else {
            last=s;if s.category == .eligible {settledSince=s.mono};previousBand=s.band;return
        }
        let dt=s.mono-previous.mono
        if dt<0 {interrupt();last=s;return}   // monotonic violation: reject, re-anchor
        Self.decay(&r,by:min(dt,C.maxUnknownStep))
        let bothEligible=previous.category == .eligible && s.category == .eligible
        // Observed camera-on accounting: assigned to the observed state, never guessed.
        if dt>C.maxObservedStep {r.observed[PassiveCategory.unknown.rawValue]+=min(dt,C.maxUnknownStep)}
        else {r.observed[(bothEligible ? PassiveCategory.eligible:(s.category == .eligible ? previous.category:s.category)).rawValue]+=dt}
        if s.category != .eligible || dt>C.maxObservedStep {settledSince=nil;lastTrusted=nil}
        else if settledSince==nil {settledSince=s.mono}
        // Trusted eligible statistics: only accepted intervals between eligible frames.
        if bothEligible && dt>=C.minTrustedStep && dt<=C.maxTrustedStep {
            r.hourEligible[s.hour]+=dt
            sessionEligible+=dt
            if !sessionQualified && sessionEligible>=C.qualifiedSession {
                sessionQualified=true;r.qualifiedSessions+=1
                if r.lastQualifiedDay != s.dayID {r.qualifiedDays+=1;r.lastQualifiedDay=s.dayID}
            }
            learnGeometry(&r,s,dt)
            learnMovement(&r,s,dt)
        }
        episodes(&r,previous,s)
        file.active=r;last=s;dirty=true
        checkpoint(now:s.mono)
        if movementRefreshed.map({s.mono-$0>=MovementLearning.refreshInterval || s.mono<$0}) ?? true {refreshMovement(at:s.mono)}
    }

    private func refreshMovement(at mono:Double?) {
        movementRefreshed=mono
        movement=MovementLearning.solve(file.active?.movement?.stats,calibration:calibration)
    }

    /// Settled, single-face, uncorrected-green frames only; the target is the
    /// baseline measurement, so the model can never widen its own training region.
    private func learnMovement(_ r:inout PassiveRecord,_ s:PassiveSample,_ dt:Double) {
        typealias M=MovementLearning
        guard s.singleFaceFresh,let settled=settledSince,s.mono-settled>=C.settle,s.band==0,
              let calibration,calibration.valid,let live=s.landmarks,live.valid,
              let deviation=s.deviation,deviation.isFinite,deviation<yellow*M.trainYellowFraction,
              let f=M.features(calibration.landmarks,live),abs(f.u)<=M.maxU,abs(f.v)<=M.maxV,
              let target=calibration.signedDeviation(live),target<yellow*M.trainYellowFraction,target > -yellow else{return}
        var m=r.movement?.valid==true ? r.movement!:MovementStats()
        m.stats[0]+=dt;m.stats[1]+=dt*f.u;m.stats[2]+=dt*f.v;m.stats[3]+=dt*target
        m.stats[4]+=dt*f.u*f.u;m.stats[5]+=dt*f.u*f.v;m.stats[6]+=dt*f.v*f.v
        m.stats[7]+=dt*f.u*target;m.stats[8]+=dt*f.v*target
        r.movement=m
    }

    private func learnGeometry(_ r:inout PassiveRecord,_ s:PassiveSample,_ dt:Double) {
        guard s.singleFaceFresh,let settled=settledSince,s.mono-settled>=C.settle,
              s.band==0,let calibration,calibration.valid,let live=s.landmarks,live.valid,
              let deviation=s.deviation,deviation.isFinite,deviation<yellow else{lastTrusted=nil;return}
        let base=calibration.landmarks
        let a=(base.noseY-base.eyesY)/(live.noseY-live.eyesY),b=(base.chinY-base.eyesY)/(live.chinY-live.eyesY)
        guard a.isFinite,b.isFinite,a>0,b>0 else{lastTrusted=nil;return}
        let rigid=min(1,max(0,(0.15-abs(log(a/b)))/0.10))
        let k=abs(log(a))<=abs(log(b)) ? a:b
        guard rigid>=0.9,k>=0.87,k<=1.15 else{lastTrusted=nil;return}
        r.trustedSeconds+=dt;r.lastTrustedWall=s.wall
        for (column,x) in [(0,log(a)),(1,log(b))] {
            if column==0 {r.logA[0]+=dt;r.logA[1]+=dt*x;r.logA[2]+=dt*x*x}
            else {r.logB[0]+=dt;r.logB[1]+=dt*x;r.logB[2]+=dt*x*x}
        }
        if let previous=lastTrusted,s.mono-previous.mono<=C.maxTrustedStep {
            let span=base.chinY-base.eyesY
            let p=previous.landmarks
            // Stationary steps only: an actual movement is not noise.
            let steps=[(live.eyesY-p.eyesY)/span,(live.noseY-p.noseY)/span,(live.chinY-p.chinY)/span]
            if steps.allSatisfy({abs($0)<0.05}) {
                func add(_ v:inout [Double],_ x:Double) {let w=v[0]+dt;v[1]=(v[1]*v[0]+dt*x*x)/w;v[0]=w}
                add(&r.noiseEyes,steps[0]);add(&r.noiseNose,steps[1]);add(&r.noiseChin,steps[2])
            }
        }
        lastTrusted=(s.mono,live)
    }

    private func episodes(_ r:inout PassiveRecord,_ p:PassiveSample,_ s:PassiveSample) {
        if s.category == .eligible {
            if previousBand==0 && s.band>=1 {r.yellowStarts+=1}
            if previousBand<2 && s.band>=2 && redSince==nil {r.redStarts+=1;redSince=s.mono}
            if s.band==3 && alertSince==nil {r.alerts+=1;r.hourAlerts[s.hour]+=1;alertSince=s.mono}
            if s.band==0,let start=redSince {
                r.redDurationHist[PassiveMath.bin(s.mono-start)]+=1
                if let alertStart=alertSince {
                    let back=s.mono-alertStart
                    r.alertOutcomes+=1;r.greenReturnHist[PassiveMath.bin(back)]+=1
                    if back<=30 {r.greenWithin30s+=1}
                }
                redSince=nil;alertSince=nil
            }
            previousBand=s.band
        } else if s.category == .bottom {
            // Bottom exit continues an existing red episode; it is not recovery.
            if s.band==3 && alertSince==nil && redSince != nil {r.alerts+=1;r.hourAlerts[s.hour]+=1;alertSince=s.mono}
        } else if redSince != nil {
            r.endedByLoss+=1;redSince=nil;alertSince=nil;previousBand=0
        } else {previousBand=0}
    }

    private func checkpoint(now:Double?=nil,force:Bool=false,synchronously:Bool=false) {
        guard dirty,let store else{return}
        if !force,let now,let lastCheckpoint,now-lastCheckpoint<C.checkpointInterval,now>=lastCheckpoint {return}
        if !force,let now,lastCheckpoint==nil {lastCheckpoint=now;return}
        if let now {lastCheckpoint=now}
        dirty=false
        store.save(file,synchronously:synchronously)
    }

    /// Bounded candidate weights from baseline-gated geometry; nil until evidence suffices or when stale.
    func candidateReliability(atWall wall:Double)->DepthReliability? {
        guard let r=file.active,r.trustedSeconds>=C.candidateMinTrustedSeconds,
              r.qualifiedSessions>=C.candidateMinSessions,wall-r.lastTrustedWall<=C.candidateStale,
              r.logA[0]>0,r.logB[0]>0 else{return nil}
        func variance(_ v:[Double])->Double {let m=v[1]/v[0];return max(1e-8,v[2]/v[0]-m*m)}
        let va=variance(r.logA),vb=variance(r.logB)
        let influence=C.candidateMaxInfluence*r.trustedSeconds/(r.trustedSeconds+C.candidatePriorSeconds)
        return DepthReliability(chinWeight:va/(va+vb),influence:influence)
    }

    func insight(eligibleOnly:Bool=true)->PassiveInsight {
        guard let r=file.active else{return .insufficientEvidence(sessions:0,days:0,eligibleHours:0)}
        let eligible=r.hourEligible.reduce(0,+)
        guard r.qualifiedSessions>=C.insightSessions,r.qualifiedDays>=C.insightDays,eligible>=C.insightEligibleSeconds else {
            return .insufficientEvidence(sessions:r.qualifiedSessions,days:r.qualifiedDays,eligibleHours:eligible/3600)
        }
        let rate=r.hourAlerts.reduce(0,+)/(eligible/3600)
        let observed=r.observed.reduce(0,+)
        let untracked=observed>0 ? (observed-r.observed[0])/observed:0
        var peak:Int?;var best=0.0
        for h in 0..<24 where r.hourEligible[h]>=C.insightHourSeconds {
            let hourRate=r.hourAlerts[h]/(r.hourEligible[h]/3600)
            if hourRate>=1.5*rate && hourRate>best {best=hourRate;peak=h}
        }
        return .summary(alertsPerEligibleHour:rate,eligibleHours:eligible/3600,alertsWithOutcome:r.alertOutcomes,
                        greenWithin30sFraction:r.alertOutcomes>=3 ? r.greenWithin30s/r.alertOutcomes:nil,
                        untrackedFraction:untracked,peakHour:peak)
    }
}

/// The one automatic Progress-page summary: an hour whose reminder rate clearly exceeds
/// the rest of eligible tracking. Nil (hidden) unless evidence qualifies; descriptive only.
struct PassivePattern:Equatable {
    var hour:Int
    var trackedSeconds:Double      // decayed eligible (trusted-band) tracking time
    var untrackedFraction:Double   // camera-on time without an eligible face, of all observed camera-on time
    static let minRatio=1.5, minRateGap=0.5   // alerts per eligible hour
    static func make(_ r:PassiveRecord)->PassivePattern? {
        typealias C=PassiveLearningConstants
        let eligible=r.hourEligible.reduce(0,+),alerts=r.hourAlerts.reduce(0,+),observed=r.observed.reduce(0,+)
        guard r.valid,r.qualifiedSessions>=C.insightSessions,r.qualifiedDays>=C.insightDays,
              eligible>=C.insightEligibleSeconds,alerts>0,observed>0 else{return nil}
        var best:(hour:Int,rate:Double)?
        for h in 0..<24 where r.hourEligible[h]>=C.insightHourSeconds && eligible-r.hourEligible[h]>=C.insightHourSeconds {
            let rate=r.hourAlerts[h]/(r.hourEligible[h]/3600)
            let rest=(alerts-r.hourAlerts[h])/((eligible-r.hourEligible[h])/3600)
            guard rate>=minRatio*rest,rate-rest>=minRateGap else{continue}
            if best.map({rate>$0.rate}) ?? true {best=(h,rate)}
        }
        guard let best else{return nil}
        return PassivePattern(hour:best.hour,trackedSeconds:eligible,untrackedFraction:min(1,max(0,(observed-r.observed[0])/observed)))
    }
}
extension PassiveLearner {
    func progressPattern(timeZone:String?=nil)->PassivePattern? {
        guard let record=file.active else{return nil}
        if let timeZone,(record.hourTimeZone ?? "America/New_York") != timeZone {return nil}
        return PassivePattern.make(record)
    }
}
