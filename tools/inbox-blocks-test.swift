// Tests the blocks of the Sessions page (Sources/Inbox.swift blocks()): a lead with its builders is one block, in the
// group of its most urgent session. On a temporary Kit folder and log with made-up sessions, never the real ones. It
// checks a lead with builders in each state, a builder that needs the person, a lead that is not in the list, a builder
// of a builder, a middle lead that is not in the list, records that lead in a loop, an idle lead with builders at work,
// the counts and the summary, the builders' short names, the search, the menu, the window's folds and selection, and
// after each state that every session is in exactly one block, in the same order each time. No window is shown.
// Run from the repo root:
//   swiftc -parse-as-library -o /tmp/inbox-blocks-test tools/inbox-blocks-test.swift $(ls Sources/*.swift | grep -v main.swift) && /tmp/inbox-blocks-test
import AppKit
import Foundation

@main struct InboxBlocksTest {
    static var failed = 0
    static func check(_ ok: Bool, _ what: String, _ got: @autoclosure () -> String = "") {
        print((ok ? "ok    " : "FAIL  ") + what + (ok || got().isEmpty ? "" : "  -- " + got()))
        if !ok { failed += 1 }
    }

    static let now = Date().timeIntervalSince1970.rounded(.down)
    static var sessions: [String: Any] = [:], builders: [String: Any] = [:], waits: [String: Any] = [:], pauses: [String: Any] = [:], checkins: [String: Any] = [:]

    static func clear() { sessions = [:]; builders = [:]; waits = [:]; pauses = [:]; checkins = [:] }

    static func session(_ id: String, _ title: String, _ state: Inbox.Group, ago: Double = 10, agents: Int = 0) {
        var app: [String: Any] = ["working": false, "archived": false, "checked": now]
        var x: [String: Any] = ["title": title, "level": "medium", "reason": "Routine work", "at": now - ago * 60]
        switch state {
        case .working: app["working"] = true; x["turn_at"] = now - ago * 60
        case .needs:
            app["needs"] = true
            app["why"] = "which plate goes first"
            let f = ISO8601DateFormatter()
            f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
            app["last_event_at"] = f.string(from: Date(timeIntervalSince1970: now - ago * 60))
        case .held:
            pauses["sid-" + id] = ["sid": "sid-" + id, "cse": "cse_" + id, "title": title, "pid": Int(getpid()), "since": now - ago * 60,
                                   "until": now + 600 + ago, "limit": "5-hour", "what": "hold", "mode": "hold", "at": 80]
        case .waits:
            waits["w" + id] = ["cse": "cse_" + id, "title": title, "kind": "at", "what": "The plate delivery", "by": now + 3600 + ago, "set_at": now - 60]
        case .idle, .local: break
        }
        x["app"] = app
        if agents > 0 {
            x["agents"] = (0..<agents).map { ["tool_use_id": "t\(id)\($0)", "type": "Explore", "desc": "Part \($0)", "level": "low", "started_at": now - 60, "done_at": NSNull()] as [String: Any] }
        }
        sessions["cse_" + id] = x
    }

    static func builder(_ id: String, of lead: String, title: String? = nil, leadTitle: String = "", work: String = "") {
        builders["cse_" + id] = ["cse": "cse_" + id, "lead": "cse_" + lead, "title": title ?? "", "lead_title": leadTitle, "work": work, "at": now - 3600]
    }

    static func read() -> Inbox.Snapshot {
        func write(_ v: Any, _ name: String) { try! JSONSerialization.data(withJSONObject: v).write(to: supportDir.appendingPathComponent(name)) }
        write(["sessions": sessions, "builders": builders, "waits": waits, "limit_pauses": pauses], "state.json")
        write(["sessions": checkins], "checkins.json")
        let snap = Inbox.snapshot()
        // every session is in exactly one block, always
        let rows = snap.rows.map(\.id).sorted(), inBlocks = snap.blocks.flatMap { $0.rows.map(\.id) }.sorted()
        check(rows == inBlocks && Set(rows).count == rows.count && rows.count == sessions.count, "every session is in exactly one block (\(rows.count))", "\(rows) in blocks \(inBlocks)")
        check(snap.blocks.allSatisfy { b in b.shown.count + b.idle.count == b.builders.count && !b.idle.contains { $0.group == .needs } },
              "each builder has a line or is in the fold, and none that needs the person is in it")
        return snap
    }

    static func ids(_ r: [Inbox.Row]) -> [String] { r.map { String($0.id.dropFirst(4)) } }
    /// "working:Lead[a b|c]": the group, the lead, its builders with a line, and those in the fold.
    static func words(_ blocks: [Inbox.Block]) -> String {
        blocks.map { b in
            "\(b.group.rawValue):" + String(b.id.dropFirst(4))
                + (b.builders.isEmpty ? "" : "[" + ids(b.shown).joined(separator: " ") + (b.idle.isEmpty ? "" : "|" + ids(b.idle).joined(separator: " ")) + "]")
        }.joined(separator: " ")
    }

    static func texts(_ items: [NSMenuItem]) -> [String] { items.filter { !$0.isSeparatorItem }.map { $0.attributedTitle?.string ?? $0.title } }

    @MainActor static func main() {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("kit-blockstest-\(getpid())")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        setenv("STTARK_KIT_DIR", dir.path, 1)
        setenv("STTARK_KIT_LOG", dir.appendingPathComponent("log").path, 1)
        defer { try? FileManager.default.removeItem(at: dir) }

        // a lead with a builder in each state, and two other sessions
        session("Lead", "Plate room board", .working, ago: 26)
        session("Ask", "Plate room board · Job card", .needs, ago: 7)
        session("Run", "Plate room board · Search", .working, ago: 41, agents: 3)
        session("Hold", "Plate room board · Plate counts", .held, ago: 5)
        session("Wait", "Plate room board · Rack labels", .waits, ago: 5)
        session("Rest", "Plate room board · Wash log", .idle, ago: 60)
        session("Rest2", "Plate room board · Print view", .idle, ago: 30)
        for b in ["Ask", "Run", "Hold", "Wait", "Rest", "Rest2"] { builder(b, of: "Lead") }
        session("Other", "Dock door repair", .working, ago: 12)
        session("Old", "Order page login", .needs, ago: 22)
        checkins["cse_Run"] = ["note_at": now - 60, "note": "Racks 1 to 6 show their plates.", "start": now - 41 * 60]
        var snap = read()
        check(words(snap.blocks) == "needs:Old needs:Lead[Ask Run Hold Wait|Rest2 Rest] working:Other",
              "one block, in the group of its most urgent session; its builders most urgent first, the idle ones in the fold", words(snap.blocks))
        check(snap.summary == "2 need you · 1 working", "the summary counts what the page shows: the held and waiting builders are in their block", snap.summary)
        check(snap.count(.needs) == 2 && Inbox.count(.needs, in: snap.blocks) == 2, "Needs you counts each session that needs the person")
        check(snap.rows(.working).count == 3, "a row's own state stays its own: 3 sessions work")
        let b = snap.blocks[1], run = b.shown[1]
        check(b.shown[0].group == .needs && b.shown[0].line(in: .needs, short: false).words.contains("which plate goes first"), "a builder that needs the person shows, with its reason")
        check(b.lead.time(in: b.group) == "working 26 min", "the lead's time under Waiting for says that it works", b.lead.time(in: b.group))
        check(run.line(in: .needs, short: false) == ("Racks 1 to 6 show their plates.", "working 41 min"), "a builder's line: its check-in, and its time with what it is", "\(run.line(in: .needs, short: false))")
        check(run.line(in: .needs, short: true).time == "41 min" && b.shown[0].line(in: .needs, short: true).words == "Which plate goes first", "in a narrow list: the time and the reason alone")
        check(run.agentsWords == "3 agents" && b.lead.agentsWords.isEmpty, "its agents that run, and no count when none run", run.agentsWords)
        check(b.idleWords == "2 idle builders", "the fold's words", b.idleWords)
        check(Inbox.states(b.builders) == "1 needs you · 1 working · 1 held · 1 waiting · 2 idle", "the builders' states in the lead's panel", Inbox.states(b.builders))

        // two builders of one project need the person: one block, 2 in the count
        session("Run", "Plate room board · Search", .needs, ago: 30)
        snap = read()
        check(words(snap.blocks).hasPrefix("needs:Lead[Run Ask ") && Inbox.count(.needs, in: snap.blocks) == 3 && snap.summary.hasPrefix("3 need you"),
              "a block takes the place of its builder that waits longest; each one that needs the person counts", words(snap.blocks) + " " + snap.summary)

        // an idle lead takes the group of its builder
        for state in [Inbox.Group.working, .held, .waits, .idle] {
            clear()
            session("Lead", "Plate room board", .idle, ago: 120)
            session("One", "Plate room board · Search", state, ago: 9)
            session("Two", "Plate room board · Job card", .idle, ago: 50)
            builder("One", of: "Lead"); builder("Two", of: "Lead")
            snap = read()
            check(snap.blocks.map(\.group) == [state], "an idle lead with a builder that is \(state.rawValue): the block is there too", words(snap.blocks))
            let t = snap.blocks[0].lead.time(in: snap.blocks[0].group)
            check(t == (state == .idle ? "2 hr" : "idle 2 hr"), "... and the idle lead's time says what it is", t)
        }
        check(snap.summary == "Nothing needs you" && snap.blocks[0].shown.isEmpty && snap.blocks[0].idle.count == 2, "all idle: one block with 2 idle builders")
        // the order of the states: needs you, working, held, waiting, idle
        let order: [Inbox.Group] = [.needs, .working, .held, .waits, .idle]
        for (i, state) in order.enumerated() {
            for less in order[(i + 1)...] {
                clear()
                session("Lead", "Plate room board", less)
                session("One", "Plate room board · Search", state)
                builder("One", of: "Lead")
                check(read().blocks.map(\.group) == [state], "\(state.rawValue) is before \(less.rawValue)")
            }
        }
        clear()
        session("Lead", "Plate room board", .waits)
        session("One", "Plate room board · Search", .held)
        builder("One", of: "Lead")
        snap = read()
        check(snap.summary.hasPrefix("1 held, the first goes on at "), "a builder's hold gives the summary its time", snap.summary)

        // a session that also waits on someone else is in the list once, in its more urgent state, with its waits
        for state in [Inbox.Group.needs, .working, .held, .idle] {
            clear()
            session("Lead", "Plate room board", .working, ago: 26)
            session("One", "Plate room board · Search", state, ago: 9)
            session("Alone", "Dock door repair", state, ago: 8)
            builder("One", of: "Lead")
            for x in ["One", "Alone"] {
                waits["w1" + x] = ["cse": "cse_" + x, "title": x, "kind": "at", "what": "The plate delivery", "by": now + 3600, "set_at": now - 60]
                waits["w2" + x] = ["cse": "cse_" + x, "title": x, "kind": "at", "what": "The rack quote", "by": now + 7200, "set_at": now - 60]
            }
            snap = read()
            let want = state == .idle ? Inbox.Group.waits : state
            let mine = snap.rows.filter { $0.id != "cse_Lead" }
            check(mine.count == 2 && mine.allSatisfy { $0.group == want && $0.waits.map(\.what) == ["The plate delivery", "The rack quote"] && $0.wait?.what == "The plate delivery" },
                  "\(state.rawValue) and it waits: once, as \(want.rawValue), with both waits", "\(snap.rows.map { "\($0.id) \($0.group.rawValue) \($0.waits.count)" })")
            check(Search.Index(snap, []).find(Search.words("rack quote")).count == 2, "... the search finds it by what it waits for")
            let row = mine.first { $0.id == "cse_Alone" }!, plain = row.says
            check(!row.subWarn && (want == .waits || !plain.contains("set times")), "... its line says its own state", plain)
            // a wait whose check fails still shows on its line, in the menu, and in the group's count there
            waits["w1Alone"] = (waits["w1Alone"] as! [String: Any]).merging(["failing": "the connector did not load", "failing_since": now - 600]) { $1 }
            snap = read()
            let bad = snap.rows.first { $0.id == "cse_Alone" }!
            check(bad.subWarn && bad.says.lowercased().contains("1 check failing"), "... a check that fails shows on its line", bad.says)
            let c = Controller()
            check(c.sessionRow(bad).attributedTitle?.string.hasSuffix("check failing") == true
                  && c.groupRow(want, snap.blocks.filter { $0.group == want }).attributedTitle?.string.hasSuffix("1 check failing") == true, "... and in the menu",
                  c.sessionRow(bad).attributedTitle?.string ?? "")
        }
        // ... also one that only the Claude app's list has, with no record of the Kit yet
        for bucket in ["blocked", "working", "idle"] {
            clear()
            waits["w1"] = ["cse": "cse_App", "title": "Core quote", "kind": "at", "what": "The quote", "by": now + 3600, "set_at": now - 60]
            let item: [String: Any] = ["id": "cse_App", "title": "Core quote", "bucket": bucket, "last": ISO8601DateFormatter().string(from: Date())]
            try! JSONSerialization.data(withJSONObject: ["sessions": [:], "waits": waits, "app_list": ["at": now, "sessions": [item]]] as [String: Any])
                .write(to: supportDir.appendingPathComponent("state.json"))
            let rows = Inbox.snapshot().rows
            check(rows.map(\.id) == ["cse_App"] && rows[0].waits.count == 1 && !rows[0].archived
                  && rows[0].group == (bucket == "blocked" ? .needs : bucket == "working" ? .working : .waits), "only in the app's list, \(bucket), and it waits: once", "\(rows.map { "\($0.id) \($0.group.rawValue)" })")
        }

        // the lead is not in the list: each of its builders is a block of its own
        clear()
        session("One", "Plate room board · Search", .working, ago: 20)
        session("Two", "Plate room board · Job card", .idle)
        builder("One", of: "Gone", leadTitle: "Plate room board"); builder("Two", of: "Gone", leadTitle: "Plate room board")
        snap = read()
        check(words(snap.blocks) == "working:One idle:Two", "no lead in the list: each builder is a row of its own", words(snap.blocks))
        check(snap.rows.first?.leads == [Lead.Ref(id: "cse_Gone", title: "Plate room board")], "... which knows its lead's name, from its record")

        // a builder of a builder, then with the middle one not in the list, then with the top one not in the list
        clear()
        session("Top", "Plate room board", .idle, ago: 30)
        session("Mid", "Plate room board · Search", .idle, ago: 20)
        session("Low", "Plate room board · Search · Index", .working, ago: 15)
        builder("Mid", of: "Top", title: "Plate room board · Search", leadTitle: "Plate room board", work: "Search")
        builder("Low", of: "Mid", title: "Plate room board · Search · Index", leadTitle: "Plate room board · Search", work: "Index")
        snap = read()
        check(words(snap.blocks) == "working:Top[Low|Mid]", "a builder of a builder is under the top lead, in one level", words(snap.blocks))
        check(ids(snap.builders(of: snap.rows.first { $0.id == "cse_Mid" }!)) == ["Low"] && ids(snap.builders(of: snap.rows.first { $0.id == "cse_Top" }!)) == ["Low", "Mid"],
              "a panel lists the builders under its session: the middle one has one, the top one both")
        sessions["cse_Mid"] = nil
        snap = read()
        check(words(snap.blocks) == "working:Top[Low]", "the middle lead is not in the list: still under the top lead", words(snap.blocks))
        session("Mid", "Plate room board · Search", .idle, ago: 20)
        sessions["cse_Top"] = nil
        snap = read()
        check(words(snap.blocks) == "working:Mid[Low]", "the top lead is not in the list: under the highest that is", words(snap.blocks))

        // records that lead in a loop, and a builder that leads itself
        clear()
        session("A", "Roll count", .working, ago: 3); session("B", "Core count", .idle, ago: 4); session("C", "Ink count", .idle, ago: 5); session("D", "Die count", .idle, ago: 6)
        builder("A", of: "B"); builder("B", of: "A"); builder("C", of: "A"); builder("D", of: "D")
        snap = read()
        check(words(snap.blocks) == "working:A[|B C] idle:D", "records in a loop: no session is lost", words(snap.blocks))

        // the order stays from one read to the next, with ties in every time
        clear()
        for i in 0..<9 { session("S\(i)", "Press job", i % 3 == 0 ? .working : .idle, ago: 10); if i % 3 > 0 { builder("S\(i)", of: "S\(i - i % 3)") } }
        let seen = Set((0..<30).map { _ in words(read().blocks) })
        check(seen.count == 1, "ties: one order in 30 reads", "\(seen)")

        // the short names
        func work(_ title: String, _ record: [String: Any], lead: String = "Plate room board") -> String {
            Lead.work(Limit.Target(sid: "", cse: "cse_X", title: title),
                      in: ["builders": ["cse_X": record.merging(["cse": "cse_X", "lead": "cse_L"]) { $1 }], "sessions": ["cse_L": ["title": lead]]])
        }
        check(work("Plate room board · Search", ["title": "Plate room board · Search", "work": "Search"]) == "Search", "short name: the record's work while the title is the record's")
        check(work("Builder · Plate room board · Search", ["title": "Builder · Plate room board · Search", "work": "Search"]) == "Search", "... also with Builder in front")
        check(work("Plate room board · Find a plate", ["title": "Plate room board · Search", "work": "Search"]) == "Find a plate", "... a new title: the part after its lead's name now")
        check(work("Plate list · Find a plate", ["title": "Plate list · Search", "lead_title": "Plate list", "work": "Search"]) == "Find a plate", "... or after its lead's name in the record")
        check(work("Builder · Plate room board · Find a plate", [:]) == "Find a plate", "... with Builder in front of a new title")
        check(work("Find a plate", ["title": "Plate room board · Search", "work": "Search"]) == "Find a plate", "... a title of its own: all of it")
        check(work("Plate room board · ", [:]) == "Plate room board · ", "... never empty")
        let long = "Plate room board for the two flexo presses"
        check(work(String(long.prefix(39)) + "… · Search", [:], lead: long) == "Search", "... after a long lead's name as builder.py cuts it")

        // the search: the same blocks, with only the sessions that match
        clear()
        session("Lead", "Plate room board", .idle, ago: 90)
        session("One", "Find a label", .working, ago: 20)
        session("Two", "Plate room board · Wash log", .idle, ago: 30)
        session("Three", "Plate room board · Job card", .needs, ago: 4)
        for x in ["One", "Two", "Three"] { builder(x, of: "Lead") }
        session("Other", "Dock door repair", .working, ago: 12)
        snap = read()
        func find(_ q: String) -> Search.Found { Search.Index(snap, []).find(Search.words(q)) }
        let all = find("plate room")
        check(words(all.groups.flatMap(\.blocks)) == "needs:Lead[Three One|Two]" && all.count == 4,
              "a search for the lead's name finds it with its builders, also one with a name of its own; it counts sessions", words(all.groups.flatMap(\.blocks)))
        let one = find("wash")
        check(words(one.groups.flatMap(\.blocks)) == "idle:Two" && one.rows[0].title == "Plate room board · Wash log" && one.count == 1,
              "a builder whose lead does not match is a row of its own, with its whole title")

        // the menu: the same groups, counts and blocks
        let c = Controller(), menu = NSMenu()
        c.build(menu, MenuFacts(), snap)
        var t = texts(menu.items)
        check(Array(t.prefix(4)) == ["Needs you (1)", "Plate room board · Job card · waiting 4 min", "Plate room board: 1 more at work", "Claude working (1)"],
              "the menu: the builder that needs the person by its whole title, what else its project has at work, and the window's counts", "\(t)")
        session("Three", "Plate room board · Job card", .idle, ago: 200)
        snap = read()
        c.build(menu, MenuFacts(), snap)
        let sub = menu.items.first { $0.submenu != nil }?.submenu?.items ?? []
        t = texts(sub)
        check(t == ["Plate room board · idle 1 hr", "Find a label · working 20 min", "2 idle builders", "Dock door repair · working 12 min"], "a submenu: the lead, its builders that show, and its idle ones in one line", "\(t)")
        check(sub.map(\.indentationLevel) == [0, 1, 1, 0], "... the builders one step in")

        // the window: the first selection, the folds, and a selected builder in a fold
        UserDefaults.standard.removeObject(forKey: KitModel.foldsKey)
        let model = KitModel(), fold = KitModel.idleFold("cse_Lead")
        model.reload()
        check(model.selected == "cse_Lead" && model.folds.isEmpty, "the first selection is the first session that the list shows; each fold is closed", model.selected ?? "none")
        model.selected = "cse_One"
        check(model.folds.isEmpty, "a builder with a line of its own opens no fold")
        model.showOnSessions("cse_Two")
        check(model.folds == [fold], "Show it on an idle builder opens its fold")
        model.toggleFold(fold)
        model.reload()
        check(model.folds.isEmpty, "closed by the person, it stays closed at the next read")
        model.search = "wash"
        model.clearSearch()
        check(model.selected == "cse_Two" && model.folds == [fold], "a search that is cleared on an idle builder opens its fold")
        model.folds = [KitModel.agentsFold("cse_Other"), KitModel.agentsFold("cse_Gone")]
        model.selected = "cse_One"
        session("One", "Find a label", .idle, ago: 1)
        _ = read()
        model.reload()
        check(model.folds == [KitModel.agentsFold("cse_Other"), fold],
              "a fold stays open through a read, one of a session that is gone is dropped, and the selected builder that becomes idle stays in view", "\(model.folds)")
        check(KitModel().folds == model.folds, "the open folds are kept for the next start")
        model.search = "wash"
        model.open("cse_Lead")
        check(!model.searching && model.selected == "cse_Lead", "a link to a lead that the search did not find shows it on the Sessions page")
        model.search = "plate"
        model.open("cse_Two")
        check(model.searching && model.picked?.key == "cse_Two", "a link to a session that the search found picks it there")
        UserDefaults.standard.removeObject(forKey: KitModel.foldsKey)

        print(failed == 0 ? "all passed" : "\(failed) failed")
        exit(failed == 0 ? 0 : 1)
    }
}
