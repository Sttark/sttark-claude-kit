// Tests Levels Claude can pick (State.effortRange, State.setEffortRange) on a temporary Kit folder and log, never the
// real ones: state.effort_range {"min", "max"} as the effort hook reads it, the full range as no key, a bad key read as
// the full range, an end picked past the other end, and the log line. Model that picks the level (State.model, setModel,
// modelMenu): no key as the newest Sonnet, a line saved by its name, and what the menu lists. Then a session's own range (sessions[cse].effort_range,
// State.sessionEffortRange, State.setSessionEffortRange): saved with who and when, read back on the row, Same as Settings,
// a bad value, its `range` log line, the phone's result values (KitActions.Values) and its Events page line.
// Run from the repo root:
//   swiftc -parse-as-library -o /tmp/effort-range-test tools/effort-range-test.swift $(ls Sources/*.swift | grep -v main.swift) && /tmp/effort-range-test
import Foundation

@main struct EffortRangeTest {
    static func main() {
        // the Kit folder and the log are read once, so they are set before the first use of either
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("kit-effortrangetest-\(getpid())")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        setenv("STTARK_KIT_DIR", dir.path, 1)
        setenv("STTARK_KIT_LOG", dir.appendingPathComponent("log").path, 1)
        defer { try? FileManager.default.removeItem(at: dir) }
        var fails = 0
        func check(_ name: String, _ ok: Bool) { print((ok ? "ok   " : "FAIL ") + name); if !ok { fails += 1 } }
        func same(_ a: (min: String, max: String)?, _ b: (String, String)) -> Bool { a.map { $0.min == b.0 && $0.max == b.1 } ?? false }

        try? JSONSerialization.data(withJSONObject: ["paused": false, "model": "m"]).write(to: State.file)
        check("no key: the full range", State.effortRange == ("low", "max"))
        State.setEffortRange("medium", "xhigh")
        let s = State.read()
        check("a narrowed range is written as min and max", (s["effort_range"] as? [String: String]) == ["min": "medium", "max": "xhigh"])
        check("other keys stay", s["model"] as? String == "m")
        check("it reads back", State.effortRange == ("medium", "xhigh"))
        State.setEffortRange("low", "max")
        check("the full range removes the key", State.read()["effort_range"] == nil && State.read()["model"] as? String == "m")
        State.change { $0.removeValue(forKey: "model") }
        check("no model key: the newest Sonnet", State.model == "sonnet")
        State.setModel("haiku")
        check("a picked line is saved as Claude Code's name for it", State.read()["model"] as? String == "haiku" && State.model == "haiku")
        func menu(_ ids: [(id: String, label: String)], _ pick: String) -> [[String]] {
            let m = State.modelMenu(ids, pick: pick)
            return [m.lines.map { "\($0.id): \($0.label)" }, m.older.map { "\($0.id): \($0.label)" }]
        }
        let four = [("claude-haiku-9-1", "Haiku 9.1"), ("claude-haiku-9", "Haiku 9"), ("claude-sonnet-9-2", "Sonnet 9.2"), ("claude-sonnet-9-1", "Sonnet 9.1")]
        let lines = ["sonnet: Newest Sonnet (9.2, recommended)", "haiku: Newest Haiku (9.1)"]
        check("the menu: each line with its version, then only the older models", menu(four, "sonnet") == [lines, ["claude-sonnet-9-1: Sonnet 9.1", "claude-haiku-9: Haiku 9"]])
        check("an older model picked by name adds nothing", menu(four, "claude-haiku-9") == menu(four, "sonnet"))
        check("a picked model that left the list keeps its entry", menu(four, "claude-sonnet-9")[1].last == "claude-sonnet-9: Sonnet 9")
        check("no list yet: the two lines", menu([], "sonnet") == [["sonnet: Newest Sonnet (recommended)", "haiku: Newest Haiku"], []])
        State.setEffortRange("low", "huge")
        check("a level the Kit doesn't know is not saved", State.read()["effort_range"] == nil)

        State.change { $0["effort_range"] = ["min": "high", "max": "low"] }
        check("min above max reads as the full range", State.effortRange == ("low", "max"))
        State.change { $0["effort_range"] = "medium" }
        check("a bad key reads as the full range", State.effortRange == ("low", "max"))

        check("From above To moves To up", State.effortRange(("medium", "high"), from: "max") == ("max", "max"))
        check("To below From moves From down", State.effortRange(("high", "max"), to: "low") == ("low", "low"))
        check("an end in the range leaves the other", State.effortRange(("low", "max"), from: "medium") == ("medium", "max"))
        check("one level is a range", State.effortRange(("high", "high"), to: "high") == ("high", "high"))

        let log = (try? String(contentsOf: dir.appendingPathComponent("log"), encoding: .utf8)) ?? ""
        check("logs each change", log.contains("app    effort range medium-xhigh (window)") && log.contains("app    effort range low-max (window)"))
        check("logs only changes", log.components(separatedBy: "effort range").count == 3)

        // One session's own range: sessions[cse].effort_range, which replaces the range in Settings for that session
        let cse = "cse_01RANGEtest", other = "cse_01OTHERtest"
        let now = Date().timeIntervalSince1970
        try? JSONSerialization.data(withJSONObject: ["effort_range": ["min": "medium", "max": "xhigh"], "sessions": [
            cse: ["title": "Press 3 job report", "level": "high", "at": now],
            other: ["title": "Supplier quote", "level": "high", "at": now]]]).write(to: State.file)
        check("session: no key is Same as Settings", State.sessionEffortRange(cse) == nil)
        check("session: the row says Same as Settings", State.sessions(hours: 1).first { $0.id == cse }?.ownRange == nil)
        check("session: its own range is saved", State.setSessionEffortRange(cse, ("high", "max"), by: .window))
        let x = (State.read()["sessions"] as? [String: Any])?[cse] as? [String: Any] ?? [:]
        let r = x["effort_range"] as? [String: Any] ?? [:]
        check("session: min, max, by and when", r["min"] as? String == "high" && r["max"] as? String == "max"
              && r["by"] as? String == "window" && Limit.num(r["set_at"]) != nil)
        check("session: the rest of its record stays", x["title"] as? String == "Press 3 job report" && x["level"] as? String == "high")
        check("session: it reads back", same(State.sessionEffortRange(cse), ("high", "max")))
        check("session: the row has it", same(State.sessions(hours: 1).first { $0.id == cse }?.ownRange, ("high", "max")))
        check("session: another session is still Same as Settings", State.sessionEffortRange(other) == nil)
        check("session: the range in Settings is not changed", State.effortRange == ("medium", "xhigh"))
        check("session: the same range again is no change", !State.setSessionEffortRange(cse, ("high", "max"), by: .window))
        check("session: a level the Kit doesn't know is not saved", !State.setSessionEffortRange(cse, ("high", "huge"), by: .phone)
              && same(State.sessionEffortRange(cse), ("high", "max")))
        check("session: Same as Settings removes it", State.setSessionEffortRange(cse, nil, by: .phone) && State.sessionEffortRange(cse) == nil
              && ((State.read()["sessions"] as? [String: Any])?[cse] as? [String: Any])?["title"] as? String == "Press 3 job report")
        State.change { s in
            var all = s["sessions"] as! [String: Any]
            var y = all[cse] as! [String: Any]
            y["effort_range"] = ["min": "max", "max": "low"]
            all[cse] = y; s["sessions"] = all
        }
        check("session: a bad value reads as Same as Settings", State.sessionEffortRange(cse) == nil)
        let log2 = (try? String(contentsOf: dir.appendingPathComponent("log"), encoding: .utf8)) ?? ""
        check("session: logs as the hook does", log2.contains("range  cse_01RANGEtest high-max, its own (window)")
              && log2.contains("range  cse_01RANGEtest same as Settings (phone)") && log2.components(separatedBy: "range  cse_").count == 3)

        // the phone's result values, and the Events page line
        check("result: its own range", NSDictionary(dictionary: KitActions.Values(range: .own("high", "max")).json)
              .isEqual(to: ["effort_range": ["min": "high", "max": "max"]]))
        check("result: Same as Settings is null", KitActions.Values(range: .settings).json["effort_range"] is NSNull)
        check("Range from a pair", KitActions.Range(("low", "high")) == .own("low", "high") && KitActions.Range(nil) == .settings)
        let f = DateFormatter(); f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        var names = Events.Names(); names.byCse[cse] = "Press 3 job report"
        let e1 = Events.kitLine(f.string(from: Date()) + " range  cse_01RANGEtest medium-xhigh, its own (window)", names)
        check("events: its own range", e1?.text == "Levels Claude can pick: Medium to Extra, only for this session"
              && e1?.detail == ["From the Kit window."] && e1?.session == cse)
        let e2 = Events.kitLine(f.string(from: Date()) + " range  cse_01RANGEtest same as Settings (command)", names)
        check("events: Same as Settings", e2?.text == "Levels Claude can pick: same as Settings" && e2?.detail == ["From the claude-effort-range command."])
        let e3 = Events.kitLine(f.string(from: Date()) + " range  cse_01RANGEtest high-high, its own (phone)", names)
        check("events: one level", e3?.text == "Levels Claude can pick: High only, only for this session" && e3?.detail == ["From the phone."])

        print(fails == 0 ? "all passed" : "\(fails) failed")
        exit(fails == 0 ? 0 : 1)
    }
}
