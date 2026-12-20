import SwiftUI

/// Deterministic logical-time checks for the live chart redraw schedule. No window,
/// camera or real clock: dates are synthetic, and schedules are iterated directly.
@main struct LiveScoreScheduleChecks {
    static func main() {
        setvbuf(stdout,nil,_IONBF,0)
        var checks=0
        func check(_ condition:Bool,_ name:String){precondition(condition,"FAIL: \(name)");checks+=1;print("PASS: \(name)")}
        func count<S:Sequence>(_ s:S,through end:Date)->(Int,Date?) where S.Element==Date {
            var n=0,last:Date?
            for date in s {if date>end {break};n+=1;last=date}
            return (n,last)
        }
        let t0=Date(timeIntervalSinceReferenceDate:800_000_000)
        let hours19=t0.addingTimeInterval(19*3600)
        // Ten minutes of 3 Hz tracking, then the camera stops (CameraModel calls interrupt()).
        let store=LiveScoreStore()
        var t=t0
        for i in 0..<1800 {store.record(deviation:Double(i%9)/10,yellow:0.45,red:0.85,at:t,eligible:true);t=t.addingTimeInterval(1.0/3)}
        store.interrupt(at:t)
        let stop=t

        // Mac89 schedule: unbounded 3 Hz redraws of an unchanged chart for the whole idle period.
        let old=count(PeriodicTimelineSchedule(from:stop,by:1.0/3).entries(from:stop,mode:.normal),through:hours19)
        let fixed=LiveScoreSchedule(points:store.points,interval:1.0/3)
        let new=count(fixed.entries(from:stop,mode:.normal),through:hours19)
        print("19 h camera-off redraws: periodic \(old.0), fixed \(new.0)")
        check(old.0>200_000,"Reproduces the unbounded idle redraw count")
        check(new.0<=908 && new.1==stop.addingTimeInterval(302),"Idle redraws end with one final frame after five minutes")
        check(Array(fixed.entries(from:stop.addingTimeInterval(3600),mode:.normal))==[stop.addingTimeInterval(3600)],"Wake after the window draws once and schedules nothing")
        check(count(fixed.entries(from:stop.addingTimeInterval(120),mode:.lowFrequency),through:hours19).0<=547,"Wake inside the window keeps scrolling only until it empties")
        check(Array(LiveScoreSchedule(points:[],interval:1.0/3).entries(from:t0,mode:.normal))==[t0],"An empty chart never ticks")

        // While data is visible the cadence is unchanged: 1/3 s, or 1 s with Reduce Motion.
        for interval in [1.0/3,1.0] {
            let live=Array(LiveScoreSchedule(points:store.points,interval:interval).entries(from:t0,mode:.normal).prefix(50))
            let periodic=Array(PeriodicTimelineSchedule(from:t0,by:interval).entries(from:t0,mode:.normal).prefix(50))
            check(zip(live,periodic).allSatisfy{abs($0.timeIntervalSince($1))<1e-6},"Visible-data cadence matches periodic \(interval) s")
        }

        // A missing face is a gap marker; the chart keeps scrolling the gap and recovery.
        let gap=LiveScoreStore()
        gap.record(deviation:0.1,yellow:0.45,red:0.85,at:t0,eligible:true)
        gap.record(deviation:nil,yellow:0.45,red:0.85,at:t0.addingTimeInterval(1),eligible:false)
        check(LiveScoreSchedule(points:gap.points,interval:1.0/3).until==t0.addingTimeInterval(303),"Missing-face gap keeps the chart live for five minutes")

        // 19 h continuous tracking: the timeline identity changes once per five minutes,
        // and a schedule created at an epoch start always reaches the next epoch, so
        // ticking never stops while readings arrive, even without schedule propagation.
        let tracking=LiveScoreStore()
        var epochs=0,previous:Int?,horizon:Date?
        t=t0
        while t<hours19 {
            tracking.record(deviation:0.2,yellow:0.45,red:0.85,at:t,eligible:true)
            let epoch=LiveScoreSchedule.epoch(tracking.points)
            if epoch != previous {
                if let horizon {precondition(horizon>=t,"FAIL: schedule ended before the next epoch")}
                horizon=LiveScoreSchedule(points:tracking.points,interval:1.0/3).until
                epochs+=1;previous=epoch
            }
            t=t.addingTimeInterval(1.0/3)
        }
        check(epochs<=19*12+1,"Timeline identity changes at most once per five minutes (\(epochs) in 19 h)")
        // Restart after the schedule ended always lands in a new epoch.
        let before=LiveScoreSchedule.epoch(store.points)
        store.record(deviation:0.1,yellow:0.45,red:0.85,at:stop.addingTimeInterval(303),eligible:true)
        check(LiveScoreSchedule.epoch(store.points) != before,"Tracking after an ended schedule rebuilds the timeline")
        print("PASS: \(checks) live score schedule checks")
    }
}
