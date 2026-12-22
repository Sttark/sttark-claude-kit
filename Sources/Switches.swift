import AppKit

/// "Bypass permissions for server sessions": the bypass hook in Claude Code's settings.
enum Bypass {
    static var installer: String { hooksDir.appendingPathComponent("install-hooks.py").path }

    static var on: Bool {
        let out = Updater.run("/usr/bin/python3", [installer, "--status"]).1
        let d = (try? JSONSerialization.jsonObject(with: Data(out.utf8))) as? [String: Bool]
        return d?["bypass"] ?? false
    }

    static func set(_ on: Bool) {
        let r = Updater.run("/usr/bin/python3", [installer, "--bypass", on ? "on" : "off"]).1
        note("bypass hook: \(r.trimmingCharacters(in: .whitespacesAndNewlines))")
    }
}

/// "Approve Claude in Chrome": the helper inside the app, run at login by a LaunchAgent.
/// It needs the Accessibility permission to press the button, which macOS ties to the helper itself.
enum ChromeApprover {
    static let label = "com.sttark.chrome-approver"
    static var plist: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/LaunchAgents/\(label).plist")
    }
    static var log: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/claude-chrome-approver.log")
    }
    /// A copy outside the app, replaced only when it changes, so an app update that doesn't touch it
    /// doesn't make macOS ask for Accessibility again.
    static var helper: URL { supportDir.appendingPathComponent("SttarkChromeApprover") }
    static var domain: String { "gui/\(getuid())" }

    static var on: Bool { FileManager.default.fileExists(atPath: plist.path) }

    /// The helper's own last word on Accessibility, from its log.
    static var needsAccessibility: Bool {
        guard on, let text = try? String(contentsOf: log, encoding: .utf8) else { return false }
        let last = text.split(separator: "\n").last(where: { $0.contains("accessibility access") }) ?? ""
        return last.contains(": no") || last.contains(": removed")
    }

    static func copyHelper() {
        guard let src = Bundle.main.url(forAuxiliaryExecutable: "SttarkChromeApprover") else { return }
        let fm = FileManager.default
        if fm.contentsEqual(atPath: src.path, andPath: helper.path) { return }
        try? fm.removeItem(at: helper)
        try? fm.copyItem(at: src, to: helper)
        if on {   // a new helper: restart it so the new code runs
            Updater.run("/bin/launchctl", ["kickstart", "-k", "\(domain)/\(label)"])
        }
    }

    static func start() {
        copyHelper()
        let d: [String: Any] = [
            "Label": label, "ProgramArguments": [helper.path],
            "RunAtLoad": true, "KeepAlive": true, "ProcessType": "Interactive",
            "StandardOutPath": log.path, "StandardErrorPath": log.path,
        ]
        try? FileManager.default.createDirectory(at: plist.deletingLastPathComponent(), withIntermediateDirectories: true)
        (d as NSDictionary).write(to: plist, atomically: true)
        Updater.run("/bin/launchctl", ["bootout", "\(domain)/\(label)"])
        Updater.run("/bin/launchctl", ["bootstrap", domain, plist.path])
        note("Chrome approver on")
    }

    static func stop() {
        Updater.run("/bin/launchctl", ["bootout", "\(domain)/\(label)"])
        try? FileManager.default.removeItem(at: plist)
        note("Chrome approver off")
    }

    static func openAccessibility() {
        NSWorkspace.shared.open(URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_Accessibility")!)
    }
}

/// "Name sessions automatically": the naming hook in Claude Code's settings.
enum Names {
    static var on: Bool {
        let out = Updater.run("/usr/bin/python3", [Bypass.installer, "--status"]).1
        let d = (try? JSONSerialization.jsonObject(with: Data(out.utf8))) as? [String: Bool]
        return d?["names"] ?? false
    }

    static func set(_ on: Bool) {
        let r = Updater.run("/usr/bin/python3", [Bypass.installer, "--names", on ? "on" : "off"]).1
        note("naming hook: \(r.trimmingCharacters(in: .whitespacesAndNewlines))")
    }
}

/// "Sttark working rules": the rules hook in front of every prompt and the STE check at the end of every reply.
/// On by default: install-hooks.py adds both on every launch unless the switch left its off marker.
enum WorkingRules {
    static var on: Bool {
        let out = Updater.run("/usr/bin/python3", [Bypass.installer, "--status"]).1
        let d = (try? JSONSerialization.jsonObject(with: Data(out.utf8))) as? [String: Bool]
        return d?["working"] ?? false
    }

    static func set(_ on: Bool) {
        let r = Updater.run("/usr/bin/python3", [Bypass.installer, "--working", on ? "on" : "off"]).1
        note("working rules: \(r.trimmingCharacters(in: .whitespacesAndNewlines))")
    }
}

/// "Multiple choice questions": a part of the Sttark working rules. On, a session that has more than one question for
/// the person asks them all at once on multiple choice cards at the end of its turn, each with "Not now"; off, the
/// questions stay in the 🔴 rows of its status table. On unless the person turned it off: the switch leaves an
/// off marker in the Kit's folder, which working-rules-hook.py reads at each prompt, so a running session follows it
/// from its next prompt.
enum MultipleChoice {
    static var marker: URL { supportDir.appendingPathComponent("multiple-choice.off") }
    static var on: Bool { !FileManager.default.fileExists(atPath: marker.path) }

    static func set(_ on: Bool) {
        if on { try? FileManager.default.removeItem(at: marker) }
        else {
            try? FileManager.default.createDirectory(at: supportDir, withIntermediateDirectories: true)
            FileManager.default.createFile(atPath: marker.path, contents: nil)
        }
        note("multiple choice questions \(on ? "on" : "off") by you")
    }
}

/// "Sync Claude profile instructions": copies the instructions from the Claude app's Profile settings into
/// ~/.claude/CLAUDE.md every 15 minutes, and puts them in front of every prompt with a hook.
/// The sync needs two Python add-ons (curl_cffi to get past Cloudflare, cryptography to read the Claude
/// app's sign-in), installed into a private folder the first time it's turned on.
enum ProfileSync {
    static let label = "com.sttark.claude-profile-sync"
    static var plist: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/LaunchAgents/\(label).plist")
    }
    static var log: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs/claude-profile-sync.log")
    }
    static var venv: URL { supportDir.appendingPathComponent("venv") }
    static var python: String { venv.appendingPathComponent("bin/python").path }
    static var domain: String { "gui/\(getuid())" }
    static var claudeAppSignedIn: Bool {
        FileManager.default.fileExists(atPath: FileManager.default.homeDirectoryForCurrentUser
            .appendingPathComponent("Library/Application Support/Claude/config.json").path)
    }
    private(set) static var settingUp = false

    static var on: Bool {
        let out = Updater.run("/usr/bin/python3", [Bypass.installer, "--status"]).1
        let d = (try? JSONSerialization.jsonObject(with: Data(out.utf8))) as? [String: Bool]
        return d?["profile"] ?? false
    }

    /// The last line the sync wrote: when it last ran and what happened.
    static var lastResult: String? {
        guard let text = try? String(contentsOf: log, encoding: .utf8) else { return nil }
        return text.split(separator: "\n").last.map(String.init)
    }

    static func start(done: @escaping (String?) -> Void) {
        settingUp = true
        DispatchQueue.global().async {
            var err: String?
            let fm = FileManager.default
            if !fm.isExecutableFile(atPath: python) {
                if Updater.run("/usr/bin/python3", ["-m", "venv", venv.path]).0 != 0 {
                    err = "Couldn't set up Python. Install Apple's command line tools: xcode-select --install"
                }
            }
            if err == nil {
                // python -m pip, not bin/pip: a copied folder's pip still points at its old place
                let r = Updater.run(python, ["-m", "pip", "install", "-q", "--disable-pip-version-check", "curl_cffi", "cryptography"])
                if r.0 != 0 { err = "Couldn't install the add-ons the sync needs: " + r.1.suffix(200) }
            }
            if err == nil {
                let home = fm.homeDirectoryForCurrentUser.path
                let d: [String: Any] = [
                    "Label": label,
                    "ProgramArguments": [python, hooksDir.appendingPathComponent("profile-sync.py").path],
                    "RunAtLoad": true, "StartInterval": 900,
                    "StandardOutPath": log.path, "StandardErrorPath": log.path,
                    "EnvironmentVariables": ["PATH": "\(home)/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin"],
                ]
                try? fm.createDirectory(at: plist.deletingLastPathComponent(), withIntermediateDirectories: true)
                (d as NSDictionary).write(to: plist, atomically: true)
                Updater.run("/bin/launchctl", ["bootout", "\(domain)/\(label)"])
                Updater.run("/bin/launchctl", ["bootstrap", domain, plist.path])
                let r = Updater.run("/usr/bin/python3", [Bypass.installer, "--profile", "on"]).1
                note("profile sync on: \(r.trimmingCharacters(in: .whitespacesAndNewlines))")
            }
            DispatchQueue.main.async { settingUp = false; done(err) }
        }
    }

    static func stop() {
        Updater.run("/bin/launchctl", ["bootout", "\(domain)/\(label)"])
        try? FileManager.default.removeItem(at: plist)
        let r = Updater.run("/usr/bin/python3", [Bypass.installer, "--profile", "off"]).1
        note("profile sync off: \(r.trimmingCharacters(in: .whitespacesAndNewlines))")
    }
}

/// "Claude window in Chrome": one Chrome window named "Claude", in the person's own signed-in profile, where the
/// claude-window tool gives each session its own tab, opened in a way that doesn't bring Chrome in front of
/// whatever the person is typing in. Making the window is the one step that brings Chrome forward, so it happens
/// only when the window is gone and a session needs it (or the person clicks), and claude-window puts the app they
/// were in back in front at once.
enum ChromeWindow {
    static var on: Bool { UserDefaults.standard.bool(forKey: "claudeWindow") }

    /// On unless the person turned it off: a registered default is never stored, so a stored false still wins.
    /// Runs after Migrate.beforeStart, which carries over only the settings that read as unset. On launch, the app
    /// installs the tool and tells the hooks for an "on" read either way; the window comes when a session needs it.
    static func registerDefault() { UserDefaults.standard.register(defaults: ["claudeWindow": true]) }
    static var tool: URL { FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin/claude-window") }
    static var chromeRunning: Bool { !NSRunningApplication.runningApplications(withBundleIdentifier: "com.google.Chrome").isEmpty }

    /// Asking Chrome while it's closed would open it, so this only asks a running Chrome. claude-window asks the
    /// person's own Chrome by its process id; "tell application" can reach a test tool's copy instead.
    static var exists: Bool {
        guard chromeRunning else { return false }
        let r = Updater.run("/bin/zsh", [hooksDir.appendingPathComponent("claude-window.sh").path, "exists"])
        return r.1.trimmingCharacters(in: .whitespacesAndNewlines) == "true"
    }

    static func installTool() {
        let fm = FileManager.default
        try? fm.createDirectory(at: tool.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? fm.removeItem(at: tool)
        try? fm.createSymbolicLink(at: tool, withDestinationURL: hooksDir.appendingPathComponent("claude-window.sh"))
    }

    /// The same step a session takes when it needs the window: make it, starting Chrome hidden if it isn't running,
    /// and put the app in front back at once. claude-window logs it.
    static func open() {
        DispatchQueue.global().async { Updater.run("/bin/zsh", [hooksDir.appendingPathComponent("claude-window.sh").path, "open"]) }
    }

    /// Every 30 seconds: each session has its own tab in the Claude window. This closes the tabs whose session's
    /// process ended or that went unused for 30 minutes; see cleanup in claude-window.sh. A window that's gone isn't
    /// made here: claude-window makes it the moment a session needs it, so nothing comes forward when nothing asked.
    static func cleanTabs() {
        guard on, chromeRunning else { return }
        DispatchQueue.global().async {
            Updater.run("/bin/zsh", [hooksDir.appendingPathComponent("claude-window.sh").path, "cleanup"])
        }
    }

    /// The hook reads this to add the browser rule to every prompt.
    static func tellHooks() { State.change { $0["claude_window"] = on } }

    static func set(_ on: Bool) {
        UserDefaults.standard.set(on, forKey: "claudeWindow")
        tellHooks()
        if on {
            installTool()
            if !exists { open() }
        } else {
            try? FileManager.default.removeItem(at: tool)
            if chromeRunning {
                Updater.run("/bin/zsh", [hooksDir.appendingPathComponent("claude-window.sh").path, "close-window"])
            }
        }
        note("Claude window in Chrome \(on ? "on" : "off")")
    }
}

/// "Links to files": a small web server on this Mac, run at login by a LaunchAgent, and the claude-link command
/// that turns a file a session made into a link to it. The person reads replies in the Claude app, often on their
/// phone, where a file path opens nothing; a link opens the file in the browser.
enum FileLinks {
    static let label = "com.sttark.claude-file-links"
    static var plist: URL {
        FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/LaunchAgents/\(label).plist")
    }
    static var tool: URL { FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent(".local/bin/claude-link") }
    static var script: String { hooksDir.appendingPathComponent("file-links.py").path }
    static var domain: String { "gui/\(getuid())" }

    static var on: Bool { FileManager.default.fileExists(atPath: plist.path) }

    static func installTool() {
        let fm = FileManager.default
        try? fm.createDirectory(at: tool.deletingLastPathComponent(), withIntermediateDirectories: true)
        try? fm.removeItem(at: tool)
        try? fm.createSymbolicLink(at: tool, withDestinationURL: URL(fileURLWithPath: script))
        chmod(script, 0o755)
    }

    /// The hook reads this to add the file link rule to every prompt.
    static func tellHooks() { State.change { $0["file_links"] = on } }

    /// On launch: an update may bring a new server, so restart it to run the new code.
    static func refresh() {
        tellHooks()
        guard on else { return }
        installTool()
        Updater.run("/bin/launchctl", ["kickstart", "-k", "\(domain)/\(label)"])
    }

    static func set(_ on: Bool) {
        if on {
            installTool()
            let d: [String: Any] = [
                "Label": label, "ProgramArguments": ["/usr/bin/python3", script, "--serve"],
                "RunAtLoad": true, "KeepAlive": true,
            ]
            try? FileManager.default.createDirectory(at: plist.deletingLastPathComponent(), withIntermediateDirectories: true)
            (d as NSDictionary).write(to: plist, atomically: true)
            Updater.run("/bin/launchctl", ["bootout", "\(domain)/\(label)"])
            Updater.run("/bin/launchctl", ["bootstrap", domain, plist.path])
        } else {
            Updater.run("/bin/launchctl", ["bootout", "\(domain)/\(label)"])
            try? FileManager.default.removeItem(at: plist)
            try? FileManager.default.removeItem(at: tool)
        }
        tellHooks()
        note("Links to files \(on ? "on" : "off")")
    }
}

/// "Sessions run on another computer": the person's sessions run on a server somewhere else (`claude rc` on a Linux
/// server with its own Kit), so this Mac is not where they start. Off by default and not in KitDefaults: it is one
/// person's choice of where their sessions live, not a way Sttark works for everyone. While it is on:
/// - DesktopDefault does not put this Mac's server first in the Claude desktop app (DesktopDefault.skip).
/// - Server.autoStart does not start this Mac's server (Server.decide). Turning the switch on stops the server the Kit
///   set up, never one set up another way, and keeps its folder; turning it off starts it again in that folder. The
///   "server" turned-off record is not touched, so the server comes back when the switch goes off.
/// - The usage limit: limit-hook.py runs inside each session, so this Mac holds only sessions that run on it. Sessions
///   on the other computer follow that computer's Kit and its own Use credits setting; nothing here holds them, and
///   "limit_credits_all" is not changed.
/// The window, the usage display and the waits of sessions on this Mac stay as they are. The hooks read
/// "sessions_elsewhere" in the state file, which the app writes at launch and at each change.
enum Elsewhere {
    static let key = "sessionsElsewhere"
    static let stateKey = "sessions_elsewhere"
    /// The folder of the Kit's server that the switch stopped, so the switch can start it there again.
    static let stoppedKey = "sessionsElsewhereStopped"
    /// Server.decide's skip reason, which Settings and the log do not show as a problem.
    static let reason = "sessions run on another computer"

    static var on: Bool { UserDefaults.standard.bool(forKey: key) }
    static var stoppedFolder: String? { UserDefaults.standard.string(forKey: stoppedKey) }

    static func tellHooks() {
        let v = on
        if State.read()[stateKey] as? Bool != v { State.change { $0[stateKey] = v } }
    }

    /// The line under "Start sessions from the Claude app" in Settings while the switch is on and this Mac's server is off.
    static func serverWords(stoppedIn folder: String?) -> String {
        guard let folder else { return "Off: your sessions run on another computer." }
        let shown = folder.replacingOccurrences(of: FileManager.default.homeDirectoryForCurrentUser.path, with: "~")
        return "Stopped by the Kit: your sessions run on another computer. It starts again in \(shown) when you turn that off."
    }

    static func set(_ on: Bool) {
        let d = UserDefaults.standard
        d.set(on, forKey: key)
        tellHooks()
        let home = FileManager.default.homeDirectoryForCurrentUser.path
        if on {
            var what = "this Mac's server was not running"
            if Server.installed {
                let folder = Server.folder ?? Server.srcFolder(home: FileManager.default.homeDirectoryForCurrentUser)
                Server.stop()
                d.set(folder, forKey: stoppedKey)
                what = "stopped this Mac's server in " + folder.replacingOccurrences(of: home, with: "~")
            } else if Server.otherRunning {
                what = "a server set up another way runs, so it is left as it is"
            }
            logLine("server", "sessions elsewhere on: \(what)")
            return
        }
        let folder = stoppedFolder
        d.removeObject(forKey: stoppedKey)
        if Server.lastSkip == reason { Server.lastSkip = "" }   // else Settings would show it as why the server didn't start
        logLine("server", "sessions elsewhere off: this Mac starts sessions again")
        if let folder, !Server.installed, !Server.turnedOff, !Server.otherRunning {
            if KitDefaults.test { logLine("server", "would start again in \(folder)") }
            else if let err = Server.start(folder: folder, quiet: true) { logLine("server", "not started: couldn't start: \(err)") }
            else { logLine("server", "started again in " + folder.replacingOccurrences(of: home, with: "~")) }
        } else {
            Server.autoStart()
        }
        DesktopDefault.now()
    }
}
