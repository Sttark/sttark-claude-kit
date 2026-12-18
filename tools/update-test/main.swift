// A stand-in app around the real Sources/Update.swift, for tools/update-test.sh.
// It has its own ID, settings and folder, so it never touches the installed Kit, its settings or its log.
// Its settings come from test.json next to the app, because a restart through `open` drops the environment.
import AppKit

let folder = Bundle.main.bundleURL.deletingLastPathComponent()
let cfg = (try? JSONSerialization.jsonObject(with: Data(contentsOf: folder.appendingPathComponent("test.json")))) as? [String: Any] ?? [:]
let logFile = URL(fileURLWithPath: cfg["log"] as? String ?? "/dev/null")
let supportDir = folder.appendingPathComponent("kit")

func note(_ s: String) {
    let line = "\(Date().timeIntervalSince1970) \(s)\n"
    if let h = try? FileHandle(forWritingTo: logFile) { h.seekToEndOfFile(); h.write(line.data(using: .utf8)!); try? h.close() }
    else { try? line.write(to: logFile, atomically: true, encoding: .utf8) }
}
enum Login { static func signIn() {} }
enum Waiting { static func open(_ url: String, id: String) {} }
enum Server { static func setUp() {} }
enum Reach { static let alertsOn = false }

let app = NSApplication.shared
app.setActivationPolicy(.prohibited)
Updater.feed = URL(string: cfg["feed"] as! String)!
Updater.firstCheck = cfg["firstCheck"] as? Double ?? 1
Updater.retryBusy = cfg["retryBusy"] as? Double ?? 2
let busy = folder.appendingPathComponent("busy").path
let updater = Updater()
updater.notify = { _, title, _ in note("notice: \(title)") }
updater.busy = { FileManager.default.fileExists(atPath: busy) }
if cfg["keepHooks"] == nil {   // as Setup.install() does before the updater starts
    let to = supportDir.appendingPathComponent("hooks")
    try? FileManager.default.createDirectory(at: supportDir, withIntermediateDirectories: true)
    try? FileManager.default.removeItem(at: to)
    try? FileManager.default.copyItem(at: Bundle.main.resourceURL!.appendingPathComponent("hooks"), to: to)
}
note("started \(Updater.version)")
updater.start()
// the file `busy` is the open menu: the run loop turns in the menu's own mode, where a plain timer does not fire
Timer.scheduledTimer(withTimeInterval: 0.1, repeats: true) { _ in
    while FileManager.default.fileExists(atPath: busy) { RunLoop.main.run(mode: .eventTracking, before: Date() + 0.2) }
}
if let again = cfg["recheck"] as? Double {   // a second check, as the hourly timer would make
    DispatchQueue.main.asyncAfter(deadline: .now() + again) { note("check again"); updater.check(force: true) }
}
DispatchQueue.main.asyncAfter(deadline: .now() + 120) { NSApp.terminate(nil) }   // the test stops it long before
app.run()
