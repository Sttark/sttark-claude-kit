import Foundation

/// "Model for new sessions": the model a new Claude Code session on this Mac starts on when nobody picked one for it.
/// session-model.py decides it and writes it in Claude Code's settings: the newest Opus unless the person picked
/// another one, after it checked the price and tried the model once. The app runs it after the day's list of models,
/// each minute (a model that stopped a session goes back at once), and at a pick in Settings, and shows its news once.
enum SessionModel {
    static let newest = "newest", leave = "leave", own = "own"

    struct Status {
        /// What the menu shows: newest, leave, own (a model the person set in Claude Code), or a model's id.
        var pick = SessionModel.newest
        /// The one line under the title: which model that is now, or why a newer one is not used.
        var line = ""
        var warn = false
        var models: [(id: String, label: String)] = []
        var own = ""
        var news: String? = nil
    }

    static var script: String { hooksDir.appendingPathComponent("session-model.py").path }
    /// The name of the model that a pick tries now; the menu waits for it.
    private(set) static var trying: String?
    private static let queue = DispatchQueue(label: "session-model")

    static func parse(_ out: String) -> Status? {
        guard let last = out.split(separator: "\n").last,
              let d = (try? JSONSerialization.jsonObject(with: Data(last.utf8))) as? [String: Any],
              let pick = d["pick"] as? String else { return nil }
        return Status(pick: pick, line: d["line"] as? String ?? "", warn: d["warn"] as? Bool ?? false,
                      models: (d["models"] as? [[String: Any]] ?? []).compactMap { m in
                          (m["id"] as? String).map { ($0, m["label"] as? String ?? $0) }
                      },
                      own: d["own"] as? String ?? "", news: d["news"] as? String)
    }

    @discardableResult
    private static func ask(_ args: String...) -> Status? { parse(Updater.run("/usr/bin/python3", [script] + args).1) }

    static var status: Status {
        var s = ask("--status") ?? Status()
        if let t = trying { s.line = "Trying \(t) on this Mac…"; s.warn = false }
        return s
    }

    /// After the day's list (--run), and each minute (--check). One at a time, off the main thread.
    static func update(_ how: String) {
        guard !KitDefaults.test else { return }
        queue.async { if let name = ask(how)?.news { tell(name) } }
    }

    /// The person's pick in Settings. A model is tried first, which takes a few seconds.
    static func pick(_ id: String, name: String, done: @escaping () -> Void) {
        guard id != own else { return }
        if id != leave { trying = name }
        queue.async {
            ask("--choose", id)
            DispatchQueue.main.async { trying = nil; done() }
        }
    }

    static func tell(_ name: String) {
        note("new sessions start on \(name)")
        Updater.post("defaults-model", "New Claude Code sessions now start on \(name)",
                     "Sessions that run keep their model. To pick another one, use Model for new sessions in Sttark Claude Kit > Settings. Click to open it.")
    }

    /// Model ids in a log line as names: claude-opus-5-5 → Opus 5.5.
    static func names(_ text: String) -> String {
        guard let re = try? NSRegularExpression(pattern: "claude-([a-z]+)-(\\d+)(?:-(\\d{1,2}))?(?:-\\d{8})?(?![\\w-])") else { return text }
        var out = text
        for m in re.matches(in: text, range: NSRange(text.startIndex..., in: text)).reversed() {
            func part(_ i: Int) -> String? { Range(m.range(at: i), in: text).map { String(text[$0]) } }
            guard let all = Range(m.range, in: out), let line = part(1), let major = part(2) else { continue }
            out.replaceSubrange(all, with: line.capitalized + " " + major + (part(3).map { "." + $0 } ?? ""))
        }
        return out
    }
}
