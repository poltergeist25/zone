import Foundation

// Synthetic-only checks for the passive learning sidecar. Uses temporary directories;
// never the user's Application Support data. Usage: passive-learning-checks <traces.json>
@main
enum PassiveLearningChecks {
    static var passed=0
    static func check(_ ok:Bool,_ name:String) {
        if ok {passed += 1;print("PASS: \(name)")} else {print("FAIL: \(name)");exit(1)}
    }
    static func close(_ a:Double,_ b:Double)->Bool {abs(a-b)<=1e-9*max(1,abs(a),abs(b))}
    static let cal=LandmarkHeightCalibration.capture(FaceHeightLandmarks(eyesY:0.40,noseY:0.50,chinY:0.62))!
    static func temp()->URL {
        let root=ProcessInfo.processInfo.environment["TMPDIR"].map{URL(fileURLWithPath:$0)} ?? FileManager.default.temporaryDirectory
        let url=root.appendingPathComponent("zone-learning-\(UUID().uuidString)")
        try! FileManager.default.createDirectory(at:url,withIntermediateDirectories:true);return url
    }
    static func sample(_ mono:Double,_ category:PassiveCategory = .eligible,band:Int=0,fresh:Bool=true,wall:Double?=nil)->PassiveSample {
        PassiveSample(mono:mono,wall:wall ?? 1.8e9+mono,hour:10,dayID:"2027-01-01",category:category,band:band,singleFaceFresh:fresh,
                      landmarks:FaceHeightLandmarks(eyesY:0.40,noseY:0.50,chinY:0.62),deviation:0.05)
    }

    static func main() {
        let compatA=String(repeating:"a",count:64),compatB=String(repeating:"b",count:64)
        // Shared Swift/Python fixture parity.
        let path=CommandLine.arguments.dropFirst().first ?? "../tests/passive-learning-traces.json"
        let fixture=try! JSONSerialization.jsonObject(with:Data(contentsOf:URL(fileURLWithPath:path))) as! [String:Any]
        let c=fixture["calibration"] as! [Double]
        let calibration=LandmarkHeightCalibration.capture(FaceHeightLandmarks(eyesY:c[0],noseY:c[1],chinY:c[2]))
        let parity=PassiveLearner(store:nil)
        parity.attach(compat:fixture["compat"] as! String,calibration:calibration,yellow:fixture["yellow"] as! Double,wall:fixture["attachWall"] as! Double)
        for op in fixture["ops"] as! [[String:Any]] {
            switch op["op"] as! String {
            case "interrupt":parity.interrupt()
            case "end":parity.endSession()
            default:
                let lm=(op["landmarks"] as? [Double]).map{FaceHeightLandmarks(eyesY:$0[0],noseY:$0[1],chinY:$0[2])}
                let names=["eligible","noFace","bottom","side","ambiguous","stale","unknown"]
                parity.observe(PassiveSample(mono:op["mono"] as! Double,wall:op["wall"] as! Double,hour:op["hour"] as! Int,dayID:op["day"] as! String,
                    category:PassiveCategory(rawValue:names.firstIndex(of:op["category"] as! String)!)!,band:op["band"] as! Int,
                    singleFaceFresh:op["fresh"] as! Bool,landmarks:lm,deviation:op["deviation"] as? Double))
            }
        }
        let expected=fixture["expected"] as! [String:Any]
        let encoded=try! JSONSerialization.jsonObject(with:JSONEncoder().encode(parity.active!)) as! [String:Any]
        var mismatches:[String]=[]
        for (key,value) in expected {
            if let list=value as? [Double],let mine=encoded[key] as? [Double] {
                if list.count != mine.count || !zip(list,mine).allSatisfy({close($0,$1)}) {mismatches.append(key)}
            } else if let number=value as? Double,let mine=encoded[key] as? Double {
                if !close(number,mine) {mismatches.append(key)}
            } else if let text=value as? String {if encoded[key] as? String != text {mismatches.append(key)}}
            else {mismatches.append(key)}
        }
        check(mismatches.isEmpty,"Swift aggregates match the Python fixture within 1e-9 (\(mismatches))")
        check(PassiveLearningStore.encode(parity.file)!.count<=PassiveLearningStore.maxBytes,"Profile stays within 16 KB")

        // Epochs: identical values still start a new random epoch; undo restores it exactly.
        let dir=temp();defer {try? FileManager.default.removeItem(at:dir)}
        let store=PassiveLearningStore(url:dir.appendingPathComponent("learning.json"))
        let learner=PassiveLearner(store:store)
        learner.attach(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9)
        for i in 0..<60 {learner.observe(sample(Double(i)/3))}
        let first=learner.active!
        check(first.trustedSeconds>0,"Trusted geometry is learned from a settled single face")
        learner.beginNewEpoch(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9+30)
        check(learner.active!.epochID != first.epochID && learner.active!.trustedSeconds==0,"Reset with identical values starts a fresh cold epoch")
        learner.attach(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9+40)
        check(learner.active!.trustedSeconds==0,"Restart does not revive the reset-superseded epoch")
        learner.undoReset(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9+50)
        check(learner.active!.epochID==first.epochID && learner.active!.trustedSeconds<=first.trustedSeconds && learner.active!.trustedSeconds>first.trustedSeconds*0.999,"Undo restores the exact previous epoch (decayed only by elapsed time)")
        learner.undoReset(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9+60)
        check(learner.active!.epochID != first.epochID && learner.active!.trustedSeconds==0,"Undo without a kept epoch starts cold")
        // Camera switch: another compat starts fresh; switching back restores a non-superseded record.
        learner.attach(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9+70)
        for i in 0..<60 {learner.observe(sample(100+Double(i)/3))}
        let cameraA=learner.active!.epochID
        learner.attach(compat:compatB,calibration:cal,yellow:0.45,wall:1.8e9+80)
        check(learner.active!.epochID != cameraA,"A different camera/calibration starts its own epoch")
        learner.attach(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9+90)
        check(learner.active!.epochID==cameraA,"Switching back restores that camera's unreset epoch")
        // Expiry.
        learner.attach(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9+61*86400)
        check(learner.active!.epochID != cameraA,"Sixty days without trusted data expire the epoch")
        learner.endSession();store.drain()
        let reloaded=PassiveLearner(store:PassiveLearningStore(url:store.url))
        check(reloaded.active?.epochID==learner.active?.epochID,"Checkpoint round-trips through atomic persistence")

        // Multi-face, stale face count and gaps never become trusted time; unknown stays separate.
        let quiet=PassiveLearner(store:nil);quiet.attach(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9)
        for i in 0..<60 {quiet.observe(sample(Double(i)/3,fresh:false))}
        for i in 0..<30 {quiet.observe(sample(20+Double(i)/3,.ambiguous))}
        quiet.observe(sample(60));quiet.observe(sample(70))
        let q=quiet.active!
        check(q.trustedSeconds==0 && q.noiseNose[0]==0,"Stale or ambiguous face evidence freezes geometry learning")
        check(q.observed[PassiveCategory.ambiguous.rawValue]>9 && q.observed[PassiveCategory.unknown.rawValue]>=10,"Ambiguous and gap time are observed, not eligible")
        check(q.observed[PassiveCategory.eligible.rawValue]<20.1,"No-face/unknown time is never added to eligible time")
        // Recovery after ambiguity resumes automatically after settling.
        for i in 0..<30 {quiet.observe(sample(80+Double(i)/3))}
        check(quiet.active!.trustedSeconds>0,"Learning resumes automatically after ambiguity clears")

        // Decay is independent of checkpoint frequency.
        func run(_ store:PassiveLearningStore?)->PassiveRecord {
            let l=PassiveLearner(store:store);l.attach(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9)
            for i in 0..<900 {l.observe(sample(Double(i)/3))}
            return l.active!
        }
        let d2=temp();defer {try? FileManager.default.removeItem(at:d2)}
        var a=run(nil),b=run(PassiveLearningStore(url:d2.appendingPathComponent("learning.json")))
        b.epochID=a.epochID
        check(close(a.observed[0],b.observed[0]) && close(a.hourEligible[10],b.hourEligible[10]) && close(a.trustedSeconds,b.trustedSeconds),"Aggregates do not depend on checkpoint writes")
        a=run(nil)
        // Backwards clock: rejected, not negative time.
        let clock=PassiveLearner(store:nil);clock.attach(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9)
        clock.observe(sample(10));clock.observe(sample(5));clock.observe(sample(5.33))
        check(clock.active!.observed.allSatisfy{$0>=0} && clock.active!.observed.reduce(0,+)<0.34,"Monotonic violation is rejected")

        // Stale queued writes never overwrite a newer snapshot.
        let d3=temp();defer {try? FileManager.default.removeItem(at:d3)}
        let raceStore=PassiveLearningStore(url:d3.appendingPathComponent("learning.json"))
        var oldFile=PassiveFile();oldFile.active=PassiveRecord(epochID:UUID().uuidString,compat:compatA,createdWall:1,decayWall:1)
        var newFile=PassiveFile();newFile.active=PassiveRecord(epochID:UUID().uuidString,compat:compatB,createdWall:2,decayWall:2)
        raceStore.save(oldFile);raceStore.save(newFile,synchronously:true);raceStore.drain()
        check(raceStore.load().active?.compat==compatB,"Old-epoch snapshot cannot overwrite a newer write")
        // Worst-case active+previous: every Double at its longest JSON spelling stays under 16 KB.
        func widest(_ compat:String)->PassiveRecord {
            var r=PassiveRecord(epochID:UUID().uuidString,compat:compat,createdWall:1.2345678901234567e+300,decayWall:1.2345678901234567e+300)
            let v=1.2345678901234567e-300
            r.lastTrustedWall=v;r.observed=r.observed.map{_ in v};r.trustedSeconds=v
            r.noiseEyes=[v,v];r.noiseNose=[v,v];r.noiseChin=[v,v];r.logA=[v,-v,v];r.logB=[v,-v,v]
            r.yellowStarts=v;r.redStarts=v;r.alerts=v;r.endedByLoss=v;r.alertOutcomes=v;r.greenWithin30s=v
            r.redDurationHist=r.redDurationHist.map{_ in v};r.greenReturnHist=r.greenReturnHist.map{_ in v}
            r.hourEligible=r.hourEligible.map{_ in v};r.hourAlerts=r.hourAlerts.map{_ in v}
            r.qualifiedSessions=v;r.qualifiedDays=v;r.lastQualifiedDay="2027-12-31";r.supersededByReset=true
            return r
        }
        var widestFile=PassiveFile();widestFile.active=widest(compatA);widestFile.previous=widest(compatB)
        check(widestFile.active!.valid && PassiveLearningStore.encode(widestFile)!.count<=PassiveLearningStore.maxBytes,
              "Worst-case active+previous profile stays within 16 KB (\(PassiveLearningStore.encode(widestFile)!.count) bytes)")
        // Coalescing: a burst of queued snapshots writes far fewer times, ending at the newest.
        let d4=temp();defer {try? FileManager.default.removeItem(at:d4)}
        let burst=PassiveLearningStore(url:d4.appendingPathComponent("learning.json"))
        for i in 0..<50 {var f=PassiveFile();f.active=PassiveRecord(epochID:UUID().uuidString,compat:i==49 ? compatB:compatA,createdWall:1,decayWall:1);burst.save(f)}
        burst.drain()
        check(burst.load().active?.compat==compatB && burst.writes>=1 && burst.writes<50,"Queued writes coalesce to the newest snapshot (\(burst.writes) writes)")

        // Corruption: one bounded quarantine slot, silent cold start.
        try! Data("{not json".utf8).write(to:raceStore.url)
        _=raceStore.load()
        try! Data("[1,2]".utf8).write(to:raceStore.url)
        check(raceStore.load().active==nil,"Corrupt file falls back silently")
        let files=try! FileManager.default.contentsOfDirectory(atPath:d3.path).filter{$0.contains("unreadable")}
        check(files.count==1,"Corrupt files never accumulate")

        // Evidence minimums: no candidate or insight from one long correlated sitting.
        let one=PassiveLearner(store:nil);one.attach(compat:compatA,calibration:cal,yellow:0.45,wall:1.8e9)
        for i in 0..<(3*3600*5) {one.observe(sample(Double(i)/3))}
        check(one.candidateReliability(atWall:1.8e9+5*3600)==nil,"One session cannot qualify candidate weights")
        if case .insufficientEvidence = one.insight() {check(true,"One session cannot produce an insight")} else {check(false,"One session cannot produce an insight")}

        // Candidate is disabled; engine decisions with nil reliability are baseline.
        check(PostureEngine.candidateQualified == false,"Unqualified candidate never reaches decisions")
        let live=FaceHeightLandmarks(eyesY:0.43,noseY:0.535,chinY:0.66)
        check(cal.deviation(live)==cal.deviation(live,reliability:nil),"Nil reliability is the exact baseline deviation")
        let bounded=cal.deviation(live,reliability:DepthReliability(chinWeight:0.5,influence:0.9))
        check(bounded==cal.deviation(live),"Out-of-bounds influence is rejected")
        print("\(passed) checks passed")
    }
}
