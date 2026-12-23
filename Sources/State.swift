import Foundation
import ServiceManagement

/// The app's folder in Application Support. STTARK_KIT_DIR and STTARK_KIT_LOG point the code at a test folder and
/// log, as they do for the hooks; the drawing tool (tools/screenshot.swift) uses them. The app itself never sets them.
let supportDir: URL = {
    let env = ProcessInfo.processInfo.environment["STTARK_KIT_DIR"] ?? ""
    let u = !env.isEmpty ? URL(fileURLWithPath: env)
        : FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("SttarkClaudeKit")
    try? FileManager.default.createDirectory(at: u, withIntermediateDirectories: true)
    return u
}()
let hooksDir = supportDir.appendingPathComponent("hooks")
let logURL: URL = {
    let env = ProcessInfo.processInfo.environment["STTARK_KIT_LOG"] ?? ""
    return !env.isEmpty ? URL(fileURLWithPath: env)
        : FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/sttark-claude-kit.log")
}()

/// One line in the same log the hook writes, so everything is in one place.
func note(_ s: String) { logLine("app", s) }

/// A log line under its first word, padded as the hooks pad theirs ("app    ", "limit  ").
func logLine(_ tag: String, _ s: String) {
    let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH:mm:ss"
    let line = f.string(from: Date()) + " " + tag.padding(toLength: max(6, tag.count), withPad: " ", startingAt: 0) + " " + s + "\n"
    if let h = try? FileHandle(forWritingTo: logURL) {
        h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); try? h.close()
    } else {
        try? line.write(to: logURL, atomically: true, encoding: .utf8)
    }
}

struct Session {
    /// The key in state.sessions: the Remote Control id (cse_…).
    let id: String
    /// Claude Code's own id for the session: its transcript's file name. Empty when not known.
    var sid: String = ""
    var title: String
    let level: String
    let reason: String
    let manual: Bool
    let at: Date
    /// From the Claude app, checked every minute: the link, and when Claude finished a reply you haven't read yet.
    var url: String = ""
    var waitingSince: Date? = nil
    var why: String = ""
    /// Claude needs you (blocked, or the reply asks you); otherwise just not opened yet.
    var needsYou = false
    /// The folder it works in (a full path; it stays on this Mac), from its saved conversation. Empty when not known.
    var folder: String = ""
    /// The levels Auto effort can pick for this session when it has its own range; nil: the range in Settings.
    var ownRange: (min: String, max: String)? = nil
}

/// The folder a session works in: the last "cwd" its saved conversation names, read from the end of the file (else its
/// start), as effort-hook.py's archived list reads it. Kept 5 minutes for each file, so a reload reads no file again.
enum Folders {
    private static var cache: [String: (folder: String, at: Date)] = [:]
    private static let lock = NSLock()
    private static let cwd = try! NSRegularExpression(pattern: #""cwd": ?"((?:[^"\\]|\\.)*)""#)

    static func of(transcript: String) -> String {
        guard transcript.hasSuffix(".jsonl") else { return "" }
        lock.lock(); defer { lock.unlock() }
        if let c = cache[transcript], -c.at.timeIntervalSinceNow < 300 { return c.folder }
        let f = read(transcript)
        cache[transcript] = (f, Date())
        return f
    }

    /// The last cwd in the file's last 64 KB (nearly every line has one), else its last 256 KB, else its first 256 KB;
    /// "" when there is none or no file.
    static func read(_ path: String) -> String {
        guard let h = FileHandle(forReadingAtPath: path) else { return "" }
        defer { try? h.close() }
        let size = (try? h.seekToEnd()) ?? 0
        var parts: [(start: UInt64, length: UInt64)] = [(size > 65536 ? size - 65536 : 0, 65536)]
        if size > 65536 { parts.append((size > 262144 ? size - 262144 : 0, 262144)) }
        if size > 262144 { parts.append((0, 262144)) }
        for (start, length) in parts {
            guard (try? h.seek(toOffset: start)) != nil, let d = try? h.read(upToCount: Int(length)) else { continue }
            let text = String(decoding: d, as: UTF8.self)
            guard let m = cwd.matches(in: text, range: NSRange(text.startIndex..., in: text)).last,
                  let r = Range(m.range(at: 1), in: text) else { continue }
            let raw = "\"" + text[r] + "\""
            if let s = try? JSONSerialization.jsonObject(with: Data(raw.utf8), options: .fragmentsAllowed) as? String { return s }
        }
        return ""
    }
}

/// The state file the hook and the app share: {"paused": bool, "sessions": {id: {...}}}.
/// Both sides take the same lock before writing.
enum State {
    static let file = supportDir.appendingPathComponent("state.json")

    static func read() -> [String: Any] {
        (try? JSONSerialization.jsonObject(with: Data(contentsOf: file))) as? [String: Any] ?? [:]
    }

    static func change(_ edit: (inout [String: Any]) -> Void) {
        let fd = open(file.path + ".lock", O_CREAT | O_RDWR, 0o644)
        guard fd >= 0 else { return }
        flock(fd, LOCK_EX)
        defer { flock(fd, LOCK_UN); close(fd) }
        var s = read()
        edit(&s)
        if let d = try? JSONSerialization.data(withJSONObject: s, options: [.prettyPrinted]) {
            try? d.write(to: file, options: .atomic)
        }
    }

    static var paused: Bool { read()["paused"] as? Bool ?? false }

    static func setPaused(_ on: Bool) {
        change { $0["paused"] = on }
        note(on ? "auto effort turned off for every session" : "auto effort turned on")
    }

    /// Manual on or off for one session: KitActions.setAuto, from the window or the phone (`origin`, for the log).
    static func setManual(_ id: String, _ on: Bool, by origin: KitActions.Origin) {
        change { s in
            var all = s["sessions"] as? [String: Any] ?? [:]
            var x = all[id] as? [String: Any] ?? [:]
            x["manual"] = on
            if !on {   // the current level, the server's latest change and an /effort until now become the starting point again
                x.removeValue(forKey: "sent")
                x.removeValue(forKey: "seen_id")
                x["effort_at"] = Date().timeIntervalSince1970
            }
            all[id] = x
            s["sessions"] = all
        }
        note("\(id) set to \(on ? "Manual" : "Auto") (\(origin.rawValue))")
    }

    /// The models the hook can use: the two newest Haiku and two newest Sonnet, as the hook last listed them.
    static var models: [(id: String, label: String)] {
        (read()["models"] as? [[String: String]] ?? []).compactMap { m in
            guard let id = m["id"], let label = m["label"] else { return nil }
            return (id, label)
        }
    }

    /// The model that picks the level: "sonnet" or "haiku", which follows each new model of that line, or the id of an
    /// older model, which stays. Claude Code takes each as it is (`claude --model`). No pick means the newest Sonnet.
    static var model: String { read()["model"] as? String ?? "sonnet" }

    static func setModel(_ id: String) {
        change { $0["model"] = id }
        note("model set to \(id)")
    }

    /// The menu of models that pick the level: the two lines, each with its newest version now, then the older models by
    /// name. The newest of a line has no entry by its own name, because a pick of it follows the line. A saved id that is
    /// not in the menu (an older model that left the list) keeps an entry, so the menu always shows the pick.
    static func modelMenu(_ models: [(id: String, label: String)], pick: String) -> (lines: [(id: String, label: String)], older: [(id: String, label: String)]) {
        var lines: [(id: String, label: String)] = [], older: [(id: String, label: String)] = []
        for (line, name) in [("sonnet", "Sonnet"), ("haiku", "Haiku")] {
            let mine = models.filter { $0.id.hasPrefix("claude-\(line)-") }   // newest first, as the hook lists them
            let notes = [mine.first?.label.replacingOccurrences(of: name + " ", with: ""), line == "sonnet" ? "recommended" : nil].compactMap { $0 }
            lines.append((line, "Newest \(name)" + (notes.isEmpty ? "" : " (\(notes.joined(separator: ", ")))")))
            older += mine.dropFirst()
        }
        if !(lines + older).contains(where: { $0.id == pick }) { older.append((pick, SessionModel.names(pick))) }
        return (lines, older)
    }

    /// The levels Auto effort and agents may get, lowest first ("low" … "max"): state.effort_range {"min", "max"}. No key,
    /// a level the Kit doesn't know, or a min above the max reads as the full range. The effort hook reads the same key.
    static var effortRange: (min: String, max: String) { effortRange(read()["effort_range"]) ?? ("low", "max") }

    /// A range of levels from an effort_range value {"min", "max"}; nil when it is not one (no value, a field missing, a
    /// level the Kit doesn't know, a min above the max). The effort hook reads it the same way (range_value()).
    static func effortRange(_ v: Any?) -> (min: String, max: String)? {
        let r = v as? [String: Any]
        let lo = r?["min"] as? String ?? "", hi = r?["max"] as? String ?? ""
        guard let a = K.levels.firstIndex(of: lo), let b = K.levels.firstIndex(of: hi), a <= b else { return nil }
        return (lo, hi)
    }

    /// One session's own range (effort_range in its record): it replaces the range in Settings for the session and for
    /// each agent it starts. Nil: none, so Same as Settings, or for a builder Same as its lead (Lead.range()). A bad value
    /// reads as none, as the hook reads it.
    static func sessionEffortRange(_ id: String, in s: [String: Any]? = nil) -> (min: String, max: String)? {
        effortRange(((s ?? read())["sessions"] as? [String: Any])?[id].flatMap { $0 as? [String: Any] }?["effort_range"])
    }

    /// Sets one session's own range, or none (nil: Same as Settings, or Same as its lead), and logs the change as the
    /// hook does (effort-hook.py set_range()): "range  cse_… medium-xhigh, its own (window)". KitActions.setRange runs it.
    /// True when it changed.
    @discardableResult
    static func setSessionEffortRange(_ id: String, _ r: (min: String, max: String)?, by origin: KitActions.Origin) -> Bool {
        if let r, !(K.levels.contains(r.min) && K.levels.contains(r.max)) { return false }
        var changed = false, builder = false
        change { s in
            builder = !Lead.above(cse: id, in: s).isEmpty
            var all = s["sessions"] as? [String: Any] ?? [:]
            var x = all[id] as? [String: Any] ?? [:]
            let before = effortRange(x["effort_range"])
            guard before.map({ [$0.min, $0.max] }) != r.map({ [$0.min, $0.max] }) else { return }
            changed = true
            if let r {
                x["effort_range"] = ["min": r.min, "max": r.max, "by": origin.rawValue, "set_at": Date().timeIntervalSince1970] as [String: Any]
            } else { x.removeValue(forKey: "effort_range") }
            all[id] = x
            s["sessions"] = all
        }
        if changed { logLine("range", "\(id) " + (r.map { "\($0.min)-\($0.max), its own" } ?? (builder ? "same as its lead" : "same as Settings")) + " (\(origin.rawValue))") }
        return changed
    }

    /// The range after one end is picked in Settings: an end picked past the other end moves the other end with it,
    /// so the lowest level is never above the highest.
    static func effortRange(_ now: (min: String, max: String), from: String? = nil, to: String? = nil) -> (min: String, max: String) {
        let i = { (l: String) in K.levels.firstIndex(of: l) ?? 0 }
        var lo = from ?? now.min, hi = to ?? now.max
        if i(lo) > i(hi) { if from != nil { hi = lo } else { lo = hi } }
        return (lo, hi)
    }

    /// Saves the range; the full range removes the key, so a Mac that never narrowed it has the state it had before.
    static func setEffortRange(_ min: String, _ max: String, by origin: KitActions.Origin = .window) {
        guard K.levels.contains(min), K.levels.contains(max) else { return }
        let before = effortRange
        guard before != (min, max) else { return }
        change { s in
            if min == K.levels.first! && max == K.levels.last! { s.removeValue(forKey: "effort_range") }
            else { s["effort_range"] = ["min": min, "max": max] }
        }
        note("effort range \(min)-\(max) (\(origin.rawValue))")
    }

    /// Asks the hook for the current list of models. Runs off the main thread; it calls the API.
    static func refreshModels(done: @escaping () -> Void = {}) {
        DispatchQueue.global().async {
            Updater.run("/usr/bin/python3", [hooksDir.appendingPathComponent("effort-hook.py").path, "--models"])
            DispatchQueue.main.async(execute: done)
        }
    }

    /// Sessions seen in the last `hours`, newest first. Archived ones are left out.
    /// The Claude app's session list as the Kit last read it (every 10 seconds while the window or the menu is open,
    /// every minute otherwise): when it was read, and each session by id. Nil when older than 15 minutes.
    static func appList(_ state: [String: Any]? = nil) -> (at: Double, items: [String: [String: Any]])? {
        let list = (state ?? read())["app_list"] as? [String: Any]
        guard let at = Limit.num(list?["at"]), Date().timeIntervalSince1970 - at < 15 * 60 else { return nil }
        var items: [String: [String: Any]] = [:]
        for x in list?["sessions"] as? [[String: Any]] ?? [] { if let id = x["id"] as? String { items[id] = x } }
        return (at, items)
    }

    static func sessions(hours: Double = 12) -> [Session] {
        let state = read()
        let all = state["sessions"] as? [String: [String: Any]] ?? [:]
        let list = appList(state)
        let cutoff = Date().addingTimeInterval(-hours * 3600)
        return all.compactMap { id, x in
            let at = Date(timeIntervalSince1970: x["at"] as? Double ?? 0)
            guard at > cutoff, !((x["app"] as? [String: Any])?["archived"] as? Bool ?? false) else { return nil }
            let t = (x["title"] as? String ?? "").trimmingCharacters(in: .whitespaces)
            var s = Session(id: id, title: t.isEmpty ? "Session " + id.suffix(6) : t,
                            level: x["level"] as? String ?? "?", reason: x["reason"] as? String ?? "",
                            manual: x["manual"] as? Bool ?? false, at: at)
            s.ownRange = effortRange(x["effort_range"])
            if let tp = x["transcript"] as? String, tp.hasSuffix(".jsonl") {
                s.sid = String((tp as NSString).lastPathComponent.dropLast(6))
                s.folder = Folders.of(transcript: tp)
            }
            let iso = ISO8601DateFormatter()
            iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            let a = x["app"] as? [String: Any]
            if let a {
                s.url = a["url"] as? String ?? ""
                s.why = a["why"] as? String ?? ""
                s.needsYou = a["needs"] as? Bool ?? false
                if (s.needsYou || (a["unseen"] as? Bool ?? false)), !(a["working"] as? Bool ?? true),
                   let d = iso.date(from: a["last_event_at"] as? String ?? "") {
                    s.waitingSince = d
                }
            }
            // the app's list, when it is newer than the minute's check of this session: its name now, and whether
            // Claude works again (then it no longer waits on you) or asks you something
            if let list, let item = list.items[id] {
                if let t = (item["title"] as? String)?.trimmingCharacters(in: .whitespaces), !t.isEmpty { s.title = t }
                if list.at > Limit.num(a?["checked"]) ?? 0 {
                    switch item["bucket"] as? String ?? "" {
                    case "working":
                        s.needsYou = false; s.waitingSince = nil; s.why = ""
                    case "blocked" where item["unread"] as? Bool ?? false:
                        s.needsYou = true
                        if s.why.isEmpty { s.why = "waiting on your answer or permission" }
                        s.waitingSince = s.waitingSince
                            ?? iso.date(from: item["last"] as? String ?? "") ?? ISO8601DateFormatter().date(from: item["last"] as? String ?? "")
                    default: break
                    }
                }
            }
            return s
        }.sorted { ($0.at, $1.title, $1.id) > ($1.at, $0.title, $0.id) }   // a full key: the state is a dictionary, with no order
    }
}

/// Copies the hook scripts out of the app and adds them to Claude Code's settings.
/// Runs on every launch, so an update brings new scripts and a removed hook comes back.
enum Setup {
    static var claudeFound: Bool {
        FileManager.default.isExecutableFile(atPath: FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent(".local/bin/claude").path)
    }

    @discardableResult
    static func install() -> String {
        let fm = FileManager.default
        guard let src = Bundle.main.resourceURL?.appendingPathComponent("hooks") else { return "no hooks in the app" }
        try? fm.createDirectory(at: hooksDir, withIntermediateDirectories: true)
        for name in (try? fm.contentsOfDirectory(atPath: src.path)) ?? [] where name.hasSuffix(".py") || name.hasSuffix(".sh") || name.hasSuffix(".js") || name.hasSuffix(".pem") {
            let to = hooksDir.appendingPathComponent(name)
            if fm.contentsEqual(atPath: src.appendingPathComponent(name).path, andPath: to.path) { continue }
            try? fm.removeItem(at: to)
            try? fm.copyItem(at: src.appendingPathComponent(name), to: to)
            try? fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: to.path)
        }
        // The Sttark skills (Resources/skills/<name>/SKILL.md), copied whole, so a skill the Kit drops goes too.
        // install-hooks.py puts them in ~/.claude/skills while the Sttark working rules switch is on.
        if let skills = Bundle.main.resourceURL?.appendingPathComponent("skills"), fm.fileExists(atPath: skills.path) {
            let to = supportDir.appendingPathComponent("skills")
            try? fm.removeItem(at: to)
            try? fm.copyItem(at: skills, to: to)
        }
        let out = Updater.run("/usr/bin/python3", [hooksDir.appendingPathComponent("install-hooks.py").path])
        let r = out.1.trimmingCharacters(in: .whitespacesAndNewlines)
        if r != "unchanged" { note("hooks: \(r)") }
        return r
    }

    static func remove() {
        let r = Updater.run("/usr/bin/python3", [hooksDir.appendingPathComponent("install-hooks.py").path, "--remove"])
        note("hooks: \(r.1.trimmingCharacters(in: .whitespacesAndNewlines))")
    }

    /// Start at login, from the copy in an Applications folder. A copy run from anywhere else (a test build)
    /// never takes it over, and the Applications copy takes it back. Set once per copy, so turning it off in
    /// System Settings > General > Login Items sticks.
    static func loginItem() {
        let d = UserDefaults.standard
        let here = Bundle.main.bundlePath
        guard here.hasSuffix(".app"), here.contains("/Applications/"), d.string(forKey: "loginItemPath") != here else { return }
        try? SMAppService.mainApp.unregister()   // drops one another copy registered
        try? SMAppService.mainApp.register()
        d.set(here, forKey: "loginItemPath")
        note("starts at login from \(here)")
    }
}
