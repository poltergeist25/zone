import Foundation

// Synthetic files only. No installed profile, camera or network access.
@main struct LocalTimeZoneChecks {
    static var checks=0
    static func check(_ condition:@autoclosure ()->Bool,_ name:String) {
        guard condition() else {fatalError("FAIL: \(name)")};checks += 1;print("PASS: \(name)")
    }
    static func near(_ a:Double,_ b:Double)->Bool {abs(a-b)<0.0001}
    static func utc(_ text:String)->Date {ISO8601DateFormatter().date(from:text)!}
    static func main() throws {
        let root=FileManager.default.temporaryDirectory.appendingPathComponent("zone-local-time-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at:root,withIntermediateDirectories:true)
        defer {try? FileManager.default.removeItem(at:root)}
        func clock(_ zone:String)->DailyProgressClock {DailyProgressClock(timeZoneProvider:{TimeZone(identifier:zone)!})}
        func store(_ name:String,_ zone:String,_ now:Date)->ProgressStore {
            ProgressStore(url:root.appendingPathComponent(name),now:{now},clock:clock(zone))
        }
        func record(_ store:ProgressStore,_ start:Date,_ duration:Double=1) {
            store.record(score:0.2,yellow:0.6,red:1,at:start,eligible:true)
            store.record(score:0.2,yellow:0.6,red:1,at:start.addingTimeInterval(duration),eligible:true)
        }
        for (zone,date,hour) in [("Asia/Tokyo","2026-01-02",3),("Asia/Kolkata","2026-01-01",23),("Asia/Kathmandu","2026-01-02",0),("America/Los_Angeles","2026-01-01",10)] {
            let instant=utc("2026-01-01T18:20:00Z")
            let progress=store(zone.replacingOccurrences(of:"/",with:"_")+".json",zone,instant)
            record(progress,instant)
            check(progress.today.dateID==date && near(progress.today.hours[hour].greenSeconds,1),"\(zone): local date and hour")
        }
        let kathmandu=store("quarter-hour.json","Asia/Kathmandu",utc("2026-01-02T00:00:00Z"))
        record(kathmandu,utc("2026-01-01T18:14:59Z"),1.5)
        check(near(kathmandu.day(id:"2026-01-01")!.hours[23].greenSeconds,1) && near(kathmandu.day(id:"2026-01-02")!.hours[0].greenSeconds,0.5),"Quarter-hour zone splits local midnight correctly")
        for (name,zone,transition,beforeHour,afterHour) in [
            ("spring","America/New_York","2026-03-08T07:00:00Z",1,3),
            ("fall","America/New_York","2026-11-01T06:00:00Z",1,1),
            ("half-spring","Australia/Lord_Howe","2026-10-03T15:30:00Z",1,2),
            ("half-fall","Australia/Lord_Howe","2026-04-04T15:00:00Z",1,1)] {
            let at=utc(transition)
            let progress=store(name+".json",zone,at.addingTimeInterval(-1))
            record(progress,at.addingTimeInterval(-0.5),1)
            let day=progress.day(for:at)
            check(near(day.trackedSeconds,1),"\(name): transition conserves real elapsed time")
            check(near(day.hours[beforeHour].greenSeconds,beforeHour==afterHour ? 1:0.5) && near(day.hours[afterHour].greenSeconds,beforeHour==afterHour ? 1:0.5),"\(name): correct local buckets")
            progress.flush()
            check(store(name+".json",zone,at).days==progress.days,"\(name): restart retains totals")
        }
        var legacyDay=DayProgress(dateID:"2026-01-01")
        legacyDay.add(120,.yellow,hour:15)
        let legacyURL=root.appendingPathComponent("legacy.json")
        try JSONEncoder().encode(DailyProgressFile(version:1,timeZone:"America/New_York",days:[legacyDay])).write(to:legacyURL)
        let migrated=store("legacy.json","Asia/Tokyo",utc("2026-01-02T00:00:00Z"))
        check(migrated.errorMessage==nil && near(migrated.day(id:"2026-01-01")!.yellowSeconds,120),"Legacy local profile migrates without losing totals")
        check(migrated.day(id:"2026-01-01")!.timeZones==["America/New_York"] && migrated.today.trackedSeconds==0,"Legacy buckets retain original date and zone; new date starts empty")
        migrated.flush()
        let decoded=try JSONDecoder().decode(DailyProgressFile.self,from:Data(contentsOf:legacyURL))
        check(decoded.version==2 && decoded.timeZone=="local-at-capture","Migrated file explicitly records capture-time policy")
        let restarted=store("legacy.json","Asia/Tokyo",utc("2026-01-02T00:00:00Z"))
        check(restarted.days==migrated.days,"Migration survives restart without duplication")

        var currentZone=TimeZone(identifier:"America/New_York")!
        var discoveryCount=0
        let changing=DailyProgressClock(timeZoneProvider:{discoveryCount += 1;return currentZone})
        let start=utc("2026-01-01T16:00:00Z")
        let traveler=ProgressStore(url:root.appendingPathComponent("travel.json"),now:{start},clock:changing)
        record(traveler,start)
        let discoveryBaseline=discoveryCount
        for i in 2...59 {traveler.record(score:0.2,yellow:0.6,red:1,at:start.addingTimeInterval(Double(i)),eligible:true)}
        check(discoveryCount==discoveryBaseline,"Per-frame calls do not rediscover the system zone")
        currentZone=TimeZone(identifier:"Asia/Tokyo")!
        traveler.record(score:0.2,yellow:0.6,red:1,at:start.addingTimeInterval(60),eligible:true)
        traveler.record(score:0.2,yellow:0.6,red:1,at:start.addingTimeInterval(61),eligible:true)
        check(near(traveler.day(id:"2026-01-01")!.greenSeconds,59) && near(traveler.day(id:"2026-01-02")!.greenSeconds,1),"Live zone change breaks the interval and uses the new local date")
        check(discoveryCount==discoveryBaseline+1,"Zone discovery refreshes once after one minute")

        let userA=store("user-a/daily-progress.json","Europe/Vilnius",start)
        record(userA,start);userA.flush()
        let userB=store("user-b/daily-progress.json","Europe/Vilnius",start)
        check(userB.days.isEmpty && userB.today.trackedSeconds==0 && !FileManager.default.fileExists(atPath:userB.url.path),"Fresh user starts empty even after another user records history")
        check(near(store("user-a/daily-progress.json","Europe/Vilnius",start).today.trackedSeconds,1),"Existing user retains only their own profile")

        let compat=String(repeating:"a",count:64),wall=start.timeIntervalSince1970
        var learned=PassiveRecord(epochID:UUID().uuidString,compat:compat,createdWall:wall,decayWall:wall)
        learned.hourEligible[15]=300;learned.hourAlerts[15]=3;learned.trustedSeconds=600
        learned.qualifiedSessions=5;learned.qualifiedDays=3;learned.lastQualifiedDay="2026-01-01"
        learned.movement=MovementStats()
        let learningURL=root.appendingPathComponent("learning.json")
        try JSONEncoder().encode(PassiveFile(active:learned)).write(to:learningURL)
        let learningStore=PassiveLearningStore(url:learningURL)
        let learner=PassiveLearner(store:learningStore)
        learner.attach(compat:compat,calibration:nil,yellow:0.6,wall:wall)
        learner.setHourTimeZone("Asia/Tokyo")
        check(learner.active!.hourEligible.reduce(0,+)==0 && learner.active!.hourAlerts.reduce(0,+)==0,"Legacy learning hours are not misrepresented as Tokyo hours")
        check(learner.active!.movement==learned.movement && learner.active!.trustedSeconds==600 && learner.active!.qualifiedSessions==5 && learner.active!.qualifiedDays==3,"Movement learning and non-hour evidence survive a zone change")
        learner.endSession()
        let reread=PassiveLearner(store:PassiveLearningStore(url:learningURL))
        check(reread.active?.hourTimeZone=="Asia/Tokyo","Learning zone survives restart")
        check(PassiveLearner(store:PassiveLearningStore(url:root.appendingPathComponent("new-user/learning.json"))).active==nil,"Fresh user has no trained learning profile")
        print("\(checks) local timezone and fresh-profile checks passed")
    }
}
