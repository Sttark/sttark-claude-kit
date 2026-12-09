// Tests that a What's new note with `needs: ["orchestrator"]` (Sources/WhatsNew.swift) is hidden from the sheet, the
// badge and the page while the Orchestrator switch is off, shows when it is turned on, and that a note it replaces
// works as usual. On copies: a temp Kit folder and a temp notes folder, never the real ones.
// Run from the repo root:
//   swiftc -parse-as-library -o /tmp/whats-new-needs-test tools/whats-new-needs-test.swift $(ls Sources/*.swift | grep -v main.swift) && /tmp/whats-new-needs-test
import Foundation

@main struct WhatsNewNeedsTest {
    static func main() {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("kit-whatsnewneeds-\(getpid())")
        let notes = dir.appendingPathComponent("notes")
        try? FileManager.default.createDirectory(at: notes, withIntermediateDirectories: true)
        setenv("STTARK_KIT_DIR", dir.path, 1)
        setenv("STTARK_KIT_LOG", dir.appendingPathComponent("log").path, 1)
        setenv("STTARK_WHATS_NEW_DIR", notes.path, 1)
        func note(_ id: String, build: Int, needs: String? = nil, replaces: String? = nil) -> String {
            "{\"id\":\"\(id)\",\"build\":\(build),\"title\":\"T\",\"kind\":\"New\",\"lead\":\"L.\",\"points\":[\"a\",\"b\"],"
                + "\"picture\":\"\(id).png\",\"alt\":\"x\"" + (needs.map { ",\"needs\":[\"\($0)\"]" } ?? "")
                + (replaces.map { ",\"replaces\":[\"\($0)\"]" } ?? "") + "}"
        }
        let index = "[" + [note("open-items", build: 3, needs: "orchestrator"), note("secret-scan", build: 2),
                           note("old-guard", build: 1), note("new-guard", build: 4, needs: "orchestrator", replaces: "old-guard")]
            .joined(separator: ",") + "]"
        try? index.write(to: notes.appendingPathComponent("index.json"), atomically: true, encoding: .utf8)
        var fails = 0
        func check(_ name: String, _ ok: Bool, _ detail: String = "") { print((ok ? "ok   " : "FAIL ") + name + (ok || detail.isEmpty ? "" : " [" + detail + "]")); if !ok { fails += 1 } }
        func ids() -> [String] { WhatsNew.all.map(\.id) }

        check("no state file: the Orchestrator switch is off", !Orchestrator.on)
        check("switch off: only the notes with no Needs show; a hidden note replaces nothing",
              ids().sorted() == ["old-guard", "secret-scan"], ids().joined(separator: ","))
        check("switch off: the badge and the sheet count only those", WhatsNew.unseen.count == 2 && WhatsNew.forSheet.count == 2)
        check("switch off: the page shows only those", WhatsNew.shown.count == 2)
        State.change { $0["orchestrator"] = true }
        check("switch on: every note shows, and the one a note replaces goes",
              ids().sorted() == ["new-guard", "open-items", "secret-scan"], ids().joined(separator: ","))
        check("switch on: the notes are new (not seen) for the person", WhatsNew.unseen.count == 3)
        State.change { $0["orchestrator"] = false }
        check("switch off again: they are gone again", ids().sorted() == ["old-guard", "secret-scan"], ids().joined(separator: ","))
        check("a note with no needs line decodes as before",
              WhatsNew.visible(try! JSONDecoder().decode(WhatsNew.Note.self, from: Data(note("x", build: 1).utf8)), orchestrator: false))

        try? FileManager.default.removeItem(at: dir)
        print(fails == 0 ? "all ok" : "\(fails) failed")
        exit(fails == 0 ? 0 : 1)
    }
}
