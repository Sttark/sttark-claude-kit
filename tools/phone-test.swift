// Tests what the Kit sends to the phone (Sources/Phone.swift) on a temporary STTARK_KIT_DIR and log, never the real
// ones. The sample state has every group the phone shows, waits of each kind, three holds (one with an agent), two
// agents in the background, the agents under rows (running, done, ended, and one with an id the schema does not take),
// idle and On this Mac only sessions (which stay on the Mac), builders under their lead with an idle lead and idle
// builders (only a count of those goes up), for a server that takes it and for one that does not, archived sessions, and
// the Usage by session list of each period (from a made-up usage/by-session.json, as usage-scan.py writes it), alone
// and in blocks, each lead with its builders (from made-up builder records), for a server that takes it and for one
// that does not.
// Marker words are planted in transcripts, prompts, replies, file and folder paths, wait targets, check scripts and
// their output, check-prompt questions, the log and the Reach me by settings; the test fails if any shows in a payload.
// Every payload is checked against phone/schema with the contract's own check (node phone/schema/check.mjs). The
// snapshot, the archived list, a delta and a usage list are written to phone/fixtures/from-mac/ for the server and the pages, with
// the times moved to a fixed day, so the files change only when the builder does. It also tests when the Kit sends:
// the pacer with a made-up clock, and the feed on real writes to the state.
// Then the link (Sources/PhoneLink.swift): its checks of an action, the key in a key file (STTARK_PHONE_KEY: the
// Keychain and the Secure Enclave are never touched), and the server's address with a path. And end to end, against
// a local copy of the server built and started from phone/ (or the phone folder in STTARK_PHONE_SERVER, such as a
// checkout of feature/phone-link before it merges) on a free port, with a test database and DEV_FAKE_USER, never the
// live one: as a Mac and as a phone page, the link, the signed challenge, the snapshot, watching, the archived list,
// an action of each kind (STTARK_WAIT_DRY, STTARK_EFFORT_DRY: nothing is started or sent to a session), bye, a
// reconnect after a restart and after a network change, the server at a new address (the same link, no new link),
// STTARK_PHONE_DRY, the removal on the phone and turning it off.
// Then where a Needs you reminder goes (Waiting.notifyDue, PhoneLink.reminderPlace; phone/DESIGN.md section 5): this
// Mac's notice when the person is at the Mac, else remind to the server when a phone can get a push, else this Mac's
// notice, never both; none for a session that sent a Reach me by message in the last 30 minutes (notify.py's
// reach_sent). On copies, with this Mac's presence and its notice put in by the test; and end to end, when the server
// has Web Push, with a stand-in push service (phone/tools/push-sink.mjs) that decrypts each push.
// Needs Node (and the server's npm packages for the end-to-end part). Run from the repo root:
//   swiftc -parse-as-library -o /tmp/phone-test tools/phone-test.swift $(ls Sources/*.swift | grep -v main.swift) && /tmp/phone-test
import CryptoKit
import Foundation

@main struct PhoneTest {
    static var fails = 0
    static func check(_ name: String, _ ok: Bool) { print((ok ? "ok   " : "FAIL ") + name); if !ok { fails += 1 } }
    /// The Mac notices the reminder tests saw, each a list of session ids.
    static var shown: [[String]] = []

    /// Planted in places that must never leave the Mac.
    static let markers = ["PROMPTMARK", "REPLYMARK", "TRANSCRIPTMARK", "PATHMARK", "TARGETMARK", "SCRIPTMARK", "OUTPUTMARK",
                          "QUESTIONMARK", "REACHMARK", "SUBJECTMARK", "FAILMARK", "DOINGMARK", "SNIPPETMARK", "LOGMARK",
                          "IDLEMARK", "LOCALMARK", "NOTEMARK", "MSGIDMARK"]
    /// The day the fixtures' times are moved to (the contract's own fixtures use it too).
    static let fixtureNow = 1_794_587_400

    static func main() {
        if CommandLine.arguments.contains("--dry-child") { E2E.dryChild() }
        // This test is no app: a Mac notice would stop it. Each reminder test puts its own, and its own presence.
        Waiting.showNotice = { due, _ in shown.append(due.map(\.id)) }
        PhoneLink.atMac = { false }
        let fm = FileManager.default
        guard fm.fileExists(atPath: "phone/schema/check.mjs") else { print("Run from the repo root."); exit(2) }
        let dir = fm.temporaryDirectory.appendingPathComponent("kit-phonetest-\(getpid())")
        let kit = dir.appendingPathComponent("kit")
        try? fm.createDirectory(at: kit, withIntermediateDirectories: true)
        setenv("STTARK_KIT_DIR", kit.path, 1)
        setenv("STTARK_KIT_LOG", dir.appendingPathComponent("log").path, 1)
        let now = Int(Date().timeIntervalSince1970)
        let mac = Phone.Mac(name: "MacBook Pro", kit: "1.150", tz: "America/New_York", account: Phone.account("name@sttark.com"))
        var state = Sample.write(dir: dir, kit: kit, now: now)
        let payloads = dir.appendingPathComponent("payloads")
        try? fm.createDirectory(at: payloads, withIntermediateDirectories: true)
        var built: [(String, [String: Any])] = []   // every payload, for the leak check and the schema check

        // ---- the snapshot ----
        let snap = Phone.snapshot(now: Date(timeIntervalSince1970: Double(now)), mac: mac)
        built.append(("snapshot.full", snap))
        let rows = snap["rows"] as? [[String: Any]] ?? []
        func rowsIn(_ g: String) -> [String] { rows.filter { $0["group"] as? String == g }.compactMap { $0["cse"] as? String } }
        func row(_ cse: String) -> [String: Any] { rows.first { $0["cse"] as? String == cse } ?? [:] }
        func obj(_ v: Any?) -> [String: Any] { v as? [String: Any] ?? [:] }
        func list(_ v: Any?) -> [[String: Any]] { v as? [[String: Any]] ?? [] }
        func int(_ v: Any?) -> Int? { (v as? NSNumber).map { $0.intValue } }
        func isNull(_ v: Any?) -> Bool { v is NSNull }

        check("needs you: the two the minute's check found, oldest first, then the one only the Claude app lists",
              rowsIn("needs_you") == ["cse_01PhoneOrderLogin", "cse_01PhoneNozzle", "cse_01PhoneBinLabels"])
        check("claude working: the longest first, in a turn or with work in the background",
              rowsIn("working") == ["cse_01PhonePressColor", "cse_01PhoneHvac", "cse_01PhoneKitDesign", "cse_01PhoneCiWatch"])
        check("waiting on someone else: one row per session, by the first deadline",
              rowsIn("waiting") == ["cse_01PhonePressCheck", "cse_01PhoneProof", "cse_01PhoneRetry", "cse_01PhoneLaminator", "cse_01PhoneParts",
                                    "cse_01PhonePrice", "cse_01PhonePowder"])
        check("held at usage limit: the longest held first", rowsIn("held") == ["cse_01PhoneInventory", "cse_01PhoneSiteMap", "cse_01PhoneUsageReport"])
        check("only the four groups, in the phone's order", rows.map { $0["group"] as? String ?? "" }
              == Array(repeating: "needs_you", count: 3) + Array(repeating: "working", count: 4) + Array(repeating: "waiting", count: 7) + Array(repeating: "held", count: 3))
        let sentIds = Set(rows.compactMap { $0["cse"] as? String })
        check("idle sessions, a reply not opened and On this Mac only stay on the Mac",
              sentIds.isDisjoint(with: ["cse_01PhoneIdle", "cse_01PhoneUnseen", "cse_01PhoneBack"]) && !rows.contains { ($0["id"] as? String ?? "").hasPrefix("local:") })
        check("a wait or a hold of a session with no Remote Control id is left out (the schema needs its cse and link)",
              !rows.contains { ($0["id"] as? String ?? "").hasPrefix("wait:") || ($0["id"] as? String ?? "").hasPrefix("hold:") })

        let order = row("cse_01PhoneOrderLogin"), nozzle = row("cse_01PhoneNozzle"), bins = row("cse_01PhoneBinLabels")
        check("needs you: waited 22 min is late, 3 min is not", order["late"] as? Bool == true && nozzle["late"] as? Bool == false)
        check("needs you: the time it waits from, as Unix seconds", int(order["time_at"]) == now - 1320 && int(obj(order["session"])["waiting_since"]) == now - 1320)
        check("needs you: why, in the row and the session", order["sub"] as? String == "Needs you: a plan waits for your go-ahead"
              && obj(order["session"])["why"] as? String == "a plan waits for your go-ahead" && obj(order["session"])["needs_you"] as? Bool == true)
        check("a session only the Claude app lists: no level, and a link made from its id",
              isNull(obj(bins["session"])["level"]) && bins["url"] as? String == "https://claude.ai/code/session_01PhoneBinLabels")
        check("the Claude Code session id when the Mac knows it", order["sid"] as? String == "5b0c2f4e-1d7a-4c11-9e2b-3a6f8d0c1e21" && isNull(bins["sid"]))

        let hvac = row("cse_01PhoneHvac"), design = row("cse_01PhoneKitDesign"), press = row("cse_01PhonePressColor"), ci = row("cse_01PhoneCiWatch")
        let bg = obj(hvac["background"])
        check("two agents in the background: counted, with the newest one's task and since when",
              int(bg["agents"]) == 2 && int(bg["bash"]) == 0 && bg["what"] as? String == "Photos of the B unit heads" && int(bg["since"]) == now - 540
              && hvac["sub"] as? String == "2 agents working · Photos of the B unit heads" && int(hvac["time_at"]) == now - 540)
        let hvacAgents = list(hvac["agents"])
        check("a row's agents in the window's order: running, the longest first, then finished, the newest first",
              hvacAgents.map { $0["id"] as? String ?? "" } == ["toolu_01PhoneHvacA", "toolu_01PhoneHvacB", "toolu_01PhoneHvacNew", "toolu_01PhoneHvacOld"])
        check("an agent whose id the schema does not take is left out, and the row stays",
              !hvacAgents.contains { ($0["id"] as? String ?? "").contains("bad") } && hvacAgents.count == 4)
        let runA = hvacAgents.first ?? [:], newA = hvacAgents.count > 2 ? hvacAgents[2] : [:], forkA = hvacAgents.last ?? [:]
        check("a running agent: its type, task, level and start; no done time",
              runA["type"] as? String == "general-purpose" && runA["task"] as? String == "Photos of the A unit heads" && runA["level"] as? String == "medium"
              && runA["state"] as? String == "running" && int(runA["started"]) == now - 900 && isNull(runA["done"]))
        check("a finished agent: done and when; Agent for no type, an empty task, Extra as xhigh",
              newA["type"] as? String == "Agent" && newA["task"] as? String == "" && newA["level"] as? String == "xhigh"
              && newA["state"] as? String == "done" && int(newA["done"]) == now - 300)
        check("a finished fork: Fork, and null for no level", forkA["type"] as? String == "Fork" && isNull(forkA["level"])
              && forkA["state"] as? String == "done" && int(forkA["done"]) == now - 1200)
        let lostA = list(row("cse_01PhoneRetry")["agents"]).first ?? [:]
        check("an agent whose end the Kit never saw, in a session stopped over 30 min ago: ended, with no done time",
              lostA["state"] as? String == "ended" && isNull(lostA["done"]) && int(lostA["started"]) == now - 4000)
        check("no agents key on a row with no agents", design["agents"] == nil && ci["agents"] == nil)
        check("a background command", int(obj(ci["background"])["bash"]) == 1 && ci["sub"] as? String == "1 background command · Watch the release build")
        check("the latest progress check-in of the work that runs: its note and when it was written",
              obj(hvac["checkin"])["note"] as? String == "It read the photos of the A unit heads and found two blocked nozzles. Next it reads the B unit photos."
              && int(obj(hvac["checkin"])["at"]) == now - 420)
        check("no check-in for a run that has none (a note of a run that ended stays on the Mac), nor for other groups",
              isNull(design["checkin"]) && isNull(press["checkin"]) && rows.filter { $0["group"] as? String != "working" }.allSatisfy { isNull($0["checkin"]) })
        check("in a turn: turn_at and the time are when the turn started; no background",
              int(obj(design["session"])["turn_at"]) == now - 360 && int(design["time_at"]) == now - 360 && isNull(design["background"])
              && isNull(obj(hvac["session"])["turn_at"]))
        check("effort: the level, Auto or Manual, and the reason", obj(design["session"])["level"] as? String == "xhigh"
              && obj(design["session"])["reason"] as? String == "Design question on a full app window"
              && obj(press["session"])["manual"] as? Bool == true && press["sub"] as? String == "Manual: you set the effort")
        let ciTitle = ci["title"] as? String ?? ""
        check("a long name is cut to 160 characters, with …", ciTitle.unicodeScalars.count <= 160 && ciTitle.hasSuffix("…") && ciTitle.hasPrefix("Rework the label press"))
        check("each session's usage setting: credits, hold at its percent, else follow",
              obj(press["limit_mode"])["mode"] as? String == "credits" && isNull(obj(press["limit_mode"])["at"])
              && obj(row("cse_01PhoneSiteMap")["limit_mode"])["mode"] as? String == "hold" && int(obj(row("cse_01PhoneSiteMap")["limit_mode"])["at"]) == 80
              && obj(design["limit_mode"])["mode"] as? String == "follow")

        let retry = row("cse_01PhoneRetry"), lam = row("cse_01PhoneLaminator"), parts = row("cse_01PhoneParts")
        let price = row("cse_01PhonePrice"), powder = row("cse_01PhonePowder"), pcheck = row("cse_01PhonePressCheck")
        func waitsOf(_ r: [String: Any]) -> [[String: Any]] { list(r["waits"]) }
        func wait(_ r: [String: Any], _ id: String) -> [String: Any] { waitsOf(r).first { $0["id"] as? String == id } ?? [:] }
        check("two pull requests: one row, both waits, by deadline", retry["sub"] as? String == "2 pull requests"
              && waitsOf(retry).map { $0["id"] as? String ?? "" } == ["a1b2c3", "d4e5f6"])
        check("a pull request: its own --what, else words with no number or repo",
              wait(retry, "a1b2c3")["what"] as? String == "Merge of the retry fix PR" && wait(retry, "d4e5f6")["what"] as? String == "Pull request closed"
              && wait(retry, "a1b2c3")["checks"] as? String == "The pull request on GitHub, every 5 min")
        var changes = Waits.Wait(id: "g7h8i9", title: "", what: "", why: "", by: nil, back: false)
        changes.kind = "pr"
        check("a pull request watched for changes (claude-wait pr ... updated): its own words, not a merge",
              Phone.what(changes, ["want": "updated"]) == "Pull request updated"
              && Phone.what(changes, ["want": "updated", "what": "Review of the roll count PR"]) == "Review of the roll count PR"
              && Phone.what(changes, ["want": "merged"]) == "Pull request merged")
        check("a session still in the list keeps its session; an archived one has none",
              obj(retry["session"])["level"] as? String == "medium" && isNull(lam["session"]) && isNull(powder["session"]))
        check("two email replies, one check failing: a warning, not bold", lam["sub"] as? String == "2 email replies"
              && lam["sub_warn"] as? String == "1 check failing" && isNull(lam["sub_strong"]))
        let e1 = wait(lam, "b2c3d4"), e2 = wait(lam, "c3d4e5"), proof0 = row("cse_01PhoneProof")
        check("an email reply: what, from, why, deadline and how it is checked (every 30 min after 3 hours)",
              e1["kind"] as? String == "email-reply" && e1["what"] as? String == "Supplier's reply to the deposit email" && e1["from"] as? String == "supplier.example"
              && e1["why"] as? String == "They said 2 workdays; later misses this week's slot" && int(e1["by"]) == now + 3 * 86400
              && e1["checks"] as? String == "Your email, for mail from supplier.example, every 30 min, 7 AM to 9 PM"
              && e1["failing"] as? Bool == false && isNull(e1["failing_since"]))
        check("a wait whose thread the person replied in: when, and nothing else of it; the other wait none",
              int(e1["replied"]) == now - 1500 && e2["replied"] == nil && wait(proof0, "e1f2a3")["replied"] == nil)
        check("a failing check: since when, never why; hourly after a day; no --what gives Email reply",
              e2["failing"] as? Bool == true && int(e2["failing_since"]) == now - 7200 && e2["what"] as? String == "Email reply"
              && e2["checks"] as? String == "Your email, every 1 hr, 7 AM to 9 PM" && isNull(e2["from"]))
        let proof = row("cse_01PhoneProof")
        check("an email address in --from goes up as its domain only: in from, the row's bold part and how it is checked",
              proof["sub_strong"] as? String == "from customer.example" && wait(proof, "e1f2a3")["from"] as? String == "customer.example"
              && wait(proof, "e1f2a3")["checks"] as? String == "Your email, for mail from customer.example, every 10 min, 7 AM to 9 PM"
              && proof["sub"] as? String == "Customer's go-ahead on the label proof")
        check("sender: an address's domain, else the name as given", Phone.sender("Dana <dana@supplier.com>") == "supplier.com"
              && Phone.sender("supplier.com") == "supplier.com" && Phone.sender("Dana Sales") == "Dana Sales" && Phone.sender("dana@").isEmpty)
        check("a check-prompt with no --what shows A yes/no check, never the question",
              parts["sub"] as? String == "A yes/no check" && wait(parts, "f6a7b8")["what"] as? String == "A yes/no check"
              && wait(parts, "f6a7b8")["checks"] as? String == "A short Haiku check, every 1 hr, 7 AM to 9 PM")
        check("a check-prompt with --what shows it", price["sub"] as? String == "Price drop on the laminator" && wait(price, "a7b8c9")["kind"] as? String == "check-prompt")
        check("a check script: its --what and its pace, never its path or output",
              wait(powder, "e5f6a7")["what"] as? String == "12 in of new snow at the resort" && wait(powder, "e5f6a7")["checks"] as? String == "The session's own check script, every 2 hr")
        check("a set time: its time is the deadline", pcheck["sub"] as? String == "A set time" && int(wait(pcheck, "b8c9d0")["by"]) == now + 7200
              && int(pcheck["time_at"]) == now + 7200 && wait(pcheck, "b8c9d0")["checks"] as? String == "The clock" && pcheck["late"] as? Bool == false)
        check("a wait's row links to its session", lam["url"] as? String == "https://claude.ai/code/session_01PhoneLaminator")
        check("a wait that came back is not listed", !waitsOf(retry).contains { $0["id"] as? String == "c9d0e1" } && !sentIds.contains("cse_01PhoneOld"))

        let site = obj(row("cse_01PhoneSiteMap")["hold"]), usageRow = obj(row("cse_01PhoneUsageReport")["hold"]), inv = obj(row("cse_01PhoneInventory")["hold"])
        check("a hold at its own percent, with one agent that holds too",
              site["hold"] as? Bool == true && int(site["at"]) == 80 && int(site["percent"]) == 81 && site["limit"] as? String == "5-hour limit"
              && int(site["agents"]) == 1 && int(site["until"]) == now + 7200 && int(site["since"]) == now - 3000
              && row("cse_01PhoneSiteMap")["sub"] as? String == "Hold 80% · 1 of its agents holds too")
        check("a wait at the usage limit", usageRow["hold"] as? Bool == false && int(usageRow["at"]) == 100 && int(usageRow["percent"]) == 100
              && row("cse_01PhoneUsageReport")["sub"] as? String == "Waits at the 5-hour limit" && int(row("cse_01PhoneUsageReport")["time_at"]) == now + 7200)
        check("one model's weekly limit is named as its bar is, and 64.5% goes as 64", inv["limit"] as? String == "Weekly, Opus" && int(inv["percent"]) == 64)

        let usage = obj(snap["usage"]), bars = list(usage["bars"])
        check("usage bars: the API's kind, the window's name, the percent and the reset",
              bars.map { $0["kind"] as? String ?? "" } == ["session", "weekly_all", "weekly_scoped"]
              && bars.map { $0["name"] as? String ?? "" } == ["5-hour limit", "Weekly", "Weekly, Opus"]
              && bars.map { int($0["percent"]) ?? -1 } == [100, 64, 64] && int(bars[0]["resets"]) == now + 7200 && int(usage["at"]) == now - 60)
        check("usage reached: the limit and until when", obj(usage["reached"])["name"] as? String == "5-hour limit" && int(obj(usage["reached"])["until"]) == now + 7200)
        check("reach: the names of the ways only, in the Kit's order", snap["reach"] as? [String] == ["email", "chat", "text", "mac"])
        check("flags", obj(snap["flags"])["paused"] as? Bool == false && obj(snap["flags"])["credits_all"] as? Bool == false)
        check("flags: Levels Claude can pick in Settings", NSDictionary(dictionary: obj(obj(snap["flags"])["effort_range"])).isEqual(to: ["min": "medium", "max": "xhigh"]))
        let rangeRows = list(snap["rows"]).filter { $0["session"] is [String: Any] }
        check("a session's own levels go up as min and max only, Same as Settings as null",
              NSDictionary(dictionary: obj(obj(rangeRows.first { $0["cse"] as? String == "cse_01PhoneKitDesign" }?["session"])["effort_range"]))
                .isEqual(to: ["min": "high", "max": "max"])
              && obj(rangeRows.first { $0["cse"] as? String == "cse_01PhoneNozzle" }?["session"])["effort_range"] is NSNull)
        // ---- a builder and its lead ----
        func same(_ a: Any?, _ b: [String: Any]) -> Bool { NSDictionary(dictionary: obj(a)).isEqual(to: b) }
        check("a builder's row has what Same as its lead gives it, each setting by itself, and never who the lead is",
              same(row("cse_01PhoneCiWatch")["lead"], ["limit_mode": ["mode": "hold", "at": 80], "effort_range": NSNull()])
              && same(row("cse_01PhoneNozzle")["lead"], ["limit_mode": ["mode": "follow", "at": NSNull()], "effort_range": ["min": "high", "max": "max"]]))
        check("a builder with its own setting has both: its own, and its lead's",
              same(row("cse_01PhonePressColor")["limit_mode"], ["mode": "credits", "at": NSNull()])
              && same(row("cse_01PhonePressColor")["lead"], ["limit_mode": ["mode": "hold", "at": 80], "effort_range": NSNull()]))
        check("a lead's row has how many builders each setting also applies to; one with its own does not count",
              same(row("cse_01PhoneSiteMap")["builders"], ["limit": 1, "range": 2]) && same(row("cse_01PhoneKitDesign")["builders"], ["limit": 1, "range": 1]))
        check("no other row has a lead or builders", list(snap["rows"]).filter { $0["lead"] != nil }.count == 3 && list(snap["rows"]).filter { $0["builders"] != nil }.count == 2)
        check("this Mac", obj(snap["mac"])["name"] as? String == "MacBook Pro" && obj(snap["mac"])["kit"] as? String == "1.150"
              && obj(snap["mac"])["tz"] as? String == "America/New_York" && obj(snap["mac"])["account"] as? String == Phone.account("name@sttark.com"))
        check("at: the time it was built", int(snap["at"]) == now)
        let text = String(data: Phone.json(snap), encoding: .utf8) ?? ""
        check("times and percents are whole numbers", text.range(of: #":-?[0-9]+\.[0-9]"#, options: .regularExpression) == nil)

        // ---- the archived list ----
        guard let v1 = Phone.archived() else { check("archived.json is read", false); finish(dir); return }
        check("archived: newest first; a session with an open wait, one the Claude app lists again, one whose conversation is gone, a bad id and a second copy are left out",
              v1.items.map(\.cse) == ["cse_01PhoneWeeklyPlan", "cse_01PhoneDoorPi", "cse_01PhoneLongTitle", "session_01PhoneBlinds", "cse_01PhoneTileFan"])
        check("archived: the folder's own name only, never a path", v1.items.map(\.folder) == ["src", "building", "", "blind_control", "tile-fan-onshape"])
        check("archived: no archive time (0) goes as null; a missing or foreign link is made from the id",
              v1.items.last?.archivedAt == nil && v1.items.last?.url == "https://claude.ai/code/session_01PhoneTileFan"
              && v1.items[3].url == "https://claude.ai/code/session_01PhoneBlinds")
        check("archived: a long name is cut to 160 characters", v1.items[2].title.unicodeScalars.count <= 160 && v1.items[2].title.hasSuffix("…"))
        let p1 = Phone.archivedPayload(v1)
        built.append(("archived.v1", p1))
        check("the snapshot names this list: its rev and count", snap["archived_rev"] as? String == v1.rev && int(snap["archived_count"]) == 5
              && p1["rev"] as? String == v1.rev && v1.rev != "0000stale0000rev")
        Sample.archived(dir: dir, kit: kit, version: 2)
        guard let v2 = Phone.archived() else { check("archived.json v2 is read", false); finish(dir); return }
        guard let delta = Phone.archivedDelta(from: v1, to: v2) else { check("a delta from v1 to v2", false); finish(dir); return }
        built.append(("archived.v2", Phone.archivedPayload(v2)))
        built.append(("archived-delta.v1-v2", delta))
        check("delta: from v1's rev to v2's, the new and the changed added (newest first), the gone removed",
              delta["base"] as? String == v1.rev && delta["rev"] as? String == v2.rev
              && list(delta["add"]).map { $0["cse"] as? String ?? "" } == ["cse_01PhoneHvacOld", "cse_01PhoneWeeklyPlan"]
              && delta["remove"] as? [String] == ["cse_01PhoneDoorPi"])
        var applied = Dictionary(uniqueKeysWithValues: p1["items"].map { list($0) }!.map { ($0["cse"] as? String ?? "", $0) })
        for x in list(delta["add"]) { applied[x["cse"] as? String ?? ""] = x }
        for c in delta["remove"] as? [String] ?? [] { applied.removeValue(forKey: c) }
        let want = Dictionary(uniqueKeysWithValues: v2.items.map { ($0.cse, $0.json) })
        check("delta: v1 with the delta is v2", Set(applied.keys) == Set(want.keys)
              && applied.allSatisfy { Phone.json($0.value) == Phone.json(want[$0.key] ?? [:]) })
        check("delta: none when nothing changed", Phone.archivedDelta(from: v2, to: v2) == nil)
        let snap2 = Phone.snapshot(now: Date(timeIntervalSince1970: Double(now)), mac: mac)
        built.append(("snapshot.archived-v2", snap2))
        check("the snapshot follows the new list", snap2["archived_rev"] as? String == v2.rev && int(snap2["archived_count"]) == 5)
        try? fm.removeItem(at: kit.appendingPathComponent("archived.json"))
        let noList = Phone.snapshot(mac: mac)
        built.append(("snapshot.no-archived", noList))
        check("no archived.json yet: no rev, a count of 0", isNull(noList["archived_rev"]) && int(noList["archived_count"]) == 0)

        // ---- a long archived list: all of it, in parts, and the newest 200 for a server that does not take more ----
        do {
            let schema = obj(obj((try? JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: "phone/schema/archived.v1.json")))) as? [String: Any])["$defs"])
            check("the most that goes up is the schema's own number", Phone.maxArchived == int(obj(schema["items"])["maxItems"]) && Phone.maxArchived == int(obj(schema["ids"])["maxItems"])
                  && Phone.maxArchived == int(obj(schema["count"])["maximum"]))
            let many = Phone.maxArchived
            Sample.manyArchived(dir: dir, kit: kit, count: many)
            let began = Date()
            guard let all = Phone.archived() else { check("a long archived.json is read", false); finish(dir); return }
            let took = Int(-began.timeIntervalSinceNow * 1000)
            check("archived: all \(many) sessions, the most that go up, with the oldest last (read in \(took) ms)", all.items.count == many && all.items.last?.title.hasSuffix(" 0001") == true)
            let again = Date()
            for _ in 0..<10 { _ = Phone.archived() }
            let quick = Int(-again.timeIntervalSinceNow * 100)
            check("archived: the same file is not read again for each snapshot (\(quick) ms each)", quick <= max(5, took / 4))
            let long = Phone.snapshot(now: Date(timeIntervalSince1970: Double(now)), mac: mac)
            built.append(("snapshot.long-archived", long))
            check("the snapshot names the long list", long["archived_rev"] as? String == all.rev && int(long["archived_count"]) == many)
            let cap = Phone.archivedMax([])
            let first = Phone.archived(max: cap)!, oldServer = Phone.snapshot(mac: mac, archivedMax: cap)
            check("a server that does not take long_archived gets the newest 200, and a snapshot that names those",
                  cap == 200 && Phone.archivedMax(["builders", "long_archived"]) == Phone.maxArchived && first.items == Array(all.items.prefix(200))
                  && oldServer["archived_rev"] as? String == first.rev && int(oldServer["archived_count"]) == 200)
            let parts = Phone.archivedMessages(from: nil, to: all)
            for (i, m) in parts.enumerated() { built.append(("\(m.event == "archived" ? "archived" : "archived-delta").part\(i + 1)", m.payload)) }
            let sizes = parts.map { Phone.json(["event": $0.event, "success": true, "payload": $0.payload]).count }
            check("a list too long for one message goes in parts, archived and then archived_delta, each under 1 MiB (\(sizes))",
                  parts.count > 1 && parts.map(\.event) == ["archived"] + parts.dropFirst().map { _ in "archived_delta" } && sizes.allSatisfy { $0 < 1 << 20 }
                  && sizes.reduce(0, +) > 1 << 20)
            var held: [String] = [], at = parts[0].payload["rev"] as? String, follows = true
            for (i, m) in parts.enumerated() {
                if i > 0 { follows = follows && m.payload["base"] as? String == at && list(m.payload["remove"]).isEmpty; at = m.payload["rev"] as? String }
                held += list(m.payload[i == 0 ? "items" : "add"]).map { $0["cse"] as? String ?? "" }
            }
            check("the parts follow each other, and end in the list that the snapshot names", follows && at == all.rev && held == all.items.map(\.cse))
            let change = Phone.archivedMessages(from: first, to: all).first
            check("the server gets a longer list as one change when it holds the newest 200 and the rest fits in a message",
                  Phone.archivedMessages(from: Phone.ArchivedList(items: Array(all.items.prefix(many - 5))), to: all).map(\.event) == ["archived_delta"])
            check("a change too long for a message: the whole list again, in parts", change?.event == "archived")
            check("nothing changed: no message", Phone.archivedMessages(from: all, to: all).isEmpty)
        }
        Sample.archived(dir: dir, kit: kit, version: 1)

        // ---- labels, names and the account ----
        let thumbs = Phone.cut(String(repeating: "👍🏽", count: 100))
        check("cut counts characters as the schema does (an emoji with a skin tone is 2) and never splits one",
              thumbs.unicodeScalars.count <= 160 && thumbs.hasSuffix("…") && thumbs.dropLast().allSatisfy { $0 == "👍🏽" })
        check("cut: 160 stays, 161 becomes 159 and …", Phone.cut(String(repeating: "x", count: 160)).count == 160
              && Phone.cut(String(repeating: "x", count: 161)) == String(repeating: "x", count: 159) + "…")
        check("cut: line breaks and runs of spaces become one space", Phone.cut("Fix the\n\n  order\tpage ") == "Fix the order page")
        check("limit names as the bars name them", Phone.limitName("5-hour") == "5-hour limit" && Phone.limitName("weekly") == "Weekly"
              && Phone.limitName("Opus weekly") == "Weekly, Opus" && Phone.limitName("usage") == "Usage limit")
        let acct = Phone.account("name@sttark.com")
        check("account: a 16-digit hash, the same for the same login however it is typed, never the address",
              acct.count == 16 && acct.allSatisfy(Phone.hexDigits.contains) && Phone.account(" Name@Sttark.com") == acct
              && Phone.account("other@sttark.com") != acct && !acct.contains("name"))
        let odd = Phone.snapshot(mac: Phone.Mac(name: "", kit: "?", tz: "Not a zone!", account: "NAME@STTARK.COM"))
        check("this Mac's facts that do not fit the schema get safe values",
              obj(odd["mac"])["name"] as? String == "Mac" && obj(odd["mac"])["kit"] as? String == "0" && obj(odd["mac"])["tz"] as? String == "UTC"
              && obj(odd["mac"])["account"] as? String == Phone.account(""))
        built.append(("snapshot.odd-mac", odd))

        // ---- when to send: the pacer, with a made-up clock ----
        var pacer = Phone.Pacer()
        let t = Date(timeIntervalSince1970: 1_800_000_000)
        let a: [String: Any] = ["v": 1, "at": 1, "rows": [1]], a2: [String: Any] = ["v": 1, "at": 2, "rows": [1]], b: [String: Any] = ["v": 1, "at": 3, "rows": [2]]
        check("pacer: the first build goes up", pacer.offer(a, now: t) == .send)
        check("pacer: a build that differs only in its time sends nothing (the clock alone never sends)", pacer.offer(a2, now: t.addingTimeInterval(1)) == .same)
        check("pacer: a change 1.5 s after a send waits 0.5 s", pacer.offer(b, now: t.addingTimeInterval(1.5)) == .wait(0.5))
        check("pacer: the change goes up 2 s after the last send", pacer.offer(b, now: t.addingTimeInterval(2)) == .send)
        check("pacer: the same again sends nothing", pacer.offer(b, now: t.addingTimeInterval(10)) == .same)
        check("pacer: a build is due 5 minutes after the last one, not before",
              !pacer.buildDue(now: t.addingTimeInterval(10 + 299)) && pacer.buildDue(now: t.addingTimeInterval(10 + 300)))
        pacer.reset()
        check("pacer: after a new connection the whole snapshot goes up at once", pacer.offer(b, now: t.addingTimeInterval(10.5)) == .send)

        // ---- when to send: the feed, on real writes as the hooks make them ----
        var limit = state["limit_pauses"] as? [String: Any] ?? [:]
        limit.removeValue(forKey: "dead-sid")   // the builder already dropped it from the file
        state["limit_pauses"] = limit
        Sample.hookWrite(state, kit: kit)
        var sends: [(at: Date, payload: [String: Any])] = []
        var drift = 0   // a change no file write shows, as age changes a wait's words: only the timed build finds it
        let feed = Phone.Feed(pacer: Phone.Pacer(gap: 2, every: 2.5), build: {
            var p = Phone.snapshot(mac: mac)
            if drift > 0 { p["archived_count"] = drift }
            return p
        }, send: { sends.append((Date(), $0)) })
        func spin(_ s: Double) { RunLoop.main.run(until: Date().addingTimeInterval(s)) }
        func retitle(_ title: String) {   // a new name in the Claude app's list, as `effort-hook.py --list` writes it
            var al = state["app_list"] as? [String: Any] ?? [:]
            al["sessions"] = list(al["sessions"]).map { x -> [String: Any] in
                var y = x
                if y["id"] as? String == "cse_01PhoneKitDesign" { y["title"] = title }
                return y
            }
            state["app_list"] = al
            Sample.hookWrite(state, kit: kit)
        }
        func title(_ p: [String: Any]) -> String? { list(p["rows"]).first { $0["cse"] as? String == "cse_01PhoneKitDesign" }?["title"] as? String }
        Sync.start()
        spin(0.3)
        feed.start()
        check("feed: the whole snapshot at start", sends.count == 1)
        spin(0.5)
        retitle("Sttark Claude Kit, take 2")
        spin(2.2)
        check("feed: a change goes up, 2 s after the last send", sends.count == 2 && sends[1].at.timeIntervalSince(sends[0].at) >= 1.95
              && title(sends[1].payload) == "Sttark Claude Kit, take 2")
        retitle("Sttark Claude Kit, take 3")
        spin(0.3)
        retitle("Sttark Claude Kit, take 4")
        spin(2.5)
        check("feed: two changes within the gap make one send, with the newest", sends.count == 3
              && sends[2].at.timeIntervalSince(sends[1].at) >= 1.95 && title(sends[2].payload) == "Sttark Claude Kit, take 4")
        state["models"] = [["id": "claude-haiku-5-5", "label": "Haiku 5.5"]]
        Sample.hookWrite(state, kit: kit)
        spin(1.0)
        check("feed: a write the phone does not show sends nothing", sends.count == 3)
        drift = 42
        spin(3.0)
        check("feed: the timed build sends a change that no write showed", sends.count == 4 && int(sends[3].payload["archived_count"]) == 42)
        spin(3.0)
        check("feed: the timed build sends nothing when nothing changed", sends.count == 4)
        feed.stop()
        if let last = sends.last?.payload { built.append(("snapshot.feed", last)) }

        // ---- usage by session ----
        let fixedNow = Date(timeIntervalSince1970: Double(fixtureNow))
        Sample.usage(kit: kit, now: fixedNow)
        let week = Phone.usage(period: "7d", now: fixedNow) ?? [:]
        built.append(("usage.7d", week))
        let wrows = list(week["rows"])
        let shares = wrows.map { ($0["share"] as? Double) ?? Double(int($0["share"]) ?? -1) }
        check("usage: the period and its days, in this Mac's time zone", week["period"] as? String == "7d"
              && week["from"] as? String == SessionUsage.day(fixedNow, plus: -6) && week["to"] as? String == SessionUsage.day(fixedNow))
        check("usage: the biggest share first, each at most 100, adding up to 100", shares == shares.sorted(by: >) && shares.allSatisfy { $0 >= 0 && $0 <= 100 }
              && abs(shares.reduce(0, +) - 100) < 0.6)
        check("usage: its agents' part is never more than its share", wrows.allSatisfy {
            (($0["agent_share"] as? Double) ?? Double(int($0["agent_share"]) ?? 0)) <= (($0["share"] as? Double) ?? Double(int($0["share"]) ?? 0)) })
        check("usage: a session with a link goes with its id; one only on this Mac, the Kit's checks and runs go with none",
              wrows.first?["cse"] as? String == "cse_01PhoneSiteMap" && wrows.filter { $0["cse"] is NSNull }.count == 3)
        check("usage: names only, never the scan's own keys (a folder's name, a session file's id)",
              wrows.map { $0["title"] as? String ?? "" }.contains("Runs with no name in ReportBot")
              && !(String(data: Phone.json(week), encoding: .utf8) ?? "").contains("sid:"))
        check("usage: agents started in the period, and when each was last active", int(wrows.first?["agents"]) == 7 * 3
              && int(wrows.first?["last_active"]) == fixtureNow - 1620)
        let tot = obj(week["total"])
        check("usage: the totals", int(tot["sessions"]) == 5 && (tot["usd"] as? Double ?? 0) > 0 && obj(week["more"])["sessions"] as? Int == 0)
        // 7 days of: the site map 1.5 h software x 12 + 0.5 h design x 5, HVAC 0.75 h design x 5, Bin label sizes 0.25 h small x 2:
        // 173.25 h, sent as 173.3
        check("usage: human work, the total's and each row's, rounded to 0.1 h", (tot["human_hours"] as? Double) == 173.3
              && (wrows.first?["human_hours"] as? Double) == 7 * 20.5 && (obj(week["more"])["human_hours"] as? Double) == 0
              && list(week["factors"]).map { $0["name"] as? String ?? "" } == ["Software", "Design", "Browser and admin", "Small or mixed"])
        let today = Phone.usage(period: "today", now: fixedNow) ?? [:], month = Phone.usage(period: "30d", now: fixedNow) ?? [:]
        let custom = Phone.usage(period: SessionUsage.day(fixedNow, plus: -20) + ".." + SessionUsage.day(fixedNow, plus: -10), now: fixedNow) ?? [:]
        built.append(contentsOf: [("usage.today", today), ("usage.30d", month), ("usage.custom", custom)])
        check("usage: Today is one day; 30 days is more use than 7", today["from"] as? String == today["to"] as? String
              && (obj(month["total"])["usd"] as? Double ?? 0) > (tot["usd"] as? Double ?? 0))
        check("usage: a custom range is its own two days, and a period the contract does not have makes nothing",
              custom["from"] as? String == SessionUsage.day(fixedNow, plus: -20) && Phone.usage(period: "week", now: fixedNow) == nil
              && Phone.usage(period: "2026-11-01T00:00..2026-11-02", now: fixedNow) == nil)
        Sample.usage(kit: kit, now: fixedNow, many: 130)
        let many = Phone.usage(period: "7d", now: fixedNow) ?? [:]
        built.append(("usage.many", many))
        check("usage: at most 100 rows; the rest go as one count and share", list(many["rows"]).count == 100
              && obj(many["more"])["sessions"] as? Int == 35 && ((obj(many["more"])["share"] as? Double) ?? 0) > 0)

        // ---- usage by session in blocks: each lead with its builders (a server whose welcome takes usage_blocks) ----
        Sample.usage(kit: kit, now: fixedNow)
        func num(_ v: Any?) -> Double { (v as? NSNumber)?.doubleValue ?? -1 }
        let ustate = Sample.usageState(now: fixtureNow)
        check("usage blocks: with no builders in the scan, the list in blocks is today's list",
              Phone.json(Phone.usage(period: "7d", state: ustate, blocks: true, now: fixedNow) ?? [:]) == Phone.json(week)
              && Phone.json(Phone.usage(period: "7d", state: [:], blocks: true, now: fixedNow) ?? [:]) == Phone.json(week))
        Sample.usage(kit: kit, now: fixedNow, blocks: true)
        let flat = Phone.usage(period: "7d", state: ustate, now: fixedNow) ?? [:]
        let blocks = Phone.usage(period: "7d", state: ustate, blocks: true, now: fixedNow) ?? [:]
        let blocks30 = Phone.usage(period: "30d", state: ustate, blocks: true, now: fixedNow) ?? [:]
        built.append(contentsOf: [("usage.flat", flat), ("usage.blocks", blocks), ("usage.blocks30", blocks30)])
        let frows = list(flat["rows"]), brows = list(blocks["rows"])
        func brow(_ cse: String) -> [String: Any] { brows.first { $0["cse"] as? String == cse } ?? [:] }
        func works(_ r: [String: Any]) -> [String] { list(r["builders"]).map { $0["work"] as? String ?? "-" } }
        check("usage blocks: without blocks, every session is a row of its own, with no block fields",
              frows.count == 13 && frows.allSatisfy { $0["builders"] == nil && $0["own_share"] == nil && $0["builders_more"] == nil })
        check("usage blocks: the totals and the rest count sessions, the same as without blocks",
              same(blocks["total"], obj(flat["total"])) && int(obj(blocks["total"])["sessions"]) == 13 && same(blocks["more"], obj(flat["more"])))
        let uSite = brow("cse_01PhoneSiteMap"), siteFlat = frows.first { $0["cse"] as? String == "cse_01PhoneSiteMap" } ?? [:]
        check("usage blocks: a lead's row is its block's total, with its own part, and its builders by their work, the biggest first",
              works(uSite) == ["CI watch", "Press color"] && num(uSite["own_share"]) == num(siteFlat["share"])
              && abs(num(uSite["share"]) - num(uSite["own_share"]) - list(uSite["builders"]).reduce(0) { $0 + num($1["share"]) }) < 0.15
              && int(uSite["agents"]) == int(siteFlat["agents"])! + list(uSite["builders"]).reduce(0) { $0 + (int($1["agents"]) ?? 0) }
              && num(uSite["human_hours"]) > num(siteFlat["human_hours"]) && uSite["title"] as? String == "Site map plan")
        check("usage blocks: a builder's line has its full title, its link and its own numbers",
              list(uSite["builders"]).first.map { $0["title"] as? String == "Site map plan · CI watch" && $0["cse"] as? String == "cse_01PhoneCiWatch"
                  && num($0["share"]) == num(frows.first { $0["cse"] as? String == "cse_01PhoneCiWatch" }?["share"]) && int($0["agents"]) == 1 } ?? false)
        check("usage blocks: a builder with use only before the period is not in its lead's block; in 30 days it is",
              !works(uSite).contains("Old map export") && works(list(blocks30["rows"]).first { $0["cse"] as? String == "cse_01PhoneSiteMap" } ?? [:]).contains("Old map export"))
        let kitLead = brow("cse_01PhoneKitDesign"), uDie = brow("cse_01PhoneDieList")
        check("usage blocks: a lead that is not in the scan heads its block under its name, its own part 0, the total its builders'",
              kitLead["title"] as? String == "Sttark Claude Kit" && num(kitLead["own_share"]) == 0 && works(kitLead) == ["Nozzle check page"]
              && num(kitLead["share"]) == num(list(kitLead["builders"]).first?["share"]))
        check("usage blocks: a lead with no use in the period heads its block; a builder of a builder and a builder that is done go under it",
              uDie["title"] as? String == "Die cabinet list" && num(uDie["own_share"]) == 0
              && Set(works(uDie)) == ["Die photos", "Cabinet labels", "Die index"] && int(uDie["last_active"]) == list(uDie["builders"]).compactMap { int($0["last_active"]) }.max())
        check("usage blocks: two sessions that name each other as lead make one block, under the first",
              works(brow("cse_01PhoneLoopA")) == ["Loop test two"] && brow("cse_01PhoneLoopB").isEmpty)
        let uHvac = brow("cse_01PhoneHvac")
        check("usage blocks: a session with no lead and no builders is a row as before",
              !uHvac.isEmpty && uHvac["own_share"] == nil && uHvac["builders"] == nil && same(uHvac, frows.first { $0["cse"] as? String == "cse_01PhoneHvac" } ?? [:]))
        let placed = brows.flatMap { r -> [String] in (r["builders"] == nil || num(r["own_share"]) > 0 ? [r["title"] as? String ?? ""] : []) + list(r["builders"]).map { $0["title"] as? String ?? "" } }
        check("usage blocks: each session with use is in exactly one place", placed.count == 13 && Set(placed) == Set(frows.map { $0["title"] as? String ?? "" }))
        let bshares = brows.map { num($0["share"]) }
        check("usage blocks: the biggest total first, and the shares still add up to 100",
              bshares == bshares.sorted(by: >) && abs(bshares.reduce(0, +) - 100) < 0.6 && brows.first?["cse"] as? String == "cse_01PhoneSiteMap")
        Sample.usage(kit: kit, now: fixedNow, many: 130, blocks: true, builders: 130)
        let capped = Phone.usage(period: "7d", state: Sample.usageState(now: fixtureNow, builders: 130), blocks: true, now: fixedNow) ?? [:]
        built.append(("usage.capped", capped))
        let crows = list(capped["rows"]), csite = crows.first { $0["cse"] as? String == "cse_01PhoneSiteMap" } ?? [:]
        let lines = crows.reduce(0) { $0 + list($1["builders"]).count }
        let inRows = crows.reduce(0) { $0 + ($1["builders"] == nil ? 1 : (num($1["own_share"]) > 0 ? 1 : 0) + list($1["builders"]).count + (int($1["builders_more"]) ?? 0)) }
        check("usage blocks: at most 100 rows and 100 builder lines, the biggest blocks first; a block whose builders do not fit keeps its total and says how many",
              crows.count == 100 && lines == Phone.builderCap && list(csite["builders"]).count == 100 && int(csite["builders_more"]) == 32
              && inRows + (int(obj(capped["more"])["sessions"]) ?? 0) == int(obj(capped["total"])["sessions"]) && int(obj(capped["more"])["sessions"]) ?? 0 > 0)
        Sample.usage(kit: kit, now: fixedNow)

        // ---- alerts off: messages kept in the Kit (notify.py keep_in_kit()) go up on their session ----
        var keptState = state
        var reach = keptState["reach"] as? [String: Any] ?? [:]
        reach["alerts"] = false
        keptState["reach"] = reach
        Sample.hookWrite(keptState, kit: kit)
        func keptItem(_ id: String, _ cse: String, _ title: String, ago: Int, _ subject: String, _ body: String) -> [String: Any] {
            ["id": id, "at": now - ago, "cse": cse, "title": title, "subject": subject, "body": body,
             "link": "https://github.com/Sttark/sample/pull/7", "url": "", "from": "session", "why": "alerts are off"]
        }
        let keptItems: [[String: Any]] = [
            keptItem("a00000000001", "cse_01PhoneUnseen", "IDLEMARK unread reply", ago: 900, "PR merged",
                     "It merged.\n\nMail from sales@supplier.example came too; the notes are in /Users/sample/PATHMARK/notes.md."),
            keptItem("a00000000002", "cse_01PhoneUnseen", "IDLEMARK unread reply", ago: 600, "Deploy done", "It is live. Nothing needed from you.")
                .merging(["replied": ["at": now - 450, "where": "the email thread \"SUBJECTMARK deploy\"", "id": "MSGIDMARK02"]]) { $1 },
            keptItem("a00000000003", "cse_01PhoneOrderLogin", "Order page login", ago: 300, "One question", String(repeating: "Long words. ", count: 120)),
            keptItem("a00000000004", "cse_01PhoneOrderLogin", "Order page login", ago: 2 * 86400, "Old one", "Two days old: not sent up."),
            keptItem("a00000000005", "cse_01PhoneIdle", "IDLEMARK quarterly notes", ago: 3 * 86400, "Older", "An idle session with an old message stays on the Mac."),
        ]
        try? JSONSerialization.data(withJSONObject: ["items": keptItems]).write(to: kit.appendingPathComponent("kept.json"))
        let keptSnap = Phone.snapshot(now: Date(timeIntervalSince1970: Double(now)), mac: mac)
        let keptRows = keptSnap["rows"] as? [[String: Any]] ?? []
        func keptRow(_ cse: String) -> [String: Any] { keptRows.first { $0["cse"] as? String == cse } ?? [:] }
        let unseen = keptRow("cse_01PhoneUnseen"), orderKept = keptRow("cse_01PhoneOrderLogin")
        let unseenMsgs = list(unseen["messages"]), orderMsgs = list(orderKept["messages"])
        check("alerts off goes up as flags.alerts_off; with alerts on it is not there",
              obj(keptSnap["flags"])["alerts_off"] as? Bool == true && obj(snap["flags"])["alerts_off"] == nil)
        check("an idle session with a message kept in the last day goes up as idle, last, with the message as its line and time",
              keptRows.last?["cse"] as? String == "cse_01PhoneUnseen" && unseen["group"] as? String == "idle"
              && unseen["sub"] as? String == "Message: Deploy done" && int(unseen["time_at"]) == now - 600
              && keptRow("cse_01PhoneIdle").isEmpty && keptRows.filter { $0["group"] as? String == "idle" }.count == 1)
        check("its messages, newest first, with subject, text (paragraphs kept), time and why; no link",
              unseenMsgs.map { $0["subject"] as? String ?? "" } == ["Deploy done", "PR merged"] && int(unseenMsgs.first?["at"]) == now - 600
              && unseenMsgs.dropFirst().first?["text"] as? String == "It merged.\n\nMail from supplier.example came too; the notes are in notes.md."
              && unseenMsgs.allSatisfy { $0["why"] as? String == "alerts are off" && $0["link"] == nil })
        check("a message the person replied to themselves: when goes up (never where, or which message); the row's line stays",
              int(unseenMsgs.first?["replied"]) == now - 450 && unseenMsgs.dropFirst().first?["replied"] == nil
              && unseen["sub"] as? String == "Message: Deploy done")
        check("a row in another group gets its messages of the last day only, the text cut to 1000",
              orderKept["group"] as? String == "needs_you" && orderMsgs.count == 1 && orderMsgs[0]["subject"] as? String == "One question"
              && ((orderMsgs[0]["text"] as? String)?.unicodeScalars.count ?? 0) <= 1000 && (orderMsgs[0]["text"] as? String ?? "").hasSuffix("…")
              && row("cse_01PhoneOrderLogin")["messages"] == nil)
        var keptForLeaks = keptSnap   // the idle session's name is meant to go up now; nothing else of it
        keptForLeaks["rows"] = keptRows.map { r -> [String: Any] in var x = r; if x["cse"] as? String == "cse_01PhoneUnseen" { x["title"] = "" }; return x }
        built.append(("snapshot.kept", keptForLeaks))
        try? fm.removeItem(at: kit.appendingPathComponent("kept.json"))
        Sample.hookWrite(state, kit: kit)

        // ---- builders under their lead, for a server that takes it (welcome, takes) ----
        let leadState = Sample.leads(state, now: now)
        Sample.hookWrite(leadState, kit: kit)
        try? JSONSerialization.data(withJSONObject: ["items": [
            keptItem("a00000000006", "cse_01PhoneDieIndex", "Die cabinet list · Die index", ago: 900, "The index is done", "Each die has its drawer number."),
        ]]).write(to: kit.appendingPathComponent("kept.json"))
        let at = Date(timeIntervalSince1970: Double(now))
        let oldWay = Phone.snapshot(now: at, mac: mac), newWay = Phone.snapshot(now: at, mac: mac, builders: true)
        let newRows = list(newWay["rows"]), oldRows = list(oldWay["rows"])
        func up(_ cse: String) -> [String: Any] { newRows.first { $0["cse"] as? String == cse } ?? [:] }
        func under(_ cse: String) -> String { let u = obj(up(cse)["under"]); return (u["cse"] as? String ?? "-") + " " + (u["work"] as? String ?? "-") }
        check("each builder says the lead that it shows under and its work, also one with a hold's lead",
              under("cse_01PhoneCiWatch") == "cse_01PhoneSiteMap CI watch" && under("cse_01PhonePressColor") == "cse_01PhoneSiteMap Press color"
              && under("cse_01PhoneNozzle") == "cse_01PhoneKitDesign Nozzle check page" && under("cse_01PhoneDiePhotos") == "cse_01PhoneDieList Die photos")
        check("a builder of a builder says the top lead that goes up", under("cse_01PhoneDieLabels") == "cse_01PhoneDieList Cabinet labels")
        let die = up("cse_01PhoneDieList")
        check("the idle lead of an active project goes up, last, with its name, link and time and its true usage setting",
              newRows.last?["cse"] as? String == "cse_01PhoneDieList" && die["group"] as? String == "idle" && die["title"] as? String == "Die cabinet list"
              && die["url"] as? String == "https://claude.ai/code/session_01PhoneDieList" && int(die["time_at"]) == now - 7000
              && same(die["limit_mode"], ["mode": "hold", "at": 70]))
        check("... and nothing more: each other field is null or empty, or not there",
              die["sub"] as? String == "" && list(die["waits"]).isEmpty && die["late"] as? Bool == false
              && ["sid", "sub_strong", "sub_warn", "session", "background", "hold"].allSatisfy { isNull(die[$0]) }
              && Set(die.keys) == ["id", "cse", "sid", "group", "title", "sub", "sub_strong", "sub_warn", "late", "time_at", "url", "session",
                                   "background", "hold", "waits", "limit_mode", "idle_builders"])
        check("idle builders are a count on their lead, less one that goes up for its message, which shows under its lead too",
              int(die["idle_builders"]) == 2 && int(up("cse_01PhoneSiteMap")["idle_builders"]) == 1 && up("cse_01PhoneKitDesign")["idle_builders"] == nil
              && under("cse_01PhoneDieIndex") == "cse_01PhoneDieList Die index" && up("cse_01PhoneDieIndex")["group"] as? String == "idle")
        check("a builder whose lead is not in the snapshot stays as it is, with its whole title",
              up("cse_01PhoneLoose")["under"] == nil && up("cse_01PhoneLoose")["title"] as? String == "Roll rack map · Scale test")
        check("no other idle session goes up: not an idle lead with idle builders only, nor an idle builder",
              Set(newRows.filter { $0["group"] as? String == "idle" }.compactMap { $0["cse"] as? String }) == ["cse_01PhoneDieList", "cse_01PhoneDieIndex"])
        let sentCse = Set(newRows.compactMap { $0["cse"] as? String })
        check("every lead that a row names is in the snapshot, and no row goes up twice",
              newRows.compactMap { obj($0["under"])["cse"] as? String }.allSatisfy(sentCse.contains) && sentCse.count == newRows.count)
        // a server from before it: the same payload as before, so with each of the new things taken out the two are equal
        let stripped = newRows.filter { $0["cse"] as? String != "cse_01PhoneDieList" }
            .map { r -> [String: Any] in var x = r; x["under"] = nil; x["idle_builders"] = nil; return x }
        var asOld = newWay
        asOld["rows"] = stripped
        check("with no takes in welcome: today's payload, with none of it", Phone.json(asOld) == Phone.json(oldWay)
              && oldRows.allSatisfy { $0["under"] == nil && $0["idle_builders"] == nil })
        // more sessions than a snapshot has rows for: an idle lead goes last, so it can fall out, and then no builder names it
        Sample.hookWrite(Sample.many(leadState, now: now, 230), kit: kit)
        let full = list(Phone.snapshot(now: at, mac: mac, builders: true)["rows"])
        let fullCse = Set(full.compactMap { $0["cse"] as? String })
        check("at most 200 rows, and a builder whose lead fell out names none", full.count == 200 && !fullCse.contains("cse_01PhoneDieList")
              && full.contains { $0["cse"] as? String == "cse_01PhoneDiePhotos" } && full.compactMap { obj($0["under"])["cse"] as? String }.allSatisfy(fullCse.contains))
        built.append(("snapshot.builders", newWay))
        built.append(("snapshot.builders-old-server", oldWay))
        let builders = newWay
        try? fm.removeItem(at: kit.appendingPathComponent("kept.json"))
        Sample.hookWrite(state, kit: kit)

        // ---- the empty state ----
        for f in ["state.json", "usage.json", "archived.json", "local-sessions.json"] { try? fm.removeItem(at: kit.appendingPathComponent(f)) }
        Sample.hookWrite(["reach": ["ways": [String](), "email": "empty@sttark.com"]], kit: kit)
        let empty = Phone.snapshot(mac: mac)
        built.append(("snapshot.empty", empty))
        check("an empty state: no rows, no usage read, no list", list(empty["rows"]).isEmpty && isNull(obj(empty["usage"])["at"])
              && list(obj(empty["usage"])["bars"]).isEmpty && isNull(obj(empty["usage"])["reached"]) && isNull(empty["archived_rev"]))

        // ---- nothing that must stay on the Mac shows ----
        var leaks: [String] = []
        for (name, p) in built {
            let low = (String(data: Phone.json(p), encoding: .utf8) ?? "").lowercased()
            for m in markers + [dir.path, "/users/", "/private/", "/var/folders", "/tmp/", "wait-scripts", ".jsonl", "@"] where low.contains(m.lowercased()) {
                leaks.append("\(name): \(m)")
            }
        }
        check("no marker, path or address in any of \(built.count) payloads" + (leaks.isEmpty ? "" : ": " + leaks.joined(separator: ", ")), leaks.isEmpty)

        // ---- the fixtures for the server and the pages ----
        let shift = now - fixtureNow
        let fixtures = [("snapshot.json", moved(snap, by: shift)), ("snapshot-builders.json", moved(builders, by: shift)), ("archived.json", p1), ("archived-delta.json", delta), ("usage.json", week), ("usage-blocks.json", blocks)]
        let out = URL(fileURLWithPath: "phone/fixtures/from-mac")
        try? fm.createDirectory(at: out, withIntermediateDirectories: true)
        for (name, p) in fixtures {
            let raw = payloads.appendingPathComponent("raw-" + name)
            try? Phone.json(p).write(to: raw)
            let before = try? Data(contentsOf: out.appendingPathComponent(name))
            let r = run(["node", "-e", "const fs=require('fs');const [a,b]=process.argv.slice(1);fs.writeFileSync(b,JSON.stringify(JSON.parse(fs.readFileSync(a,'utf8')),null,2)+'\\n')",
                         raw.path, out.appendingPathComponent(name).path])
            try? fm.removeItem(at: raw)
            let after = try? Data(contentsOf: out.appendingPathComponent(name))
            check("fixture phone/fixtures/from-mac/\(name) written" + (before == after ? " (unchanged)" : " (changed: commit it)"), r.0 == 0 && after != nil)
        }

        // ---- every payload against the schema, with the contract's own check ----
        for (name, p) in built { try? Phone.json(p, pretty: true).write(to: payloads.appendingPathComponent(name + ".json")) }
        let r = run(["node", "phone/schema/check.mjs", payloads.path])
        print(r.1.trimmingCharacters(in: .whitespacesAndNewlines).split(separator: "\n").map { "     " + $0 }.joined(separator: "\n"))
        check("every payload and fixture matches phone/schema, and a field planted in any object fails (node phone/schema/check.mjs)",
              r.0 == 0 && r.1.contains("Contract OK"))

        linkChecks(dir: dir)
        reminderChecks(dir: dir, kit: kit)
        E2E.run(dir: dir, kit: kit)
        UserDefaults.standard.removeObject(forKey: "waitingTold")
        finish(dir)
    }

    /// The link's own checks, with no server: an action the Kit must refuse, the words that go up, the key in a key
    /// file, and the server's address with a path.
    static func linkChecks(dir: URL) {
        func act(_ p: [String: Any]) -> [String: Any]? {
            var got: [String: Any]?
            PhoneLink.act(p) { got = $0 }
            return got
        }
        let by: [String: Any] = ["email": "kip.valve@sttark.com", "name": "Kip Valve"]
        let refused = [("an act that is not one of the eight", ["id": "t1", "act": "rm_rf", "args": ["cse": "cse_x"], "by": by]),
                       ("Auto as a number, not true or false", ["id": "t2", "act": "set_auto", "args": ["cse": "cse_x", "on": 1], "by": by]),
                       ("alerts with Auto's on, not alerts", ["id": "t7", "act": "set_alerts", "args": ["cse": "cse_x", "on": false], "by": by]),
                       ("alerts as a number", ["id": "t8", "act": "set_alerts", "args": ["cse": "cse_x", "alerts": 0], "by": by]),
                       ("Stop waiting with 21 waits", ["id": "t3", "act": "stop_waits", "args": ["waits": (0..<21).map { "w\($0)" }], "by": by]),
                       ("a hold with no percent", ["id": "t4", "act": "set_limit", "args": ["cse": "cse_x", "sid": NSNull(), "mode": "hold", "at": NSNull()], "by": by]),
                       ("a level that does not exist", ["id": "t5", "act": "set_level", "args": ["cse": "cse_x", "level": "huge"], "by": by]),
                       ("levels with the lowest over the highest", ["id": "t9", "act": "set_range", "args": ["cse": "cse_x", "range": ["min": "max", "max": "low"]], "by": by]),
                       ("levels as text", ["id": "t10", "act": "set_range", "args": ["cse": "cse_x", "range": "high"], "by": by]),
                       ("levels with no range", ["id": "t11", "act": "set_range", "args": ["cse": "cse_x"], "by": by]),
                       ("levels with a third key", ["id": "t12", "act": "set_range", "args": ["cse": "cse_x", "range": ["min": "low", "max": "high", "by": "x"]], "by": by]),
                       ("an id with a slash", ["id": "t6", "act": "unarchive", "args": ["cse": "../cse_x"], "by": by])] as [(String, [String: Any])]
        for (what, p) in refused {
            let r = act(p), pl = r?["payload"] as? [String: Any] ?? [:]
            check("action refused before anything runs: \(what): bad, with its id, nothing before or after",
                  r?["event"] as? String == "result" && r?["success"] as? Bool == false && pl["reason"] as? String == "bad"
                  && pl["id"] as? String == p["id"] as? String && pl["before"] is NSNull && pl["after"] is NSNull
                  && pl["words"] as? String == KitActions.Words.bad)
        }
        check("an action with no id gets no answer", act(["act": "set_auto", "args": ["cse": "cse_x", "on": true]]) == nil)
        check("a path in a hook's words never goes up", PhoneLink.safeWords("would bring cse_X back from /private/var/folders/x/PATHMARK.jsonl")
              == "would bring cse_X back from a file on this Mac" && PhoneLink.safeWords("It did not come back: ~/src/a b.") == "It did not come back: a file on this Mac b."
              && PhoneLink.safeWords("Effort is High now.") == "Effort is High now.")
        let v = PhoneLink.values(KitActions.Values(level: "high", manual: true, waits: (0..<25).map { "w\($0)" } + ["bad id"]))
        check("before and after: at most 20 waits, ids only", (v["waits"] as? [String])?.count == 20 && v["level"] as? String == "high")
        check("what the Mac signs: kit-mac-v1, its id and the challenge, one per line, as the server checks it",
              PhoneLink.signed(mac: "mac_ab", nonce: "n0nce") == Data("kit-mac-v1\nmac_ab\nn0nce".utf8))

        // the server's address: one setting, and STTARK_PHONE_URL for tests; a path is allowed
        unsetenv("STTARK_PHONE_URL")
        check("the address: kit.sttark.com, its own origin: the API and the socket at its root", PhoneLink.shown == "kit.sttark.com"
              && PhoneLink.socketURL.absoluteString == "wss://kit.sttark.com/mac" && PhoneLink.url("api/mac/link").absoluteString == "https://kit.sttark.com/api/mac/link")
        check("a link page on kit.sttark.com opens; one on another host, or at the first address, never does",
              PhoneLink.page(from: ["link": "https://kit.sttark.com/link/abc", "poll": String(repeating: "a", count: 43), "code": "ABCD", "expires_at": 1_800_000_000])?.code == "ABCD"
              && PhoneLink.page(from: ["link": "https://evil.example/link/x", "poll": String(repeating: "a", count: 43), "code": "ABCD"]) == nil
              && PhoneLink.page(from: ["link": "https://building.sttark.com/kit/link/abc", "poll": String(repeating: "a", count: 43), "code": "ABCD"]) == nil)
        setenv("STTARK_PHONE_URL", "https://building.sttark.com/kit/", 1)
        check("an address with a path: the API and the socket under it", PhoneLink.shown == "building.sttark.com/kit"
              && PhoneLink.socketURL.absoluteString == "wss://building.sttark.com/kit/mac"
              && PhoneLink.url("api/mac/link").absoluteString == "https://building.sttark.com/kit/api/mac/link")
        setenv("STTARK_PHONE_URL", "http://127.0.0.1:9", 1)
        check("a local copy: ws, not wss", PhoneLink.socketURL.absoluteString == "ws://127.0.0.1:9/mac" && PhoneLink.shown == "127.0.0.1:9")

        // the key in a key file
        let keyFile = dir.appendingPathComponent("unit-key.pem")
        setenv("STTARK_PHONE_KEY", keyFile.path, 1)
        if let k = try? PhoneLink.Key.make(), let back = PhoneLink.Key.load("file") {
            let mode = (try? FileManager.default.attributesOfItem(atPath: keyFile.path)[.posixPermissions] as? Int) ?? 0
            let msg = PhoneLink.signed(mac: "mac_x", nonce: "abcdefghijklmnop")
            let sig = (try? back.sign(msg)).flatMap { try? P256.Signing.ECDSASignature(derRepresentation: $0) }
            let pub = try? P256.Signing.PublicKey(derRepresentation: k.publicKey)
            check("a key file: made only this user can read, the same key loads, it signs in DER, the server records keychain",
                  mode == 0o600 && back.publicKey == k.publicKey && sig.map { pub?.isValidSignature($0, for: msg) == true } == true
                  && k.kind == "file" && k.serverKind == "keychain" && k.publicKey.count == 91)
            check("a key of another kind does not load from it", PhoneLink.Key.load("secure-enclave") == nil && PhoneLink.Key.load("keychain") == nil)
            PhoneLink.Key.drop("file")
            check("drop: the key file is gone", !FileManager.default.fileExists(atPath: keyFile.path) && PhoneLink.Key.load("file") == nil)
        } else {
            check("a key file is made and loads", false)
        }
        check("a new Mac id: mac_ and 32 hex digits, a new one each time", PhoneLink.newMacId().count == 36 && PhoneLink.newMacId() != PhoneLink.newMacId())
        var s = PhoneLink.Status(stage: .linked, email: "kip.valve@sttark.com", connected: true, lastSent: Date())
        check("Settings when linked: the account and Last sent", s.words.hasPrefix("Your sessions show at 127.0.0.1:9, signed in as kip.valve@sttark.com.")
              && s.words.contains("Last sent") && !s.warn && !s.canLink)
        s.connected = false
        s.problem = "no network"
        check("linked, not connected: why, as a warning", s.words.contains("Not connected: no network. The Kit tries again by itself.") && s.warn)
        check("removed on the phone: a warning, and Link this Mac… again", PhoneLink.Status(stage: .removed).warn && PhoneLink.Status(stage: .removed).canLink)
        check("off: nothing goes up", PhoneLink.Status(stage: .off).words == "Nothing goes to 127.0.0.1:9." && !PhoneLink.Status(stage: .off).canLink)

        // the phone lines on the Events page, in plain words
        func event(_ rest: String) -> KitEvent? { Events.kitLine("2026-11-15 11:32:10 phone  " + rest, Events.Names()) }
        let a = event("action set_level cse_01PhoneKitDesign by kip.valve@sttark.com: ok: Effort is High now. Auto is off for this session.")
        check("Events: an action from the phone, its words and who asked", a?.kind == .phone && a?.level == .info
              && a?.text == "From the phone: Effort is High now. Auto is off for this session." && a?.detail == ["Asked by kip.valve@sttark.com, with an effort level."])
        check("Events: an action the Kit refused is a warning", event("action rm_rf - by kip.valve@sttark.com: bad: This change is not possible.")?.level == .warn)
        check("Events: not connected, and why", event("not connected: no network; the Kit tries again")?.text == "Not connected to 127.0.0.1:9: no network"
              && event("not connected: another copy of the Kit on this Mac took over the connection; the Kit tries again in a minute")?.detail == ["The Kit tries again in a minute."])
        check("Events: removed and refused are warnings; connected and bye are routine",
              event("removed from your phone (4401): the Kit dropped this Mac's key")?.level == .warn && event("refused (4403): not on the roster")?.level == .warn
              && event("connected to kit.sttark.com")?.routine == true && event("bye: sleep")?.text == "Told 127.0.0.1:9 that this Mac sleeps")
        check("Events: linked, and the link page with its code", event("linked to kip.valve@sttark.com")?.text == "This Mac is linked to your phone"
              && event("link page opened, code KXRT, until 11:40 AM")?.detail == ["This Mac's code: KXRT.", "It works until 11:40 AM."])
        let r = event("reminder to your phone: Order page login")
        check("Events: a reminder that went to the phone, under its session", r?.kind == .phone && r?.name == "Order page login"
              && r?.text == "Reminder to your phone: it has waited on you for 10 minutes")
        check("Events: a reminder that could not go is a warning; the phones count is routine",
              event("reminder did not go to your phone, a Mac notice instead: Order page login")?.level == .warn
              && event("phones that get notices: 0")?.routine == true && event("phones that get notices: 2")?.text == "2 phones get Needs you notices")
        let q = Events.kitLine("2026-11-15 11:32:10 app    waiting notice skipped: Order page login: it sent a Reach me by message in the last 30 min", Events.Names())
        check("Events: no reminder after a Reach me by message, under its session", q?.kind == .wait && q?.name == "Order page login"
              && q?.text == "No reminder: it sent you a Reach me by message in the last 30 minutes")
        unsetenv("STTARK_PHONE_KEY")
        unsetenv("STTARK_PHONE_URL")
    }

    // MARK: where a Needs you reminder goes

    /// A session's last reply, as the minute's check writes it: the Claude app's time of its last event.
    static func reply(_ cse: String, ago: Int) {
        State.change { s in
            var all = s["sessions"] as? [String: Any] ?? [:]
            var x = all[cse] as? [String: Any] ?? [:]
            var app = x["app"] as? [String: Any] ?? [:]
            app["last_event_at"] = Sample.iso(Int(Date().timeIntervalSince1970) - ago)
            x["app"] = app
            all[cse] = x
            s["sessions"] = all
        }
    }

    /// `claude-notify` in a session, on the test folder, sending nothing (STTARK_NOTIFY_DRY).
    @discardableResult
    static func notify(_ args: [String], session: String?) -> Int32 {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        p.arguments = ["Resources/hooks/notify.py"] + args
        var env = ProcessInfo.processInfo.environment.filter { $0.key != "CLAUDE_PID" && $0.key != "CLAUDE_CODE_SESSION_ID" }
        env["STTARK_NOTIFY_DRY"] = "1"
        if let session { env["CLAUDE_CODE_BRIDGE_SESSION_ID"] = session } else { env.removeValue(forKey: "CLAUDE_CODE_BRIDGE_SESSION_ID") }
        p.environment = env
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        guard (try? p.run()) != nil else { return -1 }
        p.waitUntilExit()
        return p.terminationStatus
    }

    /// The rules with no server: where, never both, and the Reach me by rule, on the test folder.
    static func reminderChecks(dir: URL, kit: URL) {
        check("where: at the Mac, always this Mac's notice", PhoneLink.place(atMac: true, connected: true, phones: 2) == .mac
              && PhoneLink.place(atMac: true, connected: false, phones: 0) == .mac)
        check("where: away, connected, a phone gets pushes: the phone", PhoneLink.place(atMac: false, connected: true, phones: 1) == .phone)
        check("where: away with no connection, or no phone with notices on: this Mac's notice, as before the phone",
              PhoneLink.place(atMac: false, connected: false, phones: 1) == .mac && PhoneLink.place(atMac: false, connected: true, phones: 0) == .mac)
        var st = PhoneLink.Status(stage: .linked, email: "kip.valve@sttark.com", connected: true)
        st.phones = 1
        check("Settings: the line on Needs you notices while linked", st.notices == "Needs you notices go to your phone when you are away from this Mac.")
        st.phones = 0
        check("Settings: with no phone that gets them, what to do", st.notices == "Needs you notices go to your phone when you are away from this Mac. No phone gets them now: turn them on in Menu on your phone.")
        check("Settings: no line while not linked or off", PhoneLink.Status(stage: .notLinked).notices == nil && PhoneLink.Status(stage: .off).notices == nil)

        UserDefaults.standard.removeObject(forKey: "waitingTold")
        Sample.write(dir: dir, kit: kit, now: Int(Date().timeIntervalSince1970))
        let log = { (try? String(contentsOf: logURL, encoding: .utf8)) ?? "" }
        shown = []
        PhoneLink.atMac = { true }
        Waiting.notifyDue()
        check("at the Mac: this Mac's notice for the session that has needed you 22 min, not the one at 3 min", shown == [["cse_01PhoneOrderLogin"]])
        Waiting.notifyDue()
        check("once per reply: no second notice a minute later", shown.count == 1)
        reply("cse_01PhoneOrderLogin", ago: 660)
        PhoneLink.atMac = { false }
        Waiting.notifyDue()
        check("away, with no connection to the server: this Mac's notice, as before the phone", shown.count == 2 && shown[1] == ["cse_01PhoneOrderLogin"])

        // the Reach me by rule: notify.py notes reach_sent[cse] when a message goes at least one way
        check("claude-notify in a session (a dry send): it goes", notify(["Laminator quote", "The supplier answered."], session: "session_01PhoneOrderLogin") == 0)
        let sent = Waiting.reachSent()
        check("notify.py noted reach_sent for the session, now", sent["cse_01PhoneOrderLogin"].map { abs($0 - Date().timeIntervalSince1970) < 30 } == true)
        reply("cse_01PhoneOrderLogin", ago: 700)
        Waiting.notifyDue()
        check("a session that sent a Reach me by message in the last 30 min: no reminder anywhere, and the log says why",
              shown.count == 2 && log().contains("waiting notice skipped: Order page login: it sent a Reach me by message in the last 30 min"))
        State.change { s in s["reach_sent"] = ["cse_01PhoneOrderLogin": Date().timeIntervalSince1970 - 31 * 60, "cse_01PhoneOld": Date().timeIntervalSince1970 - 2 * 86400] }
        reply("cse_01PhoneOrderLogin", ago: 740)
        Waiting.notifyDue()
        check("31 min after the message: the reminder comes again", shown.count == 3)
        notify(["Nozzle check", "The test page is ready."], session: "session_01PhoneNozzle")
        check("the next message keeps the newer ones and drops one over a day old", Set(Waiting.reachSent().keys) == ["cse_01PhoneOrderLogin", "cse_01PhoneNozzle"])
        notify(["--test"], session: nil)
        check("claude-notify --test, from no session, notes nothing", Waiting.reachSent().count == 2)
        State.change { s in s["reach"] = ["ways": ["chat"], "email": ""] }
        notify(["Price drop", "It is under 9000 now."], session: "session_01PhoneKitDesign")
        check("a message that went no way (no Chat webhook) notes nothing", Waiting.reachSent()["cse_01PhoneKitDesign"] == nil)

        // Reach me by's alerts off: no reminder on this Mac or the phone, and the log says why; claude-notify keeps the
        // message in the Kit, on its session, and exits 0
        State.change { s in s["reach"] = ["ways": ["chat"], "email": "", "chat": "https://chat.googleapis.com/v1/spaces/x", "alerts": false] }
        let before = shown.count
        reply("cse_01PhoneOrderLogin", ago: 800)
        PhoneLink.atMac = { true }
        Waiting.notifyDue()
        reply("cse_01PhoneOrderLogin", ago: 860)
        PhoneLink.atMac = { false }
        Waiting.notifyDue()
        check("alerts off: no reminder at the Mac or away, and the log says why",
              shown.count == before && log().contains("waiting notice skipped: Order page login: alerts are off"))
        check("alerts off: claude-notify keeps the message on its session and exits 0",
              notify(["Laminator quote", "The supplier answered."], session: "session_01PhoneOrderLogin") == 0
              && Kept.of("cse_01PhoneOrderLogin").first?.subject == "Laminator quote" && Kept.of("cse_01PhoneOrderLogin").first?.why == "alerts are off")
        try? FileManager.default.removeItem(at: Kept.file)

        // one session's own alerts off, with Reach me by's alerts on: no reminder for it, on this Mac or the phone, and
        // its message is kept on it, the same way, with its own reason
        State.change { s in
            s["reach_sent"] = [String: Any]()
            s["reach"] = ["ways": ["chat"], "email": "", "chat": "https://chat.googleapis.com/v1/spaces/x"]
        }
        let shownBefore = shown.count
        Alerts.set("cse_01PhoneOrderLogin", on: false, title: "Order page login", by: .window)
        reply("cse_01PhoneOrderLogin", ago: 880)
        PhoneLink.atMac = { true }
        Waiting.notifyDue()
        reply("cse_01PhoneOrderLogin", ago: 900)
        PhoneLink.atMac = { false }
        Waiting.notifyDue()
        check("its alerts off: no reminder at the Mac or away, and the log says why", shown.count == shownBefore
              && log().contains("waiting notice skipped: Order page login: its alerts are off"))
        check("its alerts off: claude-notify keeps the message on the session, with its reason, and exits 0",
              notify(["Order page", "The login works."], session: "session_01PhoneOrderLogin") == 0
              && Waiting.reachSent()["cse_01PhoneOrderLogin"] == nil
              && Kept.of("cse_01PhoneOrderLogin").first?.subject == "Order page"
              && Kept.of("cse_01PhoneOrderLogin").first?.why == "this session's alerts are off")
        let events = Events.read(kitLog: logURL)
        check("the Events page: the alerts turned off, the reminder skipped, the message kept",
              events.contains { $0.text == "Alerts turned off" && $0.session == "cse_01PhoneOrderLogin" && $0.detail.first?.hasPrefix("From the Kit window.") == true }
              && events.contains { $0.text == "No reminder: its alerts are off" && $0.name == "Order page login" }
              && events.contains { $0.text.hasPrefix("Message kept in the Kit, not sent") && $0.session == "cse_01PhoneOrderLogin"
                                   && $0.detail.first?.contains("this session's alerts are off") == true })
        try? FileManager.default.removeItem(at: Kept.file)
        Alerts.set("cse_01PhoneOrderLogin", on: true, title: "Order page login", by: .phone)
        reply("cse_01PhoneOrderLogin", ago: 920)
        Waiting.notifyDue()
        check("its alerts on again: the reminder comes again", shown.count == shownBefore + 1)
        UserDefaults.standard.removeObject(forKey: "waitingTold")
    }

    static func finish(_ dir: URL) {
        try? FileManager.default.removeItem(at: dir)
        print(fails == 0 ? "all passed" : "\(fails) failed")
        exit(fails == 0 ? 0 : 1)
    }

    /// The snapshot with each time moved back by `shift` seconds: the fixture reads the same on every run.
    static func moved(_ v: Any, by shift: Int, key: String = "") -> Any {
        let times: Set<String> = ["at", "resets", "until", "time_at", "waiting_since", "turn_at", "since", "by", "failing_since", "replied", "started", "done"]
        if let d = v as? [String: Any] { return d.reduce(into: [String: Any]()) { $0[$1.key] = moved($1.value, by: shift, key: $1.key) } }
        if let a = v as? [Any] { return a.map { moved($0, by: shift) } }
        if times.contains(key), let n = v as? NSNumber, !(v is Bool), n.intValue >= 1_000_000_000 { return n.intValue - shift }
        return v
    }

    static func moved(_ p: [String: Any], by shift: Int) -> [String: Any] { moved(p as Any, by: shift) as? [String: Any] ?? [:] }

    /// Runs a command found on the PATH (node) and returns its exit code and output.
    static func run(_ args: [String]) -> (Int32, String) {
        let p = Process(), pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        p.arguments = args
        p.standardOutput = pipe
        p.standardError = pipe
        guard (try? p.run()) != nil else { return (-1, "") }
        let d = pipe.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        let out = String(data: d, encoding: .utf8) ?? ""
        if p.terminationStatus == 127 { print("Node is needed for the schema check: install it, then run the test again.") }
        return (p.terminationStatus, out)
    }
}

/// The sample state, as the hooks and the app write it, with a marker in every place that must stay on the Mac.
enum Sample {
    /// usage/by-session.json as usage-scan.py writes it, for 30 days to `now`: a session with a link and its agents,
    /// one with a link and no agents, one only on this Mac, the Kit's checks and another app's unnamed runs. Its keys
    /// hold a folder's name and a session file's id, which never go up. `many` adds that many small sessions.
    /// `blocks` adds the builders of usageState() (blockSessions), and `builders` that many more small builders of Site
    /// map plan.
    static func usage(kit: URL, now: Date, many: Int = 0, blocks: Bool = false, builders: Int = 0) {
        let days = (0..<30).map { SessionUsage.day(now, plus: $0 - 29) }
        var sessions: [[String: Any]] = [
            ["key": "cse:cse_01PhoneSiteMap", "kind": "session", "cse": "cse_01PhoneSiteMap", "title": "Site map plan", "last": now.timeIntervalSince1970 - 1620],
            ["key": "cse:cse_01PhoneHvac", "kind": "session", "cse": "cse_01PhoneHvac", "title": "HVAC updates", "last": now.timeIntervalSince1970 - 600],
            ["key": "sid:5f1c2e7a-0000-4000-8000-PATHMARK", "kind": "local", "cse": NSNull(), "title": "Bin label sizes", "last": now.timeIntervalSince1970 - 7200],
            ["key": "kit", "kind": "kit", "cse": NSNull(), "title": "Sttark Claude Kit checks", "last": now.timeIntervalSince1970 - 3600],
            ["key": "runs:ReportBot", "kind": "runs", "cse": NSNull(), "title": "Runs with no name in ReportBot", "last": now.timeIntervalSince1970 - 900],
        ]
        var rows: [[Any]] = [], agents: [[Any]] = [], work: [[Any]] = []
        for d in 0..<30 {
            rows.append([0, d, 0, 2.0, 9.0, 1.0e6, 4.0e6])
            rows.append([1, d, 1, 1.5, 1.0, 5.0e5, 3.0e5])
            rows.append([2, d, 0, 0.7, 0.0, 2.0e5, 0])
            rows.append([3, d, 2, 0.05, 0.0, 9.0e4, 0])
            rows.append([4, d, 2, 0.02, 0.0, 4.0e4, 0])
            agents.append([0, d, 3])
            // [session, day, kind, seconds at work]: the site map is software and some design, HVAC design, the rest small
            work.append([0, d, 0, 5400]); work.append([0, d, 1, 1800]); work.append([1, d, 1, 2700]); work.append([2, d, 3, 900])
        }
        for i in 0..<many {
            sessions.append(["key": "cse:cse_01PhoneMany\(i)", "kind": "session", "cse": "cse_01PhoneMany\(i)", "title": "Small session \(i)",
                             "last": now.timeIntervalSince1970 - Double(i * 60)])
            rows.append([5 + i, 29, 0, 0.01 + Double(i) * 0.0001, 0.0, 1000, 0])
        }
        if blocks {
            // [cse, title, first day, last day, own, agents]: each one's use on each day from the first to the last
            for (cse, title, from, to, own, ag) in blockSessions {
                let s = sessions.count
                sessions.append(["key": "cse:" + cse, "kind": "session", "cse": cse, "title": title, "last": now.timeIntervalSince1970 - Double((29 - to) * 86400 + 300 + s)])
                for d in from...to { rows.append([s, d, 0, own, ag, 1.0e5, ag > 0 ? 2.0e5 : 0]) }
                if ag > 0 { agents.append([s, to, 1]) }
                work.append([s, to, 3, 1800])
            }
        }
        for i in 0..<builders {
            let s = sessions.count
            sessions.append(["key": "cse:cse_01PhoneBuilt\(i)", "kind": "session", "cse": "cse_01PhoneBuilt\(i)", "title": "Site map plan · Part \(i)",
                             "last": now.timeIntervalSince1970 - Double(i * 60)])
            rows.append([s, 29, 0, 0.001 + Double(i) * 0.00001, 0.0, 1000, 0])
        }
        let j: [String: Any] = ["v": 1, "at": now.timeIntervalSince1970, "keep_days": 45, "days": days,
                                "models": [["id": "claude-opus-5-5", "name": "Opus 5.5", "priced": true], ["id": "claude-sonnet-5-5", "name": "Sonnet 5.5", "priced": true],
                                           ["id": "claude-haiku-5-5", "name": "Haiku 5.5", "priced": true]],
                                "sessions": sessions, "rows": rows, "agents": agents, "unpriced": [String: Any](),
                                "kinds": [["id": "software", "name": "Software", "x": 12], ["id": "design", "name": "Design", "x": 5],
                                          ["id": "admin", "name": "Browser and admin", "x": 2.5], ["id": "small", "name": "Small or mixed", "x": 2]],
                                "work": work]
        try? FileManager.default.createDirectory(at: kit.appendingPathComponent("usage"), withIntermediateDirectories: true)
        try? JSONSerialization.data(withJSONObject: j).write(to: kit.appendingPathComponent("usage/by-session.json"))
    }

    /// The sessions that Sample.usage adds for blocks: [cse, title, first day, last day, own, agents], days 0 to 29
    /// (29 is today). Site map plan (in the scan) has two builders in the last 7 days and one only before them; Sttark
    /// Claude Kit (not in the scan) has one; Die cabinet list has use only 20 days ago, a builder, a builder of that
    /// builder and a builder that is done; two sessions name each other as their lead.
    static let blockSessions: [(String, String, Int, Int, Double, Double)] = [
        ("cse_01PhoneCiWatch", "Site map plan · CI watch", 23, 29, 0.5, 0.5),
        ("cse_01PhonePressColor", "Press color", 0, 29, 0.3, 0.2),
        ("cse_01PhoneUseOld", "Site map plan · Old map export", 0, 19, 0.4, 0),
        ("cse_01PhoneNozzle", "Nozzle check page", 23, 29, 0.6, 0.4),
        ("cse_01PhoneDieList", "Die cabinet list", 0, 9, 0.2, 0),
        ("cse_01PhoneDiePhotos", "Die cabinet list · Die photos", 23, 29, 0.4, 0.3),
        ("cse_01PhoneDieLabels", "Die photos · Cabinet labels", 23, 29, 0.2, 0.1),
        ("cse_01PhoneDieIndex", "Die cabinet list · Die index", 27, 29, 0.1, 0),
        ("cse_01PhoneLoopA", "Loop test one", 23, 29, 0.15, 0),
        ("cse_01PhoneLoopB", "Loop test two", 23, 29, 0.12, 0),
    ]

    /// The Kit's state for the usage blocks: the leads' names and the builders' records, as builder.py writes them (CI
    /// watch's record is from an older Kit, with no title and no work), and `builders` more of Site map plan.
    static func usageState(now: Int, builders: Int = 0) -> [String: Any] {
        func rec(_ cse: String, _ lead: String, _ leadTitle: String, _ title: String?, _ work: String?, done: Bool = false) -> [String: Any] {
            var r: [String: Any] = ["cse": cse, "lead": lead, "lead_title": leadTitle, "at": now - 7200]
            if let title { r["title"] = title }
            if let work { r["work"] = work }
            if done { r["done_at"] = now - 3600 }
            return r
        }
        let site = "cse_01PhoneSiteMap", die = "cse_01PhoneDieList"
        var recs: [String: Any] = [
            "cse_01PhoneCiWatch": rec("cse_01PhoneCiWatch", site, "Site map plan", nil, nil),
            "cse_01PhonePressColor": rec("cse_01PhonePressColor", site, "Site map plan", "Press color", "Press color"),
            "cse_01PhoneUseOld": rec("cse_01PhoneUseOld", site, "Site map plan", "Site map plan · Old map export", "Old map export"),
            "cse_01PhoneNozzle": rec("cse_01PhoneNozzle", "cse_01PhoneKitDesign", "Sttark Claude Kit", "Nozzle check page", "Nozzle check page"),
            "cse_01PhoneDiePhotos": rec("cse_01PhoneDiePhotos", die, "Die cabinet list", "Die cabinet list · Die photos", "Die photos"),
            "cse_01PhoneDieLabels": rec("cse_01PhoneDieLabels", "cse_01PhoneDiePhotos", "Die photos", "Die photos · Cabinet labels", "Cabinet labels"),
            "cse_01PhoneDieIndex": rec("cse_01PhoneDieIndex", die, "Die cabinet list", "Die cabinet list · Die index", "Die index", done: true),
            "cse_01PhoneLoopA": rec("cse_01PhoneLoopA", "cse_01PhoneLoopB", "Loop test two", "Loop test one", "Loop test one"),
            "cse_01PhoneLoopB": rec("cse_01PhoneLoopB", "cse_01PhoneLoopA", "Loop test one", "Loop test two", "Loop test two"),
        ]
        for i in 0..<builders {
            recs["cse_01PhoneBuilt\(i)"] = rec("cse_01PhoneBuilt\(i)", site, "Site map plan", "Site map plan · Part \(i)", "Part \(i)")
        }
        return ["sessions": [site: ["title": "Site map plan"], "cse_01PhoneKitDesign": ["title": "Sttark Claude Kit"], die: ["title": "Die cabinet list"]],
                "builders": recs]
    }

    static func iso(_ t: Int) -> String {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f.string(from: Date(timeIntervalSince1970: Double(t)))
    }

    /// A write as the hooks make it: a new file, then a rename over state.json.
    static func hookWrite(_ obj: [String: Any], kit: URL) {
        let tmp = kit.appendingPathComponent("state.json.tmp")
        try! JSONSerialization.data(withJSONObject: obj).write(to: tmp)
        _ = rename(tmp.path, kit.appendingPathComponent("state.json").path)
    }

    /// A saved conversation with a prompt, a reply and other lines that must never leave the Mac.
    static func transcript(_ url: URL, cse: String) {
        try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        let lines = [
            #"{"type":"user","message":{"role":"user","content":"PROMPTMARK fix the order page"},"cwd":"/Users/sample/PATHMARK/src"}"#,
            #"{"type":"assistant","message":{"role":"assistant","content":[{"type":"text","text":"REPLYMARK done. TRANSCRIPTMARK"}]}}"#,
            #"{"type":"queue-operation","operation":"enqueue","content":"PROMPTMARK typed while it ran"}"#,
            #"{"type":"system","subtype":"bridge-session","bridgeSessionId":"\#(cse)"}"#,
        ]
        try? (lines.joined(separator: "\n") + "\n").write(to: url, atomically: true, encoding: .utf8)
    }

    @discardableResult
    static func write(dir: URL, kit: URL, now: Int) -> [String: Any] {
        let projects = dir.appendingPathComponent("PATHMARK-projects/-Users-sample-PATHMARK-src")
        let pid = Int(getpid())   // the app drops a hold row whose process is gone
        func tp(_ sid: String, _ cse: String) -> String {
            let u = projects.appendingPathComponent(sid + ".jsonl")
            transcript(u, cse: cse)
            return u.path
        }
        // keys the hooks never write, as a builder that copied a whole entry would pick them up
        let planted: [String: Any] = ["prompt": "PROMPTMARK what the person typed", "last_reply": "REPLYMARK what Claude said",
                                      "cwd": "/Users/sample/PATHMARK/src", "output": "OUTPUTMARK"]
        func session(_ cse: String, sid: String, _ title: String, _ level: String, ago: Int, reason: String = "", manual: Bool = false,
                     app: [String: Any] = [:], turn: Int? = nil, agents: [[String: Any]] = [], range: [String: Any]? = nil) -> (String, [String: Any]) {
            var a: [String: Any] = ["url": "https://claude.ai/code/session_" + cse.dropFirst(4), "working": false, "archived": false,
                                    "checked": now - 2, "unread": false, "seen": true]
            a.merge(app) { $1 }
            var x: [String: Any] = ["title": title, "level": level, "reason": reason, "manual": manual, "at": now - ago,
                                    "transcript": tp(sid, cse), "app": a]
            x.merge(planted) { a, _ in a }
            if let turn { x["turn_at"] = now - turn }
            if !agents.isEmpty { x["agents"] = agents }
            if let range { x["effort_range"] = range.merging(["by": "window", "set_at": now - 600]) { a, _ in a } }
            return (cse, x)
        }
        // one entry of a session's `agents` list, as the hooks write it; times are seconds ago
        func agent(_ id: String, _ type: String, _ desc: String, _ level: String, started: Int, done: Int? = nil) -> [String: Any] {
            ["tool_use_id": id, "agent_id": NSNull(), "type": type, "desc": desc, "level": level, "set_by": "kit", "reason": "",
             "started_at": now - started, "done_at": done.map { now - $0 } as Any? ?? NSNull()]
        }
        let longTitle = "Rework the label press color profiles for the new matte stock, then compare each run against the reference prints and write up which settings changed and why they did"
        let list: [(String, [String: Any])] = [
            session("cse_01PhoneOrderLogin", sid: "5b0c2f4e-1d7a-4c11-9e2b-3a6f8d0c1e21", "Order page login", "high", ago: 1320, reason: "A plan with several steps",
                    app: ["needs": true, "why": "a plan waits for your go-ahead", "last_event_at": iso(now - 1320)]),
            session("cse_01PhoneNozzle", sid: "6c1d3e5f-2e8b-4d22-8f3c-4b7a9e1d2f32", "Nozzle check page", "medium", ago: 180, reason: "Page edits",
                    app: ["needs": true, "why": "it asks which head to test first", "last_event_at": iso(now - 180)]),
            session("cse_01PhoneKitDesign", sid: "7d2e4f6a-3f9c-4e33-9a4d-5c8b0f2e3a43", "Sttark Claude Kit", "xhigh", ago: 30,
                    reason: "Design question on a full app window", app: ["working": true], turn: 360, range: ["min": "high", "max": "max"]),
            session("cse_01PhoneHvac", sid: "8e3f5a7b-4a0d-4f44-8b5e-6d9c1a3f4b54", "HVAC updates", "medium", ago: 60, reason: "Reads photos and compares them",
                    app: ["background": ["agents": 2, "bash": 0, "what": "Photos of the B unit heads", "since": now - 540]],
                    agents: [agent("toolu_01PhoneHvacA", "general-purpose", "Photos of the A unit heads", "medium", started: 900),
                             agent("toolu_01PhoneHvacB", "Explore", "Photos of the B unit heads", "low", started: 540),
                             agent("toolu_01PhoneHvacOld", "fork", "Read the service notes", "", started: 1500, done: 1200),
                             agent("toolu_01PhoneHvacNew", "", "", "extra", started: 700, done: 300),
                             agent("toolu bad/PATHMARK", "Explore", "PATHMARK an agent with an id the schema does not take", "low", started: 600)]),
            session("cse_01PhonePressColor", sid: "9f4a6b8c-5b1e-4a55-9c6f-7e0d2b4a5c65", "Press color", "high", ago: 20, manual: true,
                    app: ["working": true], turn: 840),
            session("cse_01PhoneCiWatch", sid: "0a5b7c9d-6c2f-4b66-8d7a-8f1e3c5b6d76", longTitle, "low", ago: 90, reason: "Waits for the build",
                    app: ["background": ["agents": 0, "bash": 1, "what": "Watch the release build", "since": now - 240]]),
            session("cse_01PhoneSiteMap", sid: "1b6c8d0e-7d3a-4c77-9e8b-9a2f4d6c7e87", "Site map plan", "high", ago: 3000, reason: "A plan for one map in all apps"),
            session("cse_01PhoneUsageReport", sid: "2c7d9e1f-8e4b-4d88-8f9c-0b3a5e7d8f98", "Usage report", "medium", ago: 1200, reason: "A short report"),
            session("cse_01PhoneInventory", sid: "3d8e0f2a-9f5c-4e99-9a0d-1c4b6f8e9a09", "Inventory photo cleanup", "medium", ago: 5400, reason: "Many small edits"),
            session("cse_01PhoneIdle", sid: "4e9f1a3b-0a6d-4faa-8b1e-2d5c7a9f0b1a", "IDLEMARK quarterly notes", "low", ago: 7200, reason: "IDLEMARK a short task"),
            session("cse_01PhoneUnseen", sid: "5f0a2b4c-1b7e-4abb-9c2f-3e6d8b0a1c2b", "IDLEMARK unread reply", "low", ago: 1800,
                    app: ["unseen": true, "unread": true, "seen": false, "last_event_at": iso(now - 1800)]),
            session("cse_01PhoneRetry", sid: "6a1b3c5d-2c8f-4bcc-8d3a-4f7e9c1b2d3c", "Usage report retry", "medium", ago: 3600, reason: "Small fix",
                    agents: [agent("toolu_01PhoneRetryLost", "Explore", "Find the usage rows", "low", started: 4000)]),
        ]
        var sessions: [String: Any] = [:]
        for (k, v) in list { sessions[k] = v }
        func listed(_ id: String, _ title: String, _ bucket: String, _ ago: Int, unread: Bool = false, level: String = "") -> [String: Any] {
            ["id": id, "title": title, "bucket": bucket, "last": iso(now - ago), "unread": unread, "level": level]
        }
        let appList: [String: Any] = ["at": now - 4, "sessions": [
            listed("cse_01PhoneOrderLogin", "Order page login", "blocked", 1320, unread: true, level: "high"),
            listed("cse_01PhoneNozzle", "Nozzle check page", "blocked", 180, unread: true),
            listed("cse_01PhoneBinLabels", "Bin label sizes", "blocked", 720, unread: true),
            listed("cse_01PhoneKitDesign", "Sttark Claude Kit", "working", 30),
            listed("cse_01PhoneHvac", "HVAC updates", "idle", 60),
            listed("cse_01PhonePressColor", "Press color", "working", 20),
            listed("cse_01PhoneCiWatch", longTitle, "idle", 90),
            listed("cse_01PhoneSiteMap", "Site map plan", "idle", 3000),
            listed("cse_01PhoneUsageReport", "Usage report", "idle", 1200),
            listed("cse_01PhoneInventory", "Inventory photo cleanup", "idle", 5400),
            listed("cse_01PhoneIdle", "IDLEMARK quarterly notes", "idle", 7200),
            listed("cse_01PhoneUnseen", "IDLEMARK unread reply", "idle", 1800, unread: true),
            listed("cse_01PhoneRetry", "Usage report retry", "idle", 3600),
            listed("cse_01PhoneBack", "IDLEMARK brought back from the archive", "idle", 600),
        ]]
        func pause(_ cse: String, sid: String, _ title: String, limit: String, since: Int, until: Int, mode: String, at: Int, percent: Any,
                   agent: String? = nil, pid p: Int = pid) -> [String: Any] {
            var x: [String: Any] = ["sid": sid, "cse": cse, "title": title, "limit": limit, "since": now - since, "until": now + until,
                                    "pid": p, "what": mode == "hold" ? "hold" : "wait", "mode": mode, "at": at, "percent": percent]
            if let agent { x["agent"] = agent }
            return x
        }
        let pauses: [String: Any] = [
            "1b6c8d0e-7d3a-4c77-9e8b-9a2f4d6c7e87": pause("cse_01PhoneSiteMap", sid: "1b6c8d0e-7d3a-4c77-9e8b-9a2f4d6c7e87", "Site map plan",
                                                          limit: "5-hour", since: 3000, until: 7200, mode: "hold", at: 80, percent: 81),
            "1b6c8d0e-7d3a-4c77-9e8b-9a2f4d6c7e87/toolu_1": pause("cse_01PhoneSiteMap", sid: "1b6c8d0e-7d3a-4c77-9e8b-9a2f4d6c7e87", "Site map plan",
                                                                  limit: "5-hour", since: 2990, until: 7200, mode: "hold", at: 80, percent: 81, agent: "a1b2c3d4"),
            "2c7d9e1f-8e4b-4d88-8f9c-0b3a5e7d8f98": pause("cse_01PhoneUsageReport", sid: "2c7d9e1f-8e4b-4d88-8f9c-0b3a5e7d8f98", "Usage report",
                                                          limit: "5-hour", since: 1200, until: 7200, mode: "follow", at: 100, percent: 100),
            "3d8e0f2a-9f5c-4e99-9a0d-1c4b6f8e9a09": pause("cse_01PhoneInventory", sid: "3d8e0f2a-9f5c-4e99-9a0d-1c4b6f8e9a09", "Inventory photo cleanup",
                                                          limit: "Opus weekly", since: 5400, until: 3 * 86400, mode: "hold", at: 60, percent: 64.5),
            "dead-sid": pause("cse_01PhoneDead", sid: "dead-sid", "PATHMARK gone", limit: "5-hour", since: 100, until: 600, mode: "follow", at: 100,
                              percent: 100, pid: 999_999),
            "7e8f9a0b-term": pause("", sid: "7e8f9a0b-term", "Terminal session", limit: "5-hour", since: 600, until: 7200, mode: "follow", at: 100, percent: 100),
        ]
        let modes: [String: Any] = [
            "cse_01PhoneSiteMap": ["mode": "hold", "at": 80, "cse": "cse_01PhoneSiteMap", "sid": "1b6c8d0e-7d3a-4c77-9e8b-9a2f4d6c7e87",
                                   "title": "Site map plan", "by": "typed", "set_at": now - 3600],
            "cse_01PhoneInventory": ["mode": "hold", "at": 60, "cse": "cse_01PhoneInventory", "title": "Inventory photo cleanup", "by": "menu", "set_at": now - 7200],
            "cse_01PhonePressColor": ["mode": "credits", "cse": "cse_01PhonePressColor", "title": "Press color", "by": "menu", "set_at": now - 600],
        ]
        // the waits, with each one's target, script and question planted with markers
        let script = kit.appendingPathComponent("wait-scripts/e5f6a7.sh")
        try? FileManager.default.createDirectory(at: script.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? "#!/bin/zsh\necho SCRIPTMARK 3 in so far\nexit 1\n".write(to: script, atomically: true, encoding: .utf8)
        func wait(_ id: String, _ kind: String, cse: String, sid: String = "", _ title: String, why: String, by: Int?, setAgo: Int,
                  extra: [String: Any]) -> (String, [String: Any]) {
            var w: [String: Any] = ["id": id, "kind": kind, "why": why, "set_at": now - setAgo, "cse": cse, "sid": sid, "title": title,
                                    "transcript": projects.appendingPathComponent("waiting-\(id).jsonl").path, "cwd": "/Users/sample/PATHMARK/src",
                                    "session_url": cse.isEmpty ? "" : "https://claude.ai/code/session_" + cse.dropFirst(4),
                                    "prompt": "PROMPTMARK the Kit's message when it comes back"]
            w["by"] = by.map { now + $0 } as Any? ?? NSNull()
            w.merge(extra) { $1 }
            return (id, w)
        }
        let waitList: [(String, [String: Any])] = [
            wait("a1b2c3", "pr", cse: "cse_01PhoneRetry", sid: "6a1b3c5d-2c8f-4bcc-8d3a-4f7e9c1b2d3c", "Usage report retry",
                 why: "Sunday 5 PM: the reviewer merges within a day", by: 2 * 86400, setAgo: 3600,
                 extra: ["target": "Sttark/TARGETMARK-repo#12", "want": "merged", "what": "Merge of the retry fix PR",
                         "url": "https://github.com/Sttark/TARGETMARK-repo/pull/12"]),
            wait("d4e5f6", "pr", cse: "cse_01PhoneRetry", "Usage report retry", why: "The old branch closes after the merge", by: 2 * 86400 + 3600, setAgo: 3500,
                 extra: ["target": "Sttark/TARGETMARK-repo#13", "want": "closed", "url": "https://github.com/Sttark/TARGETMARK-repo/pull/13"]),
            wait("b2c3d4", "email-reply", cse: "cse_01PhoneLaminator", "Laminator quote", why: "They said 2 workdays; later misses this week's slot",
                 by: 3 * 86400, setAgo: 5 * 3600,
                 extra: ["target": "18cTARGETMARK01", "from": "Dana Sales <dana.sales@supplier.example>", "what": "Supplier's reply to the deposit email",
                         "subject": "SUBJECTMARK deposit",
                         // the person replied in its thread themselves (watch.py): when goes up, never where or which message
                         "replied": ["at": now - 1500, "where": "the email thread \"SUBJECTMARK deposit\"", "id": "MSGIDMARK01"]]),
            wait("e1f2a3", "email-reply", cse: "cse_01PhoneProof", "Label proof", why: "They sign off within a day", by: 86400, setAgo: 1800,
                 extra: ["target": "18cTARGETMARK04", "from": "buyer@customer.example", "what": "Customer's go-ahead on the label proof"]),
            wait("c3d4e5", "email-reply", cse: "cse_01PhoneLaminator", "Laminator quote", why: "Same supplier, the older thread",
                 by: 3 * 86400 + 3600, setAgo: 26 * 3600,
                 extra: ["target": "18cTARGETMARK02", "failing": "FAILMARK the Workrouter connector did not load in the check", "failing_since": now - 7200,
                         "failures": 4]),
            wait("e5f6a7", "check-script", cse: "cse_01PhonePowder", "Powder watch", why: "Ski season ends then", by: 40 * 86400, setAgo: 86400 - 600,
                 extra: ["source": "/Users/sample/PATHMARK/src/check-snow.sh", "script": script.path, "every": 7200,
                         "what": "12 in of new snow at the resort", "output": "OUTPUTMARK 3 in so far"]),
            wait("f6a7b8", "check-prompt", cse: "cse_01PhoneParts", "Supplier parts", why: "They promised Friday", by: 4 * 86400, setAgo: 7200,
                 extra: ["target": "Has QUESTIONMARK shipped the press parts?", "every": 3600]),
            wait("a7b8c9", "check-prompt", cse: "cse_01PhonePrice", "Laminator price", why: "The quote ends Monday", by: 5 * 86400, setAgo: 1800,
                 extra: ["target": "Is the QUESTIONMARK laminator price under 9000?", "every": 3600, "what": "Price drop on the laminator"]),
            wait("b8c9d0", "at", cse: "cse_01PhonePressCheck", "Press check", why: "Look at the press run at the end of the shift", by: nil, setAgo: 3600,
                 extra: ["at": now + 7200]),
            wait("c9d0e1", "email-reply", cse: "cse_01PhoneOld", "Old wait", why: "A reply came", by: 86400, setAgo: 9000,
                 extra: ["target": "18cTARGETMARK03", "stage": "back", "what": "SNIPPETMARK replied: deposit received", "back_at": now - 300]),
            wait("d0e1f2", "at", cse: "", "Terminal job", why: "A check from Terminal", by: nil, setAgo: 600, extra: ["at": now + 3 * 3600]),
        ]
        var waits: [String: Any] = [:]
        for (k, v) in waitList { waits[k] = v }
        let state: [String: Any] = [
            "paused": false, "limit_credits_all": false, "effort_range": ["min": "medium", "max": "xhigh"], "sessions": sessions, "app_list": appList, "limit_pauses": pauses, "limit_modes": modes,
            "waits": waits,
            // Site map plan (it holds at 80%) leads the long CI session and Press color, which has its own setting; Sttark
            // Claude Kit (its own levels) leads the Nozzle check page
            "builders": ["cse_01PhoneCiWatch": ["cse": "cse_01PhoneCiWatch", "lead": "cse_01PhoneSiteMap", "lead_title": "Site map plan", "at": now - 900],
                         "cse_01PhonePressColor": ["cse": "cse_01PhonePressColor", "lead": "cse_01PhoneSiteMap", "lead_title": "Site map plan", "at": now - 1800],
                         "cse_01PhoneNozzle": ["cse": "cse_01PhoneNozzle", "lead": "cse_01PhoneKitDesign", "lead_title": "Sttark Claude Kit", "at": now - 3000]],
            // each session's alerts start off: the person turned on the three the reminder and message tests use, and
            // turned one off by hand; every other session has no choice, so its alerts are off
            "alerts": ["cse_01PhoneOrderLogin": ["on": true, "at": now - 3600, "by": "window", "title": "Order page login"],
                       "cse_01PhoneNozzle": ["on": true, "at": now - 3600, "by": "window", "title": "Nozzle check page"],
                       "cse_01PhoneKitDesign": ["on": true, "at": now - 3600, "by": "phone", "title": "Sttark Claude Kit"],
                       "cse_01PhoneCiWatch": ["on": false, "at": now - 7200, "by": "phone", "title": "CI watch"]],
            "reach": ["ways": ["chat", "email", "mac", "text", "bogus"], "email": "reachmark.person@sttark.com", "phone": "+1 864 555 0100 REACHMARK",
                      "chat": "https://chat.googleapis.com/v1/spaces/REACHMARK"],
            "keep": ["env": "env_01Sample", "alone": ["cse_01PhoneLaminator": ["transcript": projects.appendingPathComponent("alone.jsonl").path,
                                                                              "title": "Laminator quote", "at": now - 600]]],
            "models": [["id": "claude-sonnet-5-5", "label": "Sonnet 5.5"]],
        ]
        hookWrite(state, kit: kit)
        let usage: [String: Any] = ["at": now - 60, "usage": [
            "extra_usage": ["is_enabled": true, "spend_limit_reached": false],
            "limits": [["kind": "session", "percent": 100, "resets_at": iso(now + 7200), "scope": NSNull(), "is_active": true],
                       ["kind": "weekly_all", "percent": 64, "resets_at": iso(now + 3 * 86400), "scope": NSNull(), "is_active": false],
                       ["kind": "weekly_scoped", "percent": 64.5, "resets_at": iso(now + 3 * 86400 + 3600),
                        "scope": ["model": ["id": NSNull(), "display_name": "Opus"], "surface": NSNull()], "is_active": false]]]]
        try! JSONSerialization.data(withJSONObject: usage).write(to: kit.appendingPathComponent("usage.json"))
        let local: [String: Any] = ["at": now, "sessions": [
            ["id": "5f1c2e7a-local-1", "title": "LOCALMARK bin label sizes", "cwd": "/Users/sample/PATHMARK/labels", "where": "terminal",
             "last": now - 2100, "transcript": projects.appendingPathComponent("local-1.jsonl").path, "pending": false]]]
        try! JSONSerialization.data(withJSONObject: local).write(to: kit.appendingPathComponent("local-sessions.json"))
        // what else the Kit keeps on this Mac: the log (with prompt starts), the reply checks' notes, a message waiting to go
        try? ("2026-11-15 10:02:48 change cse_01PhoneOrderLogin high->xhigh (2.2s) xhigh - LOGMARK | PROMPTMARK fix the login\n"
              + "2026-11-15 10:03:00 wait   e5f6a7 checked: NO, OUTPUTMARK\n").write(to: dir.appendingPathComponent("log"), atomically: true, encoding: .utf8)
        try? #"{"cse_01PhoneOrderLogin": [{"note": "NOTEMARK REPLYMARK"}]}"#.write(to: kit.appendingPathComponent("working-notes.json"), atomically: true, encoding: .utf8)
        // the progress check-ins (checkin.py): HVAC's run has a note; Kit design's note is of a run that ended before
        // this one started, so it stays on the Mac, as do the places each record was read to
        let checkins: [String: Any] = ["sessions": [
            "cse_01PhoneHvac": ["start": now - 1500, "seen": now - 30, "sent": now - 420, "n": 1, "note_at": now - 420,
                                "note": "It read the photos of the A unit heads and found two blocked nozzles. Next it reads the B unit photos.",
                                "subject": "Photos of the B unit heads, working 18 min",
                                "files": [projects.appendingPathComponent("TRANSCRIPTMARK.jsonl").path: [1200, 5]]],
            "cse_01PhoneKitDesign": ["start": now - 360, "seen": now - 30, "sent": now - 2000, "note_at": now - 2000, "note": "NOTEMARK an old run"],
        ], "errors": [String: Any]()]
        try! JSONSerialization.data(withJSONObject: checkins).write(to: kit.appendingPathComponent("checkins.json"))
        let queue = kit.appendingPathComponent("notify-queue")
        try? FileManager.default.createDirectory(at: queue, withIntermediateDirectories: true)
        try? #"{"subject": "REPLYMARK", "body": "NOTEMARK", "phone": "REACHMARK", "ways": ["text"]}"#.write(to: queue.appendingPathComponent("x.json.hold"), atomically: true, encoding: .utf8)
        archived(dir: dir, kit: kit, version: 1)
        return state
    }

    /// The sample with more builders: the idle lead Die cabinet list with one builder at work, that one's own builder which
    /// waits, two idle ones and one idle one with a message (the test puts it in kept.json); one idle builder of Site map
    /// plan; a builder whose lead is gone; and a lead whose builders are all idle. Each idle one that must stay has a marker.
    static func leads(_ state: [String: Any], now: Int) -> [String: Any] {
        var s = state
        var sessions = s["sessions"] as? [String: Any] ?? [:], builders = s["builders"] as? [String: Any] ?? [:]
        var waits = s["waits"] as? [String: Any] ?? [:], modes = s["limit_modes"] as? [String: Any] ?? [:]
        var app = s["app_list"] as? [String: Any] ?? [:]
        var listed = app["sessions"] as? [[String: Any]] ?? []
        func add(_ cse: String, _ title: String, ago: Int, working: Bool = false, lead: String? = nil, _ leadTitle: String = "", _ work: String = "") {
            sessions[cse] = ["title": title, "level": "medium", "reason": "", "manual": false, "at": now - ago, "turn_at": now - ago,
                             "app": ["url": "https://claude.ai/code/session_" + cse.dropFirst(4), "working": working, "archived": false,
                                     "checked": now - 2, "unread": false, "seen": true]] as [String: Any]
            listed.append(["id": cse, "title": title, "bucket": working ? "working" : "idle", "last": iso(now - ago), "unread": false, "level": ""])
            if let lead { builders[cse] = ["cse": cse, "lead": lead, "lead_title": leadTitle, "title": title, "work": work, "at": now - ago - 60] as [String: Any] }
        }
        let list = "cse_01PhoneDieList", name = "Die cabinet list"
        add(list, name, ago: 7000)
        add("cse_01PhoneDiePhotos", name + " · Die photos", ago: 700, working: true, lead: list, name, "Die photos")
        add("cse_01PhoneDieLabels", "Die photos · Cabinet labels", ago: 800, lead: "cse_01PhoneDiePhotos", "Die photos", "Cabinet labels")
        add("cse_01PhoneDieIndex", name + " · Die index", ago: 900, lead: list, name, "Die index")
        add("cse_01PhoneDieIdle1", name + " · IDLEMARK wash log", ago: 5000, lead: list, name, "IDLEMARK wash log")
        add("cse_01PhoneDieIdle2", name + " · IDLEMARK old drawers", ago: 5200, lead: list, name, "IDLEMARK old drawers")
        add("cse_01PhoneSiteIdle", "Site map plan · IDLEMARK dock doors", ago: 4000, lead: "cse_01PhoneSiteMap", "Site map plan", "IDLEMARK dock doors")
        add("cse_01PhoneLoose", "Roll rack map · Scale test", ago: 500, working: true, lead: "cse_01PhoneGone", "IDLEMARK gone", "Scale test")
        add("cse_01PhoneQuiet", "IDLEMARK quiet lead", ago: 9000)
        add("cse_01PhoneQuietB", "IDLEMARK quiet lead · IDLEMARK part", ago: 9100, lead: "cse_01PhoneQuiet", "IDLEMARK quiet lead", "IDLEMARK part")
        // the sample's own builders, as builder.py writes them: the long title's builder has a short work
        for (cse, title, work) in [("cse_01PhoneCiWatch", sessions["cse_01PhoneCiWatch"].flatMap { ($0 as? [String: Any])?["title"] as? String } ?? "", "CI watch"),
                                   ("cse_01PhonePressColor", "Press color", "Press color"), ("cse_01PhoneNozzle", "Nozzle check page", "Nozzle check page")] {
            builders[cse] = (builders[cse] as? [String: Any] ?? [:]).merging(["title": title, "work": work]) { $1 }
        }
        waits["f2a3b4"] = ["id": "f2a3b4", "kind": "email-reply", "why": "They answer within a day", "set_at": now - 800, "by": now + 86400,
                           "cse": "cse_01PhoneDieLabels", "sid": "", "title": "Die photos · Cabinet labels", "target": "18cTARGETMARK05",
                           "session_url": "https://claude.ai/code/session_01PhoneDieLabels", "what": "Reply about the label stock"] as [String: Any]
        modes[list] = ["mode": "hold", "at": 70, "cse": list, "title": name, "by": "menu", "set_at": now - 7200] as [String: Any]
        app["sessions"] = listed
        s["sessions"] = sessions; s["builders"] = builders; s["waits"] = waits; s["limit_modes"] = modes; s["app_list"] = app
        return s
    }

    /// The same with `n` more sessions at work than a snapshot has rows for.
    static func many(_ state: [String: Any], now: Int, _ n: Int) -> [String: Any] {
        var s = state
        var sessions = s["sessions"] as? [String: Any] ?? [:], app = s["app_list"] as? [String: Any] ?? [:]
        var listed = app["sessions"] as? [[String: Any]] ?? []
        for i in 0..<n {
            let cse = "cse_01PhoneMany\(i)"
            sessions[cse] = ["title": "Plate \(i)", "level": "low", "reason": "", "manual": false, "at": now - 10, "turn_at": now - 10,
                             "app": ["url": "https://claude.ai/code/session_01PhoneMany\(i)", "working": true, "archived": false, "checked": now - 2,
                                     "unread": false, "seen": true] as [String: Any]] as [String: Any]
            listed.append(["id": cse, "title": "Plate \(i)", "bucket": "working", "last": iso(now - 10), "unread": false, "level": ""])
        }
        app["sessions"] = listed
        s["sessions"] = sessions; s["app_list"] = app
        return s
    }

    /// archived.json as effort-hook.py writes it: full paths that stay on the Mac, the window's `doing`, and a stale rev.
    static func archived(dir: URL, kit: URL, version: Int) {
        let base = dir.appendingPathComponent("PATHMARK-archived")
        func item(_ cse: String, _ title: String, folder: String, at: Any, url: String? = nil, transcript: Bool = true) -> [String: Any] {
            let tp = base.appendingPathComponent(cse.replacingOccurrences(of: "/", with: "-") + ".jsonl")
            if transcript { Sample.transcript(tp, cse: cse) }
            return ["cse": cse, "title": title, "folder": folder, "transcript": tp.path, "archived_at": at,
                    "url": url ?? "https://claude.ai/code/session_" + cse.dropFirst(4), "doing": "DOINGMARK what it was doing"]
        }
        let long = "Compare the South B unit heads against the service report from September, find the one nearest the roll-up door, and write the plan for its wiring check"
        var items: [[String: Any]] = [
            item("cse_01PhoneWeeklyPlan", version == 1 ? "Weekly plan" : "Weekly plan, week 47", folder: base.path + "/home/src", at: 1_794_580_200),
            item("session_01PhoneBlinds", "Blinds Wi-Fi watchdog", folder: "/Users/sample/PATHMARK/blind_control", at: 1_794_155_400, url: "https://evil.example/x"),
            item("cse_01PhoneDoorPi", "Door Pi cutover", folder: "/Users/sample/PATHMARK/building/", at: 1_794_493_800),
            item("cse_01PhoneTileFan", "Tile fan print", folder: base.path + "/tile-fan-onshape", at: 0, url: ""),
            item("cse_01PhoneLongTitle", long + " and the parts to order", folder: "~", at: 1_794_328_200),
            item("cse_01PhoneLaminator", "Laminator quote", folder: "/Users/sample/PATHMARK/quotes", at: 1_794_500_000),
            item("cse_01PhoneGone", "PATHMARK gone", folder: "/Users/sample/PATHMARK/gone", at: 1_794_400_000, transcript: false),
            item("cse_01PhoneBack", "IDLEMARK brought back", folder: "/Users/sample/PATHMARK/src", at: 1_794_450_000),
            item("bad/cse", "PATHMARK bad id", folder: "/Users/sample/PATHMARK/src", at: 1_794_440_000),
            item("cse_01PhoneWeeklyPlan", "PATHMARK second copy", folder: "/Users/sample/PATHMARK/src", at: 1_794_430_000),
        ]
        if version == 2 {
            items.removeAll { $0["cse"] as? String == "cse_01PhoneDoorPi" }
            items.insert(item("cse_01PhoneHvacOld", "HVAC fan curve", folder: "/Users/sample/PATHMARK/hvac_automation", at: 1_794_587_700), at: 0)
        }
        let file: [String: Any] = ["at": Date().timeIntervalSince1970, "rev": "0000stale0000rev", "items": items]
        // as effort-hook.py writes it: a new file, then a rename, so the Kit's watch on its folder sees it
        try! JSONSerialization.data(withJSONObject: file).write(to: kit.appendingPathComponent("archived.json"), options: .atomic)
    }

    /// archived.json with this many sessions, an hour apart, the newest first; the number in a name counts from the oldest.
    /// The names are long, so 3,000 of them do not fit in one message.
    static func manyArchived(dir: URL, kit: URL, count: Int) {
        let tp = dir.appendingPathComponent("PATHMARK-archived/many.jsonl")
        Sample.transcript(tp, cse: "cse_01PhoneMany")
        let items: [[String: Any]] = (1...count).reversed().map { i in
            let n = String(format: "%04d", i)
            return ["cse": "cse_01PhoneArchived" + n, "folder": "/Users/sample/PATHMARK/label-stock", "transcript": tp.path,
                    "title": "Count the label stock on the shelves beside the press, compare it with the last order, and write the list of what to buy, count " + n,
                    "archived_at": 1_780_000_000 + i * 3600, "url": "https://claude.ai/code/session_01PhoneArchived" + n, "doing": "DOINGMARK what it was doing"]
        }
        let file: [String: Any] = ["at": Date().timeIntervalSince1970, "rev": "0000stale0000rev", "items": items]
        try! JSONSerialization.data(withJSONObject: file).write(to: kit.appendingPathComponent("archived.json"), options: .atomic)
    }
}

/// End to end: the Kit's link (PhoneLink) against a local copy of the server, as a Mac, and as a phone page on /live.
/// The server runs from its own folder on a free port with a test database, DEV_FAKE_USER and no secrets; it is never
/// the live one. A small shell around it ends it when this test ends, even when the test stops early.
enum E2E {
    /// A made-up person (phone/test/sample-people.json).
    static let person = "kip.valve@sttark.com"
    static var server: Process?
    static var port = 0
    static var origin: String { "http://127.0.0.1:\(port)" }
    static var folder: URL!
    static var db: URL!
    static var serverLog: URL!

    static func check(_ n: String, _ ok: Bool) { PhoneTest.check(n, ok) }

    /// Spins the run loop until `cond` holds. `secs` is about how long that takes: a busy computer gets 30 at least.
    @discardableResult
    static func wait(_ secs: Double, _ cond: () -> Bool) -> Bool {
        let end = Date().addingTimeInterval(max(secs, 30))
        while !cond() && Date() < end { RunLoop.main.run(until: Date().addingTimeInterval(0.05)) }
        return cond()
    }

    static func spin(_ secs: Double) { RunLoop.main.run(until: Date().addingTimeInterval(secs)) }

    /// The server's folder: STTARK_PHONE_SERVER, else this repo's phone/. Nil, with why, when it has no sockets yet.
    static func find() -> URL? {
        let env = ProcessInfo.processInfo.environment["STTARK_PHONE_SERVER"] ?? ""
        let f = URL(fileURLWithPath: env.isEmpty ? "phone" : (env as NSString).expandingTildeInPath).standardizedFileURL
        guard FileManager.default.fileExists(atPath: f.appendingPathComponent("src/lib/hub.ts").path) else {
            print("skip the end-to-end part: \(f.path) has no sockets yet (src/lib/hub.ts, step 7a). Set STTARK_PHONE_SERVER to the phone folder of a checkout of feature/phone-link.")
            return nil
        }
        return f
    }

    /// A port nothing listens on now.
    static func freePort() -> Int {
        let s = socket(AF_INET, SOCK_STREAM, 0)
        defer { close(s) }
        var a = sockaddr_in()
        a.sin_family = sa_family_t(AF_INET)
        a.sin_addr.s_addr = inet_addr("127.0.0.1")
        a.sin_port = 0
        var len = socklen_t(MemoryLayout<sockaddr_in>.size)
        _ = withUnsafePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(s, $0, len) } }
        _ = withUnsafeMutablePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { getsockname(s, $0, &len) } }
        return Int(UInt16(bigEndian: a.sin_port))
    }

    /// A command in the server's folder, its output to a file. Returns its exit code.
    static func sh(_ args: [String], log: URL) -> Int32 {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/env")
        p.arguments = args
        p.currentDirectoryURL = folder
        var env = ProcessInfo.processInfo.environment.filter { !$0.key.hasPrefix("VAULT_") && !$0.key.hasPrefix("STTARK_") && $0.key != "BASE_PATH" }
        env["PATH"] = (env["PATH"] ?? "/usr/bin:/bin") + ":/opt/homebrew/bin:/usr/local/bin"
        p.environment = env
        FileManager.default.createFile(atPath: log.path, contents: nil)
        let h = try? FileHandle(forWritingTo: log)
        p.standardOutput = h
        p.standardError = h
        guard (try? p.run()) != nil else { return -1 }
        p.waitUntilExit()
        return p.terminationStatus
    }

    static func tail(_ u: URL, _ n: Int = 15) -> String {
        ((try? String(contentsOf: u, encoding: .utf8)) ?? "").split(separator: "\n").suffix(n).map { "       " + $0 }.joined(separator: "\n")
    }

    /// `node server.mjs`: the built app, a test database, the made-up person, this port, no secrets.
    /// Starts the server; `at` is the address it serves at (APP_ORIGIN), the test's own unless given.
    static func start(at appOrigin: String? = nil) -> Bool {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", "node server.mjs & n=$!; trap 'kill $n 2>/dev/null; wait $n; exit 0' TERM INT; "
                       + "while kill -0 $PPID 2>/dev/null && kill -0 $n 2>/dev/null; do sleep 0.2; done; kill $n 2>/dev/null"]
        p.currentDirectoryURL = folder
        var env = ProcessInfo.processInfo.environment.filter { !$0.key.hasPrefix("VAULT_") && !$0.key.hasPrefix("STTARK_") && $0.key != "BASE_PATH" }
        env["PATH"] = (env["PATH"] ?? "/usr/bin:/bin") + ":/opt/homebrew/bin:/usr/local/bin"
        env["PORT"] = "\(port)"
        env["HOST"] = "127.0.0.1"
        env["KIT_DB"] = db.path
        env["DEV_FAKE_USER"] = person
        env["APP_ORIGIN"] = appOrigin ?? origin
        env["NODE_ENV"] = "development"   // server.mjs makes it production unless told, and DEV_FAKE_USER is only for a local run
        p.environment = env
        if !FileManager.default.fileExists(atPath: serverLog.path) { FileManager.default.createFile(atPath: serverLog.path, contents: nil) }
        let h = try? FileHandle(forWritingTo: serverLog)
        h?.seekToEndOfFile()
        p.standardOutput = h
        p.standardError = h
        guard (try? p.run()) != nil else { return false }
        server = p
        return wait(30) { get("/healthz").0 == 200 }
    }

    static func stop() {
        guard let p = server else { return }
        p.terminate()
        p.waitUntilExit()
        server = nil
    }

    /// The test's browser: no cookie needed (DEV_FAKE_USER), a form post with the site's Origin, redirects followed.
    static let browser = URLSession(configuration: .ephemeral)

    static func request(_ method: String, _ url: URL, form: String? = nil) -> (Int, String) {
        var req = URLRequest(url: url)
        req.httpMethod = method
        req.timeoutInterval = 15
        if let form {
            req.httpBody = Data(form.utf8)
            req.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
            req.setValue(origin, forHTTPHeaderField: "Origin")
        }
        let sem = DispatchSemaphore(value: 0)
        var out: (Int, String) = (0, "")
        browser.dataTask(with: req) { d, r, _ in
            out = ((r as? HTTPURLResponse)?.statusCode ?? 0, d.flatMap { String(data: $0, encoding: .utf8) } ?? "")
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 20)
        return out
    }

    static func get(_ path: String) -> (Int, String) { request("GET", URL(string: origin + path)!) }

    /// A phone page's JSON call (Menu > Notices): this site's Origin, signed in as the made-up person.
    static func postJSON(_ path: String, _ body: [String: Any]) -> (Int, [String: Any]) {
        var req = URLRequest(url: URL(string: origin + path)!)
        req.httpMethod = "POST"
        req.timeoutInterval = 15
        req.httpBody = Phone.json(body)
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue(origin, forHTTPHeaderField: "Origin")
        let sem = DispatchSemaphore(value: 0)
        var out: (Int, [String: Any]) = (0, [:])
        browser.dataTask(with: req) { d, r, _ in
            out = ((r as? HTTPURLResponse)?.statusCode ?? 0, d.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any] ?? [:])
            sem.signal()
        }.resume()
        _ = sem.wait(timeout: .now() + 20)
        return out
    }

    static func serverSaid(_ s: String) -> Int {
        ((try? String(contentsOf: serverLog, encoding: .utf8)) ?? "").components(separatedBy: s).count - 1
    }

    /// A phone page's socket, as the pages open it: /live with the site's Origin, signed in as the made-up person.
    final class Page {
        let task: URLSessionWebSocketTask
        private(set) var got: [[String: Any]] = []
        init() {
            var req = URLRequest(url: URL(string: "ws://127.0.0.1:\(E2E.port)/live")!)
            req.setValue(E2E.origin, forHTTPHeaderField: "Origin")
            task = URLSession.shared.webSocketTask(with: req)
            task.maximumMessageSize = 1 << 24   // a long archived list, as a browser takes it
            task.resume()
            receive()
        }
        private func receive() {
            task.receive { [weak self] r in
                guard let self, case .success(let m) = r else { return }
                var text = ""
                if case .string(let s) = m { text = s }
                if let j = (try? JSONSerialization.jsonObject(with: Data(text.utf8))) as? [String: Any] {
                    DispatchQueue.main.async { self.got.append(j) }
                }
                self.receive()
            }
        }
        func send(_ event: String, _ payload: [String: Any]) {
            let d = Phone.json(["event": event, "success": true, "payload": payload])
            task.send(.string(String(data: d, encoding: .utf8)!)) { _ in }
        }
        /// The payloads of each message of this event, oldest first.
        func payloads(_ event: String) -> [[String: Any]] { got.filter { $0["event"] as? String == event }.compactMap { $0["payload"] as? [String: Any] } }
        func lastSnapshot(_ mac: String) -> [String: Any]? {
            payloads("snapshot").last { $0["mac"] as? String == mac }?["snapshot"] as? [String: Any]
        }
        func macState(_ mac: String) -> String? {
            ((payloads("macs").last?["macs"] as? [[String: Any]]) ?? []).first { $0["id"] as? String == mac }?["state"] as? String
        }
        func close() { task.cancel(with: .normalClosure, reason: nil) }
    }

    static var opened: [URL] = []

    /// Remove on the phone, after its confirm: the form the server's page draws for this Mac (Menu > Macs; the
    /// first server had it on /macs).
    static func removeOnPhone(_ mac: String) -> Int {
        for path in ["/menu", "/macs"] {
            let html = get(path).1
            let pattern = #"action="([^"]*/macs/"# + NSRegularExpression.escapedPattern(for: mac) + #"/remove)""#
            if let r = html.range(of: pattern, options: .regularExpression) {
                let action = html[r].dropFirst(8).dropLast().replacingOccurrences(of: "&amp;", with: "&")
                return request("POST", URL(string: origin + action)!, form: "").0
            }
            if html.contains("name=\"remove\" value=\"\(mac)\"") { return request("POST", URL(string: origin + path)!, form: "remove=" + mac).0 }
        }
        return 0
    }

    /// Links the Mac as a person does: Link this Mac… (the Kit opens the page in the test's browser), then Link on the page.
    static func link(_ what: String) -> Bool {
        let n = opened.count
        PhoneLink.link()
        guard wait(15, { opened.count > n }), let page = opened.last else { check("\(what): the Kit got a link page and opened it", false); return false }
        check("\(what): POST api/mac/link made a link page on the server's own host, and only the click opened it",
              page.host == "127.0.0.1" && page.path.hasPrefix("/link/") && opened.count == n + 1)
        let code = PhoneLink.status.code ?? ""
        check("\(what): Settings shows this Mac's 4-letter code, and Open the page again", PhoneLink.status.stage == .linking
              && code.count == 4 && code.allSatisfy { $0.isUppercase } && PhoneLink.status.canLink)
        let (g, html) = request("GET", page)
        check("\(what): the link page asks to link this Mac, with one Link button", g == 200 && html.contains("<form") && html.contains(">Link<"))
        let (p, after) = request("POST", page, form: "")
        check("\(what): Link on the page links it", p == 200 && after.contains("Linked"))
        return wait(15) { PhoneLink.status.stage == .linked && PhoneLink.status.connected }
    }

    static func run(dir: URL, kit: URL) {
        guard let f = find() else { return }
        folder = f
        db = dir.appendingPathComponent("kit.db")
        serverLog = dir.appendingPathComponent("server.log")
        let fm = FileManager.default
        print("     end to end, with the server in \(f.path)")
        if !fm.fileExists(atPath: f.appendingPathComponent("node_modules").path) {
            print("     npm ci …")
            guard sh(["npm", "ci", "--no-audit", "--no-fund"], log: dir.appendingPathComponent("npm.log")) == 0 else {
                check("the server's packages install (npm ci)", false)
                print(tail(dir.appendingPathComponent("npm.log")))
                return
            }
        }
        print("     npm run build …")
        guard sh(["npm", "run", "build"], log: dir.appendingPathComponent("build.log")) == 0 else {
            check("the server builds (npm run build)", false)
            print(tail(dir.appendingPathComponent("build.log")))
            return
        }
        port = freePort()
        guard start() else { check("the server starts and answers /healthz", false); print(tail(serverLog)); return }
        defer { stop() }
        check("a local copy of the server answers /healthz on port \(port), with a test database", fm.fileExists(atPath: db.path))

        // the Mac, on copies: a key file, the dry hooks, a stand-in for Claude's list of sessions
        let keyFile = dir.appendingPathComponent("phone-key.pem")
        let claude = dir.appendingPathComponent("claude")
        try? fm.createDirectory(at: claude.appendingPathComponent("projects"), withIntermediateDirectories: true)
        let list = dir.appendingPathComponent("sessions.json")
        for (k, v) in ["STTARK_PHONE_URL": origin, "STTARK_PHONE_KEY": keyFile.path, "STTARK_WAIT_DRY": "1", "STTARK_EFFORT_DRY": "1",
                       "STTARK_NOTIFY_DRY": "1", "STTARK_CLAUDE_KIT_TEST": "1", "STTARK_CLAUDE_DIR": claude.path, "STTARK_ARCHIVED_TEST": list.path] {
            setenv(k, v, 1)
        }
        try? fm.createDirectory(at: hooksDir, withIntermediateDirectories: true)
        let src = URL(fileURLWithPath: fm.currentDirectoryPath).appendingPathComponent("Resources/hooks")
        for h in (try? fm.contentsOfDirectory(atPath: src.path)) ?? [] where h.hasSuffix(".py") {
            try? fm.removeItem(at: hooksDir.appendingPathComponent(h))
            try? fm.copyItem(at: src.appendingPathComponent(h), to: hooksDir.appendingPathComponent(h))
        }
        let now = Int(Date().timeIntervalSince1970)
        var state = Sample.write(dir: dir, kit: kit, now: now)
        // Claude's list of sessions, for the hooks (STTARK_ARCHIVED_TEST): the sample's open ones as the Claude app
        // lists them, and the archived one that unarchive brings back. Nothing is read from Claude.
        func standIn(_ app: [String: Any]) {
            var sessions: [[String: Any]] = (app["sessions"] as? [[String: Any]] ?? []).map { x in
                ["id": x["id"] ?? "", "title": x["title"] ?? "", "status": "active", "status_bucket": x["bucket"] ?? "",
                 "last_event_at": x["last"] ?? "", "unread": x["unread"] ?? false, "external_metadata": ["effort_level": x["level"] ?? ""]]
            }
            // one more open session, idle, that only a read of this list puts in the state
            sessions.append(["id": "cse_01PhoneListedOnly", "title": "Listed by the Claude app", "status": "active", "status_bucket": "idle",
                             "last_event_at": Sample.iso(now - 900), "unread": false, "external_metadata": ["effort_level": ""]])
            sessions.append(["id": "cse_01PhoneWeeklyPlan", "status": "archived", "title": "Weekly plan"])
            try? JSONSerialization.data(withJSONObject: ["sessions": sessions]).write(to: list, options: .atomic)
        }
        standIn(state["app_list"] as? [String: Any] ?? [:])
        UserDefaults.standard.removeObject(forKey: KitDefaults.offKey)
        PhoneLink.openPage = { opened.append($0) }

        // ---- on, not linked: nothing goes up, and the browser opens only from a click ----
        PhoneLink.start()
        spin(1)
        check("on, not linked: no connection, no page opened, Settings offers Link this Mac…",
              PhoneLink.on && PhoneLink.status.stage == .notLinked && PhoneLink.socket == nil && opened.isEmpty && PhoneLink.status.canLink)

        // ---- the link, the challenge and the snapshot ----
        guard link("link") else { check("linked and connected", false); print(tail(serverLog)); return }
        let saved = PhoneLink.readSaved()
        let mac = saved.mac ?? "?"
        let phoneJSON = (try? String(contentsOf: PhoneLink.file, encoding: .utf8)) ?? ""
        let mode = (try? fm.attributesOfItem(atPath: keyFile.path)[.posixPermissions] as? Int) ?? 0
        check("the poll saw linked: the account in Settings and in phone.json, the key in its own file (only this user reads it), never in phone.json",
              PhoneLink.status.email == person && saved.email == person && saved.kind == "file" && mode == 0o600
              && !phoneJSON.contains("PRIVATE") && !phoneJSON.contains((try? String(contentsOf: keyFile, encoding: .utf8))?.split(separator: "\n").dropFirst().first.map(String.init) ?? "-"))
        check("challenge and auth: the server checked the signature and said welcome", PhoneLink.status.connected && wait(5) { serverSaid("connected, Kit") == 1 })
        let page = Page()
        wait(10) { page.lastSnapshot(mac) != nil }
        // a server from before takes (STTARK_PHONE_SERVER) says none, and gets today's payload; one that says it gets the builders' leads
        let takes = PhoneLink.takes.contains("builders")
        let want = Phone.snapshot(builders: takes)["rows"] as? [[String: Any]] ?? []
        let got = page.lastSnapshot(mac)?["rows"] as? [[String: Any]] ?? []
        func leads(_ rows: [[String: Any]]) -> [String] { rows.map { ($0["cse"] as? String ?? "") + " " + (($0["under"] as? [String: Any])?["cse"] as? String ?? "") } }
        check("the snapshot reached a phone page: \(got.count) rows, as the Mac builds them for this server"
              + (takes ? ", builders with their lead" : " (from before builders under their lead)"),
              !got.isEmpty && leads(got) == leads(want) && leads(got).contains { !$0.hasSuffix(" ") } == takes)
        check("Settings says when it last sent", PhoneLink.status.lastSent != nil && PhoneLink.status.words.contains("Last sent"))
        wait(5) { page.macState(mac) == "live" }
        check("the phone sees this Mac live", page.macState(mac) == "live")

        // ---- watching ----
        func listed() -> [String] { ((State.read()["app_list"] as? [String: Any])?["sessions"] as? [[String: Any]] ?? []).compactMap { $0["id"] as? String } }
        let unread = !listed().contains("cse_01PhoneListedOnly")
        page.send("hello", ["visible": true])
        check("a phone page shows: watching, and the Kit reads the Claude app's list at once (a stand-in here)", wait(5) { PhoneLink.watching }
              && unread && wait(10) { listed().contains("cse_01PhoneListedOnly") })
        page.send("visible", ["visible": false])
        check("no phone page shows: not watching", wait(5) { !PhoneLink.watching })

        // ---- a change on the Mac goes up, at once ----
        var al = state["app_list"] as? [String: Any] ?? [:]
        al["sessions"] = (al["sessions"] as? [[String: Any]] ?? []).map { x -> [String: Any] in
            var y = x
            if y["id"] as? String == "cse_01PhoneKitDesign" { y["title"] = "Kit design, take 2" }
            return y
        }
        state["app_list"] = al
        standIn(al)
        Sample.hookWrite(state, kit: kit)
        check("a change on the Mac reaches the phone page in seconds", wait(6) {
            (page.lastSnapshot(mac)?["rows"] as? [[String: Any]] ?? []).contains { $0["title"] as? String == "Kit design, take 2" }
        })

        // ---- the archived list: only when a phone opens Archived, then its changes ----
        page.send("open_archived", [:])
        check("Archived opens: the server asks, the Kit sends its list, the phone gets it", wait(15) {
            (page.payloads("archived").last { $0["mac"] as? String == mac }?["items"] as? [Any])?.count == Phone.archived()?.items.count
        })
        Sample.archived(dir: dir, kit: kit, version: 2)
        let v2 = Phone.archived()?.rev ?? "?"
        check("a change of the archived list goes up as archived_delta, and the phone's list follows", wait(15) {
            page.payloads("archived").last { $0["mac"] as? String == mac }?["rev"] as? String == v2
        })
        // a long list: every session to a server that takes it, the newest 200 to one from before long_archived
        let most = Phone.archivedMax(PhoneLink.takes)
        Sample.manyArchived(dir: dir, kit: kit, count: 3000)
        let longList = Phone.archived(max: most)
        check("a list of 3,000 goes up, and the phone gets \(min(3000, most)) of them" + (most == 200 ? " (from before long lists)" : ", the oldest too"), wait(20) {
            let l = page.payloads("archived").last { $0["mac"] as? String == mac }
            return l?["rev"] as? String == longList?.rev && (l?["items"] as? [Any])?.count == min(3000, most)
        })
        check("the snapshot names the same list, and the server refused nothing", wait(10) { page.lastSnapshot(mac)?["archived_rev"] as? String == longList?.rev }
              && page.lastSnapshot(mac)?["archived_count"] as? Int == min(3000, most)
              && !((try? String(contentsOf: dir.appendingPathComponent("log"), encoding: .utf8)) ?? "").contains("the server refused a message"))
        Sample.archived(dir: dir, kit: kit, version: 2)
        check("a short list again: the phone follows", wait(15) { page.payloads("archived").last { $0["mac"] as? String == mac }?["rev"] as? String == v2 })

        // ---- the usage list: only while a phone shows the Usage tab, for the period it shows ----
        // a fresh scan result with builders, so the Kit answers from it; a server from before usage_blocks gets each session
        // alone, one that takes it gets the sample's leads with their builders (its records: two under Site map plan)
        Sample.usage(kit: kit, now: Date(), blocks: true)
        let inBlocks = PhoneLink.takes.contains("usage_blocks")
        func shape(_ l: [String: Any]?) -> [String] {
            (l?["rows"] as? [[String: Any]] ?? []).map { r in
                (r["title"] as? String ?? "") + ((r["builders"] as? [[String: Any]])?.map { " > " + ($0["title"] as? String ?? "") }.joined() ?? "")
            }
        }
        let wantUsage = shape(Phone.usage(period: "7d", blocks: inBlocks))
        page.send("open_usage", ["period": "7d"])
        check("Usage opens: the server asks, the Kit sends its list for the period, the phone gets it"
              + (inBlocks ? ", each lead with its builders" : " (from before usage blocks)"), wait(15) {
            let l = page.payloads("usage").last { $0["mac"] as? String == mac }?["list"] as? [String: Any]
            return l?["period"] as? String == "7d" && shape(l) == wantUsage && shape(l).contains { $0.contains(" > ") } == inBlocks
        })
        page.send("open_usage", ["period": "30d"])
        check("another period: the Kit sends that period's list", wait(15) {
            (page.payloads("usage").last { $0["mac"] as? String == mac }?["list"] as? [String: Any])?["period"] as? String == "30d"
        })

        // ---- an action of each kind, from the phone ----
        let basis = page.lastSnapshot(mac)?["at"] as? Int ?? now
        let actions: [(String, String, [String: Any], String)] = [
            ("set an effort level", "set_level", ["cse": "cse_01PhoneKitDesign", "level": "high"], "ok"),
            ("Auto on", "set_auto", ["cse": "cse_01PhonePressColor", "on": true], "ok"),
            ("At the usage limit on a lead: credits, for its builder too", "set_limit", ["cse": "cse_01PhoneKitDesign", "sid": NSNull(), "mode": "credits", "at": NSNull()], "ok"),
            ("At the usage limit: hold at 70%", "set_limit", ["cse": "cse_01PhoneNozzle", "sid": NSNull(), "mode": "hold", "at": 70], "ok"),
            ("Alerts off", "set_alerts", ["cse": "cse_01PhoneNozzle", "alerts": false], "ok"),
            ("Levels Claude can pick: its own", "set_range", ["cse": "cse_01PhoneNozzle", "range": ["min": "low", "max": "high"]], "ok"),
            ("Levels Claude can pick: Same as Settings", "set_range", ["cse": "cse_01PhoneKitDesign", "range": NSNull()], "ok"),
            ("Stop, one wait", "stop_waits", ["waits": ["d4e5f6"]], "ok"),
            ("Bring it back now", "bring_back", ["wait": "b8c9d0"], "ok"),
            ("Bring it back, from Archived", "unarchive", ["cse": "cse_01PhoneWeeklyPlan"], "ok"),
            ("an effort level while it waits on someone else", "set_level", ["cse": "cse_01PhoneLaminator", "level": "low"], "not_now"),
            ("Bring it back now for a wait that ended", "bring_back", ["wait": "zz9999"], "gone"),
        ]
        for (i, a) in actions.enumerated() {
            let id = "e2e-\(i)"
            page.send("action", ["id": id, "mac": mac, "act": a.1, "args": a.2, "basis": basis])
            wait(25) { page.payloads("action_result").contains { $0["id"] as? String == id } }
            let r = page.payloads("action_result").first { $0["id"] as? String == id }
            check("action from the phone: \(a.0) (\(a.1)): \(a.3)" + (r.map { ", \"\($0["words"] as? String ?? "")\"" } ?? ", no answer"),
                  r?["reason"] as? String == a.3)
        }
        let log = (try? String(contentsOf: logURL, encoding: .utf8)) ?? ""
        let lines = log.split(separator: "\n").filter { $0.contains(" phone  action ") && $0.contains("by \(person)") }
        check("each action is a phone line in the log, with who asked and how it went (\(lines.count))", lines.count == actions.count
              && lines.contains { $0.contains("action set_level cse_01PhoneKitDesign by \(person): ok: Effort is High now.") })
        check("each hook says the phone asked", log.contains("set to high (phone)") && log.contains("cancelled (phone)") && log.contains("(phone)"))
        let events = Events.read(kitLog: logURL).filter { $0.kind == .phone && $0.text.hasPrefix("From the phone: ") }
        check("the Events page shows each action under Kit on your phone (\(events.count))", events.count >= actions.count - 1
              && events.contains { $0.text == "From the phone: Effort is High now. Auto is off for this session." && $0.detail.first?.contains(person) == true })
        check("the phone's session page gets a record of each change", page.payloads("record").contains { $0["act"] as? String == "set_level" && $0["reason"] as? String == "ok" }
              && page.payloads("record").contains { $0["act"] as? String == "set_alerts" && $0["words"] as? String == "Turned alerts off from the phone." })
        check("alerts off from the phone: kept by the session's id, and its row on the phone says so",
              !Alerts.on("cse_01PhoneNozzle") && wait(10) {
                  (page.lastSnapshot(mac)?["rows"] as? [[String: Any]])?.first { $0["cse"] as? String == "cse_01PhoneNozzle" }?["alerts"] as? Bool == false
              })
        check("levels from the phone: kept in the session's record, and its row on the phone says so",
              State.sessionEffortRange("cse_01PhoneNozzle").map { $0.min == "low" && $0.max == "high" } == true
              && State.sessionEffortRange("cse_01PhoneKitDesign") == nil && wait(10) {
                  let rows = page.lastSnapshot(mac)?["rows"] as? [[String: Any]] ?? []
                  let n = (rows.first { $0["cse"] as? String == "cse_01PhoneNozzle" }?["session"] as? [String: Any])?["effort_range"] as? [String: Any]
                  let k = (rows.first { $0["cse"] as? String == "cse_01PhoneKitDesign" }?["session"] as? [String: Any])?["effort_range"]
                  return n?["min"] as? String == "low" && n?["max"] as? String == "high" && k is NSNull
              })
        check("levels from the phone: the record's words", page.payloads("record").contains {
            $0["act"] as? String == "set_range" && $0["words"] as? String == "Set Levels Claude can pick to Low to High from the phone." })
        check("credits on a lead from the phone: the answer and the record say its builder too, and its builder's row has it", page.payloads("action_result").contains {
            $0["words"] as? String == "It and its builder always use usage credits at the limit now." }
              && page.payloads("record").contains { $0["words"] as? String == "Set At the usage limit to Always use credits from the phone, also for its builder." }
              && wait(10) {
                  let rows = page.lastSnapshot(mac)?["rows"] as? [[String: Any]] ?? []
                  let l = rows.first { $0["cse"] as? String == "cse_01PhoneNozzle" }?["lead"] as? [String: Any]
                  return (l?["limit_mode"] as? [String: Any])?["mode"] as? String == "credits"
              })
        check("after the actions the Kit is still connected", PhoneLink.status.connected)

        // ---- Needs you reminders: where they go, end to end ----
        reminders(dir: dir, page: page)

        // ---- STTARK_PHONE_DRY: builds and logs, connects to nothing (another copy of the Kit, on this Mac's same link) ----
        let before = serverSaid("connected, Kit")
        let child = Process()
        child.executableURL = URL(fileURLWithPath: CommandLine.arguments[0])
        child.arguments = ["--dry-child"]
        var env = ProcessInfo.processInfo.environment
        env["STTARK_PHONE_DRY"] = "1"
        child.environment = env
        child.standardOutput = FileHandle.nullDevice
        try? child.run()
        child.waitUntilExit()
        let dryLog = (try? String(contentsOf: logURL, encoding: .utf8)) ?? ""
        check("STTARK_PHONE_DRY: the Kit built and logged the snapshot and connected to nothing, though this Mac is linked",
              dryLog.contains("phone  dry: snapshot with") && dryLog.contains("phone  dry: would ask") && serverSaid("connected, Kit") == before
              && PhoneLink.status.connected)

        // ---- bye, and back ----
        PhoneLink.bye("sleep")
        check("bye sleep: the socket closes and the phone shows this Mac asleep", wait(5) { page.macState(mac) == "asleep" } && PhoneLink.socket == nil)
        PhoneLink.connectNow()
        check("on wake: connected again at once, and the phone shows it live", wait(5) { PhoneLink.status.connected && page.macState(mac) == "live" })

        // ---- a reconnect after the server restarts ----
        page.close()
        stop()
        check("the server stops: the Kit sees the drop", wait(5) { !PhoneLink.status.connected })
        spin(2)
        guard start() else { check("the server starts again", false); return }
        check("the server is back: the Kit connects again by itself (1, 2, 4 … seconds) and sends the whole snapshot again",
              wait(20) { PhoneLink.status.connected } && wait(5) { (try? String(contentsOf: serverLog, encoding: .utf8))?.contains("connected, Kit") == true })
        let page2 = Page()
        check("a new phone page gets this Mac's snapshot", wait(10) { page2.lastSnapshot(mac) != nil })

        // ---- a network change: at once, not after the wait ----
        page2.close()
        stop()
        wait(30) { PhoneLink.backoff >= 8 }
        let waitWas = PhoneLink.backoff
        guard start() else { check("the server starts again", false); return }
        let t0 = Date()
        PhoneLink.networkChanged(up: true)
        PhoneLink.networkChanged(up: true)
        let fast = wait(5) { PhoneLink.status.connected }
        check("a network change connects at once (in \(String(format: "%.1f", -t0.timeIntervalSinceNow)) s), not after the \(Int(waitWas)) s wait",
              fast && -t0.timeIntervalSinceNow < Double(waitWas) - 1)

        // ---- the server moves to a new address (as building.sttark.com/kit to kit.sttark.com): the same server,
        // database and key, so the Mac keeps its link and connects there with no new link ----
        let linkedBefore = PhoneLink.readSaved()
        let moved = "http://localhost:\(port)"
        stop()
        let pagesBefore = opened.count, connectsBefore = serverSaid("connected, Kit")   // the server ended, so its log is whole
        wait(5) { !PhoneLink.status.connected }
        setenv("STTARK_PHONE_URL", moved, 1)
        guard start(at: moved) else { check("the server starts at its new address", false); return }
        PhoneLink.networkChanged(up: true)
        check("a new address: the Mac connects there with the same Mac id and key, no new link and no link page",
              wait(20) { PhoneLink.status.connected && serverSaid("connected, Kit") > connectsBefore }
              && PhoneLink.readSaved() == linkedBefore && fm.fileExists(atPath: keyFile.path)
              && opened.count == pagesBefore && serverSaid("connected, Kit") == connectsBefore + 1)
        check("the Kit says the new address: in Settings and in the log", PhoneLink.status.words.hasPrefix("Your sessions show at localhost:\(port),")
              && ((try? String(contentsOf: logURL, encoding: .utf8)) ?? "").contains("connected to localhost:\(port)"))
        // back to the test's own address for the rest
        stop()
        wait(5) { !PhoneLink.status.connected }
        setenv("STTARK_PHONE_URL", origin, 1)
        guard start() else { check("the server starts again", false); return }
        PhoneLink.networkChanged(up: true)
        check("back at the test's address: connected again, still the same link", wait(20) { PhoneLink.status.connected } && PhoneLink.readSaved() == linkedBefore)

        // ---- removed on the phone: 4401, the key dropped, and it does not link again by itself ----
        let page3 = Page()
        wait(10) { page3.macState(mac) == "live" }
        check("Remove on the phone (Menu > Macs, after its confirm)", removeOnPhone(mac) == 200)
        check("removed: the server closed with 4401, the Kit dropped its key, Settings says Removed from your phone",
              wait(10) { PhoneLink.status.stage == .removed } && !fm.fileExists(atPath: keyFile.path)
              && PhoneLink.readSaved().mac == nil && PhoneLink.readSaved().removedAt != nil && PhoneLink.status.canLink)
        let connects = serverSaid("connected, Kit")
        spin(4)
        check("removed: no new connection and no new link by itself", PhoneLink.socket == nil && serverSaid("connected, Kit") == connects && opened.count == 1)
        check("the Events page says Removed from your phone", Events.read(kitLog: logURL).contains { $0.kind == .phone && $0.text == "Removed from your phone" && $0.level == .warn })

        // ---- link again, then turn it off ----
        guard link("link again") else { check("linked again", false); return }
        let mac2 = PhoneLink.readSaved().mac ?? "?"
        check("linked again: a new Mac id and a new key", mac2 != mac && mac2.hasPrefix("mac_") && fm.fileExists(atPath: keyFile.path))
        wait(10) { page3.macState(mac2) == "live" }
        PhoneLink.set(false)
        check("off: the Kit sent unlink, the server removed this Mac, the key is dropped, Settings says nothing goes up",
              wait(10) { PhoneLink.status.stage == .off } && !fm.fileExists(atPath: keyFile.path) && PhoneLink.readSaved().mac == nil
              && wait(10) { page3.macState(mac2) == nil } && KitDefaults.turnedOff("phone"))
        spin(3)
        check("off: no connection again", PhoneLink.socket == nil && !PhoneLink.status.connected)
        PhoneLink.set(true)
        check("on again: the record is gone, and the Mac waits for Link this Mac…", PhoneLink.on && PhoneLink.status.stage == .notLinked
              && !KitDefaults.turnedOff("phone") && PhoneLink.socket == nil)
        page3.close()
        UserDefaults.standard.removeObject(forKey: KitDefaults.offKey)
        // the server checks every message against phone/schema and says when one does not fit
        let refusedByServer = ((try? String(contentsOf: serverLog, encoding: .utf8)) ?? "").split(separator: "\n")
            .filter { $0.contains("bad message") || $0.contains("not sending") || $0.contains("answered an action it was not sent") }
        check("the server took every message the Kit sent: none refused against the contract" + (refusedByServer.isEmpty ? "" : ": " + refusedByServer.prefix(3).joined(separator: "; ")),
              refusedByServer.isEmpty)
        let after = (try? String(contentsOf: logURL, encoding: .utf8)) ?? ""
        let tailLines = after.split(separator: "\n").filter { $0.contains(" phone ") }.suffix(8).map { "       log: " + $0.dropFirst(20) }
        print(tailLines.joined(separator: "\n"))
    }

    /// Where a Needs you reminder goes, against the server: a stand-in push service (phone/tools/push-sink.mjs, in the
    /// server's folder) makes a phone's subscription and decrypts each push the server sends it.
    static func reminders(dir: URL, page: Page) {
        guard FileManager.default.fileExists(atPath: folder.appendingPathComponent("tools/push-sink.mjs").path) else {
            print("skip the reminders end to end: \(folder.path) has no Web Push yet (tools/push-sink.mjs, step 10). Set STTARK_PHONE_SERVER to the phone folder of a checkout of feature/phone-push.")
            return
        }
        let subFile = dir.appendingPathComponent("push-subscription.json"), out = dir.appendingPathComponent("pushes.jsonl")
        let sink = Process()
        sink.executableURL = URL(fileURLWithPath: "/bin/sh")
        sink.arguments = ["-c", "node tools/push-sink.mjs --subscription '\(subFile.path)' --out '\(out.path)' & n=$!; trap 'kill $n 2>/dev/null; exit 0' TERM INT; "
                          + "while kill -0 $PPID 2>/dev/null && kill -0 $n 2>/dev/null; do sleep 0.2; done; kill $n 2>/dev/null"]
        sink.currentDirectoryURL = folder
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = (env["PATH"] ?? "/usr/bin:/bin") + ":/opt/homebrew/bin:/usr/local/bin"
        sink.environment = env
        sink.standardOutput = FileHandle.nullDevice
        sink.standardError = FileHandle.nullDevice
        guard (try? sink.run()) != nil, wait(15, { FileManager.default.fileExists(atPath: subFile.path) }),
              let raw = try? Data(contentsOf: subFile), let sub = (try? JSONSerialization.jsonObject(with: raw)) as? [String: Any] else {
            check("the stand-in push service starts", false)
            return
        }
        defer { sink.terminate(); sink.waitUntilExit() }
        func pushes() -> [[String: Any]] {
            ((try? String(contentsOf: out, encoding: .utf8)) ?? "").split(separator: "\n")
                .compactMap { (try? JSONSerialization.jsonObject(with: Data($0.utf8))) as? [String: Any] }
        }
        let shownBefore = PhoneTest.shown.count
        var notices: Int { PhoneTest.shown.count - shownBefore }
        let cse = "cse_01PhoneOrderLogin"
        func due(_ ago: Int) {   // a new reply that has needed you `ago` seconds, not told yet
            PhoneTest.reply(cse, ago: ago)
        }
        let log = { (try? String(contentsOf: logURL, encoding: .utf8)) ?? "" }

        check("welcome said no phone gets pushes yet, and Settings says to turn notices on", PhoneLink.phones == 0
              && PhoneLink.status.notices?.hasSuffix("No phone gets them now: turn them on in Menu on your phone.") == true)
        let (st, on) = postJSON("/api/push/subscribe", sub)
        check("Menu > Notices on a phone: the server keeps its subscription (\(st))", st == 200 && on["on"] as? Bool == true)
        check("the Kit hears phones: 1 at once, and Settings drops what to do", wait(5) { PhoneLink.phones == 1 }
              && PhoneLink.status.notices == "Needs you notices go to your phone when you are away from this Mac.")

        // away from this Mac: remind to the server, one push, no Mac notice
        PhoneLink.atMac = { false }
        due(660)
        Waiting.notifyDue()
        check("away: the reminder goes to the phone, and the stand-in push service decrypts one push", wait(10) { pushes().count == 1 })
        let p = (pushes().first?["payload"] as? [String: Any]) ?? [:]
        check("the push: Claude needs you: Order page login, its line, its tag and the session's page (\(p["body"] as? String ?? "-"))",
              p["title"] as? String == "Claude needs you: Order page login" && p["tag"] as? String == "needs-" + cse
              && (p["body"] as? String ?? "").hasPrefix("Waiting 11 min: a plan waits for your go-ahead") && (p["url"] as? String ?? "").hasSuffix("/s/" + cse))
        check("never both: no Mac notice, and the log says it went to the phone", notices == 0 && log().contains("phone  reminder to your phone: Order page login"))
        UserDefaults.standard.removeObject(forKey: "waitingTold")
        Waiting.notifyDue()
        wait(5) { serverSaid("it went already") >= 1 }
        spin(0.5)
        check("the same reminder again (a reconnect, a second Mac): the server sends no second push", pushes().count == 1 && notices == 0
              && serverSaid("it went already") >= 1)

        // a phone page that shows: the server sends nothing, and this Mac shows nothing either
        page.send("visible", ["visible": true])
        wait(5) { PhoneLink.watching }
        due(700)
        Waiting.notifyDue()
        wait(5) { serverSaid("a page of theirs shows") >= 1 }
        spin(0.5)
        check("a phone page shows: no push, and no Mac notice (the page shows the session)", pushes().count == 1 && notices == 0
              && serverSaid("a page of theirs shows") >= 1)
        page.send("visible", ["visible": false])
        wait(5) { !PhoneLink.watching }

        // at this Mac: this Mac's notice, no push
        PhoneLink.atMac = { true }
        due(740)
        Waiting.notifyDue()
        spin(1)
        check("at the Mac: this Mac's notice, and no push", notices == 1 && pushes().count == 1)

        // a Reach me by message in the last 30 minutes: no reminder anywhere
        PhoneLink.atMac = { false }
        PhoneTest.notify(["Laminator quote", "The supplier answered."], session: "session_01PhoneOrderLogin")
        due(780)
        Waiting.notifyDue()
        spin(1.5)
        check("a session that sent a Reach me by message 0 min ago: no push and no Mac notice", pushes().count == 1 && notices == 1)
        State.change { s in s["reach_sent"] = [String: Any]() }

        // the phone turns notices off: phones 0, and the reminder is this Mac's notice again
        let (st2, off) = postJSON("/api/push/notices", ["endpoint": sub["endpoint"] ?? "", "on": false])
        check("Menu > Notices off on the phone (\(st2))", st2 == 200 && off["on"] as? Bool == false)
        check("the Kit hears phones: 0", wait(5) { PhoneLink.phones == 0 })
        due(820)
        Waiting.notifyDue()
        spin(1)
        check("away, but no phone gets pushes: this Mac's notice, and no push", notices == 2 && pushes().count == 1)
        check("every push reached the stand-in signed and decrypted", pushes().allSatisfy { $0["problem"] is NSNull })
        UserDefaults.standard.removeObject(forKey: "waitingTold")
    }

    /// Another copy of the Kit with STTARK_PHONE_DRY=1, on the same folder and key: it builds and logs a snapshot, and
    /// must connect to nothing. Link this Mac… must ask nothing either.
    static func dryChild() -> Never {
        PhoneLink.openPage = { _ in logLine("phone", "dry child opened a page: FAIL") }
        PhoneLink.start()
        RunLoop.main.run(until: Date().addingTimeInterval(1.5))
        PhoneLink.link()
        RunLoop.main.run(until: Date().addingTimeInterval(2.5))
        exit(0)
    }
}
