import Foundation

// Movement-aware learning through the real PostureEngine + PassiveLearner, fed the
// way CameraModel.receive/observeLearning feeds them. Synthetic traces only:
// ../benchmarks/movement-traces.json (version 1), shared with the Windows tests.
struct Traces:Decodable {
    var version:Int,rate:Double,calibration:[Double],yellow:Double,red:Double,delay:Double
    var train:[[Double]],heldout:[[Double]],slouch:[String:[[Double]]],persistent:[[Double]],extreme:[[Double]]
}
@main struct MovementLearningChecks {
    static var failures=0
    static func check(_ ok:Bool,_ message:String) {if !ok {failures += 1;print("FAIL:",message)}}
    static func landmarks(_ r:[Double])->FaceHeightLandmarks {FaceHeightLandmarks(eyesY:r[0],noseY:r[1],chinY:r[2])}
    static func pose(_ r:[Double])->PoseFeatures {
        var p=PoseFeatures([0,0,0,0.2,0.5,(r[0]+r[2])/2]);p.heightLandmarks=landmarks(r);return p
    }
    static func band(_ r:ZoneResult)->Int {["inside":0,"yellow":1,"outside":2,"alert":3][r.state] ?? -1}

    final class Run {
        let engine=PostureEngine(),learner:PassiveLearner?,baseline:PoseFeatures,dt:Double
        var t=1000.0
        init(_ data:Traces,learner:PassiveLearner?,calibration:LandmarkHeightCalibration) {
            var b=PoseFeatures([0,0,0,0.2,0.5,0.5]);b.landmarkHeight=calibration;baseline=b;dt=1/data.rate
            _=engine.restoreValidated(baseline:b,yellow:data.yellow,red:data.red,delay:data.delay)
            self.learner=learner
            learner?.attach(compat:SHA256Hex.digest(Data("synthetic-cam".utf8)),calibration:calibration,yellow:data.yellow,wall:2_000_000_000)
            engine.movement=learner?.movement
        }
        @discardableResult func feed(_ rows:[[Double]],lostEvery:Int?=nil)->[Int] {
            rows.enumerated().map {i,row in
                t+=dt
                let lost=lostEvery.map{i%$0==0} ?? false
                let p:PoseFeatures?=lost ? nil:pose(row)
                let result=engine.update(p,at:t)
                if let learner {
                    learner.observe(PassiveSample(mono:t,wall:2_000_000_000+t,hour:12,dayID:"2026-11-05",
                        category:lost ? .noFace:.eligible,band:band(result),singleFaceFresh:!lost,
                        landmarks:p?.heightLandmarks,deviation:p.map{PostureEngine.deviation($0,from:baseline)}))
                    engine.movement=learner.movement
                }
                return lost ? -1:band(result)
            }
        }
    }
    static func first(_ s:[Int],_ level:Int)->Int? {s.firstIndex{$0>=level}}

    /// Exact inputs/oracles of the independent review repro (M1, N1), plus the
    /// held-out brief-nod estimate benefit shared with test_movement_learning.py.
    static func lm(d:Double=0,p:Double=0,z:Double=0,noise:Double=0)->[Double] {
        let eyes=0.42+d+0.25*p+noise
        return [eyes,eyes+0.07*(1-p),eyes+0.16*(1-0.6*p)].map{0.5+($0-0.5)*(1+z)}
    }
    struct LCG {var s:Int;mutating func next()->Double {s=(s*1103515245+12345)%(1<<31);return (Double(s)/Double(1<<31)-0.5)*2}}
    static func counterexamples(_ data:Traces) {
        let c0=lm(),cal=LandmarkHeightCalibration(landmarks:landmarks(c0),referenceLineY:c0[1]+(c0[2]-c0[1])/3)
        func train(_ rows:[[Double]])->MovementCorrection? {
            let l=PassiveLearner(store:nil);Run(data,learner:l,calibration:cal).feed(rows)
            return MovementLearning.solve(l.file.active?.movement?.stats,calibration:cal)
        }
        func results(_ rows:[[Double]],_ m:MovementCorrection?,yellow:Double=0.45,red:Double=0.85)->[ZoneResult] {
            let r=Run(data,learner:nil,calibration:cal)
            _=r.engine.restoreValidated(baseline:r.baseline,yellow:yellow,red:red,delay:data.delay);r.engine.movement=m
            return rows.map{r.t+=r.dt;return r.engine.update(pose($0),at:r.t)}
        }
        var rng=LCG(s:5)
        let blocks=(0..<3600).map{i->[Double] in let relaxed=(i/180)%2==1;return lm(d:relaxed ? 0.010:0,p:relaxed ? 0.05:0,noise:0.0003*rng.next())}
        guard let slouch=train(blocks) else {check(false,"M1 model trains");return}
        let ramp=(0..<150).map{i in lm(d:0.03*min(1,Double(i)/120),p:0.15*min(1,Double(i)/120))}
        for (y,r) in [(0.45,0.85),(0.225,0.425),(0.15,0.30),(0.3,0.6)] {
            let b=results(ramp,nil,yellow:y,red:r).map(band),t=results(ramp,slouch,yellow:y,red:r).map(band)
            check(t==b,"M1 gradual slouch states \(y)/\(r)")
            if y==0.45 {check(first(b,1)==62 && first(t,1)==62,"M1 oracle yellow frame \(String(describing:first(b,1))) \(String(describing:first(t,1)))")}
        }
        for jump in stride(from:0.86,to:1.30,by:0.01) {
            let dd=(1..<3000).map{Double($0)/1e4}.first{cal.deviation(landmarks(lm(d:$0)))! >= jump}!
            let rows=Array(repeating:lm(d:0.012,p:0.06),count:30)+Array(repeating:lm(d:dd),count:3)
            check(results(rows,slouch).map(band)==results(rows,nil).map(band),"N1 red entry \(jump)")
        }
        rng=LCG(s:11)
        let nodTrain=(0..<3600).map{i->[Double] in lm(p:0.12*pow(max(0,sin(2 * .pi*Double(i)/120)),2),z:0.01*sin(Double(i)/90),noise:0.0003*rng.next())}
        guard let nod=train(nodTrain) else {check(false,"nod model trains");return}
        let brief=Array(repeating:Array(repeating:lm(),count:6)+Array(repeating:lm(p:0.12),count:3)+Array(repeating:lm(),count:6),count:20).flatMap{$0}
        let b=results(brief,nil),t=results(brief,nod)
        let eb=b.reduce(0){$0+($1.score ?? 0)},et=t.reduce(0){$0+($1.score ?? 0)}
        check(t.map(band)==b.map(band) && eb>5 && et < 0.75*eb,"brief nod estimate benefit \(eb) -> \(et)")
        check(zip(b,t).allSatisfy{($1.score ?? 0) <= ($0.score ?? 0)},"estimate never raised")
        print("brief nod apparent deviation: baseline \(eb), trained \(et)")
        // Reset drops the snapshot (N3).
        let e=PostureEngine();e.movement=nod;e.reset();check(e.movement==nil,"reset clears movement")
    }

    static func main() {
        let path=CommandLine.arguments.count>1 ? CommandLine.arguments[1]:"../benchmarks/movement-traces.json"
        guard let raw=try? Data(contentsOf:URL(fileURLWithPath:path)),let data=try? JSONDecoder().decode(Traces.self,from:raw) else {
            print("FAIL: traces unreadable at",path);exit(1)
        }
        let cal=LandmarkHeightCalibration(landmarks:landmarks(data.calibration),
            referenceLineY:data.calibration[1]+(data.calibration[2]-data.calibration[1])/3)
        check(cal.valid,"calibration")
        // Train like a live session; final snapshot from the same sums.
        let trainer=PassiveLearner(store:nil)
        Run(data,learner:trainer,calibration:cal).feed(data.train)
        let snapshot=trainer.file
        guard let model=MovementLearning.solve(snapshot.active?.movement?.stats,calibration:cal) else {print("FAIL: untrained after 45 min");exit(1)}
        check(model.betaU>0.05 && abs(model.betaU)<=1.5 && abs(model.betaV)<=1.0,"bounded coupling \(model)")
        func trained()->Run {
            let l=PassiveLearner(store:nil);let r=Run(data,learner:nil,calibration:cal)
            _=l;r.engine.movement=model;return r
        }
        // Untrained: identical scores to the existing engine.
        do {
            let fresh=PassiveLearner(store:nil);let a=Run(data,learner:fresh,calibration:cal),b=Run(data,learner:nil,calibration:cal)
            check(fresh.movement==nil,"fresh learner untrained")
            var same=true
            for row in data.heldout.prefix(900) {a.t+=a.dt;b.t+=b.dt
                if a.engine.update(pose(row),at:a.t).score != b.engine.update(pose(row),at:b.t).score {same=false}}
            check(same,"untrained fallback is bit-identical")
        }
        // Held-out fixture: superseded v1 oracle (trained warnings < 60%). Its
        // warnings are slow held excursions, indistinguishable from a slouch with
        // head tilt (review M1), so warning state is never corrected.
        let baseHeld=Run(data,learner:nil,calibration:cal).feed(data.heldout),heldTrained=trained().feed(data.heldout)
        let bw=baseHeld.filter{$0>0}.count,tw=heldTrained.filter{$0>0}.count
        check(bw>20 && heldTrained==baseHeld,"held-out warning states are the uncorrected path \(bw) -> \(tw)")
        print("held-out warning frames: baseline \(bw), trained \(tw)")
        counterexamples(data)
        // True drops: same onset frames; red/alert frames unchanged.
        var slouchOut:[String:[Int]]=[:]
        for (name,rows) in data.slouch.sorted(by:{$0.key<$1.key}) {
            let b=Run(data,learner:nil,calibration:cal).feed(rows),t=trained().feed(rows)
            slouchOut[name]=t
            for level in 1...3 where first(b,level) != nil {
                check(first(t,level) != nil && first(t,level)! <= first(b,level)!,"\(name) level \(level) not later")
                if level>=2 {check(first(t,level)==first(b,level),"\(name) level \(level) same frame")}
            }
            check(zip(b,t).allSatisfy{$0<2 || $0==$1},"\(name) red frames stay red")
            print("\(name) onsets baseline \((1...3).map{first(b,$0) ?? -1}) trained \((1...3).map{first(t,$0) ?? -1})")
        }
        // Bounded, red-preserving, out-of-distribution fallback.
        for row in data.heldout.prefix(600)+data.slouch["red_nod"]! {
            let live=landmarks(row);let r=cal.deviation(live)!,a=model.adjust(r,live:live,yellow:data.yellow,red:data.red)
            check(abs(r-a)<=MovementLearning.cap+1e-12 && (a>=data.red)==(r>=data.red),"bounded")
        }
        for row in data.extreme {let live=landmarks(row);let r=cal.deviation(live)!
            check(model.adjust(r,live:live,yellow:data.yellow,red:data.red)==r,"extreme falls back")}
        // Persistent low sitting teaches nothing; levels and calibration never move.
        do {
            let l=PassiveLearner(store:nil);let r=Run(data,learner:l,calibration:cal);r.feed(data.persistent)
            check(MovementLearning.solve(l.file.active?.movement?.stats,calibration:cal)==nil,"persistent slouch untrained")
            let t=trained();t.feed(Array(repeating:data.slouch["deep"]!,count:4).flatMap{$0})
            check(t.engine.baseline?.landmarkHeight==cal && t.engine.yellowThreshold==data.yellow && t.engine.redThreshold==data.red && t.engine.delay==data.delay,"no drift")
        }
        // Loss/reacquisition freezes learning.
        do {
            let l=PassiveLearner(store:nil);let r=Run(data,learner:l,calibration:cal);r.feed(Array(data.train.prefix(600)))
            let before=l.file.active!.movement!.stats[0];r.feed(Array(data.train[600..<900]),lostEvery:2)
            check(l.file.active!.movement!.stats[0]<=before,"lost frames never learn")
        }
        // Calibration/camera isolation: another calibration never uses this model.
        do {
            var other=cal;other.landmarks.eyesY=0.38;other.referenceLineY=0.54
            let e=PostureEngine();var b=PoseFeatures([0,0,0,0.2,0.5,0.5]);b.landmarkHeight=other
            _=e.restoreValidated(baseline:b,yellow:data.yellow,red:data.red,delay:data.delay);e.movement=model
            let e2=PostureEngine();_=e2.restoreValidated(baseline:b,yellow:data.yellow,red:data.red,delay:data.delay)
            var same=true;var t=0.0
            for row in data.heldout.prefix(600) {t+=1/3;if e.update(pose(row),at:t).score != e2.update(pose(row),at:t).score {same=false}}
            check(same,"foreign calibration model ignored")
            let l=PassiveLearner(store:nil);l.attach(compat:SHA256Hex.digest(Data("other".utf8)),calibration:other,yellow:data.yellow,wall:2e9)
            check(l.movement==nil,"new camera/calibration starts untrained")
        }
        // Persistence: coalesced writes, versioned, corrupt movement dropped alone.
        do {
            let dir=URL(fileURLWithPath:ProcessInfo.processInfo.environment["TMPDIR"] ?? NSTemporaryDirectory()).appendingPathComponent("zone-movement-\(UUID().uuidString)")
            let url=dir.appendingPathComponent("learning.json")
            let store=PassiveLearningStore(url:url);let l=PassiveLearner(store:store)
            let r=Run(data,learner:l,calibration:cal);let w0=store.writes;r.feed(data.train);l.endSession();store.drain()
            let writes=store.writes-w0
            check(Double(writes)<=Double(data.train.count)/data.rate/30+3,"coalesced writes \(writes)")
            let reloadStore=PassiveLearningStore(url:url);let reloaded=PassiveLearner(store:reloadStore)
            reloaded.attach(compat:SHA256Hex.digest(Data("synthetic-cam".utf8)),calibration:cal,yellow:data.yellow,wall:2_000_000_000+r.t)
            check(reloaded.movement != nil && reloaded.file.active?.movement?.version==1,"reload trained")
            reloaded.endSession();reloadStore.drain()   // quiesce its checkpoint before corrupting the file
            let json=try! JSONSerialization.jsonObject(with:Data(contentsOf:url)) as! [String:Any]
            for bad:Any in [["version":2,"stats":Array(repeating:0.5,count:9)],["version":1,"stats":[1.0,2.0]],["version":1,"stats":Array(repeating:-1.0,count:9)],
                         ["stats":["a":1]],["version":"1"],"x",[1,2,3]] {
                var broken=json;var active=broken["active"] as! [String:Any];active["movement"]=bad;broken["active"]=active
                try! JSONSerialization.data(withJSONObject:broken).write(to:url)
                let againStore=PassiveLearningStore(url:url);let again=PassiveLearner(store:againStore);againStore.drain()
                check(again.file.active != nil && again.file.active?.movement==nil,"corrupt movement dropped, timing kept")
            }
            try? FileManager.default.removeItem(at:dir)
        }
        if let out=ProcessInfo.processInfo.environment["ZONE_MOVEMENT_PARITY_OUT"] {
            let result:[String:Any]=["beta_u":model.betaU,"beta_v":model.betaV,"mean_u":model.meanU,"mean_v":model.meanV,
                                     "heldout":heldTrained,"slouch":slouchOut]
            try! JSONSerialization.data(withJSONObject:result).write(to:URL(fileURLWithPath:out))
        }
        print(failures==0 ? "movement learning checks passed":"\(failures) movement learning failures")
        exit(failures==0 ? 0:1)
    }
}
