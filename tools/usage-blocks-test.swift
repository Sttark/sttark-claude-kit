// Tests the blocks of the Usage page (Sources/SessionUsage.swift tree() and report()): each builder under the highest
// lead above it, from the Kit's `builders` records, and the lead's line with the total of the block. On a temporary Kit
// folder with a made-up `usage/by-session.json` and state, never the real ones. It checks a lead with builders in and out
// of the period, a builder of a builder, a done (archived) builder, a builder with only its session id, a lead with no
// use in the period, a lead that is not in the scan, records that lead in a loop, the totals and their order, the
// builders' work names, the count of sessions, the list with no records, and the window's selection and folds. After
// each report it checks that every session with use is in exactly one block. No window is shown.
// Run from the repo root:
//   swiftc -parse-as-library -o /tmp/usage-blocks-test tools/usage-blocks-test.swift $(ls Sources/*.swift | grep -v main.swift) && /tmp/usage-blocks-test
import AppKit
import Foundation

@main struct UsageBlocksTest {
    static var failed = 0
    static func check(_ ok: Bool, _ what: String, _ got: @autoclosure () -> String = "") {
        print((ok ? "ok    " : "FAIL  ") + what + (ok || got().isEmpty ? "" : "  -- " + got()))
        if !ok { failed += 1 }
    }

    static let now = Date().timeIntervalSince1970.rounded(.down)
    /// The last 7 days, today last: the period is the last 5 (days 2 to 6).
    static let days = (0..<7).map { SessionUsage.day(Date(), plus: $0 - 6) }

    static var sessions: [[String: Any]] = [], rows: [[Any]] = [], agents: [[Any]] = [], work: [[Any]] = []
    static var builders: [String: Any] = [:], state: [String: Any] = [:]

    /// A session of the scan, with `usd` of its own and `ag` of its agents' use on each of `on` days.
    @discardableResult
    static func session(_ id: String, _ title: String, own: Double, ag: Double = 0, on: [Int] = [4], started: Int = 0, kind: String = "session") -> Int {
        let s = sessions.count
        let key = kind == "session" ? "cse:cse_" + id : kind == "local" ? "sid:" + id : kind
        sessions.append(["key": key, "kind": kind, "cse": kind == "session" ? "cse_" + id : NSNull(), "title": title, "last": now - Double(100 * s)])
        for d in on {
            rows.append([s, d, 0, own, ag, own * 1000, ag * 1000])
            if started > 0 { agents.append([s, d, started]) }
            work.append([s, d, 0, 1800.0])
        }
        if kind == "session" {
            var known = state["sessions"] as? [String: Any] ?? [:]
            known["cse_" + id] = ["title": title]
            state["sessions"] = known
        }
        return s
    }

    static func builder(_ id: String, of lead: String, work: String = "", title: String = "", done: Bool = false, byKey: String? = nil) {
        var b: [String: Any] = ["lead": "cse_" + lead, "title": title, "work": work, "at": now - 3600]
        if byKey == nil { b["cse"] = "cse_" + id }
        if done { b["done_at"] = now - 600 }
        builders[byKey ?? "cse_" + id] = b
    }

    static func write(_ dir: URL) {
        try? FileManager.default.createDirectory(at: dir.appendingPathComponent("usage"), withIntermediateDirectories: true)
        let usage: [String: Any] = ["at": now, "days": days, "models": [["id": "claude-opus-5-5", "name": "Opus 5.5", "priced": true]],
                                    "sessions": sessions, "rows": rows, "agents": agents, "unpriced": [:],
                                    "kinds": [["id": "software", "name": "Software", "x": 6.0]], "work": work]
        try! JSONSerialization.data(withJSONObject: usage).write(to: dir.appendingPathComponent("usage/by-session.json"))
        state["builders"] = builders
        try! JSONSerialization.data(withJSONObject: state).write(to: dir.appendingPathComponent("state.json"))
    }

    /// The report of days 2 to 6, and the checks that hold for every one.
    static func report(_ tree: SessionUsage.Tree? = nil) -> SessionUsage.Report {
        let d = SessionUsage.read()
        let r = SessionUsage.report(d, from: days[2], to: days[6], tree: tree ?? SessionUsage.tree(d, state: State.read()))
        let inBlocks = r.blocks.flatMap { $0.lines.map(\.id) }
        check(inBlocks.sorted() == r.lines.map(\.id).sorted() && Set(inBlocks).count == inBlocks.count,
              "every session with use is in exactly one block (\(r.lines.count))", "\(inBlocks.sorted()) vs \(r.lines.map(\.id).sorted())")
        let totals = r.blocks.map(\.total.usd)
        check(totals == totals.sorted(by: >), "the blocks go biggest total first", "\(totals)")
        check(abs(r.blocks.reduce(0) { $0 + r.share($1.total.usd) } - 1) < 1e-9, "the blocks' shares add up to 100%")
        for b in r.blocks {
            var sum = SessionUsage.Line(s: -1, session: b.lead.session)
            for l in [b.lead] + b.builders { sum.add(l) }
            let same = abs(sum.own - b.total.own) < 1e-9 && abs(sum.agents - b.total.agents) < 1e-9 && abs(sum.tokens - b.total.tokens) < 1e-6
                && sum.started == b.total.started && abs(sum.human - b.total.human) < 1e-9 && abs(sum.active - b.total.active) < 1e-9
            check(same, "\(b.lead.session.title): its line is the lead and its builders together")
            check(b.builders.map(\.usd) == b.builders.map(\.usd).sorted(by: >), "\(b.lead.session.title): its builders go biggest first")
        }
        return r
    }

    static func block(_ r: SessionUsage.Report, _ key: String) -> SessionUsage.Block? { r.blocks.first { $0.id == key } }
    static func ids(_ b: SessionUsage.Block?) -> [String] { b?.builders.map(\.id) ?? [] }

    @MainActor static func main() {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("kit-usageblocks-\(getpid())")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        setenv("STTARK_KIT_DIR", dir.path, 1)
        setenv("STTARK_KIT_LOG", dir.appendingPathComponent("log").path, 1)
        defer { try? FileManager.default.removeItem(at: dir) }

        // a lead with builders in the period, one of them done, one a builder of a builder, one known by its session id
        // only, and one with use only before the period
        session("Lead", "Press 7 plates", own: 4, ag: 2, started: 1)
        session("Ink", "Press 7 plates · Ink curves", own: 10, ag: 6, started: 3)
        session("Die", "Press 7 plates · Die order", own: 3, on: [2, 3])
        session("Proof", "Press 7 plates · Proof page", own: 2, ag: 1)
        session("abcd1234", "Rack labels", own: 1, kind: "local")
        session("Old", "Press 7 plates · Old crops", own: 5, on: [0])
        builder("Ink", of: "Lead", work: "Ink curves", title: "Press 7 plates · Ink curves")
        builder("Die", of: "Lead", done: true)
        builder("Proof", of: "Ink", work: "Proof page", title: "Press 7 plates · Proof page")
        builder("abcd1234", of: "Lead", work: "Rack labels", byKey: "abcd1234")
        builder("Old", of: "Lead")
        // sessions alone, and the Kit's own checks
        session("Solo", "Dock door repair", own: 30, ag: 10, started: 2)
        session("Small", "Supplier quote", own: 0.5)
        session("kit", "The Kit's checks", own: 0.2, kind: "kit")
        // a lead with no use in the period and one builder with use
        session("Quiet", "Wash station", own: 9, on: [1])
        session("Pump", "Wash station · Pump timer", own: 6, ag: 1)
        builder("Pump", of: "Quiet", work: "Pump timer", title: "Wash station · Pump timer")
        // a builder whose lead is not in the scan at all: its name from the builder's record
        session("Orphan", "Builder · Plate rack map · Floor marks", own: 2)
        builders["cse_Orphan"] = ["cse": "cse_Orphan", "lead": "cse_Gone", "lead_title": "Plate rack map", "start": "Builder · Plate rack map · ",
                                  "title": "Builder · Plate rack map · Floor marks", "work": "Floor marks", "at": now - 3600]
        // records that lead in a loop
        session("Loop1", "Loop one", own: 1)
        session("Loop2", "Loop two", own: 1.5)
        builder("Loop1", of: "Loop2")
        builder("Loop2", of: "Loop1")
        write(dir)

        let r = report()
        check(r.lines.count == 12, "the top line still counts sessions: the 12 with use in the period", "\(r.lines.count)")
        let lead = block(r, "cse:cse_Lead")
        check(ids(lead) == ["cse:cse_Ink", "cse:cse_Die", "cse:cse_Proof", "sid:abcd1234"],
              "the lead's builders: a builder of a builder, a done one and one known by its session id, biggest first, none with no use in the period",
              "\(ids(lead))")
        check(abs((lead?.total.usd ?? 0) - (6 + 16 + 6 + 3 + 1)) < 1e-9, "the lead's line has the use of the whole block", "\(lead?.total.usd ?? 0)")
        check(lead?.total.started == 4 && lead?.lead.started == 1, "agents started: the block's 4, the lead's own 1", "\(lead?.total.started ?? -1)")
        check(lead?.total.session.title == "Press 7 plates" && lead?.total.session.cse == "cse_Lead", "the block's line has the lead's name and link")
        check(lead?.last == Date(timeIntervalSince1970: now), "the block was last active when its newest session was")
        check(lead?.builders.map(\.name) == ["Ink curves", "Die order", "Proof page", "Rack labels"],
              "each builder shows its work, without its lead's name", "\(lead?.builders.map(\.name) ?? [])")
        check(lead?.builderWords == "4 builders", "the fold says how many builders")
        check(r.blocks.first?.id == "cse:cse_Solo" && r.blocks[1].id == "cse:cse_Lead",
              "blocks go by their total: the session alone (40) before the lead's block (32), though each builder is smaller", r.blocks.map(\.id).joined(separator: " "))
        let solo = block(r, "cse:cse_Solo")
        check(solo?.builders.isEmpty == true && solo?.total.usd == solo?.lead.usd, "a session with no lead and no builders is a line as before")
        check(block(r, "kit")?.builders.isEmpty == true, "the Kit's own checks are a line of their own")

        let quiet = block(r, "cse:cse_Quiet")
        check(quiet != nil && quiet?.lead.usd == 0 && ids(quiet) == ["cse:cse_Pump"] && quiet?.total.usd == 7,
              "a lead with no use in the period heads its builders' block, with none of its own", "\(String(describing: quiet?.total.usd))")
        check(quiet?.lines.map(\.id) == ["cse:cse_Pump"], "its lines are its builders only")
        check(quiet?.total.session.title == "Wash station", "it has the name the scan has for it")
        let gone = block(r, "cse:cse_Gone")
        check(gone?.total.session.title == "Plate rack map" && gone?.lead.s == -1 && gone?.lead.session.cse == "cse_Gone" && ids(gone) == ["cse:cse_Orphan"],
              "a lead that is not in the scan heads its block, with the name from its builder's record", "\(String(describing: gone?.total.session.title))")
        check(gone?.builders.first?.name == "Floor marks", "a builder whose lead is gone still shows its work")
        let loop = r.blocks.filter { $0.lines.contains { $0.id.hasPrefix("cse:cse_Loop") } }
        check(loop.count == 1 && loop.first?.id == "cse:cse_Loop1" && ids(loop.first) == ["cse:cse_Loop2"],
              "records that lead in a loop are one block, under the first of them", loop.map { $0.id + ids($0).joined() }.joined(separator: " "))
        let again = report()
        check(again.blocks.map { $0.id + ids($0).joined() } == r.blocks.map { $0.id + ids($0).joined() }, "the same blocks each time")

        // the lead's builders out of the period: the lead alone
        let early = SessionUsage.report(SessionUsage.read(), from: days[0], to: days[1], tree: SessionUsage.tree(SessionUsage.read(), state: State.read()))
        let earlyLead = block(early, "cse:cse_Lead")
        check(earlyLead != nil && ids(earlyLead) == ["cse:cse_Old"] && earlyLead?.lead.usd == 0,
              "before the period: only the builder with use then, under its lead with none", "\(ids(earlyLead))")
        check(block(early, "cse:cse_Quiet")?.builders.isEmpty == true, "a lead whose builders had no use is a line of its own")

        // no builders in the records: each session alone, as before
        let flat = report(SessionUsage.Tree())
        check(flat.blocks.count == flat.lines.count && flat.blocks.allSatisfy { $0.builders.isEmpty } && flat.blocks.map(\.id) == flat.lines.map(\.id),
              "with no records, each session is a block of its own, in the order of the lines")

        // the window: the first selection, a builder's fold, and a period that has the builder no more
        let model = KitModel()
        model.usageData = SessionUsage.read()
        model.setUsagePeriod(.custom(days[2], days[6]))
        check(model.usageSelected == "cse:cse_Solo", "the first selection is the biggest block", "\(model.usageSelected ?? "nil")")
        check(model.usageFolds.isEmpty, "every block's builders are folded at first")
        model.usageSelected = "cse:cse_Proof"
        check(model.usageFolds == ["cse:cse_Lead"], "a builder that is selected opens its block's fold", "\(model.usageFolds)")
        model.setUsagePeriod(.custom(days[2], days[6]))
        check(model.usageSelected == "cse:cse_Proof", "a builder stays selected while it is in the period")
        model.setUsagePeriod(.custom(days[0], days[1]))
        check(model.usageSelected == "cse:cse_Quiet", "a period with no use for it selects the biggest block", "\(model.usageSelected ?? "nil")")

        print(failed == 0 ? "\nall passed" : "\n\(failed) failed")
        exit(failed == 0 ? 0 : 1)
    }
}
