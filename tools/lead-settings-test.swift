// Tests that a builder follows its lead for At the usage limit and Levels Claude can pick in the app (Sources/Lead.swift),
// on a temporary Kit folder and log, never the real ones. First tools/lead-settings-cases.json, the cases that
// tools/lead-settings-test.py runs on the hooks too, so the app and the hooks always give the same answer. Then what the
// window and the phone show and log: the row of a builder and of its lead, and a setting on the builder that its lead has.
// Run from the repo root:
//   swiftc -parse-as-library -o /tmp/lead-settings-test tools/lead-settings-test.swift $(ls Sources/*.swift | grep -v main.swift) && /tmp/lead-settings-test
import Foundation

@main struct LeadSettingsTest {
    static func main() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("kit-leadtest-\(getpid())")
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        let log = dir.appendingPathComponent("log")
        setenv("STTARK_KIT_DIR", dir.path, 1)
        setenv("STTARK_KIT_LOG", log.path, 1)
        defer { try? FileManager.default.removeItem(at: dir) }
        var fails = 0
        func check(_ name: String, _ ok: Bool, _ detail: @autoclosure () -> String = "") {
            print((ok ? "ok   " : "FAIL ") + name + (ok ? "" : "  -- " + detail())); if !ok { fails += 1 }
        }
        func json(_ x: Any) -> String { (try? JSONSerialization.data(withJSONObject: x, options: [.sortedKeys])).flatMap { String(data: $0, encoding: .utf8) } ?? "?" }

        let file = try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: "tools/lead-settings-cases.json"))) as! [String: Any]
        for c in file["cases"] as! [[String: Any]] {
            let s = c["state"] as! [String: Any]
            for (cse, want) in (c["want"] as! [String: [String: Any]]).sorted(by: { $0.key < $1.key }) {
                let tp = ((s["sessions"] as? [String: Any])?[cse] as? [String: Any])?["transcript"] as? String ?? ""
                let sid = tp.isEmpty ? "" : String((tp as NSString).lastPathComponent.dropLast(6))
                let m = Lead.limit(Limit.Target(sid: sid, cse: cse, title: ""), in: s), r = Lead.range(cse, in: s), n = Lead.followers(cse, in: s)
                var limit: [Any] = ["follow", NSNull(), m.from]
                if case .hold(let at) = m.mode { limit = ["hold", at, m.from] } else if m.mode == .credits { limit = ["credits", NSNull(), m.from] }
                let got: [String: Any] = ["limit": limit, "range": [r.min, r.max, r.from], "builders": [n.limit, n.range]]
                check("\(c["name"]!): \(cse)", json(got) == json(want), json(got) + ", not " + json(want))
            }
        }

        // the rows that the window and the phone show
        let now = Date().timeIntervalSince1970
        let lead = "cse_01LeadPress2Board", one = "cse_01BuildRollCount", two = "cse_01BuildLabelSizes"
        func session(_ t: String) -> [String: Any] { ["title": t, "level": "high", "at": now - 60, "app": ["working": true, "checked": now]] }
        try JSONSerialization.data(withJSONObject: [
            "sessions": [lead: session("Press 2 job board"), one: session("Press 2 job board · Roll count"), two: session("Press 2 job board · Label sizes")],
            "builders": [one: ["cse": one, "lead": lead, "at": now], two: ["cse": two, "lead": lead, "at": now]],
            "limit_modes": [lead: ["mode": "hold", "at": 100, "cse": lead, "set_at": now]],
        ] as [String: Any]).write(to: dir.appendingPathComponent("state.json"))
        func row(_ id: String) -> Inbox.Row? { Inbox.snapshot().rows.first { $0.id == id } }
        check("a builder's row: what its lead gives", row(one)?.lead == Lead.Gives(title: "Press 2 job board", limit: .hold(100), min: nil, max: nil), "\(String(describing: row(one)?.lead))")
        check("... in the menu: Same as its lead (hold at 100%)", row(one)?.lead?.limit.short(creditsAll: true) == "hold at 100%")
        check("the lead's row: 2 builders have each setting", row(lead)?.followers == Lead.Followers(limit: 2, range: 2) && row(lead)?.lead == nil)

        func act(_ go: (@escaping (KitActions.Result) -> Void) -> Void) -> KitActions.Result {
            var out: KitActions.Result?
            go { out = $0 }
            while out == nil { RunLoop.main.run(until: Date().addingTimeInterval(0.02)) }
            return out!
        }
        func limit(_ id: String, _ m: Limit.Mode) -> String { act { KitActions.setLimit(cse: id, sid: nil, mode: m, origin: .window, done: $0) }.words }
        func range(_ id: String, _ r: KitActions.Range) -> String { act { KitActions.setRange(cse: id, range: r, origin: .phone, done: $0) }.words }
        var w = limit(lead, .credits)
        check("use credits on a lead: the answer names its 2 builders", w == "It and its 2 builders always use usage credits at the limit now.", w)
        w = limit(two, .credits)
        check("the lead's own setting on a builder is a setting of its own", w == "It always uses usage credits at the limit now."
              && Limit.mode(Limit.Target(sid: "", cse: two, title: "")) == .credits && row(lead)?.followers == Lead.Followers(limit: 1, range: 2), w)
        w = limit(lead, .hold(80))
        check("hold on a lead with one builder that follows it", w == "It and its builder never use usage credits now. They hold at 80%.", w)
        w = limit(two, .follow)
        check("Same as its lead", w == "It uses the usage limit setting of its lead now: hold at 80%.", w)
        w = limit(lead, .follow)
        check("Same as Settings on the lead", w == "It and its 2 builders use the usage limit setting in Settings now.", w)
        w = range(lead, .own("medium", "xhigh"))
        check("a range on a lead", w == "Claude picks only Medium to Extra for this session, its 2 builders and their agents now.", w)
        w = range(one, .own("low", "low"))
        check("a range on a builder", w == "Claude picks only Low for this session and its agents now.", w)
        w = range(one, .settings)
        check("... and Same as its lead", w == "It uses the levels of its lead now: Medium to Extra.", w)
        w = range(lead, .settings)
        check("Same as Settings on the lead", w == "It and its 2 builders use the levels in Settings now: Low to Max.", w)
        let lines = (try? String(contentsOf: log, encoding: .utf8)) ?? ""
        check("the log says follow its lead on a builder, and follow the menu on the lead", lines.contains("mode   01BuildL follow its lead (window)")
              && lines.contains("mode   01LeadPr follow the menu (window)") && lines.contains("range  \(one) same as its lead (phone)")
              && lines.contains("range  \(lead) same as Settings (phone)"), lines)
        let f = DateFormatter(); f.locale = Locale(identifier: "en_US_POSIX"); f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        let e = Events.kitLine(f.string(from: Date()) + " range  \(one) same as its lead (phone)", Events.Names())
        check("events: Same as its lead", e?.text == "Levels Claude can pick: same as its lead" && e?.detail == ["From the phone."], "\(String(describing: e))")
        print(fails == 0 ? "\nall passed" : "\n\(fails) failed")
        exit(fails == 0 ? 0 : 1)
    }
}
