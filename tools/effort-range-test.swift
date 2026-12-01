// Tests Levels Claude can pick (State.effortRange, State.setEffortRange) on a temporary Kit folder and log, never the
// real ones: state.effort_range {"min", "max"} as the effort hook reads it, the full range as no key, a bad key read as
// the full range, an end picked past the other end, and the log line.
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

        try? JSONSerialization.data(withJSONObject: ["paused": false, "model": "m"]).write(to: State.file)
        check("no key: the full range", State.effortRange == ("low", "max"))
        State.setEffortRange("medium", "xhigh")
        let s = State.read()
        check("a narrowed range is written as min and max", (s["effort_range"] as? [String: String]) == ["min": "medium", "max": "xhigh"])
        check("other keys stay", s["model"] as? String == "m")
        check("it reads back", State.effortRange == ("medium", "xhigh"))
        State.setEffortRange("low", "max")
        check("the full range removes the key", State.read()["effort_range"] == nil && State.read()["model"] as? String == "m")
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

        print(fails == 0 ? "all passed" : "\(fails) failed")
        exit(fails == 0 ? 0 : 1)
    }
}
