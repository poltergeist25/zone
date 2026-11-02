import AppKit
import SwiftUI

/// Settings language picker renders: LTR, RTL and long native names. Synthetic
/// temporary preferences, camera never started, visuals not presented. Output PNGs
/// go only to the directory given as the first argument (use ./qa/...).
@main struct LanguageRenderChecks {
    static func main() throws {
        precondition((2...3).contains(CommandLine.arguments.count), "usage: LanguageRenderChecks <qa output directory> [language]")
        if CommandLine.arguments.count == 3 {
            ZoneLocalization.configureAtStartup(override: CommandLine.arguments[2])
            precondition(ZoneLocalization.catalog.language == CommandLine.arguments[2], "Requested language must load from the real bundled resources")
        }
        let output = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        try FileManager.default.createDirectory(at: output, withIntermediateDirectories: true)
        let temporary = ProcessInfo.processInfo.environment["TMPDIR"].map { URL(fileURLWithPath: $0, isDirectory: true) } ?? FileManager.default.temporaryDirectory
        let root = temporary.appendingPathComponent("zone-language-render-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let app = NSApplication.shared; app.setActivationPolicy(.prohibited); app.appearance = NSAppearance(named: .aqua)
        let requestedLanguage = CommandLine.arguments.count == 3 ? CommandLine.arguments[2] : nil
        let camera = "synthetic-language-camera"
        // Real released catalog choices, isolated synthetic camera/preferences.
        let choices = ZoneCatalog.supportedTags
        precondition(choices.count == 41 && choices.suffix(11) == ["bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil"])
        precondition(ZoneLocalization.catalog.approved == choices, "Run with all 41 real staged catalogs")
        let names = choices.map { ZoneLocalization.displayName($0) }
        precondition(names.contains("Português (Brasil)") && names.contains("العربية") && names.contains("עברית") && names.contains("Deutsch"), "\(names)")
        precondition(Set(names).count == names.count && !names.contains(where: \.isEmpty), "Language names are distinct and non-empty")
        var rendered: [String] = []
        func render(_ name: String, language: String?, direction: LayoutDirection, page: ControlsPage = .settings) throws {
            // CameraModel preserves the saved selection but the global catalog
            // normally changes at the app's startup/action boundary. Apply that
            // boundary here so each image really contains its named language.
            ZoneLocalization.apply(override: language)
            if let language {
                precondition(ZoneLocalization.catalog.language == language, "Render the actual requested bundled catalog")
            }
            let directory = root.appendingPathComponent(name, isDirectory: true)
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            var preferences = PosturePreferences(); preferences.selectedCameraID = camera; preferences.language = language
            preferences.calibrations[camera] = SavedCalibration(cameraID: camera, baseline: [0, 0.4, 0, 0.3, 0.6, 0.5], yellow: 0.45, red: 0.85)
            let store = PreferencesStore(url: directory.appendingPathComponent("preferences.json"))
            try JSONEncoder().encode(preferences).write(to: store.url) // plain fixture write
            let original = try Data(contentsOf: store.url)
            let model = CameraModel(store: store, observesLifecycle: false, presentsVisuals: false)
            model.cameras = [CameraChoice(id: camera, name: "Studio Display Camera")]
            precondition(model.language == language && model.hasSavedCalibration && !model.cameraEnabled && !model.active)
            if page == .posture {
                let now = Date()
                for second in 0...300 {
                    model.liveScore.record(deviation: 0.2 + 0.6 * Double(second) / 300, yellow: 0.45, red: 0.85, at: now.addingTimeInterval(Double(second) - 300), eligible: true)
                }
            }
            model.controlsPage = page
            let size = ZoneWindowLayout.size
            let view = NSHostingView(rootView: MainView(model: model, languages: choices, layoutDirection: direction).preferredColorScheme(.light))
            let window = NSWindow(contentRect: NSRect(origin: .zero, size: size), styleMask: .borderless, backing: .buffered, defer: false)
            window.isReleasedWhenClosed = false; window.contentView = view; view.frame = NSRect(origin: .zero, size: size)
            RunLoop.main.run(until: Date().addingTimeInterval(0.15)); view.layoutSubtreeIfNeeded()
            precondition(view.frame.size == size, "Language row cannot grow the fixed controls window")
            let bitmap = view.bitmapImageRepForCachingDisplay(in: view.bounds)!
            view.cacheDisplay(in: view.bounds, to: bitmap)
            try bitmap.representation(using: .png, properties: [:])!.write(to: output.appendingPathComponent(name + ".png"))
            window.close(); model.stop()
            let after = try Data(contentsOf: store.url)
            precondition(after == original, "Rendering must not rewrite preferences or calibration")
            precondition(!model.cameraEnabled && !model.active, "Camera stays off")
            rendered.append(name)
        }
        if let requestedLanguage {
            // A focused review may select one script without rendering the
            // entire fixture matrix again. All three native pages are covered.
            let direction:LayoutDirection = ZoneLocalization.isRightToLeft ? .rightToLeft : .leftToRight
            try render("language-settings-\(requestedLanguage)", language: requestedLanguage, direction: direction)
            try render("language-posture-\(requestedLanguage)", language: requestedLanguage, direction: direction, page: .posture)
            try render("language-progress-\(requestedLanguage)", language: requestedLanguage, direction: direction, page: .progress)
        } else {
            try render("language-settings-ltr-system-default", language: nil, direction: .leftToRight)
            try render("language-settings-ltr-long-pt-BR", language: "pt-BR", direction: .leftToRight)
            try render("language-settings-rtl-ar", language: "ar", direction: .rightToLeft)
            try render("language-settings-rtl-he", language: "he", direction: .rightToLeft)
            try render("language-settings-ltr-zh-Hans", language: "zh-Hans", direction: .leftToRight)
            for language in choices {
                let direction: LayoutDirection = (language == "ar" || language == "he") ? .rightToLeft : .leftToRight
                try render("language-settings-\(language)", language: language, direction: direction)
            }
            try render("language-posture-rtl-chart", language: "ar", direction: .rightToLeft, page: .posture)
            try render("language-progress-rtl", language: "ar", direction: .rightToLeft, page: .progress)
        }
        print("PASS: \(rendered.count) synthetic language renders (\(rendered.joined(separator: ", "))); fixed window size, prefs bytes unchanged, camera off")
    }
}
