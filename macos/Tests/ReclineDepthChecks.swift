import Foundation

/// Synthetic pinhole faces only: no camera, video or personal measurements.
@main struct ReclineDepthChecks {
    static func main() {
        var checks=0
        func check(_ condition:Bool,_ name:String){precondition(condition,"FAIL: \(name)");checks+=1;print("PASS: \(name)")}
        // Eyes, nose tip (2 cm nearer) and chin of a rigid head; f is focal/image height.
        func face(back:Double=0,down:Double=0,eyesAbove:Double=0.10,depth:Double=0.6)->FaceHeightLandmarks {
            func y(_ h:Double,_ z:Double)->Double {0.5-1.21*(eyesAbove-down+h)/(depth+back-z)}
            return FaceHeightLandmarks(eyesY:y(0,0),noseY:y(-0.05,0.02),chinY:y(-0.12,0))
        }
        func uncorrected(_ c:LandmarkHeightCalibration,_ l:FaceHeightLandmarks)->Double {
            let position=(l.noseY-c.referenceLineY)/(l.noseY-l.eyesY)
            let neutral=(c.landmarks.noseY-c.referenceLineY)/(c.landmarks.noseY-c.landmarks.eyesY)
            return max(0,position<0 ? 0.45*max(0,(position-neutral)/(-neutral)):0.45+position*0.40)
        }
        let base=LandmarkHeightCalibration.capture(face())!
        check(base.deviation(face())!<0.000001 && base.depthScale(face())==1,"Calibrated pose is unchanged")

        // Rigid depth: leaning back 15-30 cm previously read as sinking.
        for back in [0.15,0.25,0.30] {
            let reclined=face(back:back)
            check(uncorrected(base,reclined)>0.12,"Fixture reproduces the depth-only drift at \(back) m")
            check(base.deviation(reclined)!<0.06,"Depth-only recline \(back) m stays near the chosen height")
        }
        check(base.deviation(face(back:-0.15))!<0.06,"Leaning in at the same height stays green")
        // A camera above the eyes: leaning back used to read taller and hide a real drop.
        let high=LandmarkHeightCalibration.capture(face(eyesAbove:-0.06))!
        let hiddenDrop=face(back:0.25,down:0.045,eyesAbove:-0.06)
        check(uncorrected(high,hiddenDrop)<PostureEngine.defaultYellow && high.deviation(hiddenDrop)!>=PostureEngine.defaultYellow,
              "Reclined real drop below a high camera is no longer masked")

        // True vertical slouch at fixed depth keeps the exact prior result.
        for down in [0.02,0.04,0.07] {
            let slouch=face(down:down)
            check(abs(base.deviation(slouch)!-uncorrected(base,slouch))<0.02,"Vertical slouch \(down) m is unchanged")
        }
        check(base.deviation(face(down:0.07))!>=PostureEngine.defaultRed-0.02,"Deep vertical slouch still reaches red")
        // Combined slouch + depth is measured as the same drop at the calibrated distance.
        for (back,down) in [(0.15,0.04),(0.25,0.07),(-0.08,0.05)] {
            let combined=base.deviation(face(back:back,down:down))!,still=base.deviation(face(down:down))!
            check(abs(combined-still)<0.07 && combined>=PostureEngine.defaultYellow,"Slouch \(down) m while moving \(back) m stays yellow/red")
        }

        // Non-rigid proportion changes are not treated as distance.
        let p=face()
        let nod=FaceHeightLandmarks(eyesY:p.eyesY,noseY:p.noseY+0.012,chinY:p.chinY-0.012)
        let jaw=FaceHeightLandmarks(eyesY:p.eyesY,noseY:p.noseY,chinY:p.chinY+0.03)
        let crush=FaceHeightLandmarks(eyesY:base.referenceLineY,noseY:base.referenceLineY+0.03,chinY:base.referenceLineY+0.04)
        check(base.depthScale(nod)==1 && base.depthScale(jaw)==1 && base.depthScale(crush)==1,"Nod, jaw and distorted faces get no depth rescale")
        check(abs(base.depthScale(face(back:0.6))-1.5)<0.000001,"Extreme distance correction is bounded")

        // Engine response: reclining alone stays inside; slouch while reclined alerts on the usual delay;
        // sitting up clears on the first valid frame.
        func pose(_ l:FaceHeightLandmarks)->PoseFeatures {var v=PoseFeatures([0,0.4,0,0.3,0.5,l.noseY]);v.heightLandmarks=l;return v}
        let engine=PostureEngine();engine.calibrate()
        for i in 0...32 {_=engine.update(pose(face()),at:Double(i)/10)}
        engine.yellowThreshold=0.45;engine.redThreshold=0.85;engine.delay=2
        var states:[String]=[]
        for i in 0...50 {states.append(engine.update(pose(face(back:0.25*min(1,Double(i)/20))),at:4+Double(i)/10).state)}
        check(states.allSatisfy{$0=="inside"},"Gradual recline alone never warns")
        var last=ZoneResult(state:"")
        for i in 0...25 {last=engine.update(pose(face(back:0.25,down:0.09)),at:9.2+Double(i)/10)}
        check(last.alert,"Slouch while reclined reaches the red reminder after the delay")
        check(engine.update(pose(face(back:0.25)),at:11.8).state=="inside","Sitting up while reclined clears to green immediately")
        print("PASS: \(checks) recline depth checks")
    }
}
