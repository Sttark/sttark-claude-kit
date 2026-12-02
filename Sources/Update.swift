import AppKit
import ServiceManagement
import UserNotifications

/// Looks for a newer version on GitHub every hour and installs it by itself, in place, with no click.
/// It waits while the menu or a dialog is open, never takes the screen, and says nothing when it works.
/// Only a failed install shows a notice; clicking it, or Update to … in the menu, tries again.
/// The state and the hooks live outside the app, so they stay as they are.
final class Updater: NSObject, UNUserNotificationCenterDelegate {
    static let repo = "Sttark/sttark-claude-kit"
    static let asset = "SttarkClaudeKit.zip"
    /// Off on the `orchestrator` branch, so the official release does not replace this test build.
    /// Turn it back on before the branch goes to `main`.
    static let enabled = false
    /// Where the latest release is read; tools/update-test.sh points it at a fake release.
    static var feed = URL(string: "https://api.github.com/repos/\(repo)/releases/latest")!
    static var firstCheck: TimeInterval = 20
    static var retryBusy: TimeInterval = 60
    /// A release that failed to install by itself is tried again on its own at most this often.
    static var retryFailed: TimeInterval = 6 * 3600

    struct Release { let build: Int; let version: String; let url: URL }
    private(set) var available: Release?
    private(set) var installing = false
    private(set) var lastCheck = Date.distantPast
    private var retryPending = false
    var changed: () -> Void = {}
    /// True while the person is in the menu or a dialog, so the app doesn't restart under them.
    var busy: () -> Bool = { NSApp.modalWindow != nil }
    /// Shows a notice. tools/update-test.sh swaps it for a log line, so a test never asks for notice permission.
    var notify: (_ id: String, _ title: String, _ body: String) -> Void = Updater.post

    static var build: Int { Int(Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "") ?? 0 }
    static var version: String { Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "?" }

    func start() {
        UNUserNotificationCenter.current().delegate = self
        guard Self.enabled else { note("update: off on this build"); return }
        DispatchQueue.main.asyncAfter(deadline: .now() + Self.firstCheck) { self.check(force: true) }
        Timer.scheduledTimer(withTimeInterval: 3600, repeats: true) { [weak self] _ in self?.check(force: true) }
    }

    /// Also called when the menu opens; at most once an hour unless asked.
    /// With `done` (Check for updates in the menu) the caller decides what to do; without it a new version installs by itself.
    func check(force: Bool = false, done: ((String) -> Void)? = nil) {
        guard Self.enabled else { done?("Updates are off on this build."); return }
        guard force || Date().timeIntervalSince(lastCheck) > 3600 else { return }
        lastCheck = Date()
        var req = URLRequest(url: Self.feed)
        req.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
        req.timeoutInterval = 20
        URLSession.shared.dataTask(with: req) { data, _, _ in
            let j = data.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]
            let tag = (j?["tag_name"] as? String ?? "").trimmingCharacters(in: CharacterSet(charactersIn: "v"))
            let build = Int(tag.split(separator: ".").last ?? "") ?? 0
            let link = (j?["assets"] as? [[String: Any]] ?? []).first { $0["name"] as? String == Self.asset }?["browser_download_url"] as? String
            DispatchQueue.main.async {
                guard j != nil else { done?("Couldn't reach GitHub. Try again later."); return }
                if build > Self.build, let link, let url = URL(string: link) {
                    self.available = Release(build: build, version: tag, url: url)
                    if let done { done("Version \(tag) is ready.") } else { self.installByItself() }
                } else {
                    self.available = nil
                    done?("You have the latest version (\(Self.version)).")
                }
                self.changed()
            }
        }.resume()
    }

    /// Installs the new version unless the person is in the menu or a dialog (then again in a minute),
    /// or this same version already failed to install by itself in the last few hours.
    func installByItself() {
        guard let r = available, !installing else { return }
        let d = UserDefaults.standard
        if d.integer(forKey: "autoFailedBuild") == r.build,
           Date().timeIntervalSince1970 - d.double(forKey: "autoFailedAt") < Self.retryFailed { return }
        if busy() {
            guard !retryPending else { return }
            retryPending = true
            DispatchQueue.main.asyncAfter(deadline: .now() + Self.retryBusy) {
                self.retryPending = false
                self.installByItself()
            }
            return
        }
        install(byItself: true)
    }

    /// Only when an update failed to install by itself, once per version: click it to try again.
    private func notifyFailed(_ r: Release) {
        guard UserDefaults.standard.integer(forKey: "failNotifiedBuild") < r.build else { return }
        UserDefaults.standard.set(r.build, forKey: "failNotifiedBuild")
        notify("update", "Sttark Claude Kit \(r.version) didn't install",
               "Click to try again. It takes a few seconds and keeps your settings.")
    }

    /// The Kit's own notice on this Mac (an update that failed, a setup it did). With Reach me by's alerts off it shows
    /// nothing: the Events page has it, and the window or the menu shows what it is about.
    static func post(_ id: String, _ title: String, _ body: String) {
        guard Reach.alertsOn else {
            note("notice not shown, alerts are off: \(title) | \(body)")
            return
        }
        let c = UNUserNotificationCenter.current()
        c.requestAuthorization(options: [.alert]) { ok, _ in
            guard ok else { return }
            let n = UNMutableNotificationContent()
            n.title = title
            n.body = body
            c.add(UNNotificationRequest(identifier: id, content: n, trigger: nil))
        }
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler done: @escaping () -> Void) {
        let id = response.notification.request.identifier
        let url = response.notification.request.content.userInfo["url"] as? String ?? ""
        let sid = response.notification.request.content.userInfo["id"] as? String ?? ""
        DispatchQueue.main.async {
            if id == "server-ask" { Server.setUp() }
            else if id == "phone-link" { NotificationCenter.default.post(name: .init("kitPhoneLink"), object: nil) }   // PhoneLink.link
            else if id.hasPrefix("login") { Login.signIn() } else if id.hasPrefix("defaults") || id.hasPrefix("server-") { NotificationCenter.default.post(name: .init("kitOpenSettings"), object: nil) } else if id.hasPrefix("waiting") || id.hasPrefix("notify") { Waiting.open(url, id: sid) } else { self.install() }
        }
        done()
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler done: @escaping (UNNotificationPresentationOptions) -> Void) {
        done([.banner])
    }

    /// Download, check it's signed by us, swap it in where this copy sits, and start it.
    /// By itself it never shows a dialog: a failure goes to the log and a notice, and the menu keeps Update to ….
    func install(byItself: Bool = false) {
        guard Self.enabled, let r = available, !installing else { return }
        installing = true
        changed()
        note("update: downloading \(r.version)\(byItself ? " by itself" : "")")
        URLSession.shared.downloadTask(with: r.url) { zip, _, error in
            let result: String? = {
                guard let zip else { return "The download failed: \(error?.localizedDescription ?? "no file")" }
                let fm = FileManager.default
                let tmp = fm.temporaryDirectory.appendingPathComponent("SttarkClaudeKit-update-\(r.build)")
                try? fm.removeItem(at: tmp)
                try? fm.createDirectory(at: tmp, withIntermediateDirectories: true)
                guard Self.run("/usr/bin/ditto", ["-x", "-k", zip.path, tmp.path]).0 == 0 else { return "Couldn't unpack the download." }
                let new = tmp.appendingPathComponent("SttarkClaudeKit.app")
                guard Self.signedLikeThisApp(new) else { return "The download isn't signed by Sttark, so it wasn't installed." }
                let here = URL(fileURLWithPath: Bundle.main.bundlePath)
                let old = tmp.appendingPathComponent("previous.app")
                do {
                    try fm.moveItem(at: here, to: old)
                    do { try fm.moveItem(at: new, to: here) } catch { try? fm.moveItem(at: old, to: here); throw error }
                } catch {
                    return "Couldn't replace the app in \(here.deletingLastPathComponent().path): \(error.localizedDescription)"
                }
                return nil
            }()
            DispatchQueue.main.async {
                if let result {
                    note("update failed: \(result)")
                    self.installing = false
                    self.changed()
                    if byItself {
                        UserDefaults.standard.set(r.build, forKey: "autoFailedBuild")
                        UserDefaults.standard.set(Date().timeIntervalSince1970, forKey: "autoFailedAt")
                        self.notifyFailed(r)
                        return
                    }
                    let a = NSAlert()
                    a.messageText = "Update didn't install"
                    a.informativeText = result + "\n\nYou can also download it from github.com/\(Self.repo)/releases."
                    NSApp.activate(ignoringOtherApps: true)
                    a.runModal()
                    return
                }
                note("update: installed \(r.version), restarting")
                // Kit on your phone says bye with why "update" as the app quits (PhoneLink)
                NotificationCenter.default.post(name: .init("kitWillUpdate"), object: nil)
                let p = Process()
                p.executableURL = URL(fileURLWithPath: "/bin/sh")
                p.arguments = ["-c", "sleep 1; /usr/bin/open -g \"$0\"", Bundle.main.bundlePath]
                try? p.run()
                NSApp.terminate(nil)
            }
        }.resume()
    }

    /// The new copy has to pass the same signature rule as this one (the Sttark certificate and this app's ID).
    /// A build made on someone's own Mac has no certificate, so for that one only a valid signature and the ID are checked.
    static func signedLikeThisApp(_ app: URL) -> Bool {
        let (_, out) = run("/usr/bin/codesign", ["-d", "-r-", Bundle.main.bundlePath])
        // a build without a certificate prints its rule as a comment: "# designated => cdhash …"
        guard let line = out.split(separator: "\n").map({ $0.hasPrefix("# ") ? $0.dropFirst(2) : $0 })
                .first(where: { $0.hasPrefix("designated => ") }) else { return false }
        let rule = line.dropFirst(14)
        let id = Bundle.main.bundleIdentifier ?? ""
        let req = rule.contains("cdhash") ? "identifier \"\(id)\"" : String(rule)
        return run("/usr/bin/codesign", ["--verify", "--deep", "--strict", "-R=" + req, app.path]).0 == 0
    }

    @discardableResult
    static func run(_ tool: String, _ args: [String]) -> (Int32, String) {
        let p = Process(), pipe = Pipe()
        p.executableURL = URL(fileURLWithPath: tool)
        p.arguments = args
        p.standardOutput = pipe
        p.standardError = pipe
        guard (try? p.run()) != nil else { return (-1, "") }
        let d = pipe.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit()
        return (p.terminationStatus, String(data: d, encoding: .utf8) ?? "")
    }
}
