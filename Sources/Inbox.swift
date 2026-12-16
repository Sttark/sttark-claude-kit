import Foundation

/// The session inbox: every recent session in one group, from the shared state the hooks and the app write.
/// The window's Sessions page and the menu's glance both read it, so they always agree.
///
/// Each session shows once, in the first group that fits: held at the usage limit, needs you, Claude working,
/// waiting on someone else (a wait handed to the Kit), then idle. The sessions that run only on this Mac (Terminal,
/// or "This computer" in the desktop app, with no Remote Control) show before idle, since each one can move to
/// Remote Control.
///
/// The list shows blocks, not single sessions: a lead with its builders is one block, in the group of its most urgent
/// session (blocks()). The window, its search and the menu all show the same blocks.
enum Inbox {
    enum Group: String, CaseIterable {
        case needs, working, waits, held, local, idle

        var title: String {
            switch self {
            case .needs: return "Needs you"
            case .working: return "Claude working"
            case .waits: return "Waiting on someone else"
            case .held: return "Held at usage limit"
            case .idle: return "Idle"
            case .local: return "On this Mac only"
            }
        }

        /// The SF Symbol the window and the menu show for the group.
        var symbol: String {
            switch self {
            case .needs: return "bell"
            case .working: return "waveform.path.ecg"
            case .waits: return "hourglass"
            case .held: return "pause.circle"
            case .idle: return "moon.zzz"
            case .local: return "desktopcomputer"
            }
        }

        /// The time column's heading.
        var column: String {
            switch self {
            case .needs: return "Waiting for"
            case .working: return "Working for"
            case .waits: return "Deadline"
            case .held: return "Goes on"
            case .idle, .local: return "Last active"
            }
        }

        /// Its place on the page.
        var order: Int { Group.allCases.firstIndex(of: self)! }

        /// How urgent a session in this group is in its block, 0 first: a block shows in the group of its most urgent
        /// session. This is not the order of the groups on the page.
        var urgency: Int {
            switch self {
            case .needs: return 0
            case .working: return 1
            case .held: return 2
            case .waits: return 3
            case .local: return 4
            case .idle: return 5
            }
        }
    }

    struct Row: Identifiable {
        /// The session's Remote Control id when it has one, so a row keeps its place when it moves to another group.
        let id: String
        let group: Group
        let title: String
        let sub: String
        /// A part of `sub` drawn in ink (who or what it waits on).
        var subStrong = ""
        let time: String
        /// What the time column counts from (needs you, working, idle, on this Mac only) or to (a wait's deadline, a
        /// hold's end). The phone gets this time, not the words (Phone.swift).
        var timeAt: Date? = nil
        /// The time is late: waited past the notice, or past a deadline.
        var late = false
        var session: Session? = nil
        /// The first wait (by deadline) and every wait of the session: a session that waits on several things is one row.
        /// A session in a more urgent group keeps its waits here too.
        var wait: Waits.Wait? = nil
        var waits: [Waits.Wait] = []
        /// `subStrong` is a warning (a check that fails).
        var subWarn = false
        var hold: Limit.Waiting? = nil
        /// A session that runs only on this Mac (On this Mac only).
        var local: LocalSessions.Item? = nil
        /// What a session runs in the background after its turn ended (Claude working, with no turn).
        var background: Background? = nil
        /// The latest progress check-in of its work (Claude working only): what got done and what is next.
        var checkin: Checkins.Note? = nil
        /// Messages kept in the Kit app for this session (Kept), newest first: the last 7 days.
        var kept: [Kept.Message] = []
        /// The agents the session started (Agents), running first: the page folds them into one line under the row.
        var agents: [Agents.Item] = []
        /// The sessions above a builder (Lead.leads), its own lead first; none for every other session.
        var leads: [Lead.Ref] = []
        /// A builder's work, without its lead's name (Lead.work): its name on its line under its lead.
        var work = ""
        /// What a builder has from its lead when it has no setting of its own (Lead); nil for every other session.
        var lead: Lead.Gives? = nil
        /// How many open builders have this session's settings too.
        var followers = Lead.Followers()
        /// When the person replied themselves where the row's item is about: an idle row's newest message (it is
        /// handled now), or a wait's thread (it still waits for the other person). The row says "You replied <time>"
        /// first, so it does not read as an open item.
        var replied: Date? = nil
        /// A session that waits on someone else and is archived: the Claude app's list (fresh) does not show it.
        /// Its panel offers Unarchive, which sends it nothing.
        var archived = false
        /// The time with what it is, for the menu: "waiting 15 min", "continues Sat 2:00 AM", "deadline Mon 9:00 AM".
        var timeLabel: String {
            guard !time.isEmpty else { return "" }
            let now = time == "just now"
            switch group {
            case .needs: return now ? "waiting just now" : "waiting \(time)"
            case .working: return now ? "started just now" : "working \(time)"
            case .waits: return "deadline \(time)"
            case .held: return "continues \(time)"
            case .idle, .local: return now ? "active just now" : "active \(time) ago"
            }
        }
        /// The time with what it is, as a lead or a builder shows it: timeLabel, but "idle 2 hr".
        var timeWords: String { time.isEmpty ? "" : group == .idle || group == .local ? "idle \(time)" : timeLabel }
        /// What its time says in a block of the group `g`: the time only, while the column's heading is true for it; else
        /// the time with what it is, such as "idle 2 hr" for an idle lead under Claude working.
        func time(in g: Group) -> String { group == g ? time : timeWords }
        /// The agents that run now: "3 agents"; empty with none.
        var agentsWords: String {
            let n = agents.lazy.filter(\.running).count
            return n == 0 ? "" : n == 1 ? "1 agent" : "\(n) agents"
        }
        /// What a builder says beside its state: the start of its latest check-in, why it needs the person, or what it holds
        /// or waits for. Empty when there is nothing to say but that it works or is idle.
        var says: String {
            // a wait whose check fails never fails silently: first on the line of a session that does more than wait
            group != .waits && subWarn ? [subStrong.prefix(1).uppercased() + subStrong.dropFirst(), doing].filter { !$0.isEmpty }.joined(separator: " · ") : doing
        }
        private var doing: String {
            if let n = checkin { return n.text }
            switch group {
            case .needs, .held: return sub
            case .waits: return [sub, subStrong].filter { !$0.isEmpty }.joined(separator: " · ")
            case .working:
                // its count of agents has its own place on the line
                guard let b = background else { return "" }
                return b.agents == 0 ? b.words : b.what
            case .idle, .local:
                let more = session.map { sub == Inbox.effortWords($0) } == true ? "" : sub
                return [replied.map(Kept.youReplied) ?? "", more].filter { !$0.isEmpty }.joined(separator: " · ")
            }
        }
        /// The words and the time of a builder's line in a block of the group `g`. `short`, for a narrow list: the time
        /// alone and the reason alone, since the line's mark shows the state too.
        func line(in g: Group, short: Bool) -> (words: String, time: String) {
            let t = short ? time : self.time(in: g)
            if short, group == .needs, let why = session?.why.nilIfEmpty { return (why.prefix(1).uppercased() + why.dropFirst(), t) }
            // the state in a word, when neither the words nor the time say it
            let state = t != time ? "" : group == .working ? "Working" : group == .idle ? "Idle" : ""
            return (says.nilIfEmpty ?? state, t)
        }
        /// The link that opens the session in the Claude app.
        var url: String { session?.url.nilIfEmpty ?? wait?.sessionURL.nilIfEmpty ?? "" }
        /// The folder the session works in, a full path, when the Kit knows it: from its saved conversation, its wait,
        /// or (On this Mac only) the list of local sessions. Empty when not known.
        var folder: String {
            session?.folder.nilIfEmpty ?? local?.cwd.nilIfEmpty ?? waits.lazy.map(\.folder).first { !$0.isEmpty } ?? ""
        }
        /// The same, with the home folder as "~".
        var folderShort: String { Search.home(folder) }
        var target: Limit.Target? {
            if let s = session { return Limit.Target(sid: s.sid, cse: s.id, title: s.title) }
            if let h = hold { return h.target }
            if let w = wait, !w.cse.isEmpty { return Limit.Target(sid: "", cse: w.cse, title: w.title) }
            return nil
        }
    }

    /// One place on the list: a lead with its builders, or a session with no lead and no builder there.
    struct Block: Identifiable {
        let lead: Row
        /// Every builder under it, also a builder of a builder, in one level: the most urgent first, then in the order
        /// of their group.
        let builders: [Row]
        /// The group that the block shows in: the one of its most urgent session.
        let group: Group
        var id: String { lead.id }
        var rows: [Row] { [lead] + builders }
        /// The builders with a line of their own: each one that needs the person, works, holds or waits.
        var shown: [Row] { builders.filter { $0.group != .idle } }
        /// The builders that fold into one line.
        var idle: [Row] { builders.filter { $0.group == .idle } }
        /// "3 idle builders".
        var idleWords: String { idle.count == 1 ? "1 idle builder" : "\(idle.count) idle builders" }
    }

    /// The blocks that the sessions make, each session in exactly one. A builder goes under the highest lead above it that
    /// is among `rows`; with none there, it is a block of its own. A block takes the place in its group that its most
    /// urgent session has in `rows`, so the blocks keep the order of the rows.
    static func blocks(_ rows: [Row]) -> [Block] {
        var at: [String: Int] = [:]
        for (i, r) in rows.enumerated() {
            for id in [r.id, r.target?.cse ?? ""] where !id.isEmpty && at[id] == nil { at[id] = i }
        }
        func up(_ i: Int) -> Int? { rows[i].leads.lazy.reversed().compactMap { at[$0.id] }.first { $0 != i } }
        /// The row that heads the block of row `i`. Records that lead in a loop: the first of the loop, for each of them.
        func head(_ i: Int) -> Int {
            var path = [i]
            while let n = up(path[path.count - 1]) {
                if let k = path.firstIndex(of: n) { return path[k...].min()! }
                path.append(n)
            }
            return path[path.count - 1]
        }
        var members: [Int: [Int]] = [:]
        for i in rows.indices { members[head(i), default: []].append(i) }
        // the place of a block is the place of its most urgent row
        let urgent = members.mapValues { $0.min { (rows[$0].group.urgency, $0) < (rows[$1].group.urgency, $1) }! }
        return urgent.sorted { (rows[$0.value].group.order, $0.value) < (rows[$1.value].group.order, $1.value) }.map { h, first in
            let builders = members[h]!.filter { $0 != h }.sorted { (rows[$0].group.urgency, $0) < (rows[$1].group.urgency, $1) }
            return Block(lead: rows[h], builders: builders.map { rows[$0] }, group: rows[first].group)
        }
    }

    /// The count in a group's heading: the blocks that show in it; under Needs you, each session that needs the person.
    static func count(_ g: Group, in blocks: [Block]) -> Int {
        g == .needs ? blocks.reduce(0) { $0 + $1.rows.lazy.filter { $0.group == .needs }.count } : blocks.lazy.filter { $0.group == g }.count
    }

    /// How many sessions are in each state: "1 needs you · 3 working · 2 idle".
    static func states(_ rows: [Row]) -> String {
        Group.allCases.sorted { $0.urgency < $1.urgency }.compactMap { g -> String? in
            let n = rows.lazy.filter { $0.group == g }.count
            guard n > 0 else { return nil }
            switch g {
            case .needs: return "\(n) need\(n == 1 ? "s" : "") you"
            case .working: return "\(n) working"
            case .held: return "\(n) held"
            case .waits: return "\(n) waiting"
            case .idle, .local: return "\(n) idle"
            }
        }.joined(separator: " · ")
    }

    struct Snapshot {
        /// Every session, each with its own state. The list shows them as `blocks`.
        var rows: [Row] = []
        var reach = Reach.Settings(ways: [], email: "", phone: "", chat: "")
        var creditsAll = false
        var paused = false
        /// Levels Claude can pick in Settings: the range of each session with no range of its own.
        var effortRange: (min: String, max: String) = ("low", "max")
        /// The sessions whose alerts the person turned on, by Remote Control id (Alerts); every other session's are off.
        var alertsOn: Set<String> = []
        func rows(_ g: Group) -> [Row] { rows.filter { $0.group == g } }
        /// A row's alerts: on or off, or nil for a row with no Remote Control id, which has no switch.
        func alerts(_ r: Row) -> Bool? {
            guard let c = r.target?.cse, c.hasPrefix("cse_") || c.hasPrefix("session_") else { return nil }
            return alertsOn.contains(Alerts.cse(c))
        }
        func count(_ g: Group) -> Int { rows.lazy.filter { $0.group == g }.count }
        /// The list: the page's groups in their order, with the blocks in each.
        var blocks: [Block] { Inbox.blocks(rows) }
        /// Every builder under a lead, also a builder of its builder, in the order of its block.
        func builders(of r: Row) -> [Row] {
            let ids = [r.id, r.target?.cse ?? ""]
            guard rows.contains(where: { $0.leads.contains { ids.contains($0.id) } }) else { return [] }
            return blocks.first { $0.rows.contains { $0.id == r.id } }?.builders.filter { $0.id != r.id && $0.leads.contains { ids.contains($0.id) } } ?? []
        }

        /// The page's status line: "3 need you · 2 held, the first goes on at 4:40 PM", with the counts of the group headings.
        var summary: String {
            var parts: [String] = []
            let blocks = blocks
            let n = Inbox.count(.needs, in: blocks), w = Inbox.count(.working, in: blocks), o = Inbox.count(.waits, in: blocks)
            let h = blocks.filter { $0.group == .held }
            if n > 0 { parts.append("\(n) need\(n == 1 ? "s" : "") you") }
            if w > 0 { parts.append("\(w) working") }
            if o > 0 { parts.append("\(o) wait\(o == 1 ? "s" : "") on someone else") }
            if !h.isEmpty {
                let next = h.flatMap(\.rows).compactMap { $0.hold?.until }.min()
                parts.append("\(h.count) held" + (next.map { ", the first goes on at \(Limit.clock($0))" } ?? ""))
            }
            return parts.isEmpty ? "Nothing needs you" : parts.joined(separator: " · ")
        }
    }

    /// Reads the state once. `hours`: how far back an idle session still shows.
    static func snapshot(hours: Double = 12) -> Snapshot {
        let state = State.read()
        var snap = Snapshot()
        snap.reach = Reach.settings(state)
        snap.creditsAll = state["limit_credits_all"] as? Bool ?? false
        snap.paused = state["paused"] as? Bool ?? false
        snap.effortRange = State.effortRange(state["effort_range"]) ?? ("low", "max")
        snap.alertsOn = Alerts.turnedOn(state)
        let raw = state["sessions"] as? [String: [String: Any]] ?? [:]
        let sessions = State.sessions(hours: 24)
        let kept = Dictionary(grouping: Kept.all(), by: \.cse)
        var used = Set<String>()
        func session(cse: String, sid: String) -> Session? {
            sessions.first { (!cse.isEmpty && $0.id == cse) || (!sid.isEmpty && $0.sid == sid) }
        }

        // The sessions the Claude app lists (not archived, not runs of a scheduled task), read every 10 seconds while
        // the window or the menu is open and every minute otherwise (Sync.swift). Only those show as needs you, working or idle; without a fresh list, the Kit's own sessions do.
        let iso = ISO8601DateFormatter()
        iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        let list = state["app_list"] as? [String: Any]
        let fresh = Limit.num(list?["at"]).map { Date().timeIntervalSince1970 - $0 < 15 * 60 } ?? false
        let listed = fresh ? (list?["sessions"] as? [[String: Any]] ?? []) : []
        let listedIds: Set<String>? = fresh ? Set(listed.compactMap { $0["id"] as? String }) : nil
        func inApp(_ id: String) -> Bool { listedIds?.contains(id) ?? true }
        // sessions the app lists that the Kit has no record of yet (older ones, or ones its hooks never ran in)
        var extra: [Session] = []
        var bucket: [String: String] = [:]
        for x in listed {
            guard let id = x["id"] as? String else { continue }
            bucket[id] = x["bucket"] as? String ?? ""
            guard !sessions.contains(where: { $0.id == id }) else { continue }
            let last = (x["last"] as? String).flatMap { iso.date(from: $0) ?? ISO8601DateFormatter().date(from: $0) } ?? .distantPast
            var e = Session(id: id, title: (x["title"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "Session " + id.suffix(6),
                            level: x["level"] as? String ?? "", reason: "", manual: false, at: last)
            e.url = "https://claude.ai/code/session_" + id.dropFirst(4)
            if bucket[id] == "blocked" { e.needsYou = true; e.why = "waiting on your answer or permission"; e.waitingSince = last }
            extra.append(e)
        }

        // held at the usage limit
        for h in Limit.waiting {
            let s = session(cse: h.cse, sid: h.sid)
            if let s { used.insert(s.id) }
            let agents = h.agents == 0 ? "" : h.agents == 1 ? " · 1 of its agents holds too" : " · \(h.agents) of its agents hold too"
            let sub = h.hold ? "Hold \(h.at)%" + agents
                : (snap.creditsAll ? "Goes on with usage credits" : "Waits at the \(h.limit) limit") + agents
            var r = Row(id: s?.id ?? "hold:" + h.sid, group: .held, title: s?.title ?? h.title, sub: sub, time: Limit.clock(h.until))
            r.timeAt = h.until
            r.session = s
            r.hold = h
            snap.rows.append(r)
        }

        // needs you, oldest first: only where the person must act (a question, a decision, a permission). A
        // finished reply that needs nothing, read or not, is idle; it shows "Finished; reply not opened" there.
        var unread: [String: Date] = [:]
        for s in Waiting.sessions + extra.filter(\.needsYou) where !used.contains(s.id) && inApp(s.id) {
            guard s.needsYou else { unread[s.id] = s.waitingSince; continue }
            used.insert(s.id)
            let w = s.waitingSince!
            var r = Row(id: s.id, group: .needs, title: s.title, sub: "Needs you" + (s.why.isEmpty ? "" : ": " + s.why),
                        time: Waiting.ago(w))
            r.timeAt = w
            r.late = -w.timeIntervalSinceNow >= Waiting.after
            r.session = s
            snap.rows.append(r)
        }

        // Claude working, the longest first: in a turn, or with agents or background commands still running after it
        // in a turn: the app's list when it is newer than the minute's check of the session, else that check
        let listAt = Limit.num(list?["at"]) ?? 0
        func inTurn(_ s: Session) -> Bool {
            let app = raw[s.id]?["app"] as? [String: Any]
            if let b = bucket[s.id], listAt > Limit.num(app?["checked"]) ?? 0 { return b == "working" }
            return app?["working"] as? Bool == true || bucket[s.id] == "working"
        }
        let notes = Checkins.latest(state)
        let working = (sessions + extra).filter { !used.contains($0.id) && inApp($0.id) && (inTurn($0) || background(raw[$0.id]) != nil) }
        func turnAt(_ s: Session) -> Date? { Limit.num(raw[s.id]?["turn_at"]).map { Date(timeIntervalSince1970: $0) } }
        func since(_ s: Session) -> Date? { inTurn(s) ? turnAt(s) : background(raw[s.id])?.since }
        for s in working.sorted(by: { (since($0) ?? $0.at, $0.title, $0.id) < (since($1) ?? $1.at, $1.title, $1.id) }) {
            used.insert(s.id)
            let bg = inTurn(s) ? nil : background(raw[s.id])
            var r = Row(id: s.id, group: .working, title: s.title, sub: bg.map(\.words) ?? effortWords(s),
                        time: since(s).map(Waiting.ago) ?? "")
            r.timeAt = since(s)
            r.session = s
            r.background = bg
            r.checkin = notes[s.id]
            snap.rows.append(r)
        }

        // waits handed to the Kit, one row per session, by its first wait in Waits.before's order. A session that needs
        // you, works or holds keeps its one row above, with its waits on it
        var bySession: [String: [Waits.Wait]] = [:], order: [String] = []
        for w in Waits.list(state) {
            let key = w.cse.isEmpty ? "wait:" + w.id : w.cse
            if bySession[key] == nil { order.append(key) }
            bySession[key, default: []].append(w)
        }
        for key in order {
            let ws = bySession[key]!, w = ws[0]
            if !w.cse.isEmpty { used.insert(w.cse) }
            let there = w.cse.isEmpty ? nil : snap.rows.firstIndex { $0.target?.cse == w.cse }
            var r = there.map { snap.rows[$0] } ?? Row(id: key, group: .waits, title: w.title, sub: ws.count == 1 ? w.what : waitsWords(ws),
                                                       time: w.by.map(day) ?? "")
            if there == nil {
                if ws.count == 1, !w.from.isEmpty { r.subStrong = "from " + w.from }
                r.timeAt = w.by
                r.late = w.by.map { $0 < Date() } ?? false
                r.session = session(cse: w.cse, sid: "")
                r.replied = ws.compactMap(\.replied).max()
            }
            let failing = ws.filter { !$0.failing.isEmpty }.count
            if failing > 0 { r.subStrong = ws.count == 1 || failing == ws.count ? "check failing" : "\(failing) check\(failing == 1 ? "" : "s") failing"; r.subWarn = true }
            r.wait = w
            r.waits = ws
            r.archived = !w.cse.isEmpty && listedIds.map { !$0.contains(w.cse) } ?? false
            if let there { snap.rows[there] = r } else { snap.rows.append(r) }
        }

        // the rest: every other session the app lists (or, without the list, the last `hours`), newest first
        let cutoff = Date().addingTimeInterval(-hours * 3600)
        let rest = (sessions + extra).filter { !used.contains($0.id) && inApp($0.id)
            && (listedIds != nil || $0.at > cutoff || unread[$0.id] != nil) }
        for s in rest.sorted(by: { (unread[$0.id] ?? $0.at, $1.title, $1.id) > (unread[$1.id] ?? $1.at, $0.title, $0.id) }) {
            // a message kept in the Kit in the last day says the most: it is what the session had to tell you
            let message = kept[s.id]?.first { -$0.at.timeIntervalSinceNow < Kept.recent }
            let sub = message.map { "Message: " + $0.subject } ?? (unread[s.id] != nil ? "Finished; reply not opened" : effortWords(s))
            var r = Row(id: s.id, group: .idle, title: s.title, sub: sub, time: Waiting.ago(unread[s.id] ?? s.at))
            r.timeAt = unread[s.id] ?? s.at
            r.session = s
            r.replied = message?.replied   // the person answered it themselves: the row says so first
            snap.rows.append(r)
        }

        // on this Mac only: started in Terminal or the desktop app without Remote Control; they can move to it
        for x in LocalSessions.items {
            let now = x.pending ? "Moves to Remote Control when its reply ends"
                : x.busy ? "Open in \(x.whereWords), Claude working" : x.pid != nil ? "Open in \(x.whereWords)" : "In \(x.whereWords)"
            var r = Row(id: "local:" + x.id, group: .local, title: x.title, sub: now, time: Waiting.ago(x.last))
            r.timeAt = x.last
            r.local = x
            snap.rows.append(r)
        }
        let hasBuilders = !Limit.dicts(state["builders"]).isEmpty
        for i in snap.rows.indices {
            guard let t = snap.rows[i].target else { continue }
            if !t.cse.isEmpty { snap.rows[i].kept = kept[t.cse] ?? [] }
            if hasBuilders {
                snap.rows[i].lead = Lead.gives(t, in: state)
                snap.rows[i].followers = Lead.followers(t.cse, in: state)
                snap.rows[i].leads = Lead.leads(t, in: state)
                if !snap.rows[i].leads.isEmpty { snap.rows[i].work = Lead.work(t, in: state) }
            }
        }
        // each session's agents: one with no end still runs while the session works or holds at the limit, or worked
        // in the last 30 min; else its end was lost, and it shows as finished
        for i in snap.rows.indices {
            guard let s = snap.rows[i].session, let x = raw[s.id] else { continue }
            let r = snap.rows[i]
            let app = x["app"] as? [String: Any]
            let busy = r.group == .working || r.group == .held || (background(x)?.agents ?? 0) > 0
            var last = s.at
            for t in [Limit.num(x["turn_at"]), Limit.num(x["at"])].compactMap({ $0 }) { last = max(last, Date(timeIntervalSince1970: t)) }
            for v in [app?["last_event_at"], (fresh ? listed.first { $0["id"] as? String == s.id }?["last"] : nil)] {
                if let t = v as? String, let d = iso.date(from: t) ?? ISO8601DateFormatter().date(from: t) { last = max(last, d) }
            }
            snap.rows[i].agents = Agents.read(x, busy: busy, lastActive: last)
        }
        return snap
    }

    /// Agents (any kind) and background commands a session still runs after its turn, as the hook's minute check
    /// last found them (effort-hook.py background()). Dropped when that check is more than 3 minutes old.
    struct Background {
        let agents: Int
        let bash: Int
        /// The newest one's description.
        let what: String
        /// When the oldest one started.
        let since: Date

        /// "2 agents working · Fix the map", "1 background command · Watch CI".
        var words: String {
            let a = agents == 1 ? "1 agent" : "\(agents) agents", b = bash == 1 ? "1 background command" : "\(bash) background commands"
            let head = agents > 0 && bash > 0 ? "\(a) and \(b) working" : agents > 0 ? "\(a) working" : b
            return head + (what.isEmpty ? "" : " · " + what)
        }
    }

    static func background(_ x: [String: Any]?) -> Background? {
        guard let app = x?["app"] as? [String: Any], let b = app["background"] as? [String: Any],
              let checked = Limit.num(app["checked"]), Date().timeIntervalSince1970 - checked < 180 else { return nil }
        let agents = Int(Limit.num(b["agents"]) ?? 0), bash = Int(Limit.num(b["bash"]) ?? 0)
        guard agents + bash > 0 else { return nil }
        return Background(agents: agents, bash: bash, what: b["what"] as? String ?? "",
                          since: Date(timeIntervalSince1970: Limit.num(b["since"]) ?? checked))
    }

    /// "2 email replies", "2 pull requests", or "3 waits" when they are of more than one kind.
    static func waitsWords(_ ws: [Waits.Wait]) -> String {
        let n = ws.count
        let kinds = Set(ws.map(\.kind))
        guard kinds.count == 1 else { return "\(n) waits" }
        switch ws[0].kind {
        case "email-reply": return "\(n) email replies"
        case "pr": return "\(n) pull requests"
        case "at": return "\(n) set times"
        default: return "\(n) checks"
        }
    }

    /// "Auto · design question on a full app window", or "Manual: you set the effort".
    static func effortWords(_ s: Session) -> String {
        s.manual ? "Manual: you set the effort" : "Auto" + (s.reason.isEmpty ? "" : " · " + s.reason)
    }

    /// "4:40 PM" today, "Mon 9:00 AM" within a week, else "Apr 20".
    static func day(_ d: Date) -> String {
        let f = DateFormatter()
        let days = d.timeIntervalSinceNow / 86400
        f.dateFormat = Calendar.current.isDateInToday(d) ? "h:mm a" : (days > -1 && days < 6) ? "EEE h:mm a" : "MMM d"
        return f.string(from: d)
    }

    /// "Mon Nov 16, 9:00 AM · in 3 days".
    static func longDay(_ d: Date) -> String {
        let f = DateFormatter()
        f.dateFormat = "EEE MMM d, h:mm a"
        return f.string(from: d) + " · " + relative(d)
    }

    /// "in 3 days", "in 2 hr", "in 12 min", "5 min ago", with no-break spaces so a line never ends inside one.
    static func relative(_ d: Date) -> String {
        let s = d.timeIntervalSinceNow
        let a = abs(s)
        let t = a < 3600 ? "\(max(1, Int(a / 60)))\u{00a0}min" : a < 86400 ? "\(Int(a / 3600))\u{00a0}hr"
            : "\(Int((a / 86400).rounded()))\u{00a0}day\(Int((a / 86400).rounded()) == 1 ? "" : "s")"
        return s >= 0 ? "in\u{00a0}" + t : t + "\u{00a0}ago"
    }

    /// "10 min", "2 hr".
    static func every(_ secs: Double) -> String {
        secs >= 3600 ? "\(Int(secs / 3600)) hr" : "\(Int(max(1, secs / 60))) min"
    }

    /// How the Kit checks a wait, as wait.py does it.
    static func checks(_ w: Waits.Wait) -> String {
        let age = -(w.setAt ?? Date()).timeIntervalSinceNow
        let modelGap = max(w.every > 0 ? w.every : 600, age < 3 * 3600 ? 0 : age < 86400 ? 1800 : 3600)
        switch w.kind {
        case "pr": return "The pull request on GitHub, every 5 min"
        case "at": return "The clock"
        case "email-reply":
            let box = w.mailbox.isEmpty ? "Your email" : w.mailbox
            let only = !w.query.isEmpty ? ", for mail that matches its search" : w.from.isEmpty ? "" : ", for mail from \(w.from)"
            if w.via == "mail" { return box + only + ", read directly, every \(every(max(w.every, 300)))" }
            if !w.mailbox.isEmpty { return box + only + ", once this Mac signs in to it" }
            return box + only + ", every \(every(modelGap)), 7 AM to 9 PM"
        case "check-prompt": return "A short Haiku check, every \(every(modelGap)), 7 AM to 9 PM"
        case "check-script": return "The session's own check script, every \(every(w.every > 0 ? w.every : 600))"
        default: return "Every minute"
        }
    }
}

extension String {
    var nilIfEmpty: String? { isEmpty ? nil : self }
}
