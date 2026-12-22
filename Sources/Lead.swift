import Foundation

/// A builder follows its lead for two settings: At the usage limit (Limit) and Levels Claude can pick (State.effortRange).
/// Each one, on its own: the session's own setting, when it has one; else, for a builder, its lead's, else that one's
/// lead's when it is a builder too, and so on up; else Settings. Looked up each time and never copied, so a change on a
/// lead counts for its builders at once.
///
/// The hooks do the same: limit-hook.py leads(), mode_from() and followers(), effort-hook.py range_from(). The two must
/// always give the same answer for the same state file: tools/lead-settings-test.py and tools/lead-settings-test.swift
/// check both on tools/lead-settings-cases.json.
enum Lead {
    /// What a builder has from its lead for each setting when it has none of its own: what Same as its lead means.
    struct Gives: Equatable {
        /// Its lead's name, as the Kit shows it. Empty when the Kit has none.
        let title: String
        /// The lead's At the usage limit setting (or the one it has from its own lead); `.follow`: none, so Settings.
        let limit: Limit.Mode
        /// The lead's Levels Claude can pick, in the same way; nil: none, so the range in Settings.
        let min: String?, max: String?
        var range: (min: String, max: String)? { if let min, let max { return (min, max) }; return nil }
    }

    /// How many open builders have this session's settings: one with a setting of its own does not count for it.
    struct Followers: Equatable {
        var limit = 0, range = 0
    }

    /// The record of the builder that a session is (`builders`), by its Remote Control id, or, for one from an older Kit,
    /// by its conversation's id. With more than one, the newest.
    private static func record(_ s: [String: Any], sid: String = "", cse: String) -> [String: Any]? {
        Limit.dicts(s["builders"]).filter { k, b in
            (!cse.isEmpty && (k == cse || b["cse"] as? String == cse)) || (!sid.isEmpty && k == sid)
        }.map(\.value).max { Limit.num($0["at"]) ?? 0 < Limit.num($1["at"]) ?? 0 }
    }

    /// The sessions whose setting this session has when it has none of its own, the nearest first. Empty for a session that
    /// is no builder, or a builder with no lead. A loop ends it.
    static func above(sid: String = "", cse: String, in s: [String: Any]) -> [String] {
        var out: [String] = [], seen: Set<String> = [cse.isEmpty ? sid : cse]
        var b = record(s, sid: sid, cse: cse)
        while let lead = b?["lead"] as? String, !lead.isEmpty, !seen.contains(lead) {
            out.append(lead)
            seen.insert(lead)
            b = record(s, cse: lead)
        }
        return out
    }

    /// A session above a builder, with its name: the one it has now, else the one in the builder's own record (an archived
    /// lead that the Kit no longer knows).
    struct Ref: Equatable {
        let id: String
        let title: String
    }

    /// The sessions above a builder with their names, the nearest first (above()).
    static func leads(_ t: Limit.Target, in s: [String: Any]) -> [Ref] {
        var b = record(s, sid: t.sid, cse: t.cse)
        return above(sid: t.sid, cse: t.cse, in: s).map { id in
            let now = (session(id, s)["title"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            let ref = Ref(id: id, title: now.nilIfEmpty ?? b?["lead_title"] as? String ?? "")
            b = record(s, cse: id)
            return ref
        }
    }

    /// The most characters of its lead's title that a builder's title starts with (effort-hook.py LEAD_CHARS).
    private static let leadChars = 40

    /// A builder's work, without its lead's name, for its line under its lead: the record's `work` while the session has
    /// the record's title; else its title with no lead's name in front (its lead's name now, or the record's, each whole
    /// or cut as builder.py cuts it); else its whole title.
    static func work(_ t: Limit.Target, in s: [String: Any]) -> String {
        guard let b = record(s, sid: t.sid, cse: t.cse) else { return t.title }
        if let w = (b["work"] as? String)?.nilIfEmpty, b["title"] as? String == t.title { return w }
        let mark = "Builder · "   // a builder's title can start with this, before its lead's name
        let title = t.title.hasPrefix(mark) ? String(t.title.dropFirst(mark.count)) : t.title
        let lead = session(b["lead"] as? String ?? "", s)["title"] as? String ?? ""
        var starts = [(b["start"] as? String ?? "").replacingOccurrences(of: mark, with: "")]
        for name in [lead, b["lead_title"] as? String ?? ""] where !name.isEmpty {
            let one = name.split(whereSeparator: \.isWhitespace).joined(separator: " ")
            starts.append(one + " · ")
            if one.count > leadChars {
                starts.append(one.prefix(leadChars - 1).trimmingCharacters(in: .whitespaces) + "… · ")
            }
        }
        for start in starts where !start.isEmpty && title.hasPrefix(start) && title.count > start.count {
            return String(title.dropFirst(start.count))
        }
        return title
    }

    private static func session(_ cse: String, _ s: [String: Any]) -> [String: Any] {
        (s["sessions"] as? [String: Any])?[cse] as? [String: Any] ?? [:]
    }

    /// A session known by its Remote Control id, with its conversation's id (its transcript's name) when the Kit knows it:
    /// a setting can be kept under either.
    private static func target(_ cse: String, _ s: [String: Any]) -> Limit.Target {
        let tp = session(cse, s)["transcript"] as? String ?? ""
        return Limit.Target(sid: tp.hasSuffix(".jsonl") ? String((tp as NSString).lastPathComponent.dropLast(6)) : "", cse: cse, title: "")
    }

    /// The nearest lead's At the usage limit setting, and whose it is; `.follow` and "": no lead above has one.
    private static func limitAbove(_ up: [String], _ s: [String: Any]) -> (mode: Limit.Mode, from: String) {
        for lead in up {
            let m = Limit.mode(target(lead, s), in: s)
            if m != .follow { return (m, lead) }
        }
        return (.follow, "")
    }

    private static func rangeAbove(_ up: [String], _ s: [String: Any]) -> (min: String, max: String, from: String)? {
        for lead in up { if let r = State.sessionEffortRange(lead, in: s) { return (r.min, r.max, lead) } }
        return nil
    }

    /// What a session does at the usage limit, and the lead it has that from ("" for its own setting, and for Settings,
    /// which is `.follow`). limit-hook.py mode_from().
    static func limit(_ t: Limit.Target, in s: [String: Any]) -> (mode: Limit.Mode, from: String) {
        let own = Limit.mode(t, in: s)
        return own != .follow ? (own, "") : limitAbove(above(sid: t.sid, cse: t.cse, in: s), s)
    }

    /// The levels Claude can pick for a session, and the session that has that range: itself, a lead, or "" for Settings.
    /// effort-hook.py range_from().
    static func range(_ cse: String, in s: [String: Any]) -> (min: String, max: String, from: String) {
        if let r = State.sessionEffortRange(cse, in: s) { return (r.min, r.max, cse) }
        if let r = rangeAbove(above(cse: cse, in: s), s) { return r }
        let r = State.effortRange(s["effort_range"]) ?? ("low", "max")
        return (r.min, r.max, "")
    }

    /// What Same as its lead gives this session now; nil when it is no builder, or has no lead.
    static func gives(_ t: Limit.Target, in s: [String: Any]) -> Gives? {
        let up = above(sid: t.sid, cse: t.cse, in: s)
        guard let lead = up.first else { return nil }
        let r = rangeAbove(up, s)
        return Gives(title: (session(lead, s)["title"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines),
                     limit: limitAbove(up, s).mode, min: r?.min, max: r?.max)
    }

    /// The open builders (not done, not archived) that have this session's settings: those whose way up comes to it
    /// before any session with a setting of its own. limit-hook.py followers().
    static func followers(_ cse: String, in s: [String: Any]) -> Followers {
        guard !cse.isEmpty else { return Followers() }
        var limit = Set<String>(), range = Set<String>()
        for b in Limit.dicts(s["builders"]).values {
            guard let x = b["cse"] as? String, !x.isEmpty, (Limit.num(b["done_at"]) ?? 0) == 0,
                  !((session(x, s)["app"] as? [String: Any])?["archived"] as? Bool ?? false) else { continue }
            let up = above(cse: x, in: s)
            guard let i = up.firstIndex(of: cse) else { continue }
            let between = [x] + up[..<i]
            if !between.contains(where: { Limit.mode(target($0, s), in: s) != .follow }) { limit.insert(x) }
            if !between.contains(where: { State.sessionEffortRange($0, in: s) != nil }) { range.insert(x) }
        }
        return Followers(limit: limit.count, range: range.count)
    }

    /// "its builder" or "its 3 builders": who a setting on a lead also counts for.
    static func builders(_ n: Int) -> String { n == 1 ? "its builder" : "its \(n) builders" }
}
