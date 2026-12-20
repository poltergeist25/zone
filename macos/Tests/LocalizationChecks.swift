import Foundation

@main struct LocalizationChecks {
    static func main() throws {
        var checks = 0
        func check(_ value: @autoclosure () -> Bool, _ name: String = #function, line: Int = #line) {
            guard value() else { fatalError("FAIL line \(line): \(name)") }; checks += 1
        }
        check(ZoneCatalog.resolve(["es-MX", "fr-FR"], approved: ["en"]) == "en")
        check(ZoneCatalog.resolve(["es-MX"], approved: ["en", "es"]) == "es")
        check(ZoneCatalog.resolve(["pt_BR"], approved: ["en", "pt-BR"]) == "pt-BR")
        let english = ["Camera off":"Camera off", "From {0} to {1}":"From {0} to {1}", "Hello {0}":"Hello {0}", "%.1f seconds":"%.1f seconds"]
        let translated = ZoneCatalog(language: "test", messages: ["From {0} to {1}":"{1} ← {0}", "Hello {0}":"Broken {1}"], english: english)
        check(translated.text("Camera off") == "Camera off")
        check(translated.text("Not cataloged") == "Not cataloged")
        check(translated.text("From {0} to {1}", arguments: ["A", "B"]) == "B ← A")
        check(translated.text("Hello {0}", arguments: ["Jane"]) == "Hello Jane")
        check(translated.text("Hello {0}", arguments: ["{1}"]) == "Hello {1}")
        let message: ZoneMessage = "Hello \("José")"
        check(message.key == "Hello {0}" && message.arguments == ["José"])
        check(L("Camera off") == "Camera off")
        // Only explicit test fixtures use expansion/RTL, never a shipping locale.
        let pseudo = ZoneCatalog(language: "test", messages: ["Camera off":"［ Càmerà öff expanded ］"], english: english)
        check(pseudo.text("Camera off").contains("expanded"))
        let rtl = ZoneCatalog(language: "test", messages: ["Hello {0}":"مرحبا {0}"], english: english)
        check(rtl.text("Hello {0}", arguments: ["سارة"]) == "مرحبا سارة")

        // Malformed substitutions never ship: each falls back to English for that key.
        for broken in ["Hola {0", "Hola {0} }", "Hola {0} {0}", "Hola", "Hola {0} 100%", "Hola %@ {0}"] {
            check(ZoneCatalog(language: "test", messages: ["Hello {0}": broken], english: english).text("Hello {0}", arguments: ["A"]) == "Hello A", broken)
        }
        for broken in ["%d s", "%.1f %s", "%.1f % s", "s"] {
            check(ZoneCatalog(language: "test", messages: ["%.1f seconds": broken], english: english).format("%.1f seconds", 2.0, locale: Locale(identifier: "en")) == "2.0 seconds", broken)
        }
        check(ZoneCatalog(language: "test", messages: ["%.1f seconds": "%.1f s"], english: english).format("%.1f seconds", 2.5, locale: Locale(identifier: "de")) == "2,5 s")
        check(ZoneCatalog(language: "test", messages: ["%.1f seconds": "%%%.1f"], english: english).format("%.1f seconds", 2.5, locale: Locale(identifier: "en")) == "%2.5")

        // Negotiation for every engineering target once a registry approves it.
        let all = ZoneCatalog.supportedTags
        check(all == ["en", "es", "fr", "de", "pt-BR", "ja", "ko", "zh-Hans", "ar", "he", "it", "zh-Hant", "pl", "id", "tr", "ru", "nl", "vi", "hi", "sv", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil", "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"])
        let expectations: [(String, String)] = [
            ("en-US", "en"), ("en-GB", "en"), ("es-419", "es"), ("es-MX", "es"), ("es_ES", "es"), ("fr-CA", "fr"), ("fr-FR", "fr"),
            ("de-AT", "de"), ("de-CH", "de"), ("pt-BR", "pt-BR"), ("pt_BR", "pt-BR"), ("pt", "pt-BR"), ("pt-PT", "pt-PT"), ("pt_PT", "pt-PT"), ("pt-Latn-BR", "pt-BR"),
            ("ja-JP", "ja"), ("ja", "ja"), ("ko-KR", "ko"), ("zh-Hans-CN", "zh-Hans"), ("zh-Hans", "zh-Hans"), ("zh-CN", "zh-Hans"),
            ("zh-SG", "zh-Hans"), ("zh_CN", "zh-Hans"), ("ar-SA", "ar"), ("ar-EG", "ar"), ("ar", "ar"), ("he-IL", "he"), ("he", "he"),
            // Script/region matching never borrows the other Chinese script.
            ("zh-Hant-TW", "zh-Hant"), ("zh-TW", "zh-Hant"), ("zh-HK", "zh-Hant"), ("zh-MO", "zh-Hant"),
            ("zh-Hans-TW", "zh-Hans"), ("zh-Hant-CN", "zh-Hant"),
            ("it-CH", "it"), ("pl-PL", "pl"), ("id-ID", "id"), ("in-ID", "id"), ("tr-TR", "tr"),
            ("ru-RU", "ru"), ("nl-BE", "nl"), ("vi-VN", "vi"), ("hi-IN", "hi"), ("sv-FI", "sv"),
            ("uk-UA", "uk"), ("cs-CZ", "cs"), ("th-TH", "th"), ("ro-RO", "ro"),
            ("fi-FI", "fi"), ("da-DK", "da"), ("nb", "nb"), ("nb-NO", "nb"), ("no", "nb"), ("no-NO", "nb"),
            ("nn", "en"), ("nn-NO", "en"), ("hu-HU", "hu"), ("el-GR", "el"),
            ("bg-BG", "bg"), ("sk-SK", "sk"), ("hr-HR", "hr"), ("lt-LT", "lt"),
            ("sr", "sr-Cyrl"), ("sr-RS", "sr-Cyrl"), ("sr-BA", "sr-Cyrl"), ("sr-ME", "sr-Cyrl"),
            ("sr-Latn-RS", "sr-Latn"), ("sr-Latn-BA", "sr-Latn"), ("sr-Latn-ME", "sr-Latn"),
            ("sr_Cyrl_RS", "sr-Cyrl"), ("SR_latn_RS", "sr-Latn"), ("sr-Cyrl-ME", "sr-Cyrl"),
            ("sr-Latn-RS-u-nu-latn", "sr-Latn"), ("sr-Latn-BA-u-ca-gregory", "sr-Latn"),
            ("sr-Latn-ME-u-nu-latn", "sr-Latn"), ("sr-Cyrl-RS-u-nu-latn", "sr-Cyrl"), ("sr-Latn-RS-x-cyrl", "sr-Latn"),
            ("sr-RS-u-nu-latn", "sr-Cyrl"), ("sr-Arab-RS", "en"), ("sr-Grek-BA", "en"), ("sr-Arab-RS-u-nu-latn", "en"),
            ("sr-Latn-Cyrl-RS", "en"), ("sh-Arab-BA", "en"), ("sh", "sr-Latn"), ("sh-BA", "sr-Latn"),
            ("sl-SI", "sl"), ("et-EE", "et"), ("ms-MY", "ms"), ("ms-SG", "ms"),
            ("lv-LV", "lv"), ("fil-PH", "fil"), ("tl", "fil"), ("tl-PH", "fil"),
            ("bn", "bn"), ("bn-BD", "bn"), ("bn-IN", "bn"), ("bn-Beng-IN", "bn"),
            ("ur", "ur"), ("ur-PK", "ur"), ("ur-IN", "ur"), ("ur-Arab-PK", "ur"), ("ur-Aran-IN", "ur"), ("ur_Arab_IN", "ur"),
            ("ur-Latn-PK", "en"), ("ur-Deva-IN", "en"), ("ur-Arab-Aran", "en"),
            ("ta-IN", "ta"), ("ta-LK", "ta"), ("ta-SG", "ta"), ("te-IN", "te"),
            ("fa", "fa"), ("fa-IR", "fa"), ("fa-AF", "fa"), ("fa-IR-u-nu-latn", "fa"), ("fa-Latn-IR", "en"),
            ("mr-IN", "mr"), ("gu-IN", "gu"), ("kn-IN", "kn"), ("ml-IN", "ml"),
            // Only Gurmukhi Punjabi ships: bare pa/pa-IN maximize to Guru; Shahmukhi never borrows it.
            ("pa", "pa-Guru"), ("pa-IN", "pa-Guru"), ("pa-Guru", "pa-Guru"), ("pa-Guru-IN", "pa-Guru"), ("pa_Guru_IN", "pa-Guru"),
            ("PA-guru", "pa-Guru"), ("pa-Guru-PK", "pa-Guru"), ("pa-Guru-IN-u-nu-guru", "pa-Guru"),
            ("pa-Arab", "en"), ("pa-Arab-PK", "en"), ("pa-Aran-PK", "en"), ("pa-PK", "en"), ("pa-Arab-PK-u-nu-latn", "en"),
            ("pa-Latn", "en"), ("pa-Guru-Arab", "en"), ("pnb", "en"),
            ("iw-IL", "he"), ("zh-Hant-CN-u-nu-latn", "zh-Hant"), ("zh-Latn-TW", "en"),
            ("tlh", "en"), ("", "en"), ("x-bogus", "en")]
        for (system, expected) in expectations {
            check(ZoneCatalog.resolve([system], approved: all) == expected, system + " → " + expected)
            check(ZoneCatalog.resolve([system], approved: ["en"]) == "en", system + " → en while English-only")
        }
        check(ZoneCatalog.resolve(["zh-TW", "ja-JP"], approved: all) == "zh-Hant")
        check(ZoneCatalog.resolve(["zh-TW", "ja-JP"], approved: ["en", "ja", "zh-Hans"]) == "ja")
        check(ZoneCatalog.resolve(["en-GB", "ar"], approved: all) == "en")
        check(ZoneCatalog.resolve([], approved: all) == "en")
        check(ZoneCatalog.resolve(["pt-PT", "pt-BR"], approved: ["en", "pt-BR"]) == "pt-BR")
        check(ZoneCatalog.resolve(["pt"], approved: ["en", "pt-PT", "pt-BR"]) == "pt-BR", "Broad Portuguese stays Brazilian regardless of registry order")
        check(ZoneCatalog.resolve(["pt-PT"], approved: ["en", "pt-BR", "pt-PT"]) == "pt-PT")
        check(ZoneCatalog.resolve(["nn-NO"], approved: ["en", "nb"]) == "en", "Nynorsk is not Bokmål")
        check(ZoneCatalog.resolve(["uk-UA"], approved: ["en", "ru"]) == "en", "Ukrainian never borrows Russian")
        check(ZoneCatalog.resolve(["ru-UA"], approved: all) == "ru")
        check(ZoneCatalog.approvedOverride("no-NO", approved: all) == nil, "Persist only canonical picker IDs")

        for (requested, unavailable) in [("sr", "sr-Latn"), ("sr-RS", "sr-Latn"), ("sr-Latn-RS", "sr-Cyrl"), ("sh-BA", "sr-Cyrl")] {
            check(ZoneCatalog.resolve([requested], approved: ["en", unavailable]) == "en", "Never borrow another Serbian script")
            check(ZoneCatalog.resolve([requested, "fr"], approved: ["en", unavailable, "fr"]) == "fr")
        }
        check(ZoneCatalog.resolve(["sr-Arab-RS", "fr"], approved: all) == "fr")
        check(ZoneCatalog.resolve(["pa-PK", "fr"], approved: all) == "fr" && ZoneCatalog.resolve(["pa-Arab", "ur"], approved: all) == "ur", "Shahmukhi falls through to the next preference")
        check(ZoneCatalog.resolve(["pa"], approved: ["en", "hi"]) == "en" && ZoneCatalog.resolve(["mr-IN"], approved: ["en", "hi"]) == "en", "Indic languages never borrow Hindi")
        check(ZoneCatalog.resolve(["fa-IR"], approved: ["en", "ar"]) == "en" && ZoneCatalog.resolve(["ur-PK"], approved: ["en", "ar", "fa"]) == "en", "Persian/Urdu never borrow Arabic or each other")
        check(ZoneCatalog.approvedOverride("pa-guru", approved: all) == "pa-Guru" && ZoneCatalog.approvedOverride("pa", approved: all) == nil, "Overrides persist the canonical pa-Guru ID")
        for tag in ["sr-Latn", "sr-Cyrl"] {
            check(ZoneCatalog.approvedOverride(tag, approved: all) == tag)
        }
        for alias in ["sr", "sr-RS", "sh-BA", "tl-PH", "ms-MY"] {
            check(ZoneCatalog.approvedOverride(alias, approved: all) == nil, "Overrides use canonical picker IDs")
        }

        // Override: approved wins over macOS; unknown/removed falls back to negotiation.
        check(ZoneCatalog.resolve(override: "ar", preferences: ["en-US"], approved: ["en", "ar"]) == "ar")
        check(ZoneCatalog.resolve(override: "en", preferences: ["es-MX"], approved: ["en", "es"]) == "en")
        check(ZoneCatalog.resolve(override: "ar", preferences: ["es-MX"], approved: ["en", "es"]) == "es")
        check(ZoneCatalog.resolve(override: "ar", preferences: ["ja-JP"], approved: ["en"]) == "en")
        check(ZoneCatalog.resolve(override: nil, preferences: ["zh-Hans-CN"], approved: all) == "zh-Hans")
        check(ZoneCatalog.approvedOverride("ZH-hans", approved: all) == "zh-Hans")
        check(ZoneCatalog.approvedOverride("zh-Hant", approved: all) == "zh-Hant" && ZoneCatalog.approvedOverride("", approved: all) == nil)
        for tag in all.suffix(21) {
            check(ZoneCatalog.numericCardinalCategory(tag, Double.nan) == "other")
            check(ZoneCatalog.numericCardinalCategory(tag, Double.infinity) == "other")
            check(ZoneCatalog.numericCardinalCategory(tag, 1) == ZoneCatalog.numericCardinalCategory(tag, 1.0), "C numeric counts carry no written fraction digits")
        }
        check(ZoneCatalog.numericCardinalCategory("lv", 1.11) == "zero", "Frozen Latvian operands avoid platform fraction artifacts")
        check(ZoneCatalog.numericCardinalCategory("sr-Latn", 2.10) == "one", "Numeric 2.10 carries the same operands as 2.1")
        check(ZoneCatalog.numericCardinalCategory("en", 1) == nil, "Existing locale selection stays with Foundation")
        check(ZoneCatalog.numericCardinalCategory("hi", 0.5) == nil, "Hindi keeps its accepted Foundation path")
        check(ZoneCatalog.numericCardinalCategory("ur", 1.0) == "one" && ZoneCatalog.numericCardinalCategory("ur", 0) == "other", "Urdu i=1,v=0 on numeric operands")
        check(ZoneCatalog.numericCardinalCategory("pa-Guru", 0.5) == "other" && ZoneCatalog.numericCardinalCategory("pa-Guru", 0) == "one", "Punjabi n=0..1 is integral 0 or 1 only")
        check(ZoneCatalog.numericCardinalCategory("bn", 0.5) == "one" && ZoneCatalog.numericCardinalCategory("ta", 0.5) == "other", "Hindi-family i=0 differs from n=1")
        check(ZoneCatalog.numericCardinalCategory("pa", 1) == nil, "Only the canonical pa-Guru catalog uses the frozen rule")

        // Direction is derived from the selected message language only.
        for tag in all {
            let rightToLeft = Locale.Language(identifier: tag).characterDirection == .rightToLeft
            check(rightToLeft == ["ar", "he", "ur", "fa"].contains(tag), tag + " direction")
        }
        check(!ZoneLocalization.isRightToLeft && ZoneLocalization.catalog.language == "en")
        // Logical-order RTL substitution keeps numerals as data; chart geometry is
        // computed from chronology, not text direction (see LanguageRenderChecks).
        let logical = ZoneCatalog(language: "ar", messages: ["From {0} to {1}": "من {0} إلى {1}"], english: english)
        check(logical.text("From {0} to {1}", arguments: ["9:00", "17:00"]) == "من 9:00 إلى 17:00")

        // Locale-aware numbers, percent and Eastern-time dates for the message locale.
        check(1234.5.formatted(.number.grouping(.never).locale(Locale(identifier: "de"))) == "1234,5")
        check(1.5.formatted(.number.precision(.fractionLength(0...1)).locale(Locale(identifier: "fr"))) == "1,5")
        check(1.5.formatted(.number.precision(.fractionLength(0...1)).locale(Locale(identifier: "en"))) == "1.5")
        let arabicPercent = 0.5.formatted(.percent.precision(.fractionLength(0)).locale(Locale(identifier: "ar")))
        check(arabicPercent.contains("٥٠") || arabicPercent.contains("50"), arabicPercent)
        check(0.5.formatted(.percent.precision(.fractionLength(0)).locale(Locale(identifier: "fr"))).hasPrefix("50"))
        check(String(format: "%.1f", locale: Locale(identifier: "pt-BR"), 2.5) == "2,5")
        let instant = Date(timeIntervalSince1970: 1_793_280_600) // 2026-10-29 13:30 UTC = 9:30 Eastern
        func eastern(_ tag: String, _ template: String) -> String {
            let formatter = DateFormatter(); formatter.timeZone = TimeZone(identifier: "America/New_York")
            formatter.calendar = Calendar(identifier: .gregorian); formatter.locale = Locale(identifier: tag)
            formatter.setLocalizedDateFormatFromTemplate(template); return formatter.string(from: instant)
        }
        check(eastern("en", "jm").contains("9:30") && eastern("en", "jm").contains("AM"))
        check(eastern("de", "jm") == "09:30" && eastern("fr", "jm") == "09:30")
        check(eastern("ja", "jm") == "9:30" && eastern("ja", "MMMd").contains("10月29日"))
        check(eastern("zh-Hans", "MMMd").contains("10月29日") && eastern("ko", "MMMd").contains("10월 29일"))
        check(eastern("es", "MMMd").contains("29") && eastern("pt-BR", "EEEE").lowercased() == "quinta-feira")
        var calendar = Calendar(identifier: .gregorian); calendar.timeZone = TimeZone(identifier: "America/New_York")!
        check(calendar.component(.day, from: instant) == 29 && calendar.component(.hour, from: instant) == 9, "Eastern boundaries independent of locale")

        let temporary = ProcessInfo.processInfo.environment["TMPDIR"].map { URL(fileURLWithPath: $0, isDirectory: true) } ?? FileManager.default.temporaryDirectory
        let fixtures = temporary.appendingPathComponent("zone-localization-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: fixtures) }
        func write(_ data: Data, _ url: URL) throws {
            try FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
            try data.write(to: url) // plain write: no atomic replacement directory needed
        }
        func makeBundle(_ name: String) throws -> URL {
            let root = fixtures.appendingPathComponent(name + ".bundle", isDirectory: true)
            try write(PropertyListSerialization.data(fromPropertyList: ["CFBundleIdentifier":"com.zone.localization.\(name)", "CFBundleDevelopmentRegion":"en", "CFBundlePackageType":"BNDL"], format: .xml, options: 0), root.appendingPathComponent("Info.plist"))
            return root
        }

        // Plural categories come from Foundation's rules for the selected locale. These
        // resources below are SYNTHETIC runtime fixtures, not product translations.
        if CommandLine.arguments.count > 1 {
            let resources = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
            let englishStrings = try Data(contentsOf: resources.appendingPathComponent("en.lproj/Localizable.strings"))
            let englishMessages = try PropertyListSerialization.propertyList(from: englishStrings, format: nil) as! [String: String]
            let root = try makeBundle("plural")
            for name in ["Localizable.strings", "InfoPlist.strings", "Localizable.stringsdict"] {
                try write(Data(contentsOf: resources.appendingPathComponent("en.lproj/" + name)), root.appendingPathComponent("en.lproj/" + name))
            }
            func rule(_ variants: [String: String], type: String = "f") -> Data {
                var plural: [String: Any] = ["NSStringFormatSpecTypeKey": "NSStringPluralRuleType", "NSStringFormatValueTypeKey": type]
                variants.forEach { plural[$0.key] = $0.value }
                return try! PropertyListSerialization.data(fromPropertyList: ["%.1f seconds": ["NSStringLocalizedFormatKey": "%#@n@", "n": plural]], format: .xml, options: 0)
            }
            let six = ["zero", "one", "two", "few", "many", "other"]
            var fixtures: [(String, Data)] = [
                ("ar", rule(Dictionary(uniqueKeysWithValues: six.map { ($0, $0.uppercased() + " %.1f") }))),
                ("he", rule(["one": "ONE %.1f", "two": "TWO %.1f", "many": "MANY %.1f", "other": "OTHER %.1f"])),
                ("ja", rule(["other": "OTHER %.1f"])),
                ("fr", rule(["one": "ONE %.1f", "few": "FEW %d"])), // malformed: no other + wrong spec
            ]
            let addedCategories: [(String, [String])] = [
                ("uk", ["one", "few", "many", "other"]), ("cs", ["one", "few", "many", "other"]),
                ("th", ["other"]), ("ro", ["one", "few", "other"]),
                ("fi", ["one", "other"]), ("da", ["one", "other"]), ("nb", ["one", "other"]),
                ("hu", ["one", "other"]), ("el", ["one", "other"]), ("pt-PT", ["one", "many", "other"]),
                ("bg", ["one", "other"]), ("sk", ["one", "few", "many", "other"]),
                ("hr", ["one", "few", "other"]), ("sr-Latn", ["one", "few", "other"]),
                ("sr-Cyrl", ["one", "few", "other"]), ("lt", ["one", "few", "many", "other"]),
                ("sl", ["one", "two", "few", "other"]), ("et", ["one", "other"]),
                ("ms", ["other"]), ("lv", ["zero", "one", "other"]), ("fil", ["one", "other"])
            ] + ["bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"].map { ($0, ["one", "other"]) }
            for (tag, categories) in addedCategories {
                fixtures.append((tag, rule(Dictionary(uniqueKeysWithValues: categories.map { ($0, $0.uppercased() + " %.1f") }))))
            }
            for (tag, plural) in fixtures {
                var messages = englishMessages; messages["%.1f seconds"] = "\(tag.uppercased())-STRINGS %.1f"
                try write(PropertyListSerialization.data(fromPropertyList: messages, format: .binary, options: 0), root.appendingPathComponent(tag + ".lproj/Localizable.strings"))
                try write(plural, root.appendingPathComponent(tag + ".lproj/Localizable.stringsdict"))
            }
            try write(JSONEncoder().encode(["en", "ar", "he", "ja", "fr"] + addedCategories.map { $0.0 }), root.appendingPathComponent("Localizations.json"))
            let bundle = Bundle(url: root)!
            func categories(_ tag: String, _ values: [Double]) -> [String] {
                let catalog = ZoneCatalog(bundle: bundle, preferences: [tag])
                precondition(catalog.language == tag)
                return values.map { String(catalog.format("%.1f seconds", $0, locale: Locale(identifier: tag)).prefix { $0.isLetter || $0 == "-" }) }
            }
            // Foundation receives C numeric values, so 1 and 1.0 are the same
            // input here. Windows separately tests Decimal's visible digits.
            let boundaries: [Double] = [0, 1, 1.0, 1.5, 2, 4, 5, 11, 21, 22, 101, 1_000_000]
            let expectedCategories = [
                "uk": "MANY ONE ONE OTHER FEW FEW MANY MANY ONE FEW ONE MANY",
                "cs": "OTHER ONE ONE MANY FEW FEW OTHER OTHER OTHER OTHER OTHER OTHER",
                "th": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "ro": "FEW ONE ONE FEW FEW FEW FEW FEW OTHER OTHER FEW OTHER",
                "fi": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "da": "OTHER ONE ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "nb": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "hu": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "el": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "pt-PT": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER MANY",
                "bg": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "sk": "OTHER ONE ONE MANY FEW FEW OTHER OTHER OTHER OTHER OTHER OTHER",
                "hr": "OTHER ONE ONE OTHER FEW FEW OTHER OTHER ONE FEW ONE OTHER",
                "sr-Latn": "OTHER ONE ONE OTHER FEW FEW OTHER OTHER ONE FEW ONE OTHER",
                "sr-Cyrl": "OTHER ONE ONE OTHER FEW FEW OTHER OTHER ONE FEW ONE OTHER",
                "lt": "OTHER ONE ONE MANY FEW FEW FEW OTHER ONE FEW ONE OTHER",
                "sl": "OTHER ONE ONE FEW TWO FEW OTHER OTHER OTHER OTHER ONE OTHER",
                "et": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "ms": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "lv": "ZERO ONE ONE OTHER OTHER OTHER OTHER ZERO ONE OTHER ONE ZERO",
                "fil": "ONE ONE ONE ONE ONE OTHER ONE ONE ONE ONE ONE ONE",
                "bn": "ONE ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "fa": "ONE ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "gu": "ONE ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "kn": "ONE ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "ur": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "ta": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "te": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "mr": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "ml": "OTHER ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "pa-Guru": "ONE ONE ONE OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER"
            ]
            for (tag, _) in addedCategories {
                let expected = expectedCategories[tag]!.split(separator: " ").map(String.init)
                check(categories(tag, boundaries) == expected, "Numeric plural boundaries for \(tag)")
                check(categories(tag, boundaries.map { -$0 }) == expected, "Numeric plurals use absolute counts for \(tag)")
            }
            // Foundation receives numeric doubles. 2.10 becomes 2.1; this is
            // numeric plural coverage, not proof of written v/f trailing zeros.
            let fractions: [Double] = [1.1, 1.11, 1.21, 2.10, 0.4, 0.6, 0.9, 3, 12, 13, 14, 102]
            let fractionCategories = [
                "bg": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "sk": "MANY MANY MANY MANY MANY MANY MANY FEW OTHER OTHER OTHER OTHER",
                "hr": "ONE OTHER ONE ONE FEW OTHER OTHER FEW OTHER OTHER OTHER FEW",
                "sr-Latn": "ONE OTHER ONE ONE FEW OTHER OTHER FEW OTHER OTHER OTHER FEW",
                "sr-Cyrl": "ONE OTHER ONE ONE FEW OTHER OTHER FEW OTHER OTHER OTHER FEW",
                "lt": "MANY MANY MANY MANY MANY MANY MANY FEW OTHER OTHER OTHER FEW",
                "sl": "FEW FEW FEW FEW FEW FEW FEW FEW OTHER OTHER OTHER TWO",
                "et": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "ms": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "lv": "ONE ZERO ONE ONE OTHER OTHER OTHER OTHER ZERO ZERO ZERO OTHER",
                "fil": "ONE ONE ONE ONE OTHER OTHER OTHER ONE ONE ONE OTHER ONE",
                "bn": "OTHER OTHER OTHER OTHER ONE ONE ONE OTHER OTHER OTHER OTHER OTHER",
                "fa": "OTHER OTHER OTHER OTHER ONE ONE ONE OTHER OTHER OTHER OTHER OTHER",
                "gu": "OTHER OTHER OTHER OTHER ONE ONE ONE OTHER OTHER OTHER OTHER OTHER",
                "kn": "OTHER OTHER OTHER OTHER ONE ONE ONE OTHER OTHER OTHER OTHER OTHER",
                "ur": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "ta": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "te": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "mr": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "ml": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER",
                "pa-Guru": "OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER OTHER"
            ]
            for (tag, source) in fractionCategories {
                let expected = source.split(separator: " ").map(String.init)
                let actual = categories(tag, fractions)
                check(actual == expected, "Numeric fraction/teen boundaries for \(tag): \(actual), expected \(expected)")
                check(categories(tag, fractions.map { -$0 }) == expected, "Negative numeric fractions for \(tag)")
            }
            check(categories("da", [0.1, 0.10, 0.0, 1.00, 1.50, 2.1]) == ["ONE", "ONE", "OTHER", "ONE", "ONE", "OTHER"])
            // Independent oracle: official CLDR 49 rule strings evaluated by
            // tools/cldr_plural_fixture.py (self-checked on every official sample).
            if CommandLine.arguments.count > 2 {
                let oracle = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[2]))) as! [String: Any]
                check((oracle["version"] as? [String: String])?["_cldrVersion"] == "49", "Frozen CLDR 49 oracle")
                let languages = oracle["languages"] as! [String: [String: Any]]
                check(Set(languages.keys) == Set(all.suffix(10)), "Oracle covers exactly the languages50 batch")
                var foundationDifferences: [String] = []
                for (tag, entry) in languages.sorted(by: { $0.key < $1.key }) {
                    let pairs = (entry["numeric"] as! [[Any]]) + (entry["numeric_official_decimals"] as! [[Any]])
                    let values = pairs.map { ($0[0] as! NSNumber).doubleValue }
                    let expected = pairs.map { ($0[1] as! String).uppercased() }
                    check(categories(tag, values) == expected, "Runtime plural selection matches the CLDR oracle for \(tag)")
                    check(categories(tag, values.map { -$0 }) == expected, "Negative numeric counts for \(tag)")
                    check(zip(values, expected).allSatisfy { ZoneCatalog.numericCardinalCategory(tag, $0.0)?.uppercased() == $0.1 }, "Frozen numeric rule for \(tag)")
                    // Informational: Foundation's own stringsdict choice for the same numbers.
                    let proxy = Bundle(url: root.appendingPathComponent(tag + ".lproj"))!.localizedString(forKey: "%.1f seconds", value: nil, table: nil)
                    let platform = values.map { String(String(format: proxy, locale: Locale(identifier: tag), $0).prefix { $0.isLetter }) }
                    let differing = zip(values, zip(platform, expected)).filter { $0.1.0 != $0.1.1 }.map { "\($0.0)→\($0.1.0)" }
                    if !differing.isEmpty { foundationDifferences.append(tag + ": " + differing.joined(separator: " ")) }
                }
                // Real authored resources: the cached runtime path selects the
                // CLDR category's own stringsdict template for every registered batch locale.
                let registry = try JSONDecoder().decode([String].self, from: Data(contentsOf: resources.appendingPathComponent("Localizations.json")))
                check(Array(registry.suffix(10)) == Array(all.suffix(10)), "Registry ends with the languages50 batch")
                let real = try makeBundle("real50")
                try FileManager.default.copyItem(at: resources.appendingPathComponent("en.lproj"), to: real.appendingPathComponent("en.lproj"))
                for tag in all.suffix(10) { try FileManager.default.copyItem(at: resources.appendingPathComponent(tag + ".lproj"), to: real.appendingPathComponent(tag + ".lproj")) }
                try write(JSONEncoder().encode(["en"] + all.suffix(10)), real.appendingPathComponent("Localizations.json"))
                for tag in all.suffix(10) {
                    let raw = try PropertyListSerialization.propertyList(from: Data(contentsOf: resources.appendingPathComponent(tag + ".lproj/Localizable.stringsdict")), format: nil) as! [String: [String: Any]]
                    let rule = raw["%.1f seconds"]!.first { $0.key != "NSStringLocalizedFormatKey" }!.value as! [String: String]
                    let catalog = ZoneCatalog(bundle: Bundle(url: real)!, preferences: [tag])
                    let locale = Locale(identifier: tag)
                    check(catalog.language == tag && catalog.hasPluralRule("%.1f seconds"), "Real \(tag) plural resource loads")
                    let entry = languages[tag]!["numeric"] as! [[Any]]
                    for pair in entry {
                        let value = (pair[0] as! NSNumber).doubleValue
                        check(catalog.format("%.1f seconds", value, locale: locale) == String(format: rule[pair[1] as! String]!, locale: locale, value), "Real \(tag) template for \(value)")
                    }
                }
                print("Foundation stringsdict vs CLDR 49 (numeric) for languages50: " + (foundationDifferences.isEmpty ? "no differences" : foundationDifferences.joined(separator: "; ")) + "; runtime uses the frozen oracle-checked rule")
            }
            check(categories("ro", [19, 20, 100, 119, 120]) == ["FEW", "OTHER", "OTHER", "FEW", "OTHER"])
            let arabic = categories("ar", [0, 1, 2, 3, 11, 100])
            check(arabic == ["ZERO", "ONE", "TWO", "FEW", "MANY", "OTHER"], "Arabic six categories: \(arabic)")
            let hebrew = categories("he", [1, 2, 3, 100])
            check(hebrew[0] == "ONE" && hebrew[1] == "TWO" && hebrew[2] == "OTHER", "Hebrew one/two/other: \(hebrew)")
            check(categories("ja", [1, 2]) == ["OTHER", "OTHER"], "Japanese has only other")
            check(categories("fr", [1, 2]) == ["FR-STRINGS", "FR-STRINGS"], "Malformed plural uses validated .strings, not mixed English")
            check(!ZoneCatalog(bundle: bundle, preferences: ["fr"]).hasPluralRule("%.1f seconds"))
            check(ZoneCatalog(bundle: bundle, preferences: ["ar-EG"]).format("%.1f seconds", 3.0, locale: Locale(identifier: "ar")).contains("٣") ||
                  ZoneCatalog(bundle: bundle, preferences: ["ar-EG"]).format("%.1f seconds", 3.0, locale: Locale(identifier: "ar")).contains("3"))
            check(ZoneCatalog(bundle: bundle, preferences: ["en-US"], override: "he").language == "he", "Override selects approved bundled language")
            check(ZoneCatalog(bundle: bundle, preferences: ["en-US"], override: "he").selection == "he")
            check(ZoneCatalog(bundle: bundle, preferences: ["ar"], override: "de").language == "ar", "Unbundled override follows system")

            // Registry entries without resources or outside the target list are ignored.
            let sparse = try makeBundle("sparse")
            try FileManager.default.copyItem(at: resources.appendingPathComponent("en.lproj"), to: sparse.appendingPathComponent("en.lproj"))
            try write(JSONEncoder().encode(["en", "es", "xx"]), sparse.appendingPathComponent("Localizations.json"))
            try write(englishStrings, sparse.appendingPathComponent("xx.lproj/Localizable.strings"))
            let sparseCatalog = ZoneCatalog(bundle: Bundle(url: sparse)!, preferences: ["es-MX"], override: "xx")
            check(sparseCatalog.approved == ["en"] && sparseCatalog.language == "en" && sparseCatalog.selection == nil)

            // Staged English bundle (loose resources copied as the stager does).
            let staged = try makeBundle("staged")
            try FileManager.default.copyItem(at: resources.appendingPathComponent("en.lproj"), to: staged.appendingPathComponent("en.lproj"))
            try FileManager.default.copyItem(at: resources.appendingPathComponent("Localizations.json"), to: staged.appendingPathComponent("Localizations.json"))
            let catalog = ZoneCatalog(bundle: Bundle(url: staged)!, preferences: ["es-MX"])
            check(catalog.language == "en" && catalog.approved == ["en"])
            check(catalog.english == englishMessages, "Staging preserves the complete current English catalog")
            check(["Language", "System default"].allSatisfy { catalog.english[$0] == $0 })
            check(catalog.english["Restart Zone to apply the language"] == nil, "Immediate language changes need no restart prompt")
            check(catalog.text("Could not load saved settings. {0}", arguments: ["Synthetic problem"]) == "Could not load saved settings. Synthetic problem")
            check(catalog.hasPluralRule("%.1f seconds"))
            check(catalog.format("%.1f seconds", 1.0, locale: Locale(identifier: "en")) == "1.0 seconds" && catalog.format("%.1f seconds", 2.5, locale: Locale(identifier: "en")) == "2.5 seconds")
            check(Bundle(url: staged)!.localizedString(forKey: "NSCameraUsageDescription", value: nil, table: "InfoPlist").contains("not recorded or uploaded"))
            var start = ProcessInfo.processInfo.systemUptime
            var total = 0
            for _ in 0..<100_000 { total += catalog.text("Camera off").count }
            check(total == 1_000_000)
            print("100000 cached static lookups: \(ProcessInfo.processInfo.systemUptime-start)s; no resource reads/regex in lookup path")
            let locale = Locale(identifier: "en")
            start = ProcessInfo.processInfo.systemUptime
            for value in 0..<10_000 { total += catalog.format("%.1f seconds", Double(value % 5), locale: locale).count }
            print("10000 cached plural formats: \(ProcessInfo.processInfo.systemUptime-start)s (Settings label only; not per frame)")
        }
        print("Localization checks passed: \(checks)")
    }
}
