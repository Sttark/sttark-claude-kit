// Tests "Sessions run on another computer" (Elsewhere in Sources/Switches.swift) on a temporary Kit folder, log and
// server LaunchAgent file, never the real ones: the switch is off at first and written to the state file
// (sessions_elsewhere) as the hooks read it; while on, the three things this Mac did as the main machine are skipped:
// DesktopDefault puts nothing first in the Claude app (DesktopDefault.skip), Server.autoStart starts no server
// (Server.decide), and the Kit's server is stopped and its folder kept, while the usage limit setting
// (limit_credits_all) and the "server" turned-off record stay as they were, so nothing at the limit changes for
// sessions on this Mac. Off again: the folder comes back for the start. STTARK_CLAUDE_KIT_TEST is set, so nothing
// starts for real; the server's label, file and screen are test names, so the real server is never touched.
// Run from the repo root:
//   swiftc -parse-as-library -o /tmp/sessions-elsewhere-test tools/sessions-elsewhere-test.swift $(ls Sources/*.swift | grep -v main.swift) && /tmp/sessions-elsewhere-test
import Foundation

@main struct SessionsElsewhereTest {
    static func main() {
        let fm = FileManager.default
        // the Kit folder, the log and the server's names are read once, so they are set before the first use of any
        let dir = fm.temporaryDirectory.appendingPathComponent("kit-elsewheretest-\(getpid())")
        try? fm.createDirectory(at: dir, withIntermediateDirectories: true)
        setenv("STTARK_KIT_DIR", dir.appendingPathComponent("kit").path, 1)
        setenv("STTARK_KIT_LOG", dir.appendingPathComponent("log").path, 1)
        setenv("STTARK_CLAUDE_KIT_TEST", "1", 1)
        setenv("STTARK_SERVER_LABEL", "com.sttark.claude-rc-elsewheretest", 1)
        setenv("STTARK_SERVER_PLIST", dir.appendingPathComponent("server.plist").path, 1)
        setenv("STTARK_SERVER_SCREEN", "claude-rc-elsewheretest", 1)
        setenv("STTARK_SERVER_LOG", dir.appendingPathComponent("server.log").path, 1)
        defer { try? fm.removeItem(at: dir) }
        // this test program's own defaults, never the app's
        let d = UserDefaults.standard
        for k in [Elsewhere.key, Elsewhere.stoppedKey, KitDefaults.offKey] { d.removeObject(forKey: k) }
        defer { for k in [Elsewhere.key, Elsewhere.stoppedKey, KitDefaults.offKey] { d.removeObject(forKey: k) } }
        var fails = 0
        func check(_ name: String, _ ok: Bool) { print((ok ? "ok   " : "FAIL ") + name); if !ok { fails += 1 } }
        func log() -> String { (try? String(contentsOf: logURL, encoding: .utf8)) ?? "" }

        check("the server file is a test copy", Server.test && Server.plist.path.hasPrefix(dir.path))
        try? JSONSerialization.data(withJSONObject: ["limit_credits_all": false, "model": "m"]).write(to: State.file)

        // off by default: not in KitDefaults, so no launch turns it on
        check("off by default", !Elsewhere.on)
        Elsewhere.tellHooks()
        check("off is written to the state file", State.read()[Elsewhere.stateKey] as? Bool == false)
        check("not one of the switches the Kit turns on", KitDefaults.names[Elsewhere.key] == nil
              && !KitDefaults.due(on: [Elsewhere.key: false], claudeAppSignedIn: true).contains(Elsewhere.key))

        // a server the Kit set up, in a folder the person picked
        let folder = dir.appendingPathComponent("work").path
        try? fm.createDirectory(atPath: folder, withIntermediateDirectories: true)
        (Server.definition(folder: folder, screenrc: dir.appendingPathComponent("rc").path) as NSDictionary)
            .write(to: Server.plist, atomically: true)
        check("the test server is set up", Server.installed && Server.folder == folder)
        check("off: new sessions start on this Mac's server", DesktopDefault.skip(on: true, elsewhere: false, serverFolder: folder) == nil)

        Elsewhere.set(true)
        let s = State.read()
        check("on is written to the state file", s[Elsewhere.stateKey] as? Bool == true)
        check("other keys stay", s["model"] as? String == "m")
        check("it reads back", Elsewhere.on)
        // 1. DesktopDefault
        check("on: DesktopDefault writes nothing",
              DesktopDefault.skip(on: true, elsewhere: Elsewhere.on, serverFolder: folder) == Elsewhere.reason)
        check("its own off switch still comes first", DesktopDefault.skip(on: false, elsewhere: true, serverFolder: folder) == "turned off in Settings")
        // 2. the server: stopped, its folder kept, and never started by itself
        check("on: the Kit's server is stopped", !Server.installed)
        check("its folder is kept", Elsewhere.stoppedFolder == folder)
        check("the log says so", log().contains("server sessions elsewhere on: stopped this Mac's server in \(folder)"))
        check("on: autoStart starts nothing, and asks for no sign-in or install",
              Server.decide(installed: false, sessionsElsewhere: Elsewhere.on, elsewhere: false, turnedOff: false, claudeFound: false,
                            signedIn: false, folder: { "/Users/x/src" }) == .skip(Elsewhere.reason))
        Server.lastSkip = ""
        Server.autoStart()
        check("autoStart skips it, with no problem line", Server.lastSkip == Elsewhere.reason && !log().contains("not started"))
        check("Settings says the Kit stopped it, and where it starts again",
              Elsewhere.serverWords(stoppedIn: folder).hasPrefix("Stopped by the Kit") && Elsewhere.serverWords(stoppedIn: folder).contains(folder))
        check("Settings with no server stopped", Elsewhere.serverWords(stoppedIn: nil) == "Off: your sessions run on another computer.")
        // 3. the usage limit: nothing changes for sessions on this Mac
        check("the Use credits setting is not changed", State.read()["limit_credits_all"] as? Bool == false && !Limit.creditsAll)
        check("the server is not recorded as turned off", !Server.turnedOff)

        Elsewhere.set(false)
        check("off is written again", State.read()[Elsewhere.stateKey] as? Bool == false && !Elsewhere.on)
        check("off: the stopped folder is used for the start, then dropped",
              log().contains("server would start again in \(folder)") && Elsewhere.stoppedFolder == nil)
        check("off: DesktopDefault may write again", DesktopDefault.skip(on: true, elsewhere: Elsewhere.on, serverFolder: folder) == nil)
        check("off: autoStart may start it again",
              Server.decide(installed: false, sessionsElsewhere: Elsewhere.on, elsewhere: false, turnedOff: false, claudeFound: true,
                            signedIn: true, folder: { "/Users/x/src" }) == .start("/Users/x/src"))

        // on with no server: nothing to stop, nothing kept. (Not off again here: with no folder kept, off runs autoStart,
        // which reads the real Claude Code login from the Keychain.)
        Elsewhere.set(true)
        check("on with no server: nothing kept", Elsewhere.stoppedFolder == nil && log().contains("this Mac's server was not running"))

        print(fails == 0 ? "\nall passed" : "\n\(fails) failed")
        exit(fails == 0 ? 0 : 1)
    }
}
