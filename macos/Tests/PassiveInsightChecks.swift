import AppKit
import SwiftUI

// Automatic Progress reminder-pattern summary: gating, hide/show, 51-locale text and live
// language switching on the real ProgressViewPanel. Synthetic aggregates only.
// Usage: passive-insight-checks <Resources dir> [render output dir]
@main
enum PassiveInsightChecks {
    static var passed=0
    static func check(_ ok:Bool,_ name:String) {
        if ok {passed += 1;print("PASS: \(name)")} else {print("FAIL: \(name)");exit(1)}
    }
    static func record(sessions:Double=6,days:Double=4,alerts:[Int:Double]=[:],eligible:[Double]?=nil,untracked:Double=600)->PassiveRecord {
        var r=PassiveRecord(epochID:UUID().uuidString,compat:String(repeating:"a",count:64),createdWall:1.8e9,decayWall:1.8e9)
        r.hourEligible=eligible ?? (0..<24).map{(9..<15).contains($0) ? 3600:0}
        for (h,a) in alerts {r.hourAlerts[h]=a}
        r.observed[0]=r.hourEligible.reduce(0,+);r.observed[PassiveCategory.noFace.rawValue]=untracked
        r.qualifiedSessions=sessions;r.qualifiedDays=days
        return r
    }
    static let peaked:[Int:Double]=[9:1,10:1,11:1,12:6,13:1,14:1]

    static func main() {
        _=NSApplication.shared
        let resources=URL(fileURLWithPath:CommandLine.arguments.dropFirst().first ?? "Resources")
        let output=CommandLine.arguments.count>2 ? URL(fileURLWithPath:CommandLine.arguments[2]):nil

        let shown=PassivePattern.make(record(alerts:peaked))
        check(shown?.hour==12 && shown?.trackedSeconds==6*3600 && abs((shown?.untrackedFraction ?? 0)-600/(6*3600+600))<1e-12,"Clear hour shows with eligible tracking and untracked share")
        check(PassivePattern.make(record())==nil,"No reminders: hidden")
        check(PassivePattern.make(record(sessions:4.9,alerts:peaked))==nil && PassivePattern.make(record(days:2.9,alerts:peaked))==nil,"Fewer than 5 sessions or 3 days: hidden")
        check(PassivePattern.make(record(alerts:[9:2,10:2,11:2,12:2,13:2,14:2]))==nil,"Equal hourly rates: hidden")
        check(PassivePattern.make(record(alerts:[9:1,10:1,11:1,12:1.4,13:1,14:1]))==nil,"Rate gap under 0.5 reminders per eligible hour: hidden")
        var short=(0..<24).map{(9..<14).contains($0) ? 3600.0:0};short[14]=1800
        check(PassivePattern.make(record(alerts:[14:5],eligible:short))==nil,"Peak hour under one eligible hour: hidden")
        check(PassivePattern.make(record(alerts:[12:4],eligible:(0..<24).map{$0==12 ? 7200:0}))==nil,"No comparison hours: hidden")
        var gaps=record(alerts:peaked);gaps.observed[PassiveCategory.stale.rawValue]=1800;gaps.observed[PassiveCategory.unknown.rawValue]=1800
        check(abs(PassivePattern.make(gaps)!.untrackedFraction-4200/(6*3600+4200))<1e-12 && PassivePattern.make(gaps)!.trackedSeconds==6*3600,"Missing/unknown face time counts as untracked, never as tracked")
        check(PostureEngine.candidateQualified==false,"Candidate stays disabled")

        let learner=PassiveLearner(store:nil)
        check(learner.progressPattern()==nil,"Fresh learner: hidden")

        // Catalog: every approved locale translates both strings, no English fallback.
        let tags=(try! JSONSerialization.jsonObject(with:Data(contentsOf:resources.appendingPathComponent("Localizations.json"))) as! [String])
        check(tags.count==51,"51 approved locales")
        let keys=["More reminders around {0}.","{0} tracked · {1} of camera time untracked"]
        var missing:[String]=[]
        for tag in tags {
            let table=NSDictionary(contentsOf:resources.appendingPathComponent("\(tag).lproj/Localizable.strings")) as? [String:String] ?? [:]
            for key in keys {
                guard let value=table[key],value.contains("{0}"),key.contains("{1}") ? value.contains("{1}"):true,
                      tag=="en" || value != key else {missing.append("\(tag):\(key)");continue}
            }
        }
        check(missing.isEmpty,"Both strings translated in all 51 locales with placeholders (\(missing.prefix(3)))")

        // Real panel render with live language switching; hidden/visible per evidence.
        let bundle=Bundle(url:resources)!
        let root=ProcessInfo.processInfo.environment["TMPDIR"].map{URL(fileURLWithPath:$0)} ?? FileManager.default.temporaryDirectory
        let temp=root.appendingPathComponent("zone-insight-\(UUID().uuidString)")
        try! FileManager.default.createDirectory(at:temp,withIntermediateDirectories:true)
        defer {try? FileManager.default.removeItem(at:temp)}
        let store=ProgressStore(url:temp.appendingPathComponent("daily-progress.json"))
        let qualified=PassiveLearner(store:nil)
        qualified.attach(compat:String(repeating:"a",count:64),calibration:nil,yellow:0.45,wall:1.8e9)
        var file=qualified.file;var r=record(alerts:peaked);r.epochID=file.active!.epochID;file.active=r
        let injected=PassiveLearningStore(url:temp.appendingPathComponent("learning.json"))
        injected.save(file,synchronously:true)
        let loaded=PassiveLearner(store:injected)
        check(loaded.progressPattern()?.hour==12,"Persisted qualifying profile drives the panel")
        var rendered:[String]=[]
        func render(_ tag:String,_ width:CGFloat,_ learner:PassiveLearner?)->String {
            ZoneLocalization.apply(override:tag,bundle:bundle,preferences:[tag])
            let size=NSSize(width:width,height:575)
            let view=NSHostingView(rootView:ProgressViewPanel(store:store,learner:learner).preferredColorScheme(.light)
                .environment(\.layoutDirection,ZoneLocalization.isRightToLeft ? .rightToLeft:.leftToRight)
                .frame(width:size.width,height:size.height,alignment:.top).background(Color(red:0.965,green:0.955,blue:0.925)))
            let window=NSWindow(contentRect:NSRect(origin:.zero,size:size),styleMask:.borderless,backing:.buffered,defer:false)
            window.isReleasedWhenClosed=false;window.contentView=view;view.frame=NSRect(origin:.zero,size:size)
            RunLoop.main.run(until:Date().addingTimeInterval(0.15));view.layoutSubtreeIfNeeded()
            if let output {
                let image=view.bitmapImageRepForCachingDisplay(in:view.bounds)!
                view.cacheDisplay(in:view.bounds,to:image)
                let name="progress-pattern-\(tag)-\(Int(width))\(learner==nil ? "-hidden":"").png"
                try! image.representation(using:.png,properties:[:])!.write(to:output.appendingPathComponent(name));rendered.append(name)
            }
            window.close()
            guard let p=learner?.progressPattern() else{return ""}
            return L("More reminders around \(ProgressTimeline.hourLabel(p.hour)).")+"  "+L("\(ProgressTimeline.duration(p.trackedSeconds)) tracked · \(ProgressTimeline.percent(p.untrackedFraction)) of camera time untracked")
        }
        if let output {try! FileManager.default.createDirectory(at:output,withIntermediateDirectories:true)}
        let english=render("en",960,loaded)
        check(english=="More reminders around 12 PM.  6h tracked · 3% of camera time untracked","English summary text (\(english))")
        _=render("en",960,nil)
        for (tag,width) in [("en",560.0),("de",560.0),("ar",960.0),("he",560.0),("ja",960.0),("fil",560.0),("ur",560.0),("ta",560.0)] {
            let text=render(tag,width,loaded)
            if tag != "en" {check(!text.contains("More reminders") && !text.contains("{"),"Live switch to \(tag) localizes the summary (\(text))")}
        }
        var allLocales:[String]=[]
        for tag in tags {
            ZoneLocalization.apply(override:tag,bundle:bundle,preferences:[tag])
            let line=L("More reminders around \(ProgressTimeline.hourLabel(12)).")
            if line.contains("{") || (tag != "en" && line.hasPrefix("More reminders")) {allLocales.append(tag)}
        }
        check(allLocales.isEmpty,"Every locale formats the hour without fallback (\(allLocales))")
        ZoneLocalization.apply(override:"en",bundle:bundle,preferences:["en"])
        if let output {try! JSONSerialization.data(withJSONObject:rendered).write(to:output.appendingPathComponent("native-renders.json"))}
        print("\(passed) checks passed")
    }
}
