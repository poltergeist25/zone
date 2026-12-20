import Foundation
import Combine

/// English source text is the stable catalog key. Interpolations become named
/// positional tokens, so translators may move arguments without evaluating code.
struct ZoneMessage: ExpressibleByStringLiteral, ExpressibleByStringInterpolation, Equatable {
    let key: String
    let arguments: [String]
    init(stringLiteral value: String) { key = value; arguments = [] }
    init(stringInterpolation value: StringInterpolation) { key = value.key; arguments = value.arguments }
    struct StringInterpolation: StringInterpolationProtocol {
        var key = ""
        var arguments: [String] = []
        init(literalCapacity: Int, interpolationCount: Int) { key.reserveCapacity(literalCapacity) }
        mutating func appendLiteral(_ value: String) { key += value }
        mutating func appendInterpolation<T>(_ value: T) {
            key += "{\(arguments.count)}"
            arguments.append(String(describing: value))
        }
        mutating func appendInterpolation(_ value: Int) {
            key += "{\(arguments.count)}"; arguments.append(ZoneLocalization.integer(value))
        }
    }
}

/// Immutable catalog cache: no catalog reads, network or locale negotiation in
/// the camera frame loop. Only locales listed in Localizations.json are eligible.
struct ZoneCatalog {
    let language: String
    let messages: [String: String]
    let english: [String: String]
    private let compiled: [String: [Part]]
    private enum Part { case text(String), argument(Int) }
    private static let tokenPattern = try! NSRegularExpression(pattern: #"\{(\d+)\}"#)
    private static func tokens(_ value: String) -> [String] {
        tokenPattern.matches(in: value, range: NSRange(value.startIndex..., in: value))
            .compactMap { Range($0.range, in: value).map { String(value[$0]) } }.sorted()
    }
    private static func compile(_ value: String) -> [Part] {
        var result: [Part] = [], cursor = value.startIndex
        for match in tokenPattern.matches(in: value, range: NSRange(value.startIndex..., in: value)) {
            guard let range = Range(match.range, in: value), let number = Range(match.range(at: 1), in: value), let index = Int(value[number]) else { continue }
            result.append(.text(String(value[cursor..<range.lowerBound])))
            result.append(.argument(index)); cursor = range.upperBound
        }
        result.append(.text(String(value[cursor...])))
        return result
    }
    /// Engineering-supported tags. Shipping still requires an entry in the reviewed
    /// Localizations.json registry plus complete resources; this list grants nothing.
    static let supportedTags = ["en", "es", "fr", "de", "pt-BR", "ja", "ko", "zh-Hans", "ar", "he", "it", "zh-Hant", "pl", "id", "tr", "ru", "nl", "vi", "hi", "sv", "uk", "cs", "th", "ro", "fi", "da", "nb", "hu", "el", "pt-PT", "bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil", "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]
    private static func normalized(_ tag: String) -> String { tag.replacingOccurrences(of: "_", with: "-") }
    private static func negotiationTag(_ value: String) -> String? {
        let tag = normalized(value).components(separatedBy: ".")[0].lowercased()
        guard tag.range(of: #"^[a-z]{2,3}(?:-[a-z0-9]{2,8}|-[a-z0-9])*$"#, options: .regularExpression) != nil else { return nil }
        var parts = tag.split(separator: "-").map(String.init)
        // A Unicode extension/private-use sequence cannot supply a script or region.
        if let extensionStart = parts.dropFirst().firstIndex(where: { $0.count == 1 }) {
            parts = Array(parts[..<extensionStart])
        }
        let base = parts[0]
        let scripts = parts.dropFirst().filter { $0.count == 4 }
        if base == "sr" || base == "sh" {
            guard scripts.count <= 1, scripts.allSatisfy({ $0 == "latn" || $0 == "cyrl" }) else { return nil }
            // Explicit script wins even for RS/BA/ME. Never let likely-subtag
            // region inference turn a Latin request into Cyrillic or vice versa.
            return "sr-" + (scripts.first ?? (base == "sh" ? "latn" : "cyrl"))
        }
        if base == "zh" {
            guard scripts.count <= 1, scripts.allSatisfy({ $0 == "hans" || $0 == "hant" }) else { return nil }
            if let script = scripts.first { return "zh-" + script }
            // Preserve Foundation's existing region/likely-script inference.
            return parts.joined(separator: "-")
        }
        if base == "ur" {
            // Foundation maximizes Urdu to Nastaliq (Aran); explicit Arab is the same written language.
            guard scripts.count <= 1, scripts.allSatisfy({ $0 == "arab" || $0 == "aran" }) else { return nil }
            return parts.filter { $0.count != 4 }.joined(separator: "-")
        }
        if base == "pa" {
            // Only Gurmukhi ships. Shahmukhi (explicit Arab/Aran, or likely-subtag
            // pa-PK) never borrows it; bare pa and pa-IN maximize to Gurmukhi.
            guard scripts.count <= 1, scripts.allSatisfy({ $0 == "guru" }) else { return nil }
            return parts.joined(separator: "-")
        }
        // Norwegian means Bokmål here. Nynorsk (nn) is a separate language.
        if base == "no" || base == "nb" { return "nb" }
        if parts == ["pt"] { return "pt-BR" }
        if let alias = ["iw": "he", "in": "id", "tl": "fil"][base] { parts[0] = alias }
        return parts.joined(separator: "-")
    }
    /// Language, script and region with likely subtags filled in by Foundation, so
    /// zh-CN/zh-SG reach zh-Hans while zh-TW/zh-HK (Hant) never borrow it.
    private static func subtags(_ tag: String) -> (language: String, script: String, region: String)? {
        let maximal = Locale.Language(identifier: Locale.Language(identifier: normalized(tag)).maximalIdentifier)
        guard let language = maximal.languageCode?.identifier.lowercased(), !language.isEmpty else { return nil }
        return (language, maximal.script?.identifier ?? "", maximal.region?.identifier ?? "")
    }
    /// A saved override counts only when it names an approved bundled language.
    static func approvedOverride(_ value: String?, approved: [String]) -> String? {
        guard let value = value.map(normalized), !value.isEmpty else { return nil }
        return approved.first { $0.caseInsensitiveCompare(value) == .orderedSame }
    }
    static func resolve(_ preferences: [String], approved: [String]) -> String {
        let candidates = approved.compactMap { tag in subtags(tag).map { (tag, $0) } }
        for preference in preferences {
            guard let preference = negotiationTag(preference) else { continue }
            if let exact = approvedOverride(preference, approved: approved) { return exact }
            guard let wanted = subtags(preference) else { continue }
            let sameScript = candidates.filter { $0.1.language == wanted.language && $0.1.script == wanted.script }
            if let match = sameScript.first(where: { $0.1.region == wanted.region }) ?? sameScript.first { return match.0 }
        }
        return "en"
    }
    static func resolve(override: String?, preferences: [String], approved: [String]) -> String {
        approvedOverride(override, approved: approved) ?? resolve(preferences, approved: approved)
    }
    let approved: [String]
    let preferences: [String]
    /// The validated override in effect for this launch; nil means macOS default.
    let selection: String?
    private let plurals: [String: String]
    private let pluralVariants: [String: [String: String]]
    init(language: String, messages: [String: String], english: [String: String], plurals: [String: String] = [:],
         approved: [String] = ["en"], preferences: [String] = [], selection: String? = nil,
         pluralVariants: [String: [String: String]] = [:]) {
        self.language = language; self.english = english
        self.approved = approved; self.preferences = preferences; self.selection = selection
        var resolved = english
        // A malformed {n} or printf substitution falls back to English for that key.
        for (key, value) in messages where Self.signatureMatches(key, value) { resolved[key] = value }
        self.messages = resolved
        compiled = resolved.mapValues(Self.compile)
        // Plural formats were validated from their raw stringsdict in loadPlurals;
        // the Foundation proxy text itself is the "%#@variable@" format key.
        self.plurals = plurals.filter { english[$0.key] != nil }
        self.pluralVariants = pluralVariants.filter { english[$0.key] != nil && plurals[$0.key] != nil }
    }
    init(bundle: Bundle = .main, preferences: [String] = Locale.preferredLanguages, override: String? = nil) {
        let approvedURL = bundle.url(forResource: "Localizations", withExtension: "json")
        let decoded = approvedURL.flatMap { try? Data(contentsOf: $0) }
            .flatMap { try? JSONDecoder().decode([String].self, from: $0) } ?? ["en"]
        // A registry entry without its .lproj is not shippable; English stays available.
        var approved = decoded.filter { Self.supportedTags.contains($0) && bundle.path(forResource: $0, ofType: "lproj") != nil }
        if !approved.contains("en") { approved.insert("en", at: 0) }
        let selection = Self.approvedOverride(override, approved: approved)
        let language = Self.resolve(override: selection, preferences: preferences, approved: approved)
        func directory(_ language: String) -> Bundle? { bundle.path(forResource: language, ofType: "lproj").flatMap(Bundle.init(path:)) }
        func load(_ language: String) -> [String: String] {
            guard let path = directory(language)?.path(forResource: "Localizable", ofType: "strings"),
                  let data = FileManager.default.contents(atPath: path),
                  let result = try? PropertyListSerialization.propertyList(from: data, format: nil) as? [String: String] else { return [:] }
            return result
        }
        let english = load("en")
        // Plural rules come only from the selected language. A missing or invalid
        // rule uses that language's validated .strings template, never mixed English.
        let plurals = Self.loadPluralData(directory(language), english: english)
        self.init(language: language, messages: language == "en" ? english : load(language), english: english, plurals: plurals.formats,
                  approved: approved, preferences: preferences, selection: selection, pluralVariants: plurals.variants)
    }
    private static let printfPattern = try! NSRegularExpression(pattern: #"%(?:\d+\$)?[-+ #0]*\d*(?:\.\d+)?(?:hh|h|ll|l|q|z|t|j)?[a-zA-Z@]"#)
    /// Same {n} tokens and printf conversions, with no stray braces or percent signs.
    static func signatureMatches(_ key: String, _ value: String) -> Bool {
        func stray(_ text: String) -> [Int] {
            let bare = tokenPattern.stringByReplacingMatches(in: text, range: NSRange(text.startIndex..., in: text), withTemplate: "")
            let percent = text.replacingOccurrences(of: "%%", with: "").filter { $0 == "%" }.count
            return [bare.filter { $0 == "{" }.count, bare.filter { $0 == "}" }.count, percent - formatSignature(text).count]
        }
        return tokens(key) == tokens(value) && formatSignature(key) == formatSignature(value) && stray(key) == stray(value)
    }
    /// Sorted printf conversions, ignoring literal %%. Used only at startup.
    static func formatSignature(_ value: String) -> [String] {
        let stripped = value.replacingOccurrences(of: "%%", with: "")
        return printfPattern.matches(in: stripped, range: NSRange(stripped.startIndex..., in: stripped))
            .compactMap { Range($0.range, in: stripped).map { String(stripped[$0]) } }.sorted()
    }
    static let pluralCategories: Set<String> = ["zero", "one", "two", "few", "many", "other"]
    /// Validate a stringsdict entry: one %#@variable@ plural rule whose variants
    /// all keep the key's printf conversion and include the mandatory "other".
    static func validPluralEntry(key: String, entry: Any) -> Bool {
        guard let entry = entry as? [String: Any], let format = entry["NSStringLocalizedFormatKey"] as? String else { return false }
        let variables = entry.keys.filter { $0 != "NSStringLocalizedFormatKey" }
        guard variables.count == 1, let name = variables.first, format == "%#@\(name)@",
              let rule = entry[name] as? [String: Any], rule["NSStringFormatSpecTypeKey"] as? String == "NSStringPluralRuleType",
              let type = rule["NSStringFormatValueTypeKey"] as? String,
              formatSignature(key).count == 1,
              formatSignature(key).first?.last.map(String.init) == type else { return false }
        let variants = rule.filter { $0.key != "NSStringFormatSpecTypeKey" && $0.key != "NSStringFormatValueTypeKey" }
        guard variants["other"] != nil, Set(variants.keys).isSubset(of: pluralCategories) else { return false }
        return variants.values.allSatisfy { ($0 as? String).map { tokens($0).isEmpty && formatSignature($0) == formatSignature(key) } ?? false }
    }
    /// Startup only: retain Foundation formats and validated category templates.
    /// New locales use frozen numeric rules; existing locales use platform rules.
    static func loadPlurals(_ directory: Bundle?, english: [String: String]) -> [String: String] {
        loadPluralData(directory, english: english).formats
    }
    private static func loadPluralData(_ directory: Bundle?, english: [String: String]) -> (formats: [String: String], variants: [String: [String: String]]) {
        guard let directory, let path = directory.path(forResource: "Localizable", ofType: "stringsdict"),
              let data = FileManager.default.contents(atPath: path),
              let raw = try? PropertyListSerialization.propertyList(from: data, format: nil) as? [String: Any] else { return ([:], [:]) }
        var result: [String: String] = [:]
        var variants: [String: [String: String]] = [:]
        for (key, entry) in raw where english[key] != nil && validPluralEntry(key: key, entry: entry) {
            result[key] = directory.localizedString(forKey: key, value: key, table: nil)
            let entry = entry as! [String: Any]
            let name = entry.keys.first { $0 != "NSStringLocalizedFormatKey" }!
            variants[key] = (entry[name] as! [String: Any]).filter { pluralCategories.contains($0.key) }.mapValues { $0 as! String }
        }
        return (result, variants)
    }
    /// Frozen CLDR cardinal rules for the next ten languages (both Serbian scripts).
    /// C numeric arguments have no written precision: 1 and 1.0 are identical,
    /// and 2.10 is 2.1. Parse the shortest decimal representation to avoid binary
    /// fraction artifacts in platform plural operands (notably Latvian 1.11).
    /// Existing locales retain Foundation selection. No resource work occurs here.
    /// The languages50 batch (bn … pa-Guru) uses the same numeric CLDR 49 path.
    private static let numericCardinalTags: Set<String> = ["bg", "sk", "hr", "lt", "sr-Latn", "sr-Cyrl", "sl", "et", "ms", "lv", "fil",
                                                           "bn", "ur", "ta", "te", "fa", "mr", "gu", "kn", "ml", "pa-Guru"]
    private static let operandLocale = Locale(identifier: "en_US_POSIX")
    static func numericCardinalCategory(_ language: String, _ value: CVarArg) -> String? {
        guard numericCardinalTags.contains(language) else { return nil }
        guard let number = value as? NSNumber else { return "other" }
        let n = abs(number.doubleValue)
        guard n.isFinite, let decimal = Decimal(string: String(n), locale: operandLocale) else { return "other" }
        let text = NSDecimalNumber(decimal: decimal).stringValue
        let fraction = text.split(separator: ".", omittingEmptySubsequences: false).dropFirst().first ?? ""
        let v = fraction.count, f10 = Int(fraction.suffix(1)) ?? 0, f100 = Int(fraction.suffix(2)) ?? 0
        let i = n.rounded(.down), i10 = i.truncatingRemainder(dividingBy: 10), i100 = i.truncatingRemainder(dividingBy: 100)
        let integer = n == i
        switch language {
        case "bg": return n == 1 ? "one" : "other"
        case "sk":
            if v != 0 { return "many" }
            return i == 1 ? "one" : (2...4).contains(i) ? "few" : "other"
        case "hr", "sr-Latn", "sr-Cyrl":
            if (v == 0 && i10 == 1 && i100 != 11) || (f10 == 1 && f100 != 11) { return "one" }
            if (v == 0 && (2...4).contains(i10) && !(12...14).contains(i100)) || ((2...4).contains(f10) && !(12...14).contains(f100)) { return "few" }
        case "lt":
            if integer && i10 == 1 && !(11...19).contains(i100) { return "one" }
            if integer && (2...9).contains(i10) && !(11...19).contains(i100) { return "few" }
            if fraction.contains(where: { $0 != "0" }) { return "many" }
        case "sl":
            if v != 0 || (3...4).contains(i100) { return "few" }
            return i100 == 1 ? "one" : i100 == 2 ? "two" : "other"
        case "et": return i == 1 && v == 0 ? "one" : "other"
        case "ms": return "other"
        case "lv":
            if (integer && (i10 == 0 || (11...19).contains(i100))) || (v == 2 && (11...19).contains(f100)) { return "zero" }
            if (integer && i10 == 1 && i100 != 11) || (v == 2 && f10 == 1 && f100 != 11) || (v != 2 && f10 == 1) { return "one" }
        case "fil":
            if (v == 0 && ((1...3).contains(i) || ![4.0, 6.0, 9.0].contains(i10))) || (v != 0 && ![4, 6, 9].contains(f10)) { return "one" }
        case "bn", "fa", "gu", "kn": return i == 0 || n == 1 ? "one" : "other"
        case "ur": return i == 1 && v == 0 ? "one" : "other"
        case "ta", "te", "mr", "ml": return n == 1 ? "one" : "other"
        case "pa-Guru": return n == 0 || n == 1 ? "one" : "other"
        default: break
        }
        return "other"
    }
    /// Locale-aware plural/printf formatting for a cataloged single-number key.
    func format(_ key: String, _ value: CVarArg, locale: Locale) -> String {
        if let variants = pluralVariants[key], let category = Self.numericCardinalCategory(language, value) {
            // Foundation's explicit-zero resource convention remains available.
            let selected = (value as? NSNumber)?.doubleValue == 0 && variants["zero"] != nil ? "zero" : category
            if let template = variants[selected] ?? variants["other"] {
                return String(format: template, locale: locale, value)
            }
        }
        return String(format: plurals[key] ?? messages[key] ?? key, locale: locale, value)
    }
    func hasPluralRule(_ key: String) -> Bool { plurals[key] != nil }
    func text(_ key: String, arguments: [String] = []) -> String {
        let template = messages[key] ?? key
        guard !arguments.isEmpty else { return template }
        // Approved resource templates are compiled once at startup. No regular
        // expression, resource read or locale selection occurs for a known key.
        let parts = compiled[key] ?? Self.compile(template)
        var output = ""
        for part in parts {
            switch part {
            case .text(let value): output += value
            case .argument(let index): output += arguments.indices.contains(index) ? arguments[index] : "{\(index)}"
            }
        }
        return output
    }
}

final class ZoneLocalization: ObservableObject {
    static let shared = ZoneLocalization()
    @Published private(set) var revision: UInt = 0
    static let didChange = Notification.Name("ZoneLanguageDidChange")
    private(set) static var startupOverride: String?
    static func configureAtStartup(override: String?) { startupOverride = override }
    private static let lock = NSRecursiveLock()
    private struct State {
        let catalog: ZoneCatalog
        let locale: Locale
        let integers: NumberFormatter
        init(catalog: ZoneCatalog) {
            self.catalog = catalog
            locale = Locale(identifier: catalog.language)
            integers = NumberFormatter(); integers.locale = locale
            integers.numberStyle = .decimal; integers.usesGroupingSeparator = false
            integers.maximumFractionDigits = 0
        }
    }
    private static var state = State(catalog: ZoneCatalog(override: startupOverride))
    static var catalog: ZoneCatalog { lock.lock(); defer { lock.unlock() }; return state.catalog }
    static var locale: Locale { lock.lock(); defer { lock.unlock() }; return state.locale }
    static var isRightToLeft: Bool { Locale.Language(identifier: catalog.language).characterDirection == .rightToLeft }
    /// Native, self-describing names for the approved picker choices.
    static let languageNames: [String: String] = Dictionary(uniqueKeysWithValues: catalog.approved.map { ($0, displayName($0)) })
    static func displayName(_ tag: String) -> String {
        let native = Locale(identifier: tag)
        let name = native.localizedString(forIdentifier: tag) ?? tag
        return name.prefix(1).uppercased(with: native) + name.dropFirst()
    }
    /// Explicit user action only. Swaps one fully validated cache; no resource
    /// work is added to camera delivery and no model/view identity is replaced.
    static func apply(override: String?, bundle: Bundle = .main, preferences: [String] = Locale.preferredLanguages) {
        precondition(Thread.isMainThread)
        let next = State(catalog: ZoneCatalog(bundle: bundle, preferences: preferences, override: override))
        lock.lock(); state = next; lock.unlock()
        shared.revision &+= 1
        NotificationCenter.default.post(name: didChange, object: nil)
    }
    static func integer(_ value: Int) -> String {
        lock.lock(); defer { lock.unlock() }
        return state.integers.string(from: NSNumber(value: value)) ?? String(value)
    }
    static func text(_ message: ZoneMessage) -> String { catalog.text(message.key, arguments: message.arguments) }
    static func format(_ key: String, _ value: CVarArg) -> String {
        lock.lock(); defer { lock.unlock() }
        return state.catalog.format(key, value, locale: state.locale)
    }
}

func L(_ message: ZoneMessage) -> String {
    ZoneLocalization.text(message)
}

/// Retained guidance keeps its source/arguments, so a language change can
/// translate the current message without guessing from already-rendered text.
func LM(_ message: ZoneMessage) -> ZoneMessage { message }

/// Plural-capable printf message, e.g. LF("%.1f seconds", delay). The key stays
/// the English catalog key; the selected locale picks the plural category.
func LF(_ key: StaticString, _ value: CVarArg) -> String {
    ZoneLocalization.format("\(key)", value)
}

/// Use only for already-dynamic display labels (never state or persistence IDs).
func localizedLabel(_ english: String) -> String { ZoneLocalization.catalog.text(english) }
