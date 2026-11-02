import Foundation

@main struct PreferencesTests {
    static var checks=0
    static var fixtureWrites=false
    static func save(_ preferences:PosturePreferences,_ store:PreferencesStore)throws {
        guard fixtureWrites else{return try store.save(preferences)}
        guard preferences.valid else{throw PreferencesError.invalid}
        try JSONEncoder().encode(preferences).write(to:store.url)
    }
    static func check(_ condition:@autoclosure ()->Bool,_ name:String) {
        guard condition()else{fatalError("FAIL: \(name)")};checks += 1;print("PASS: \(name)")
    }
    static func main()throws {
        if CommandLine.arguments.count==3 && CommandLine.arguments[1]=="--read-saved" {
            let saved=try PreferencesStore(url:URL(fileURLWithPath:CommandLine.arguments[2])).load()
            guard let saved,let calibration=saved.calibration(for:"camera-A"),saved.selectedCameraID=="camera-A",saved.delay==3.5,calibration.baseline==[0,-0.6,0,0.4,0.5,0.5]else{exit(2)}
            print("Independent process restored saved geometry and settings");return
        }
        // Honor an explicit TMPDIR (sandboxed runs); Foundation may otherwise pick the per-user folder.
        let temporary=ProcessInfo.processInfo.environment["TMPDIR"].map{URL(fileURLWithPath:$0,isDirectory:true)} ?? FileManager.default.temporaryDirectory
        let directory=temporary.appendingPathComponent("posture-preferences-tests-\(UUID().uuidString)",isDirectory:true)
        defer{try? FileManager.default.removeItem(at:directory)}
        let url=directory.appendingPathComponent("preferences.json")
        let store=PreferencesStore(url:url)
        if CommandLine.arguments.contains("--language-only") {
            // Sandboxes that deny Foundation's atomic replacement can still verify the
            // language field with plain fixture writes; the full suite uses store.save.
            fixtureWrites=true
            try FileManager.default.createDirectory(at:directory,withIntermediateDirectories:true)
            var preferences=PosturePreferences();preferences.selectedCameraID="camera-A";preferences.delay=3.5
            try languageChecks(store:store,preferences:preferences,url:url)
            print("\(checks) language persistence checks passed");return
        }
        let missing=try store.load()
        check(missing==nil,"Missing file has no invented calibration")
        var preferences=PosturePreferences()
        preferences.selectedCameraID="camera-A";preferences.delay=3.5
        preferences.calibrations["camera-A"]=SavedCalibration(cameraID:"camera-A",baseline:[0,-0.6,0,0.4,0.5,0.5],yellow:0.8,red:1.3)
        try store.save(preferences)
        let restored=try PreferencesStore(url:url).load()!
        check(restored.selectedCameraID=="camera-A" && restored.delay==3.5,"Fresh store loads selected camera and delay")
        check(restored.calibration(for:"camera-A")?.baseline==preferences.calibration(for:"camera-A")?.baseline,"Six baseline values roundtrip exactly")
        check(restored.calibration(for:"camera-B")==nil,"Calibration never crosses camera IDs")
        check(restored.reminderMode == nil,"Existing settings without mode keep smoke default")
        check(restored.resolvedSmokeDepth==8,"Legacy profile defaults to requested8x")
        check(restored.resolvedMenuBarStyle == .color,"Existing profiles default to the color icon")
        check(restored.resolvedLiveChartMotion == .responsive,"Missing chart motion defaults to more frequent actual samples")
        for motion in LiveChartMotion.allCases {
            preferences.liveChartMotion=motion.rawValue;try store.save(preferences)
            let loaded=try store.load()!
            check(loaded.resolvedLiveChartMotion==motion && loaded.calibration(for:"camera-A")?.baseline==restored.calibration(for:"camera-A")?.baseline,"Chart motion persists without changing height")
        }
        preferences.liveChartMotion="future-motion";try store.save(preferences)
        let futureMotion=try store.load()!
        check(futureMotion.resolvedLiveChartMotion == .responsive && futureMotion.calibration(for:"camera-A") != nil,"Unknown chart motion does not invalidate calibration")
        preferences.liveChartMotion=nil
        for style in MenuBarStyle.allCases {
            preferences.menuBarStyle=style.rawValue;try store.save(preferences)
            let loaded=try store.load()!
            check(loaded.resolvedMenuBarStyle == .color && loaded.menuBarStyle==style.rawValue && loaded.calibration(for:"camera-A")?.baseline==restored.calibration(for:"camera-A")?.baseline,"Menu style persists without changing height")
        }
        preferences.menuBarStyle="future-appearance";try store.save(preferences)
        let future=try store.load()!
        check(future.resolvedMenuBarStyle == .color && future.calibration(for:"camera-A") != nil,"Unknown menu appearance keeps saved calibration usable")
        check(restored.resolvedRedAlertEnabled,"Existing profiles keep the red card enabled")
        for enabled in [false,true] {
            preferences.redAlertEnabled=enabled;try store.save(preferences)
            let loaded=try store.load()!
            check(loaded.resolvedRedAlertEnabled==enabled && loaded.calibration(for:"camera-A")?.baseline==restored.calibration(for:"camera-A")?.baseline,"Red-card toggle persists without changing height")
        }
        preferences.redAlertEnabled=nil
        preferences.menuBarStyle=nil
        for value in [0.0,2,8,10,25,50] {
            preferences.smokeDepth=value;try store.save(preferences)
            let loaded=try store.load()!
            check(loaded.resolvedSmokeDepth==min(10,value) && loaded.calibration(for:"camera-A")?.baseline==restored.calibration(for:"camera-A")?.baseline,"Depth \(value)x persists without recalibration")
        }
        for legacy in [ReminderMode.smoke2,.smokeWide,.smoke8,.smoke20] {
            preferences.reminderMode=legacy;preferences.smokeDepth=nil;try store.save(preferences)
            let loaded=try store.load()!
            check(loaded.resolvedSmokeDepth==8 && loaded.reminderMode==legacy,"Legacy preset decodes and migrates to8x")
        }
        preferences.reminderMode = .menuBar;try store.save(preferences)
        let modeRoundtrip=try store.load()!
        check(modeRoundtrip.reminderMode == .menuBar,"Comparison mode survives disk reload")
        for mode in ReminderMode.allCases {
            preferences.reminderMode=mode;try store.save(preferences)
            let modeSaved=try store.load()!
            check(modeSaved.reminderMode==mode && modeSaved.calibration(for:"camera-A")?.baseline==restored.calibration(for:"camera-A")?.baseline,"\(mode.title) saves without changing calibration")
        }
        preferences.reminderMode=nil;try store.save(preferences)
        let child=Process();child.executableURL=URL(fileURLWithPath:CommandLine.arguments[0]);child.arguments=["--read-saved",url.path]
        let pipe=Pipe();child.standardOutput=pipe;child.standardError=pipe;try child.run();child.waitUntilExit()
        check(child.terminationStatus==0,"New process restores actual disk settings")
        let engine=PostureEngine();engine.calibrate();_=engine.update(PoseFeatures([0,-0.6,0,0.4,0.5,0.5]),at:0);engine.pause()
        let saved=restored.calibration(for:"camera-A")!
        check(engine.restoreValidated(baseline:PoseFeatures(saved.baseline),yellow:saved.yellow,red:saved.red,delay:restored.delay),"Validated saved calibration restores engine")
        check(!engine.paused && !engine.calibrating && !engine.alert && engine.baseline != nil,"Restore clears pause, calibration and alert history")
        let bent=PoseFeatures([0,-0.6,0,0.4,0.5,0.7])
        check(!engine.update(bent,at:100).alert,"Restored engine requires fresh sustained deviation")
        check(!engine.restoreValidated(baseline:PoseFeatures([Double.nan,0,0,0.4,0.5,0.5]),yellow:0.8,red:1.3,delay:2),"Nonfinite restored baseline rejected")
        check(!engine.restoreValidated(baseline:PoseFeatures(saved.baseline),yellow:0.8,red:0.9,delay:2),"Invalid restored zone order rejected")
        check(!engine.restoreValidated(baseline:PoseFeatures(saved.baseline),yellow:0.8,red:1.3,delay:9),"Invalid restored delay rejected")
        check(restored.featureSchema=="seated-height-v2" && saved.featureSchema=="seated-height-v2","New feature schema roundtrips")
        var legacy=preferences
        legacy.featureSchema="seated-face-v1"
        legacy.calibrations["camera-A"]?.featureSchema="seated-face-v1"
        legacy.reminderMode = .menuBar;legacy.smokeDepth=12.5;legacy.yellow=0.8;legacy.red=1.3
        try JSONEncoder().encode(legacy).write(to:url)
        let migrated=try store.load()!
        check(migrated.featureSchema=="seated-height-v2" && migrated.calibrations.isEmpty,"Validated legacy geometry is discarded during migration")
        check(migrated.selectedCameraID==legacy.selectedCameraID && migrated.delay==legacy.delay && migrated.reminderMode==legacy.reminderMode && migrated.smokeDepth==12.5,"Migration preserves camera, delay, style and fractional depth")
        check(migrated.yellow==0.6 && migrated.red==1,"Migration resets height boundaries")
        try store.save(migrated)
        let migratedAgain=try PreferencesStore(url:url).load()!
        check(migratedAgain.featureSchema=="seated-height-v2" && migratedAgain.calibrations.isEmpty && migratedAgain.smokeDepth==12.5,"Migrated settings persist in current schema")
        var malformedLegacy=legacy;malformedLegacy.calibrations["camera-A"]?.baseline=[0,0,0]
        try JSONEncoder().encode(malformedLegacy).write(to:url)
        do{_=try store.load();fatalError("Malformed legacy baseline migrated")}catch{checks += 1;print("PASS: Malformed legacy geometry rejected before migration")}
        malformedLegacy=legacy;malformedLegacy.calibrations["camera-A"]?.featureSchema="body-pose-v0"
        try JSONEncoder().encode(malformedLegacy).write(to:url)
        do{_=try store.load();fatalError("Mixed legacy feature schemas migrated")}catch{checks += 1;print("PASS: Mixed legacy schemas rejected")}
        malformedLegacy=legacy;malformedLegacy.version=99
        try JSONEncoder().encode(malformedLegacy).write(to:url)
        do{_=try store.load();fatalError("Unknown legacy version migrated")}catch{checks += 1;print("PASS: Unknown legacy version rejected")}
        malformedLegacy=legacy;malformedLegacy.red=0.85
        try JSONEncoder().encode(malformedLegacy).write(to:url)
        do{_=try store.load();fatalError("Invalid legacy boundaries migrated")}catch{checks += 1;print("PASS: Invalid legacy boundaries rejected")}
        try Data("not json".utf8).write(to:url)
        do{_=try store.load();fatalError("Corrupted preferences accepted")}catch{checks += 1;print("PASS: Corrupted JSON rejected")}
        var invalidFixtures:[(String,PosturePreferences)]=[]
        var bad=preferences;bad.version=999;invalidFixtures.append(("Unknown version",bad))
        bad=preferences;bad.featureSchema="body-pose-v0";invalidFixtures.append(("Unknown feature schema",bad))
        bad=preferences;bad.calibrations["camera-A"]?.featureSchema="body-pose-v0";invalidFixtures.append(("Old per-camera schema",bad))
        bad=preferences;bad.calibrations["camera-A"]?.cameraID="camera-B";invalidFixtures.append(("Mismatched record camera",bad))
        bad=preferences;bad.calibrations["camera-A"]?.baseline=[0,0,0,0.4,0.5];invalidFixtures.append(("Wrong baseline length",bad))
        bad=preferences;bad.calibrations["camera-A"]?.red=0.85;invalidFixtures.append(("Overlapping stored zones",bad))
        bad=preferences;bad.delay=0;invalidFixtures.append(("Out-of-range stored delay",bad))
        bad=preferences;bad.selectedCameraID=" ";invalidFixtures.append(("Empty selected camera",bad))
        bad=preferences;bad.smokeDepth = -1;invalidFixtures.append(("Depth below0",bad))
        bad=preferences;bad.smokeDepth=51;invalidFixtures.append(("Depth above50",bad))
        for (name,invalid) in invalidFixtures {
            try JSONEncoder().encode(invalid).write(to:url)
            do{_=try store.load();fatalError("\(name) accepted")}catch{checks += 1;print("PASS: \(name) rejected on disk")}
        }
        try store.save(preferences)
        preferences.calibrations.removeValue(forKey:"camera-A");try store.save(preferences)
        let invalidated=try PreferencesStore(url:url).load()
        check(invalidated?.calibration(for:"camera-A")==nil,"Explicit calibration invalidation survives reload")
        check(invalidated?.delay==3.5,"Invalidation preserves other settings")
        try languageChecks(store:store,preferences:preferences,url:url)
        let blocked=directory.appendingPathComponent("blocked");try Data("file".utf8).write(to:blocked)
        do{try PreferencesStore(url:blocked.appendingPathComponent("preferences.json")).save(preferences);fatalError("Write failure not thrown")}catch{checks += 1;print("PASS: Save failure is surfaced")}
        print("\(checks) persistence checks passed")
    }
    /// Language override persistence: additive, optional and never a reason to drop heights.
    static func languageChecks(store:PreferencesStore,preferences base:PosturePreferences,url:URL)throws {
        var preferences=base
        preferences.calibrations["camera-A"]=SavedCalibration(cameraID:"camera-A",baseline:[0,-0.6,0,0.4,0.5,0.5],yellow:0.8,red:1.3)
        try save(preferences,store)
        let baseline=try store.load()!.calibration(for:"camera-A")!.baseline
        // A profile written before the language field existed (no "language" key).
        var legacy=try JSONSerialization.jsonObject(with:Data(contentsOf:url)) as! [String:Any]
        legacy.removeValue(forKey:"language")
        try JSONSerialization.data(withJSONObject:legacy).write(to:url)
        let old=try store.load()!
        check(old.language==nil && old.resolvedLanguageOverride(approved:["en"])==nil,"Legacy profile without language follows system default")
        check(store.loadLanguageSelection()==nil && old.calibration(for:"camera-A")?.baseline==baseline && old.delay==3.5,"Legacy profile keeps calibration and settings")
        check(ZoneCatalog.resolve(override:old.language,preferences:["de-AT"],approved:["en","de"])=="de","Default selection negotiates macOS language")
        for (saved,approved,expected,name) in [("es",["en","es"],"es","Valid approved override"),("pt_BR",["en","pt-BR"],"pt-BR","Underscore override normalizes"),
                                               ("fr",["en"],nil,"Removed language"),("tlh",["en","es"],nil,"Unknown language"),("../../x",["en"],nil,"Malformed tag"),("",["en"],nil,"Empty tag")] as [(String,[String],String?,String)] {
            preferences.language=saved;try save(preferences,store)
            let loaded=try PreferencesStore(url:url).load()!
            check(loaded.language==saved && store.loadLanguageSelection()==saved,"\(name) persists verbatim")
            check(loaded.resolvedLanguageOverride(approved:approved)==expected,"\(name) resolves to \(expected ?? "system default")")
            check(loaded.calibration(for:"camera-A")?.baseline==baseline && loaded.yellow==preferences.yellow && loaded.red==preferences.red && loaded.delay==3.5,"\(name) keeps calibration, thresholds and delay")
            let effective=ZoneCatalog.resolve(override:loaded.language,preferences:["ja-JP"],approved:approved)
            check(expected.map{effective==$0} ?? (effective=="en"),"\(name) launches in \(expected ?? "en") without approved system language")
        }
        preferences.language=nil;try save(preferences,store)
        let cleared=try store.load()!
        check(cleared.language==nil && store.loadLanguageSelection()==nil,"Return to system default clears override")
        let raw=try JSONSerialization.jsonObject(with:Data(contentsOf:url)) as! [String:Any]
        check(raw["version"] as? Int==1 && raw["language"]==nil,"Schema version unchanged; default omits language key")
        // The startup read tolerates a profile that the full loader rejects.
        var invalid=raw;invalid["delay"]=99;invalid["language"]="es"
        try JSONSerialization.data(withJSONObject:invalid).write(to:url)
        check(store.loadLanguageSelection()=="es","Startup language read is independent of other validation")
        try Data("not json".utf8).write(to:url)
        check(store.loadLanguageSelection()==nil,"Unreadable profile follows system default")
        try save(base,store)
    }
}
