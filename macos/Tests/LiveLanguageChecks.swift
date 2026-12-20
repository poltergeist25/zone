import Foundation
import AppKit
import SwiftUI

/// Compile with -DPOSTURE_RENDER and all Sources into a temporary .app whose
/// Resources contain the real staged catalogs. Never starts a hardware camera.
@main struct LiveLanguageChecks {
    static func main() throws {
        let app=NSApplication.shared;app.setActivationPolicy(.prohibited)
        precondition(ZoneLocalization.catalog.approved == ZoneCatalog.supportedTags,"Run with all released resources in the test bundle")
        // Literal reviewed UI copy is an independent smoke oracle: choosing a
        // language must change the actual guidance/menu, not just its tag.
        var expected: [(tag:String, settings:String, open:String, guidance:String)] = [
            ("en","Settings","Open Zone","Opening Synthetic camera…"),
            ("es","Ajustes","Abrir Zone","Abriendo Synthetic camera…"),
            ("fr","Réglages","Ouvrir Zone","Ouverture de Synthetic camera…"),
            ("de","Einstellungen","Zone öffnen","Synthetic camera wird geöffnet …"),
            ("pt-BR","Configurações","Abrir Zone","Abrindo Synthetic camera…"),
            ("ja","設定","Zoneを開く","Synthetic cameraを開いています…"),
            ("ko","설정","Zone 열기","Synthetic camera 여는 중…"),
            ("zh-Hans","设置","打开 Zone","正在打开 Synthetic camera…"),
            ("ar","الإعدادات","فتح Zone","جارٍ فتح Synthetic camera…"),
            ("he","הגדרות","פתיחת Zone","פותחים את Synthetic camera…"),
            ("it","Impostazioni","Apri Zone","Apertura di Synthetic camera…"),
            ("zh-Hant","設定","打開 Zone","正在開啟 Synthetic camera…"),
            ("pl","Ustawienia","Otwórz Zone","Otwieranie: Synthetic camera…"),
            ("id","Pengaturan","Buka Zone","Membuka Synthetic camera…"),
            ("tr","Ayarlar","Zone'u aç","Synthetic camera açılıyor…"),
            ("ru","Настройки","Открыть Zone","Открываем Synthetic camera…"),
            ("nl","Instellingen","Open Zone","Synthetic camera openen…"),
            ("vi","Cài đặt","Mở Zone","Đang mở Synthetic camera…"),
            ("hi","सेटिंग","Zone खोलें","Synthetic camera खुल रहा है…"),
            ("sv","Inställningar","Öppna Zone","Öppnar Synthetic camera…")
        ]
        // New catalogs are integrated independently. Read their raw bundled
        // strings as the display oracle, bypassing the cache/formatting under test;
        // retained twenty-language literals above remain frozen smoke checks.
        let additions = ["uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil", "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]
        for tag in additions {
            let path = Bundle.main.path(forResource: tag, ofType: "lproj")!
            let data = try Data(contentsOf: URL(fileURLWithPath: path).appendingPathComponent("Localizable.strings"))
            let messages = try PropertyListSerialization.propertyList(from: data, format: nil) as! [String: String]
            let settings = messages["Settings"]!, open = messages["Open Zone"]!, guidance = messages["Opening {0}…"]!
            precondition(!settings.isEmpty && !open.isEmpty && guidance.contains("{0}"), "Complete contextual labels for \(tag)")
            expected.append((tag, settings, open, guidance.replacingOccurrences(of: "{0}", with: "Synthetic camera")))
        }
        precondition(ZoneCatalog.supportedTags == expected.map { $0.tag },"Exercise the exact 51 intended released locales")
        let directory=FileManager.default.temporaryDirectory.appendingPathComponent("zone-live-language-\(UUID().uuidString)")
        defer {try? FileManager.default.removeItem(at:directory)}
        try FileManager.default.createDirectory(at:directory,withIntermediateDirectories:true)
        let store=PreferencesStore(url:directory.appendingPathComponent("preferences.json"))
        let camera="synthetic-language-camera"
        var preferences=PosturePreferences();preferences.selectedCameraID=camera
        preferences.calibrations[camera]=SavedCalibration(cameraID:camera,baseline:[0,0.4,0,0.3,0.6,0.5],yellow:0.45,red:0.85)
        try store.save(preferences)
        ZoneLocalization.apply(override:"en")
        let model=CameraModel(store:store,observesLifecycle:false,presentsVisuals:false)
        let baseline=PoseFeatures([0,0.4,0,0.3,0.6,0.5])
        precondition(model.engine.restoreValidated(baseline:baseline,yellow:0.45,red:0.85,delay:2))
        model.active=true;model.stage="monitoring";model.state="yellow";model.hasPose=true;model.score=0.6
        model.controlsPage = .settings
        model.setMessage(LM("Opening \("Synthetic camera")…"))
        let originalMessage=model.message
        let now=Date()
        model.liveScore.record(deviation:0.6,yellow:0.45,red:0.85,at:now,eligible:true)
        model.progressStore.record(score:0.6,yellow:0.45,red:0.85,at:now,eligible:true)
        model.progressStore.record(score:0.6,yellow:0.45,red:0.85,at:now.addingTimeInterval(0.5),eligible:true)
        let historyEncoder=JSONEncoder();historyEncoder.outputFormatting = .sortedKeys
        let history=try historyEncoder.encode(model.progressStore.days)
        let savedBefore=try store.load()!
        let savedState=try historyEncoder.encode(savedBefore)
        let points=model.liveScore.points
        let current=model.liveScore.current, yellow=model.yellow, red=model.red
        let calibration=preferences.calibrations[camera]!
        let live=model.liveScore,progress=model.progressStore,session=model.session,engine=model.engine
        let root=NSHostingView(rootView:MainView(model:model))
        let delegate=ZoneAppDelegate(model:model)
        let englishMenu=delegate.makeStatusMenu().items.map(\.title)
        let initialRevision=ZoneLocalization.shared.revision
        // Finish every sweep in English so the following phase always begins
        // from a different language; no unchanged-choice no-op is counted.
        let switches=Array(expected.dropFirst()) + [expected[0]]
        var changes:UInt=0
        func assertPreserved(active:Bool,paused:Bool,state:String) throws {
            precondition(model.liveScore === live && model.progressStore === progress && model.session === session && model.engine === engine,"Session owners stay identical")
            precondition(model.active==active && model.paused==paused && model.state==state && model.stage=="monitoring" && model.score==0.6 && model.hasPose && model.controlsPage == .settings,"Tracking/paused/off intent stays unchanged")
            precondition(!model.session.isRunning,"Synthetic test never opens the camera")
            precondition(model.engine.baseline?.values==baseline.values && model.yellow==yellow && model.red==red,"Calibration/thresholds are untouched")
            let afterHistory=try historyEncoder.encode(model.progressStore.days)
            precondition(afterHistory==history,"Progress history survives")
            precondition(model.liveScore.current==current && model.liveScore.points.count==points.count && zip(model.liveScore.points,points).allSatisfy { $0.0.date==$0.1.date && $0.0.value==$0.1.value && $0.0.originalSample==$0.1.originalSample },"Every chart sample and score survives")
            var saved=try store.load()!
            precondition(saved.language==ZoneLocalization.catalog.language && saved.calibrations[camera]?.baseline==calibration.baseline && saved.calibrations[camera]?.yellow==calibration.yellow && saved.calibrations[camera]?.red==calibration.red)
            saved.language=savedBefore.language
            let afterSavedState=try historyEncoder.encode(saved)
            precondition(afterSavedState==savedState,"No preference other than language changes")
        }
        func switchAndCheck(_ item:(tag:String,settings:String,open:String,guidance:String),active:Bool,paused:Bool,state:String) throws {
            let tag=item.tag
            model.setLanguage(tag)
            changes += 1
            RunLoop.main.run(until:Date().addingTimeInterval(0.02))
            precondition(ZoneLocalization.catalog.language == tag && model.language == tag,"Choice applies in this process")
            precondition(ZoneLocalization.isRightToLeft == ["ar","he","ur","fa"].contains(tag),"Live direction follows the selected language")
            try assertPreserved(active:active,paused:paused,state:state)
            precondition(L("Settings")==item.settings,"The contextual settings label translates for \(tag)")
            precondition(model.message==item.guidance,"Retained source guidance and its argument translate immediately for \(tag)")
            precondition(delegate.makeStatusMenu().items.first?.title==item.open,"The actual native menu uses the selected locale for \(tag)")
            if tag != "en" {
                precondition(model.message != originalMessage && model.message.contains("Synthetic camera"),"Current retained guidance translates without losing arguments")
                precondition(delegate.makeStatusMenu().items.map(\.title) != englishMenu,"Next native menu uses the new language")
            }
            _=root.fittingSize
        }
        for item in switches {try switchAndCheck(item,active:true,paused:false,state:"yellow")}
        model.paused=true;model.state="paused"
        for item in switches {try switchAndCheck(item,active:true,paused:true,state:"paused")}
        model.active=false;model.paused=false;model.state="idle"
        for item in switches {try switchAndCheck(item,active:false,paused:false,state:"idle")}
        precondition(changes==153 && ZoneLocalization.shared.revision==initialRevision+changes,"Each of 51 locales applies once in tracking, paused and camera-off states")
        precondition(model.message==originalMessage,"Switching back restores the same source message")
        model.setLanguage(nil)
        precondition(model.language==nil && ZoneLocalization.catalog.language==ZoneCatalog.resolve(Locale.preferredLanguages,approved:ZoneCatalog.supportedTags),"System default applies live")
        let saved=try store.load()!
        precondition(saved.language==nil && saved.calibrations[camera]?.baseline==calibration.baseline)
        // A failed language save must not change the current language or saved height.
        let blocked=directory.appendingPathComponent("blocked")
        try Data("not a directory".utf8).write(to:blocked)
        let failing=CameraModel(store:PreferencesStore(url:blocked.appendingPathComponent("preferences.json")),observesLifecycle:false,presentsVisuals:false)
        let before=ZoneLocalization.catalog.language
        failing.setLanguage(before=="es" ? "fr":"es")
        precondition(failing.language==nil && ZoneLocalization.catalog.language==before && failing.persistenceMessage != nil,"Failed save keeps the running choice")
        model.active=false // Only synthetic flags were set; no capture lifecycle to stop.
        print("PASS: all 51 locales / 50 languages apply immediately in tracking, paused and camera-off states (153 switches); contextual labels/guidance and native menus, owner identities, every chart sample, history, calibration and other preferences preserved; LTR/RTL/system default and failed-save rollback")
    }
}
