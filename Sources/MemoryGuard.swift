import Foundation

/// Memory guard (Resources/hooks/skill-trigger-hook.py, with the Sttark working rules): before a session or an agent
/// starts another agent or a heavy or background job, the hook reads this Mac's memory pressure and swap, and stops the
/// start when the Mac is near its limit, so many jobs at once do not fill the swap and restart the Mac. Its log lines
/// start with "memory". On unless the person turns it off in Settings ("memoryGuard" in KitDefaults' turned-off record).
/// The hook reads "memory_guard" in the state file, which the app writes at launch and at each change, since a running
/// session keeps the hooks it started with.
enum MemoryGuard {
    static let id = "memoryGuard"
    static var on: Bool { !KitDefaults.turnedOff(id) }

    static func tellHooks() {
        let v = on
        if State.read()["memory_guard"] as? Bool != v { State.change { $0["memory_guard"] = v } }
    }

    static func set(_ on: Bool) {
        KitDefaults.chose(id, on: on)
        tellHooks()
    }
}
