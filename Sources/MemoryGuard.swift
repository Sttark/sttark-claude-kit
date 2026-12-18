import Foundation

/// Memory guard (Resources/hooks/skill-trigger-hook.py, with the Sttark working rules): before a session or an agent
/// starts another agent, a builder or a heavy or background job, the hook reads this Mac's memory pressure and swap, and
/// stops the start when the Mac is near its limit, so many jobs at once do not fill the swap and restart the Mac. Its
/// log lines start with "memory". The person picks one of three modes in Settings, for this Mac and their macOS user:
/// - on (the default): stops a start at warning pressure with little free memory or much swap, and at critical pressure.
/// - critical: stops a start only at critical pressure, the level before macOS restarts the Mac.
/// - off: stops nothing ("memoryGuard" in KitDefaults' turned-off record, as before the modes).
/// Critical is kept apart in UserDefaults ("memoryGuardCritical"), so a Mac that had the switch off stays off.
/// The hook reads "memory_guard" in the state file (true, "critical" or false), which the app writes at launch and at
/// each change, since a running session keeps the hooks it started with.
enum MemoryGuard {
    enum Mode: String, CaseIterable { case on, critical, off }

    static let id = "memoryGuard"
    static let criticalKey = "memoryGuardCritical"

    static var mode: Mode {
        if KitDefaults.turnedOff(id) { return .off }
        return UserDefaults.standard.bool(forKey: criticalKey) ? .critical : .on
    }

    /// What the hook reads in the state file.
    static func hookValue(_ m: Mode) -> Any {
        switch m {
        case .on: return true
        case .critical: return "critical"
        case .off: return false
        }
    }

    static func tellHooks() {
        let v = hookValue(mode)
        let now = State.read()["memory_guard"]
        let same: Bool
        switch v {
        case let b as Bool: same = (now as? Bool) == b
        case let s as String: same = (now as? String) == s
        default: same = false
        }
        if !same { State.change { $0["memory_guard"] = v } }
    }

    static func set(_ m: Mode) {
        KitDefaults.chose(id, on: m != .off)
        UserDefaults.standard.set(m == .critical, forKey: criticalKey)
        tellHooks()
    }
}
