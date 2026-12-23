import AppKit
import SwiftUI

/// The Kit's window: Sessions (the session inbox and one session's settings), Archived (the archived sessions this
/// Mac can bring back), Usage (each session's share of your use in a period), Settings (every one-time setting),
/// What's new and Events. It opens only when the person picks Open Sttark Claude Kit or a session in the menu, and only
/// then does the app come to the front: nothing here opens, activates or takes the keyboard by itself.
/// Colors are the brand tokens for light and dark, so the window follows the system look as it changes.
final class KitWindow: NSObject, NSWindowDelegate {
    static let shared = KitWindow()
    let model = KitModel()
    private(set) var window: NSWindow?
    private var timer: Timer?
    private var observer: NSObjectProtocol?

    /// The person is using the window now: it is the key window of the active app. An update waits for that.
    var inUse: Bool { NSApp.isActive && window?.isKeyWindow == true }

    /// Only from a click in the menu.
    /// `sheet`: with the What's new sheet on top.
    func show(_ page: KitModel.Page = .sessions, select: String? = nil, sheet: Bool = false, controller: Controller) {
        model.controller = controller
        model.go(page)   // a search left typed would hide the page asked for
        if let select { model.selected = select }
        model.reload()
        model.reloadFacts()
        let w = window ?? make()
        // While the window is open the Kit is a regular app: in the Dock and Command-Tab, with its menus. Only here,
        // after the person's click; it goes back to the menu bar only when the window closes.
        NSApp.setActivationPolicy(.regular)
        NSApp.activate(ignoringOtherApps: true)
        w.makeKeyAndOrderFront(nil)
        if page == .news { model.markNewsSeen() }
        if page == .events { model.readEvents() }
        if page == .archived { Archived.refresh(olderThan: 30) }
        if page == .usage { model.refreshUsage() }
        if sheet { model.openSheet() }
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 3, repeats: true) { [weak self] _ in self?.tick() }
        if observer == nil {
            // a change on disk shows at once; the 3-second tick stays as a fallback
            observer = NotificationCenter.default.addObserver(forName: .kitStateChanged, object: nil, queue: .main) { [weak self] _ in
                guard let self, let w = self.window, w.isVisible else { return }
                self.model.reload()
                if self.model.page == .events { self.model.readEvents() }
            }
        }
        Sync.readList(minGap: 3)
        note("window: opened at \(page.rawValue)" + (select.map { " (\($0.prefix(12)))" } ?? ""))
    }

    private func make() -> NSWindow {
        let w = KitNSWindow(contentRect: NSRect(x: 0, y: 0, width: 1180, height: 760),
                         styleMask: [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView],
                         backing: .buffered, defer: false)
        w.title = "Sttark Claude Kit"
        w.titleVisibility = .hidden
        w.titlebarAppearsTransparent = true
        w.isReleasedWhenClosed = false
        w.isRestorable = false   // an update's restart never brings it back by itself
        w.minSize = NSSize(width: 960, height: 600)
        w.contentView = NSHostingView(rootView: KitRoot(model: model))
        w.setFrameAutosaveName("SttarkClaudeKitWindow")
        if !w.setFrameUsingName("SttarkClaudeKitWindow") { w.center() }
        w.delegate = self
        window = w
        return w
    }

    /// Every 3 seconds while it shows: the sessions; the settings every 30 seconds, as they run commands.
    private var ticks = 0
    private func tick() {
        guard let w = window, w.isVisible else { return }
        model.reload()
        ticks += 1
        if model.page == .settings && ticks % 10 == 0 { model.reloadFacts() }
        if model.page == .events { model.readEvents() }
        if model.page == .usage && ticks % 20 == 0 { model.refreshUsage() }   // each minute: what the records gained
    }

    @objc func zoomIn() { model.zoom(by: 1) }
    @objc func zoomOut() { model.zoom(by: -1) }
    @objc func actualSize() { model.zoom(by: 0) }
    /// Edit > Search Sessions (Command-F): the top bar's search field takes the keyboard.
    @objc func find() { model.findTick += 1 }

    func windowWillClose(_ notification: Notification) {
        timer?.invalidate()
        timer = nil
        DispatchQueue.main.async { NSApp.setActivationPolicy(.accessory) }
    }

    /// The window is an accessory app's, with no menu bar of its own; these give it the usual keys
    /// (Copy and Paste in the search field, Command-W to close).
    static func installMainMenu() {
        let main = NSMenu()
        let appItem = NSMenuItem()
        let app = NSMenu()
        app.addItem(withTitle: "Close Window", action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        app.addItem(.separator())
        app.addItem(withTitle: "Quit Sttark Claude Kit", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = app
        main.addItem(appItem)
        let editItem = NSMenuItem()
        let edit = NSMenu(title: "Edit")
        edit.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        edit.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        edit.addItem(.separator())
        edit.addItem(withTitle: "Search Sessions", action: #selector(KitWindow.find), keyEquivalent: "f").target = KitWindow.shared
        editItem.submenu = edit
        main.addItem(editItem)
        let viewItem = NSMenuItem()
        let view = NSMenu(title: "View")
        for (title, key, sel) in [("Actual Size", "0", #selector(KitWindow.actualSize)), ("Zoom In", "=", #selector(KitWindow.zoomIn)),
                                  ("Zoom Out", "-", #selector(KitWindow.zoomOut))] {
            let i = view.addItem(withTitle: title, action: sel, keyEquivalent: key)
            i.target = KitWindow.shared
        }
        viewItem.submenu = view
        main.addItem(viewItem)
        NSApp.mainMenu = main
    }
}

/// Command-plus, Command-equals, Command-minus and Command-zero zoom the window, as in the Claude app, whether or
/// not the View menu gets the keys first. Escape clears the top bar's search, wherever the keyboard is in the window.
final class KitNSWindow: NSWindow {
    override func performKeyEquivalent(with e: NSEvent) -> Bool {
        let mods = e.modifierFlags.intersection([.command, .option, .control])
        if KitNSWindow.clearsSearch(e, KitWindow.shared.model) { return true }
        if mods == .command, let c = e.charactersIgnoringModifiers {
            switch c {
            case "=", "+": KitWindow.shared.model.zoom(by: 1); return true
            case "-", "_": KitWindow.shared.model.zoom(by: -1); return true
            case "0": KitWindow.shared.model.zoom(by: 0); return true
            default: break
            }
        }
        return super.performKeyEquivalent(with: e)
    }

    /// Escape, with no Command, Option or Control, while a search is typed: clears it, and the page shows again.
    static func clearsSearch(_ e: NSEvent, _ model: KitModel) -> Bool {
        guard e.type == .keyDown, e.keyCode == 53, e.modifierFlags.intersection([.command, .option, .control]).isEmpty,
              !model.search.isEmpty else { return false }
        model.clearSearch()
        return true
    }
}

/// What the window shows, read from the shared state. The settings run commands, so they're read off the main thread.
final class KitModel: ObservableObject {
    enum Page: String { case sessions, archived, usage, settings, news, events }
    @Published var page: Page = .sessions
    @Published var snap = Inbox.Snapshot()
    /// The selected session. One in the fold of idle builders opens that fold, so its line shows.
    @Published var selected: String? {
        didSet { if let f = fold(of: selected, in: snap.blocks) { folds.insert(f) } }
    }
    /// The top bar's search, on every page (Search): while words are typed, the window shows what it found, over the
    /// page it was on, which shows again when the search is cleared.
    @Published var search = ""
    /// The session picked among what the search found: a row's id, or "archived:" and an archived session's id.
    @Published var searchPick: String?
    /// Edit > Search Sessions (Command-F): the search field takes the keyboard.
    @Published var findTick = 0
    /// The search's texts, made again after each read of the state, and what the last words found.
    private var searchIndex: Search.Index?
    private var foundFor: (q: String, found: Search.Found)?
    @Published var facts = MenuFacts()
    @Published var factsRead = false
    @Published var usage = Usage()
    @Published var notes: [WhatsNew.Note] = []
    @Published var unseen = 0
    /// The What's new sheet, with the notes it shows.
    @Published var sheet: [WhatsNew.Note] = []
    /// A What's new picture shown bigger, over the page.
    @Published var big: WhatsNew.Note?
    @Published var zoom: CGFloat = K.zoom
    /// The Events page: what the Kit did, newest first, and its filters.
    @Published var events: [KitEvent] = []
    @Published var eventSearch = ""
    @Published var eventKind: KitEvent.Kind?
    @Published var eventSession: String?
    @Published var eventProblems = false
    @Published var eventRoutine = false
    @Published var openEvent: String?
    private var eventsStamp = ""
    private var eventsReading = false
    /// What the last Move to Remote Control said, over the session list: the moved row leaves its group at once.
    @Published var moveNote: (ok: Bool, words: String, at: Date)? = nil
    /// The session being moved now (its row id), and the one whose "close it there?" question shows.
    @Published var moving: String? = nil
    @Published var confirmMove: String? = nil
    /// The Archived page: the list, the selected session, the one being unarchived, and what the last Unarchive
    /// said (over the list, with its session's name, so Show it can open it on the Sessions page). The top bar's search
    /// finds archived sessions too.
    @Published var archived = Archived.List()
    @Published var archivedSelected: String?
    @Published var bringing: String? = nil
    @Published var backNote: (ok: Bool, words: String, at: Date, id: String, title: String)? = nil
    /// Kit on your phone, as PhoneLink last said: Settings draws the Phone box from it at once.
    @Published var phone = PhoneLink.Status()
    /// The Usage page: the scan's last result and which lead each builder in it is under, the period, the selected line
    /// (a block's lead or a builder), all or the top 15, the blocks whose builders are open, and whether a scan runs now.
    @Published var usageData = SessionUsage.Data() { didSet { usageTree = SessionUsage.tree(usageData, state: State.read()) } }
    private(set) var usageTree = SessionUsage.Tree()
    @Published var usagePeriod: SessionUsage.Period = .week
    @Published var usageSelected: String? {
        didSet { if let b = usageReport.blocks.first(where: { $0.builders.contains { $0.id == usageSelected } }) { usageFolds.insert(b.id) } }
    }
    @Published var usageFolds: Set<String> = []
    @Published var usageAll = false
    @Published var usageReading = false
    /// The ⓘ notes that are open, by key (InfoButton and InfoNote).
    @Published var openNotes: Set<String> = []
    /// The sessions (row ids) whose finished agents all show in the panel (Show all 8 finished).
    @Published var agentsOpen: Set<String> = []

    func toggleAgents(_ id: String) {
        if agentsOpen.contains(id) { agentsOpen.remove(id) } else { agentsOpen.insert(id) }
    }

    /// The folds that the person opened on the list: a session's agents, or a lead's idle builders. Each stays open until
    /// it is closed, also when the window closes or the Kit starts again.
    @Published var folds = Set(UserDefaults.standard.stringArray(forKey: KitModel.foldsKey) ?? []) {
        didSet { if folds != oldValue { UserDefaults.standard.set(folds.sorted(), forKey: KitModel.foldsKey) } }
    }
    static let foldsKey = "kitOpenFolds"
    static func agentsFold(_ id: String) -> String { "agents:" + id }
    static func idleFold(_ lead: String) -> String { "idle:" + lead }

    /// A click on a fold's line: it opens in place, or closes.
    func toggleFold(_ key: String) {
        if folds.contains(key) { folds.remove(key) } else { folds.insert(key) }
    }

    /// The fold that a session's line is in on the list, open or closed: its lead's idle builders. nil for every session
    /// that always shows.
    private func fold(of id: String?, in blocks: [Inbox.Block]) -> String? {
        guard let id, let b = blocks.first(where: { $0.idle.contains { $0.id == id } }) else { return nil }
        return KitModel.idleFold(b.id)
    }

    /// Whether the ⓘ note `key` is open, for an InfoButton and its InfoNote.
    func note(_ key: String) -> Binding<Bool> {
        Binding(get: { self.openNotes.contains(key) },
                set: { if $0 { self.openNotes.insert(key) } else { self.openNotes.remove(key) } })
    }
    weak var controller: Controller?
    /// A test draws the window from made-up facts and never runs a command.
    var fixedFacts: MenuFacts?

    func reload() {
        let was = fold(of: selected, in: snap.blocks)
        snap = Inbox.snapshot()
        let blocks = snap.blocks
        usage = Usage.read()
        notes = WhatsNew.shown
        unseen = WhatsNew.unseen.count
        if selected == nil || !snap.rows.contains(where: { $0.id == selected }) { selected = blocks.first?.id }
        // the selected builder just became idle: its line stays in view
        if was == nil, let f = fold(of: selected, in: blocks) { folds.insert(f) }
        // the folds of sessions that are gone; a read with no session at all says nothing about them
        if !snap.rows.isEmpty {
            let ids = Set(snap.rows.map(\.id)), kept = folds.filter { ids.contains(String($0.drop { $0 != ":" }.dropFirst())) }
            if kept != folds { folds = kept }
        }
        archived = Archived.read()
        if archivedSelected == nil || !archived.items.contains(where: { $0.id == archivedSelected }) { archivedSelected = archived.items.first?.id }
        searchIndex = nil
        foundFor = nil
    }

    /// The archived sessions, newest first.
    var archivedRows: [Archived.Item] { archived.items }

    // MARK: the search

    /// The words of the top bar's search; none when nothing (or only spaces) is typed.
    var searchWords: [String] { Search.words(search) }
    /// A search is typed: the window shows what it found, over the page it was on.
    var searching: Bool { !searchWords.isEmpty }

    /// What the search finds now: the Sessions page's groups, then the archived sessions.
    var found: Search.Found {
        if let f = foundFor, f.q == search { return f.found }
        let index = searchIndex ?? Search.Index(snap, archived.items)
        searchIndex = index
        let f = index.find(searchWords)
        foundFor = (search, f)
        return f
    }

    /// The session the search shows on the right: the one picked, while the search still finds it, else the first.
    enum Picked {
        case row(Inbox.Row), archived(Archived.Item)
        var key: String {
            switch self { case .row(let r): return r.id; case .archived(let x): return "archived:" + x.id }
        }
    }
    var picked: Picked? {
        let f = found
        if let p = searchPick {
            if let x = f.archived.first(where: { "archived:" + $0.id == p }) { return .archived(x) }
            if let r = f.rows.first(where: { $0.id == p }) { return .row(r) }
        }
        if let r = f.rows.first { return .row(r) }
        return f.archived.first.map { .archived($0) }
    }

    /// The search's ×, Escape, or the page's own name in the sidebar: the page shows again, with the session picked in
    /// the search selected on it when it lists that session.
    func clearSearch() {
        guard !search.isEmpty else { return }
        switch picked {
        case .row(let r)? where page == .sessions: selected = r.id
        case .archived(let x)? where page == .archived: archivedSelected = x.id
        default: break
        }
        search = ""
        searchPick = nil
    }

    /// Another page from the sidebar: the search is cleared, so the page shows.
    func go(_ p: Page) {
        search = ""
        searchPick = nil
        page = p
    }

    /// A session on the Sessions page, selected in its group (Show it, after Unarchive).
    func showOnSessions(_ id: String) {
        go(.sessions)
        selected = id
    }

    /// A session picked in a panel (a lead's builder, a builder's lead): its own panel shows. In a search that does not
    /// find it, the Sessions page shows it.
    func open(_ id: String) {
        if !searching { selected = id } else if found.rows.contains(where: { $0.id == id }) { searchPick = id } else { showOnSessions(id) }
    }

    /// The archived sessions by the day each was last active: "Today", "Yesterday", "Thursday, Nov 12".
    var archivedDays: [(day: String, items: [Archived.Item])] {
        var out: [(day: String, items: [Archived.Item])] = []
        let cal = Calendar.current, f = DateFormatter()
        f.dateFormat = "EEEE, MMM d"
        for x in archivedRows {
            let day = cal.isDateInToday(x.at) ? "Today" : cal.isDateInYesterday(x.at) ? "Yesterday" : f.string(from: x.at)
            if out.last?.day == day { out[out.count - 1].items.append(x) } else { out.append((day, [x])) }
        }
        return out
    }

    var archivedItem: Archived.Item? { archived.items.first { $0.id == archivedSelected } }

    /// The Usage page's period, added up, with each builder under its lead.
    var usageReport: SessionUsage.Report {
        let s = SessionUsage.span(usagePeriod)
        return SessionUsage.report(usageData, from: s.from, to: s.to, tree: usageTree)
    }

    /// The last scan's result at once, then a scan of what the records gained (at most every 30 seconds).
    func refreshUsage() {
        usageData = SessionUsage.read()
        pickUsage()
        usageReading = true
        SessionUsage.refresh(olderThan: 30) { [weak self] in
            guard let self else { return }
            self.usageReading = false
            self.usageData = SessionUsage.read()
            self.pickUsage()
        }
    }

    /// The selected line stays when it is in the new period, else the biggest block.
    func pickUsage() {
        let blocks = usageReport.blocks
        if usageSelected == nil || !blocks.contains(where: { $0.id == usageSelected || $0.builders.contains { $0.id == usageSelected } }) {
            usageSelected = blocks.first?.id
        }
    }

    func setUsagePeriod(_ p: SessionUsage.Period) {
        usagePeriod = p
        usageAll = false
        pickUsage()
    }

    /// Custom's two days, as dates for the pickers.
    var customFrom: Binding<Date> {
        Binding(get: { SessionUsage.date(SessionUsage.span(self.usagePeriod).from) ?? Date() },
                set: { d in self.setUsagePeriod(SessionUsage.Period(key: SessionUsage.day(d) + ".." + SessionUsage.span(self.usagePeriod).to) ?? .week) })
    }
    var customTo: Binding<Date> {
        Binding(get: { SessionUsage.date(SessionUsage.span(self.usagePeriod).to) ?? Date() },
                set: { d in self.setUsagePeriod(SessionUsage.Period(key: SessionUsage.span(self.usagePeriod).from + ".." + SessionUsage.day(d)) ?? .week) })
    }

    /// Unarchive: the session goes back to the Claude app's list, and the Sessions page, on the same link, with
    /// nothing sent to it. From the Archived page, or from an archived session that waits (its waits stay open).
    /// One that is not archived any more is in the list already, so that note is not a problem either.
    func bringBack(_ x: Archived.Item) { bringBack(id: x.id, title: x.title) }

    func bringBack(id: String, title: String) {
        bringing = id
        backNote = nil
        KitActions.unarchive(cse: id, origin: .window) { [weak self] r in
            guard let self else { return }
            self.bringing = nil
            self.backNote = (r.reason == .ok || r.reason == .gone, r.words, Date(), id, title)
            self.changed()
        }
    }

    /// The events, read off the main thread, and only when a log changed since the last read.
    func readEvents() {
        let files = [logURL, KitLogs.all[1].url]
        let stamp = files.map { u -> String in
            let v = try? u.resourceValues(forKeys: [.fileSizeKey, .contentModificationDateKey])
            return "\(v?.fileSize ?? 0)/\(v?.contentModificationDate?.timeIntervalSince1970 ?? 0)"
        }.joined(separator: ",")
        guard stamp != eventsStamp, !eventsReading else { return }
        eventsReading = true
        DispatchQueue.global(qos: .userInitiated).async {
            let ev = Events.read()
            DispatchQueue.main.async {
                self.events = ev
                self.eventsStamp = stamp
                self.eventsReading = false
            }
        }
    }

    var eventMatches: [KitEvent] {
        let words = eventSearch.lowercased().split(separator: " ").map(String.init)
        return events.filter { e in
            if !eventRoutine && e.routine && e.level == .info { return false }
            if eventProblems && e.level == .info { return false }
            if let k = eventKind, e.kind != k && !(k == .problem && e.level != .info) { return false }
            if let n = eventSession, e.name != n { return false }
            if !words.isEmpty {
                let hay = ([e.name ?? "", e.text, e.kind.title] + e.detail).joined(separator: " ").lowercased()
                if !words.allSatisfy({ hay.contains($0) }) { return false }
            }
            return true
        }
    }
    var shownEvents: [KitEvent] { Array(eventMatches.prefix(1500)) }
    var shownEventsCut: Bool { eventMatches.count > 1500 }
    /// The sessions in the events, the most recent first.
    var eventSessionNames: [String] {
        var seen = Set<String>(), out: [String] = []
        for e in events { if let n = e.name, !seen.contains(n) { seen.insert(n); out.append(n) } }
        if let s = eventSession, !seen.contains(s) { out.insert(s, at: 0) }
        return out
    }
    var eventFiltered: Bool { eventKind != nil || eventSession != nil || eventProblems || eventRoutine || !eventSearch.isEmpty }
    func clearEventFilters() { eventKind = nil; eventSession = nil; eventProblems = false; eventRoutine = false; eventSearch = "" }
    func snapHas(_ cse: String) -> Bool { snap.rows.contains { $0.id == cse } }
    /// The session's name: to that session on the Sessions page when it is listed there, else its events only.
    func goToSession(_ e: KitEvent) {
        if let c = e.session, snapHas(c) { selected = c; page = .sessions }
        else { eventSession = e.name }
    }
    /// Problems in the last day, for the page's status line.
    var recentProblems: Int {
        let since = Date().addingTimeInterval(-86400)
        return events.filter { $0.level != .info && $0.last > since }.count
    }

    func reloadFacts() {
        if let f = fixedFacts { facts = f; factsRead = true; return }
        guard let u = controller?.updater else { return }
        DispatchQueue.global().async {
            let f = MenuFacts.current(u)
            DispatchQueue.main.async { self.facts = f; self.factsRead = true }
        }
    }

    /// After a change: the sessions now, and the settings once the command that made it has had time to finish.
    func changed() {
        reload()
        reloadFacts()
        Sync.readList()   // the Kit changed a session: the Claude app's list too
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) { self.reload(); self.reloadFacts() }
    }

    func markNewsSeen() {
        WhatsNew.markSeen(WhatsNew.all, "the What's new page")
        unseen = 0
    }

    /// The sheet: the new notes, seen as soon as it opens.
    func openSheet() {
        let notes = WhatsNew.forSheet
        guard !notes.isEmpty else { page = .news; return }
        WhatsNew.markSeen(notes, "the sheet")
        unseen = WhatsNew.unseen.count
        sheet = notes
    }

    var row: Inbox.Row? { snap.rows.first { $0.id == selected } }

    /// 70% to 200% in steps of 10%, remembered across restarts; 0 is Actual Size.
    func zoom(by step: Int) {
        let z = step == 0 ? 1 : min(2, max(0.7, ((K.zoom * 10).rounded() + CGFloat(step)) / 10))
        guard z != K.zoom || step == 0 else { return }
        K.zoom = z
        UserDefaults.standard.set(Double(z), forKey: "kitZoom")
        zoom = z
    }

    /// A session's alerts on or off, from the bell on its row or its Alerts switch. The row shows the new state at once;
    /// the state file then says what is so.
    func setAlerts(_ r: Inbox.Row, on: Bool) {
        guard let c = r.target?.cse else { return }
        let id = Alerts.cse(c)
        if on { snap.alertsOn.insert(id) } else { snap.alertsOn.remove(id) }
        KitActions.setAlerts(cse: id, on: on, origin: .window) { [weak self] _ in self?.changed() }
    }
}

/// The 5-hour and weekly limits, from the usage the hooks read (usage.json, at most a minute old while sessions run).
struct Usage {
    struct Bar: Identifiable {
        let id: String; let name: String; let percent: Int; let resets: Date?
        /// The usage API's kind: session (the 5-hour limit), weekly_all, or weekly_scoped (one model's weekly limit).
        var kind = ""
    }
    var bars: [Bar] = []
    var at: Date?

    static func read() -> Usage {
        let f = supportDir.appendingPathComponent("usage.json")
        guard let c = (try? JSONSerialization.jsonObject(with: Data(contentsOf: f))) as? [String: Any],
              let u = c["usage"] as? [String: Any] else { return Usage() }
        let iso = ISO8601DateFormatter()
        iso.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        var out = Usage(at: Limit.num(c["at"]).map { Date(timeIntervalSince1970: $0) })
        for (i, l) in (u["limits"] as? [[String: Any]] ?? []).enumerated() {
            let kind = l["kind"] as? String ?? ""
            let scope = l["scope"] as? [String: Any]
            // a model's own limit names its model as {"model": {"display_name": "Opus"}}
            let model = ((scope?["model"] as? [String: Any])?["display_name"] as? String
                         ?? scope?["model"] as? String ?? scope?["name"] as? String ?? "").capitalized
            let name = kind == "session" ? "5-hour limit" : kind == "weekly_all" ? "Weekly" : model.isEmpty ? "Weekly, one model" : "Weekly, \(model)"
            let r = (l["resets_at"] as? String).flatMap { iso.date(from: $0) ?? ISO8601DateFormatter().date(from: $0) }
            out.bars.append(Bar(id: "\(i)", name: name, percent: Int(Limit.num(l["percent"]) ?? 0), resets: r, kind: kind))
        }
        return out
    }
}

// MARK: look

/// The brand's tokens and type for the window, light and dark.
enum K {
    static let paper = Color(nsColor: Tokens.paper), card = Color(nsColor: Tokens.card), ink = Color(nsColor: Tokens.ink)
    static let steel = Color(nsColor: Tokens.steel), line = Color(nsColor: Tokens.line), hair = Color(nsColor: Tokens.hair)
    static let side = Color(nsColor: Tokens.side), panel = Color(nsColor: Tokens.panel), wash = Color(nsColor: Tokens.wash)
    static let gray = Color(nsColor: Tokens.gray), green = Color(nsColor: Tokens.green), greenText = Color(nsColor: Tokens.greenText)
    static let greenHover = Color(nsColor: Tokens.greenHover), highlight = Color(nsColor: Tokens.highlight)
    static let warnText = Color(nsColor: Tokens.warnText), warnMark = Color(nsColor: Tokens.warnMark)
    static let goodText = Color(nsColor: Tokens.goodText)
    static let infoMark = Color(nsColor: Tokens.infoMark), track = Color(nsColor: Tokens.track)
    static let infoText = Color(nsColor: Tokens.infoText), infoSoft = Color(nsColor: Tokens.infoSoft), infoBorder = Color(nsColor: Tokens.infoBorder)
    /// Usage by session's data colors: a session's own use in the brand's blue, its agents' in a tint of it.
    static let session = Color(nsColor: Tokens.infoMark), agents = Color(nsColor: Tokens.agents)

    /// The window's zoom (View > Zoom In, Zoom Out, Actual Size): every size in the window is multiplied by it.
    static var zoom: CGFloat = {
        let z = UserDefaults.standard.double(forKey: "kitZoom")
        return z >= 0.7 && z <= 2 ? CGFloat(z) : 1
    }()

    /// A length at the window's zoom.
    static func z(_ x: CGFloat) -> CGFloat { (x * zoom).rounded() }

    /// Helvetica Neue, the guide's fallback for Founders Grotesk, at 400 or 600, at the window's zoom.
    static func font(_ size: CGFloat, _ semibold: Bool = false) -> Font {
        .custom("Helvetica Neue", size: size * zoom).weight(semibold ? .semibold : .regular)
    }

    /// The native controls' size for the zoom.
    static var control: ControlSize { zoom < 0.9 ? .small : zoom < 1.25 ? .large : .extraLarge }

    static let levels = ["low", "medium", "high", "xhigh", "max"]
}

/// A card: the card ground, a hairline border, 8 pt corners.
struct Box<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 0) { content }
            .background(K.card, in: RoundedRectangle(cornerRadius: 8))
            .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(K.hair))
    }
}

/// A line between two rows of a box.
struct Hairline: View {
    var body: some View { Rectangle().fill(K.hair).frame(height: 1) }
}

/// The one main action: green fill, white semibold; at 55% while it can't be used, as the guide's disabled button.
struct GreenButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View { Green(configuration: configuration) }

    private struct Green: View {
        let configuration: ButtonStyleConfiguration
        @Environment(\.isEnabled) var enabled
        var body: some View {
            configuration.label
                .font(K.font(13, true))
                .foregroundColor(.white)
                .padding(.horizontal, 16)
                .frame(height: 30)
                .background(configuration.isPressed ? K.greenHover : K.green, in: RoundedRectangle(cornerRadius: 6))
                .opacity(enabled ? 1 : 0.55)
        }
    }
}

// MARK: panels people can size

/// The widths of the window's left sidebar and its right panel (the selected session, an archived session, a usage
/// line), as people drag their edges. Kept per Mac in the app's defaults; 0 means the default width. A double-click
/// on an edge puts its default back. Every right panel shares one width, so the panel does not jump between pages.
enum Panels {
    static let sidebarKey = "kitSidebarWidth", detailKey = "kitDetailWidth"
    static var sidebarDefault: Double { Double(min(K.z(220), 280)) }
    static var detailDefault: Double { Double(min(K.z(340), 420)) }
    static var sidebarRange: ClosedRange<Double> { Double(K.z(190))...Double(K.z(420)) }
    static var detailRange: ClosedRange<Double> { Double(K.z(280))...Double(K.z(900)) }
    /// The room the list in the middle always keeps.
    static var middleMin: Double { Double(K.z(320)) }

    static func sidebarWidth(_ stored: Double) -> CGFloat {
        CGFloat(stored > 0 ? min(max(stored, sidebarRange.lowerBound), sidebarRange.upperBound) : sidebarDefault)
    }
    /// The right panel's width: the stored one in its range, and never so wide that the list in the middle gets
    /// under middleMin in a window of `room` (the width right of the sidebar).
    static func detailMax(_ room: Double) -> Double {
        max(detailRange.lowerBound, min(detailRange.upperBound, room - middleMin - 1))
    }
    static func detailWidth(_ stored: Double, room: Double) -> CGFloat {
        CGFloat(min(stored > 0 ? max(stored, detailRange.lowerBound) : detailDefault, detailMax(room)))
    }
}

private struct PanelRoomKey: EnvironmentKey { static let defaultValue = Double.infinity }
extension EnvironmentValues {
    /// The window's width right of the sidebar, for the right panel's widest width.
    var panelRoom: Double {
        get { self[PanelRoomKey.self] }
        set { self[PanelRoomKey.self] = newValue }
    }
}

/// The line between two panels, which people drag to size the panel beside it. It shows the resize pointer over a
/// strip 9 points wide; a double-click puts the default width back (a stored 0).
struct PanelEdge: View {
    @Binding var width: Double
    /// The panel's width on screen now, where a drag starts from.
    let now: CGFloat
    let range: ClosedRange<Double>
    /// true when the panel is left of the edge, so a drag to the right makes it wider.
    let panelOnLeft: Bool
    /// Where the drag of each edge started (by its side) and whether this edge set the resize pointer. Kept outside
    /// the view, since SwiftUI makes the view again at each step of a drag.
    private static var start: [Bool: Double] = [:]
    private static var pushed = false

    var body: some View {
        Rectangle().fill(K.hair).frame(width: 1)
            .overlay(
                Color.clear.frame(width: 9).contentShape(Rectangle())
                    .onHover { inside in
                        if inside && !Self.pushed { NSCursor.resizeLeftRight.push(); Self.pushed = true }
                        if !inside && Self.pushed && Self.start[panelOnLeft] == nil { NSCursor.pop(); Self.pushed = false }
                    }
                    .gesture(DragGesture(minimumDistance: 0, coordinateSpace: .global)
                        .onChanged { g in
                            let s = Self.start[panelOnLeft] ?? Double(now)
                            Self.start[panelOnLeft] = s
                            let d = Double(g.translation.width)
                            width = min(max(s + (panelOnLeft ? d : -d), range.lowerBound), range.upperBound)
                        }
                        .onEnded { g in
                            Self.start[panelOnLeft] = nil
                            // a double-click (no move) puts the usual width back
                            if abs(g.translation.width) < 1, (NSApp.currentEvent?.clickCount ?? 0) >= 2 { width = 0 }
                            if Self.pushed { NSCursor.pop(); Self.pushed = false }
                        })
                    .help("Drag to change the width. Double-click for the usual width.")
            )
            .zIndex(1)
    }
}

/// The edge of a right panel, with its shared stored width.
struct DetailEdge: View {
    @AppStorage(Panels.detailKey) private var detail: Double = 0
    @Environment(\.panelRoom) private var room
    var body: some View {
        let top = Panels.detailMax(room)
        PanelEdge(width: $detail, now: Panels.detailWidth(detail, room: room),
                  range: Panels.detailRange.lowerBound...max(Panels.detailRange.lowerBound, top), panelOnLeft: false)
    }
}

private struct DetailWidth: ViewModifier {
    @AppStorage(Panels.detailKey) private var detail: Double = 0
    @Environment(\.panelRoom) private var room
    func body(content: Content) -> some View { content.frame(width: Panels.detailWidth(detail, room: room)) }
}

extension View {
    /// A right panel at the width people set by dragging its edge (Panels).
    func detailWidth() -> some View { modifier(DetailWidth()) }
}

// MARK: the window

struct KitRoot: View {
    @ObservedObject var model: KitModel
    @AppStorage(Panels.sidebarKey) private var sidebar: Double = 0
    var body: some View {
        GeometryReader { g in
        HStack(spacing: 0) {
            Sidebar(model: model).frame(width: Panels.sidebarWidth(sidebar))
            PanelEdge(width: $sidebar, now: Panels.sidebarWidth(sidebar), range: Panels.sidebarRange, panelOnLeft: true)
            VStack(spacing: 0) {
                Header(model: model)
                Rectangle().fill(K.hair).frame(height: 1)
                if model.searching {
                    SearchPage(model: model)
                } else {
                    switch model.page {
                    case .sessions: SessionsPage(model: model)
                    case .archived: ArchivedPage(model: model)
                    case .usage: UsagePage(model: model)
                    case .settings: SettingsPage(model: model)
                    case .news: NewsPage(model: model)
                    case .events: EventsPage(model: model)
                    }
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(K.card)
        }
        .frame(width: g.size.width, height: g.size.height)
        .environment(\.panelRoom, Double(g.size.width - Panels.sidebarWidth(sidebar) - 1))
        }
        .font(K.font(13))
        .foregroundColor(K.ink)
        .ignoresSafeArea()
        .id(model.zoom)   // a zoom change draws every view again at the new size
        .sheet(isPresented: Binding(get: { !model.sheet.isEmpty }, set: { if !$0 { model.sheet = [] } })) {
            NewsSheet(notes: model.sheet, onContinue: { model.sheet = [] },
                      onAll: { model.sheet = []; model.page = .news; model.markNewsSeen() })
        }
    }
}

struct Sidebar: View {
    @ObservedObject var model: KitModel
    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Color.clear.frame(height: max(52, K.z(52)))   // the window's buttons
            nav(.sessions, "Sessions", "tray", badge: model.snap.count(.needs), strong: true)
            nav(.archived, "Archived", "archivebox")
            nav(.usage, "Usage", "chart.bar")
            nav(.settings, "Settings", "gearshape")
            nav(.news, "What's new", "sparkles", text: Updater.version == "?" ? "" : Updater.version)
            nav(.events, "Events", "list.bullet.rectangle")
            Spacer()
            UsageBox(usage: model.usage)
        }
        .padding(.horizontal, 10)
        .padding(.bottom, 12)
        .frame(maxHeight: .infinity)
        .background(K.side)
    }

    func nav(_ p: KitModel.Page, _ title: String, _ icon: String, badge: Int = 0, strong: Bool = false, text: String = "") -> some View {
        // while a search shows, no page is where you are; a click clears the search and opens the page
        let on = model.page == p && !model.searching
        return Button {
            model.go(p)
            if p == .settings { model.reloadFacts() }
            if p == .news { model.markNewsSeen() }
            if p == .events { model.readEvents() }
            if p == .archived { Archived.refresh(olderThan: 30) }
            if p == .usage { model.refreshUsage() }
        } label: {
            HStack(spacing: 8) {
                Image(systemName: icon).font(.system(size: 13 * K.zoom)).foregroundColor(on ? K.greenText : K.steel).frame(width: K.z(18))
                Text(title).font(K.font(13.5, on))
                Spacer()
                if badge > 0 {
                    Text("\(badge)").font(K.font(12, true)).foregroundColor(Color(nsColor: Tokens.card))
                        .padding(.horizontal, 7).frame(minWidth: 20, minHeight: 18).background(K.ink, in: Capsule())
                        .accessibilityLabel("\(badge) need you")
                } else if !text.isEmpty {
                    Text(text).font(K.font(12, p == .news && model.unseen > 0)).foregroundColor(K.steel)
                }
            }
            .padding(.horizontal, K.z(10))
            .frame(height: K.z(30))
            .background(on ? K.wash : .clear, in: RoundedRectangle(cornerRadius: 6))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }
}

/// The usage limits, at the foot of the sidebar: a bar each, when it resets, and how old the read is.
struct UsageBox: View {
    let usage: Usage
    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Rectangle().fill(K.hair).frame(height: 1).padding(.horizontal, -10)
            Text("USAGE").font(K.font(12, true)).tracking(0.7).foregroundColor(K.steel)
            if usage.bars.isEmpty {
                Text("No usage read yet. It is read while a session runs.").font(K.font(12)).foregroundColor(K.steel)
            }
            ForEach(usage.bars) { b in
                VStack(alignment: .leading, spacing: 3) {
                    HStack {
                        Text(b.name).font(K.font(12, true))
                        Spacer()
                        Text("\(b.percent)%").font(K.font(12, b.percent >= 100))
                    }
                    GeometryReader { g in
                        ZStack(alignment: .leading) {
                            Capsule().fill(K.track)
                            Capsule().fill(b.percent >= 100 ? K.warnMark : K.steel)
                                .frame(width: g.size.width * CGFloat(min(100, max(0, b.percent))) / 100)
                        }
                    }
                    .frame(height: 6)
                    if let r = b.resets { Text("Resets \(Limit.clock(r))").font(K.font(12)).foregroundColor(K.steel) }
                }
                .accessibilityElement(children: .combine)
            }
            if let at = usage.at {
                let old = -at.timeIntervalSinceNow > 15 * 60
                Text("Read \(Limit.clock(at))" + (old ? ", may be old" : "")).font(K.font(12)).foregroundColor(old ? K.warnText : K.steel)
            }
        }
        .padding(.horizontal, 10)
    }
}

struct Header: View {
    @ObservedObject var model: KitModel
    var body: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 1) {
                Text(title).font(K.font(15, true)).lineLimit(1)
                Text(subtitle).font(K.font(12)).foregroundColor(K.steel).lineLimit(1).truncationMode(.tail)
            }
            Spacer(minLength: 8)
            SearchField(model: model)
        }
        .padding(.leading, K.z(20))
        .padding(.trailing, K.z(16))
        .frame(height: max(52, K.z(52)))
    }

    /// A page's name, as the sidebar says it.
    static func name(_ p: KitModel.Page) -> String {
        switch p {
        case .sessions: return "Sessions"; case .archived: return "Archived"; case .usage: return "Usage"; case .settings: return "Settings"
        case .news: return "What's new"; case .events: return "Events"
        }
    }

    var title: String {
        if model.searching { return "Search" }
        switch model.page {
        case .sessions: return "Sessions"; case .archived: return "Archived"; case .usage: return "Usage by session"; case .settings: return "Settings"
        case .news: return "What's new"; case .events: return "Events"
        }
    }
    var subtitle: String {
        if model.searching {
            let n = model.found.count
            return (n == 0 ? "No session matches" : n == 1 ? "1 session matches" : "\(n) sessions match")
                + " · Escape goes back to \(Header.name(model.page))"
        }
        switch model.page {
        case .sessions: return model.snap.summary
        case .archived:
            guard let at = model.archived.at else { return "Reading the archived sessions…" }
            let old = -at.timeIntervalSinceNow > 15 * 60
            return "Newest first · read \(Limit.clock(at))" + (old ? ", may be old" : "")
        case .usage:
            let s = SessionUsage.span(model.usagePeriod)
            let read = model.usageData.at.map { " · read " + Limit.clock($0) } ?? ""
            return "Claude Code on this Mac · " + SessionUsage.spanWords(from: s.from, to: s.to) + read
        case .settings: return "Saved as you change them"
        case .news: return "What changed in the Kit in the last 7 days, newest first"
        case .events:
            let n = model.recentProblems
            return (n == 0 ? "No problems in the last day" : "\(n) problem\(n == 1 ? "" : "s") in the last day") + ". Newest first."
        }
    }
}

// MARK: sessions

struct SessionsPage: View {
    @ObservedObject var model: KitModel
    var body: some View {
        HStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    MoveNote(model: model)
                    let blocks = model.snap.blocks
                    let groups = Inbox.Group.allCases.filter { g in blocks.contains { $0.group == g } }
                    if groups.isEmpty {
                        Text("No sessions in the last 12 hours.")
                            .foregroundColor(K.steel).padding(.top, 24).padding(.leading, 8)
                    }
                    ForEach(groups, id: \.self) { g in
                        let here = blocks.filter { $0.group == g }
                        GroupHeader(group: g, count: Inbox.count(g, in: blocks))
                        VStack(alignment: .leading, spacing: 0) {
                            ForEach(Array(here.enumerated()), id: \.element.id) { i, b in
                                if i > 0 { BlockView.gap(here[i - 1], b, selected: model.selected, folds: model.folds) }
                                BlockView(model: model, block: b, selected: model.selected) { model.selected = $0 }
                            }
                        }
                        .underHeading()
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, 16)
            }
            DetailEdge()
            Group {
                if let r = model.row { DetailView(model: model, row: r).id(r.id) } else {
                    Text("Pick a session to see it here.").foregroundColor(K.steel).frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            }
            .detailWidth()
            .background(K.panel)
        }
    }
}

/// What the last Move to Remote Control said, over the session list, for 5 minutes or until hidden.
struct MoveNote: View {
    @ObservedObject var model: KitModel
    var body: some View {
        if let n = model.moveNote, -n.at.timeIntervalSinceNow < 300 {
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: n.ok ? "checkmark.circle" : "exclamationmark.triangle")
                    .foregroundColor(n.ok ? K.infoMark : K.warnMark)
                Text(n.words).font(K.font(12.5)).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 4)
                Button { model.moveNote = nil } label: { Image(systemName: "xmark") }
                    .buttonStyle(.borderless).help("Hide this message.")
            }
            .padding(10)
            .background(K.wash, in: RoundedRectangle(cornerRadius: 6))
            .padding(.top, 10)
        }
    }
}

/// What the last Unarchive said, over the list, for 5 minutes or until hidden; Show it opens the session on the
/// Sessions page.
struct BackNote: View {
    @ObservedObject var model: KitModel
    var body: some View {
        if let n = model.backNote, -n.at.timeIntervalSinceNow < 300 {
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: n.ok ? "checkmark.circle" : "exclamationmark.triangle").foregroundColor(n.ok ? K.infoMark : K.warnMark)
                (Text(n.title).font(K.font(12.5, true)) + Text(": " + n.words).font(K.font(12.5))).fixedSize(horizontal: false, vertical: true)
                Spacer(minLength: 4)
                if n.ok && model.snapHas(n.id) {
                    Button("Show it") { model.showOnSessions(n.id) }
                        .controlSize(.small).help("Opens it on the Sessions page.")
                }
                Button { model.backNote = nil } label: { Image(systemName: "xmark") }
                    .buttonStyle(.borderless).help("Hide this message.")
            }
            .padding(10)
            .background(K.wash, in: RoundedRectangle(cornerRadius: 6))
            .padding(.top, 10)
        }
    }
}

struct GroupHeader: View {
    let group: Inbox.Group
    let count: Int
    var body: some View {
        ListHeader(icon: group.symbol, title: group.title, count: count, column: group.column,
                   color: group == .needs ? K.warnMark : group == .working ? K.infoMark : K.steel, trailing: RowView.afterTime)
    }
}

/// A list's group heading: its icon, its name and count, and the time column's name on the right. `trailing`: how far
/// the rows' time ends from their right edge when they have a column after it (the Sessions page's alerts bell), so the
/// name stays over the time. The icon has a column of its own, so every heading's name starts at the same place, and
/// the group's rows sit one step in (`underHeading()`), their names under the heading's name.
struct ListHeader: View {
    let icon: String
    let title: String
    let count: Int
    let column: String
    var color = K.steel
    var trailing: CGFloat = 0
    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: icon).font(.system(size: 12 * K.zoom, weight: .medium)).foregroundColor(color)
                .frame(width: ListHeader.iconColumn)
            Text(title).font(K.font(12, true))
            Text("\(count)").font(K.font(12))
            Spacer()
            Text(column).font(K.font(12))
            if trailing > 14 { Color.clear.frame(width: trailing - 14, height: 1) }   // less this row's padding and spacing
        }
        .foregroundColor(K.steel)
        .padding(.horizontal, ListHeader.edge)
        .padding(.top, 14)
        .padding(.bottom, 4)
    }

    static var iconColumn: CGFloat { K.z(16) }
    static let edge: CGFloat = 8
    /// How far a group's rows sit in from its heading: a row's name (after the row's own padding, `RowView.lead`) starts
    /// under the heading's name, past its icon.
    static var indent: CGFloat { edge + iconColumn + 6 - RowView.lead }
}

extension View {
    /// A group's rows, one step in from its heading (ListHeader.indent); the right edge stays, so the time column
    /// stays under the heading's column name.
    func underHeading() -> some View { padding(.leading, ListHeader.indent) }
}

struct LevelChip: View {
    let level: String
    let manual: Bool
    /// A finished agent's level: its words in steel, as the rest of its row.
    var dim = false
    /// Its tip, when it is not a session's (an agent's level).
    var tip: String? = nil
    var body: some View {
        Text(levelNames[level] ?? level).font(K.font(12, true))
            .foregroundColor(dim ? K.steel : K.ink)
            .padding(.horizontal, 6).frame(height: 17)
            .overlay(Capsule().strokeBorder(K.gray, style: StrokeStyle(lineWidth: 1, dash: manual ? [2, 2] : [])))
            .help(tip ?? (manual ? "Manual: you set this level" : "Auto: Claude picks the level"))
    }
}

/// One block of the list: a session's row, then its builders one step in, behind a thin line: a line for each one that
/// needs the person, works, holds or waits, and one line that the idle ones fold into. In a search each builder it
/// found has its line, idle or not.
struct BlockView: View {
    @ObservedObject var model: KitModel
    let block: Inbox.Block
    let selected: String?
    var inSearch = false
    /// A click on a session's line: its row id.
    let pick: (String) -> Void

    var body: some View {
        let lead = block.lead
        VStack(alignment: .leading, spacing: 0) {
            RowView(row: lead, group: block.group, selected: lead.id == selected, alerts: model.snap.alerts(lead),
                    reach: model.snap.reach, setAlerts: { on in model.setAlerts(lead, on: on) },
                    agentsOpen: model.folds.contains(KitModel.agentsFold(lead.id)),
                    toggleAgents: { model.toggleFold(KitModel.agentsFold(lead.id)) })
                .onTapGesture { pick(lead.id) }
            if !block.builders.isEmpty {
                // each line's times and reasons go short together, so the lines agree
                ViewThatFits(in: .horizontal) {
                    builders(short: false)
                    builders(short: true)
                }
                .padding(.leading, K.z(6))
                .overlay(alignment: .leading) { Rectangle().fill(K.gray).frame(width: 1) }
                .padding(.leading, RowView.lead + AgentLines.rail)
                .padding(.bottom, K.z(6))
            }
        }
    }

    func builders(short: Bool) -> some View {
        let key = KitModel.idleFold(block.id), open = model.folds.contains(key)
        return VStack(alignment: .leading, spacing: 0) {
            ForEach(inSearch ? block.builders : block.shown) { line($0, short: short) }
            if !inSearch && !block.idle.isEmpty {
                FoldLine(words: block.idleWords, open: open, tip: open ? "Hides the idle builders." : "Shows the idle builders.",
                         mark: StateMark.width) { model.toggleFold(key) }
                    .padding(.leading, BuilderLine.lead)
                if open { ForEach(block.idle) { line($0, short: short) } }
            }
        }
    }

    func line(_ r: Inbox.Row, short: Bool) -> some View {
        BuilderLine(row: r, group: block.group, selected: r.id == selected, short: short, alerts: model.snap.alerts(r) == true)
            .onTapGesture { pick(r.id) }
    }

    /// Between two blocks: a hairline, or only its space beside the selected line, whose ground is edge enough.
    @ViewBuilder static func gap(_ a: Inbox.Block, _ b: Inbox.Block, selected: String?, folds: Set<String> = [], inSearch: Bool = false) -> some View {
        let last = a.builders.isEmpty ? a.lead.id : inSearch ? a.builders.last?.id
            : a.idle.isEmpty ? a.shown.last?.id : folds.contains(KitModel.idleFold(a.id)) ? a.idle.last?.id : nil
        if selected != nil && (b.lead.id == selected || last == selected) { Color.clear.frame(height: 1) } else { Hairline().padding(.horizontal, 10) }
    }
}

/// A line that opens and closes what is folded under it: "3 agents running · 23 finished", "3 idle builders".
struct FoldLine: View {
    let words: String
    let open: Bool
    let tip: String
    /// The chevron's column.
    var mark: CGFloat = K.z(12)
    let toggle: () -> Void
    var body: some View {
        Button(action: toggle) {
            HStack(spacing: 6) {
                Image(systemName: open ? "chevron.down" : "chevron.right")
                    .font(.system(size: 9 * K.zoom, weight: .semibold)).frame(width: mark)
                Text(words).font(K.font(12)).lineLimit(1)
                Spacer(minLength: 8)
            }
            .foregroundColor(K.steel)
            .frame(minHeight: K.z(22))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(tip)
        .accessibilityLabel(words)
        .accessibilityHint(tip)
    }
}

/// A session's state as a mark: its group's symbol, so color is never alone.
struct StateMark: View {
    static var width: CGFloat { K.z(14) }
    let group: Inbox.Group
    var body: some View {
        Image(systemName: group.symbol).font(.system(size: 10.5 * K.zoom, weight: .medium))
            .foregroundColor(group == .needs ? K.warnMark : group == .working ? K.infoMark : K.steel)
            .frame(width: StateMark.width)
            .accessibilityLabel(group.title)
    }
}

/// A builder under its lead, on one line: its state's mark, its work without its lead's name, its state or the start of
/// its latest check-in, its agents that run, its time, and a bell only while its alerts are on (the switch is in its
/// panel). A click selects it.
struct BuilderLine: View {
    let row: Inbox.Row
    /// The group that its block shows in, whose heading names the time column.
    let group: Inbox.Group
    let selected: Bool
    /// In a narrow list: the time and the reason with no state in words (Inbox.Row.line).
    var short = false
    var alerts = false

    static var lead: CGFloat { K.z(6) }

    /// All of it, also what the line has no room for.
    var tip: String {
        [row.title, row.says, row.agentsWords.nilIfEmpty.map { $0 + " running" } ?? "", row.timeWords,
         alerts ? "Alerts on. The switch is in its panel." : ""].filter { !$0.isEmpty }.joined(separator: "\n")
    }

    var body: some View {
        let line = row.line(in: group, short: short)
        HStack(spacing: RowView.bellGap) {
            HStack(spacing: 6) {
                StateMark(group: row.group)
                Text(row.work.nilIfEmpty ?? row.title).font(K.font(12.5, true)).lineLimit(1).layoutPriority(1)
                // ideal: the room that its words ask for; with less, the list shows the short lines. min: what a long name
                // always leaves them, more for a reason that needs the person
                Text(line.words).font(K.font(12)).foregroundColor(row.group == .needs || row.subWarn ? K.warnText : K.steel)
                    .lineLimit(1).truncationMode(.tail)
                    .frame(minWidth: line.words.isEmpty ? 0 : K.z(row.group == .needs ? 90 : 40),
                           idealWidth: line.words.isEmpty ? 0 : K.z(120), maxWidth: .infinity, alignment: .leading)
                if !row.agentsWords.isEmpty { Text(row.agentsWords).font(K.font(12)).foregroundColor(K.steel).fixedSize() }
                Text(line.time).font(K.font(12, row.late)).foregroundColor(row.late ? K.warnText : K.steel).fixedSize()
                    .padding(.leading, 4)
            }
            Group {
                if alerts {
                    Image(systemName: "bell").font(.system(size: 12.5 * K.zoom)).foregroundColor(K.steel)
                        .accessibilityLabel("Alerts on")
                } else { Color.clear }
            }
            .frame(width: RowView.bellColumn, height: 1)
        }
        .padding(.leading, BuilderLine.lead)
        .padding(.trailing, RowView.edge)
        .frame(minHeight: K.z(24))
        .background(selected ? K.wash : .clear, in: RoundedRectangle(cornerRadius: 6))
        .contentShape(Rectangle())
        .help(tip)
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
    }
}

struct RowView: View {
    let row: Inbox.Row
    /// The group that its block shows in, when that is not the session's own: the time then says what it is ("idle 2 hr").
    var group: Inbox.Group? = nil
    let selected: Bool
    /// The session's alerts: on or off, with the bell at the row's end that turns them off or on in one click; nil
    /// for a row with no Remote Control id, which has no bell. `reach`: Reach me by's settings, for the bell's tip.
    var alerts: Bool? = nil
    var reach: Reach.Settings? = nil
    var setAlerts: (Bool) -> Void = { _ in }
    /// The session's agents are open under it, and the click on their fold that opens or closes them.
    var agentsOpen = false
    var toggleAgents: () -> Void = {}

    /// What the bell's tip says: the state, where messages go, and what a click does.
    static func tip(on: Bool, reach: Reach.Settings?) -> String {
        guard on else { return "Alerts off: nothing about this session goes out. Its messages stay here, on the session. Click to turn them on." }
        if let r = reach, !r.alerts { return "Alerts on for this session, but off for every session in Settings. Click to turn this session's off." }
        if let r = reach, !r.ways.isEmpty { return "Alerts on: this session can reach you by \(Reach.summary(r)). Click to turn them off." }
        return "Alerts on: this session can reach you. Click to turn them off."
    }

    /// The bell's column, the space before it, the row's padding after it, and so how far the time ends from the right.
    static var bellColumn: CGFloat { K.z(26) }
    static var bellGap: CGFloat { K.z(4) }
    static var edge: CGFloat { K.z(4) }
    static var afterTime: CGFloat { bellGap + bellColumn + edge }
    /// The row's padding before its name (ArchivedRow's too).
    static var lead: CGFloat { K.z(10) }

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: RowView.bellGap) {
                HStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 2) {
                        HStack(spacing: 6) {
                            Text(row.title).font(K.font(13.5, true)).lineLimit(1)
                            if let s = row.session, row.group == .working || row.group == .idle, levelNames[s.level] != nil {
                                LevelChip(level: s.level, manual: s.manual)
                            }
                        }
                        // "You replied 2:30 PM" first: the person answered the row's item themselves (a kept message
                        // is handled; a wait still waits for the other person), so it shows before the line is cut
                        (Text(row.replied.map { Kept.youReplied($0) + " · " } ?? "").foregroundColor(K.ink)
                         + Text(row.sub) + Text(row.subStrong.isEmpty ? "" : " · ") + Text(row.subStrong).foregroundColor(row.subWarn ? K.warnText : K.ink))
                            .font(K.font(12)).foregroundColor(K.steel).lineLimit(1).truncationMode(.tail)
                    }
                    Spacer(minLength: 8)
                    Text(row.time(in: group ?? row.group)).font(K.font(12, row.late)).foregroundColor(row.late ? K.warnText : K.steel)
                }
                .accessibilityElement(children: .combine)
                .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
                // the session's alerts, beside its time: one click turns them off or on
                if let on = alerts {
                    Button { setAlerts(!on) } label: {
                        Image(systemName: on ? "bell" : "bell.slash")
                            .font(.system(size: 12.5 * K.zoom, weight: on ? .regular : .semibold))
                            .foregroundColor(on ? K.steel : K.ink)
                            .frame(width: RowView.bellColumn, height: RowView.bellColumn)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help(RowView.tip(on: on, reach: reach))
                    .accessibilityLabel(on ? "Alerts on" : "Alerts off")
                    .accessibilityHint(on ? "Turns this session's alerts off." : "Turns this session's alerts on.")
                } else {
                    Color.clear.frame(width: RowView.bellColumn, height: 1)
                }
            }
            // the latest check-in under both, the row's whole width, so more of the note shows
            if let n = row.checkin { CheckinLine(note: n) }
            // its agents, folded into one line
            if !row.agents.isEmpty { AgentLines(agents: row.agents, open: agentsOpen, toggle: toggleAgents) }
        }
        .padding(.leading, RowView.lead)
        .padding(.trailing, RowView.edge)
        .padding(.vertical, K.z(6))
        .frame(minHeight: K.z(44))
        .background(selected ? K.wash : .clear, in: RoundedRectangle(cornerRadius: 6))
        .contentShape(Rectangle())
    }
}

/// A working session's latest progress check-in on its row: its age, then the note, on one line.
struct CheckinLine: View {
    let note: Checkins.Note
    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 5) {
            Image(systemName: "text.bubble").font(.system(size: 11 * K.zoom)).foregroundColor(K.infoMark)
            (Text(note.age + ": ").foregroundColor(K.steel) + Text(note.text).foregroundColor(K.ink))
                .font(K.font(12)).lineLimit(1).truncationMode(.tail)
        }
        .help(note.text)
    }
}

/// A session's agents under its row: one line with how many run and how many finished, which opens them in place, one
/// step in, behind a thin line, the running ones first, then the finished ones in steel. In a narrow list the agents'
/// types go first, for every row at once (each row's tip still says it), so the tasks show; "Fork" stays. In a narrower
/// one the times go short too ("31 min", "32 min ago"), and a task that still has no room is cut.
struct AgentLines: View {
    let agents: [Agents.Item]
    let open: Bool
    var toggle: () -> Void = {}
    /// How far the thin line is in from the row's text: under the middle of the fold's chevron. A lead's builders have
    /// theirs at the same place.
    static var rail: CGFloat { K.z(6) }
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            FoldLine(words: Agents.fold(agents), open: open, tip: open ? "Hides the agents." : "Shows the agents.", toggle: toggle)
            if open {
                ViewThatFits(in: .horizontal) {
                    lines(types: true, whole: true)
                    lines(types: false, whole: true)
                    lines(types: false, whole: false, short: true)
                }
                .padding(.leading, AgentLines.rail)
            }
        }
        .padding(.trailing, RowView.bellGap + RowView.bellColumn)
    }

    func lines(types: Bool, whole: Bool, short: Bool = false) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(agents) { AgentLine(agent: $0, type: types, whole: whole, short: short) }
        }
        .padding(.leading, K.z(8))
        .overlay(alignment: .leading) { Rectangle().fill(K.gray).frame(width: 1) }
    }
}

/// One agent under its session: running (a blue dot) or finished (a check, in steel), what it does, its type ("Fork" for
/// a fork; `type` false leaves out any other type), its level as the session rows show theirs, and how long it runs or
/// how long ago it finished. `whole`: its task is never cut, so the row fits only where all of it shows. `short`: the
/// time without "running" or "done"; the dot or the check still says which.
struct AgentLine: View {
    let agent: Agents.Item
    var type = true
    var whole = false
    var short = false
    var body: some View {
        let dim = !agent.running
        HStack(spacing: 6) {
            AgentMark(agent: agent)
            Text(agent.desc.isEmpty ? agent.typeName : agent.desc).font(K.font(12.5))
                .foregroundColor(dim ? K.steel : K.ink).lineLimit(1).truncationMode(.tail)
                .fixedSize(horizontal: whole, vertical: false)
            if (type || agent.isFork) && !agent.desc.isEmpty {
                Text(agent.typeName).font(K.font(12)).foregroundColor(K.steel).lineLimit(1).fixedSize()
            }
            if agent.levelName != nil {
                LevelChip(level: agent.level, manual: false, dim: dim, tip: agent.tip).fixedSize()
            }
            Spacer(minLength: 8)
            Text(short ? agent.shortTime : agent.timeWords).font(K.font(12)).foregroundColor(K.steel).fixedSize()
        }
        .frame(minHeight: K.z(22))
        .help(agent.tip)
        .accessibilityElement(children: .combine)
    }
}

/// A running agent's blue dot, or a finished one's check.
struct AgentMark: View {
    let agent: Agents.Item
    var body: some View {
        Group {
            if agent.running {
                Circle().fill(K.infoMark).frame(width: K.z(6), height: K.z(6))
            } else {
                Image(systemName: "checkmark").font(.system(size: 9 * K.zoom, weight: .semibold)).foregroundColor(K.steel)
            }
        }
        .frame(width: K.z(10))
        .accessibilityLabel(agent.running ? "Running" : "Finished")
    }
}

/// One session: what it is doing or waits on, and its own settings, moved here from the menu's submenus.
struct DetailView: View {
    @ObservedObject var model: KitModel
    let row: Inbox.Row

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                HStack(alignment: .top, spacing: 8) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(row.title).font(K.font(19, true)).fixedSize(horizontal: false, vertical: true)
                        StatusChip(text: status, warn: row.group == .needs || row.late || row.group == .waits && row.subWarn)
                        builderOf
                    }
                    Spacer()
                    if !row.url.isEmpty || row.target?.cse.hasPrefix("cse_") == true {
                        Button { Waiting.open(row.url, id: row.session?.id ?? row.wait?.cse ?? row.hold?.cse ?? "") } label: { Label("Open", systemImage: "arrow.up.right").labelStyle(TrailingIcon()) }
                            .controlSize(K.control)
                            .help("Opens this session in the Claude app.")
                    }
                }
                facts
                if let n = row.checkin { checkin(n) }
                messages
                actions
                waits
                builders
                if let s = row.session, row.group != .waits { effort(s); levelRange(s) }
                if !row.agents.isEmpty { agents(row.agents) }
                if let t = row.target { usage(t) }
                if let on = model.snap.alerts(row) { alerts(on) }
            }
            .padding(K.z(16))
            .textSelection(.enabled)
        }
        .controlSize(K.control)
    }

    var status: String {
        switch row.group {
        case .needs: return row.session?.needsYou == true ? "Needs you" : "Reply not opened"
        case .working: return "Claude working"
        case .waits:
            if row.waits.contains(where: { !$0.failing.isEmpty }) { return "Check failing" }
            return row.wait.map { $0.by.map { $0 < Date() } == true ? "Past its deadline" : $0.from.isEmpty || row.waits.count > 1 ? "Waiting on someone else" : "Waiting on \($0.from)" } ?? "Waiting"
        case .held: return row.hold?.hold == true ? "On hold at \(row.hold!.at)%" : "At the usage limit"
        case .idle: return "Idle"
        case .local: return row.local?.pending == true ? "Moves when its reply ends" : "On this Mac only"
        }
    }

    @ViewBuilder var facts: some View {
        let kv = pairs
        if !kv.isEmpty { FactsBox(pairs: kv).padding(.top, 12) }
    }

    var pairs: [(String, String)] {
        var p: [(String, String)] = []
        switch row.group {
        case .needs:
            if let s = row.session, let w = s.waitingSince {
                p.append(("Waiting for", "\(Waiting.ago(w)), since \(Limit.clock(w))"))
                p.append(("Why", s.needsYou ? (s.why.isEmpty ? "Claude needs you here." : s.why.prefix(1).uppercased() + s.why.dropFirst() + ".")
                                             : "Claude finished, and you haven't opened the reply yet."))
            }
        case .working:
            if let b = row.background {
                p.append(("Working for", "\(row.time), since \(Limit.clock(b.since)). The turn ended; its work goes on in the background."))
                p.append(("Running", b.words.prefix(1).uppercased() + b.words.dropFirst()))
                p.append(("Then", "Claude reads the results when they finish. The session then needs you or goes idle."))
            } else {
                p.append(("Working for", row.time.isEmpty ? "Started before the Kit kept turn times" : row.time))
            }
        case .waits:
            if row.waits.count > 1, let w = row.wait {
                p.append(("Waits on", Inbox.waitsWords(row.waits) + ". It comes back when any one ends, at a reply or at its deadline."))
                p.append(("Then", DetailView.then(w, model.snap.reach, alerts: model.snap.alerts(row) ?? true)))
            } else if let w = row.wait {
                p.append(("Waits on", w.what + (w.from.isEmpty ? "" : ", from \(w.from)")))
                if let r = w.replied { p.append(("You replied", DetailView.repliedWords(r))) }
                if let by = w.by { p.append(("Deadline", Inbox.longDay(by))) }
                if !w.why.isEmpty { p.append(("Why then", w.why)) }
                p.append(("Kit checks", Inbox.checks(w)))
                if !w.failing.isEmpty { p.append(("Check failing", DetailView.failingWords(w))) }
                p.append(("Then", DetailView.then(w, model.snap.reach, alerts: model.snap.alerts(row) ?? true)))
            }
        case .held:
            if let h = row.hold {
                let level = h.percent.map { "the \(h.limit) limit was at \($0)% at \(Limit.clock(h.since))" }
                    ?? "the \(h.limit) limit reached it at \(Limit.clock(h.since))"
                p.append((h.hold ? "Holds at" : "Waits", h.hold ? "\(h.at)%: \(level)" : "Since \(Limit.clock(h.since)), for the \(h.limit) limit"))
                p.append(("Goes on", "\(Limit.clock(h.until)), when the limit resets, with no model calls until then"))
                if h.agents > 0 { p.append(("Agents", h.agents == 1 ? "1 of its agents holds too" : "\(h.agents) of its agents hold too")) }
            }
        case .idle:
            if let s = row.session { p.append(("Last active", "\(Waiting.ago(s.at)) ago, at \(Limit.clock(s.at))")) }
        case .local:
            if let x = row.local {
                p.append(("Runs", "Only on this Mac, in \(x.whereWords)" + (x.inDesktop ? ", under This computer" : "")
                          + ". Your phone and the Claude app's list don't show it."))
                p.append(("Now", x.pending ? "Open, and Claude is in a reply. It moves when the reply ends."
                                 : x.busy ? "Open in \(x.whereWords), and Claude is in a reply"
                                 : x.pid != nil ? "Open in \(x.whereWords)" : "Closed"))
                if !x.cwd.isEmpty { p.append(("Folder", x.folder)) }
                p.append(("Last active", "\(Waiting.ago(x.last)) ago, at \(Limit.clock(x.last))"))
            }
        }
        // the folder it works in, which the search finds it by (On this Mac only has it above)
        if row.group != .local, !row.folder.isEmpty { p.append(("Folder", row.folderShort)) }
        return p
    }

    /// What happens when a wait ends: the session comes back and tells the person the ways checked, or, with alerts
    /// off (for every session, or this session's own), its message stays on the session here.
    static func then(_ w: Waits.Wait, _ r: Reach.Settings, alerts: Bool = true) -> String {
        let out = r.alerts && !r.ways.isEmpty
        if w.cse.isEmpty {
            return out ? "You get a message by \(Reach.summary(r)); open the session yourself."
                       : "The Kit keeps its message here; open the session yourself."
        }
        if !alerts { return "Comes back to your list; its alerts are off, so its message stays here, on the session." }
        return "Comes back to your list; " + Reach.then(r) + "."
    }

    /// An email reply wait whose thread the person replied in: when, and that the wait goes on. Their own reply does
    /// not end it; the other person's reply, or the deadline, does.
    static func repliedWords(_ at: Date) -> String {
        Limit.clock(at) + ", in its thread. It still waits for their reply, until its deadline."
    }

    /// "Since 8:01 AM: the Workrouter connector did not load … The Kit tries again every 10 min."
    static func failingWords(_ w: Waits.Wait) -> String {
        (w.failingSince.map { "Since \(Limit.clock($0)): " } ?? "") + w.failing + ". The Kit tries again every 10 min; the deadline still brings the session back."
    }

    /// Messages kept in the Kit for this session (Kept): what it, or the Kit for it, would have sent you with alerts on.
    /// The newest 5 of the last 7 days; the Events page has each one too. Not a warning: alerts off is a choice.
    @ViewBuilder var messages: some View {
        if let newest = row.kept.first {
            VStack(alignment: .leading, spacing: 6) {
                Text("Messages").font(K.font(12.5, true))
                ForEach(row.kept.prefix(5)) { m in
                    Box {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack(alignment: .firstTextBaseline) {
                                Text(m.subject).font(K.font(12.5, true)).fixedSize(horizontal: false, vertical: true)
                                Spacer(minLength: 6)
                                Text(Inbox.day(m.at)).font(K.font(12)).foregroundColor(K.steel)
                            }
                            Text(m.body).font(K.font(12.5)).fixedSize(horizontal: false, vertical: true)
                            if !m.link.isEmpty, let u = URL(string: m.link) {
                                Link(destination: u) { Text(m.link).font(K.font(12)).underline().foregroundColor(K.ink).lineLimit(1).truncationMode(.middle) }
                            }
                            // the person answered it themselves, where it is about: it is handled
                            if let r = m.replied {
                                StatusChip(text: Kept.youReplied(r), good: true)
                                    .help(Kept.repliedTip(m.repliedWhere))
                                    .padding(.top, 2)
                            }
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 7)
                    }
                }
                Text(Kept.notSent(newest.why) + (row.kept.count > 5 ? " \(row.kept.count - 5) older ones are on the Events page." : " Each one is on the Events page too."))
                    .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
            }
            .padding(.top, 16)
        }
    }

    /// A session with several waits, or one that waits while it needs the person, works or holds: each wait, with its
    /// deadline, its reason and how the Kit checks it. Then what the person can do with them.
    @ViewBuilder var waits: some View {
        let also = row.group != .waits
        if also, !row.waits.isEmpty { Text("Also waits on someone else").font(K.font(12.5, true)).padding(.top, 16) }
        if also || row.waits.count > 1 {
            ForEach(row.waits, id: \.id) { w in
                Box {
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(alignment: .firstTextBaseline) {
                            Text(w.what + (w.from.isEmpty ? "" : ", from \(w.from)")).font(K.font(12.5, true)).fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 6)
                            if row.waits.count > 1 {
                                Button("Stop") { KitActions.stopWaits([w.id], origin: .window) { _ in model.changed() } }
                                    .controlSize(.small).help("Drops this wait only. The session's other waits stay.")
                            }
                        }
                        if let by = w.by {
                            Text("Deadline " + Inbox.longDay(by)).font(K.font(12.5)).foregroundColor(by < Date() ? K.warnText : K.ink)
                        }
                        if let r = w.replied {
                            Text("You replied " + DetailView.repliedWords(r)).font(K.font(12.5)).fixedSize(horizontal: false, vertical: true)
                        }
                        if !w.why.isEmpty { Text(w.why).font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true) }
                        Text(Inbox.checks(w)).font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
                        if !w.failing.isEmpty {
                            Text("Check failing. " + DetailView.failingWords(w)).font(K.font(12)).foregroundColor(K.warnText).fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 7)
                }
                .padding(.top, 8)
            }
        }
        if let w = row.wait {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    if row.archived {
                        Button(model.bringing == w.cse ? "Unarchiving…" : "Unarchive") { model.bringBack(id: w.cse, title: row.title) }
                            .disabled(model.bringing != nil)
                            .help("Puts the session back in your list and sends it nothing. The Kit still watches for its waits.")
                    }
                    Button("Stop watching") { KitActions.stopWaits((row.waits.isEmpty ? [w] : row.waits).map(\.id), origin: .window) { _ in model.changed() } }
                        .help("The Kit stops watching for " + (row.waits.count > 1 ? "all its waits" : "this wait") + ". It sends the session nothing.")
                }
                if let n = model.backNote, n.id == w.cse, -n.at.timeIntervalSinceNow < 300 {
                    Text(n.words).font(K.font(12.5)).foregroundColor(n.ok ? K.ink : K.warnText).fixedSize(horizontal: false, vertical: true)
                }
                if w.kind == "pr", !w.url.isEmpty {
                    Button { Waiting.open(w.url) } label: { Label("Open the pull request", systemImage: "arrow.up.right").labelStyle(TrailingIcon()) }
                }
            }
            .controlSize(K.control)
            .padding(.top, 12)
        }
    }

    @ViewBuilder var actions: some View {
        if let x = row.local {
            moveActions(x)
        } else if let h = row.hold {
            // the session's own setting below is the one control: to go on now, set it to Always use credits
            Text((h.hold ? "Holds at \(h.at)% until \(Limit.clock(h.until))." : "Waits at the \(h.limit) limit until \(Limit.clock(h.until)).")
                 + " To go on now, set this session to Always use credits below.")
                .font(K.font(12.5)).fixedSize(horizontal: false, vertical: true)
                .padding(.top, 12)
        }
    }

    /// On this Mac only: move it to Remote Control. A session open somewhere runs in one place only, so moving it
    /// closes it there: the Kit asks first. One in a reply moves when the reply ends.
    @ViewBuilder func moveActions(_ x: LocalSessions.Item) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            if !x.pending {
                let moving = model.moving == row.id
                HStack(spacing: 8) {
                    Button(moving ? "Moving…" : "Move to Remote Control") { if x.pid != nil { model.confirmMove = row.id } else { startMove(x) } }
                        .buttonStyle(GreenButtonStyle())
                        .disabled(model.moving != nil)
                        .help("Starts this session again with Remote Control, with its whole conversation, in the same folder on this Mac.")
                    if moving { ProgressView().controlSize(.small) }
                }
            }
            Text("It keeps its whole conversation and its folder on this Mac. Then it shows on your phone and in the Claude app, and the Kit keeps it running after a restart."
                 + (x.inDesktop ? " The old entry stays under This computer in the desktop app: archive it there." : ""))
                .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
        }
        .controlSize(K.control)
        .padding(.top, 12)
        .alert(x.busy ? "Move \"\(x.title)\" when Claude finishes this reply?" : "Close \"\(x.title)\" in \(x.whereWords) and move it?",
               isPresented: Binding(get: { model.confirmMove == row.id }, set: { if !$0 { model.confirmMove = nil } })) {
            Button(x.busy ? "Move When the Reply Ends" : "Close and Move") { startMove(x) }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text(x.busy ? "Claude is in a reply in \(x.whereWords). When the reply ends, the session closes there and opens with Remote Control, with its whole conversation."
                        : "A session runs in one place only. It closes in \(x.whereWords) and opens with Remote Control, with its whole conversation.")
        }
    }

    func startMove(_ x: LocalSessions.Item) {
        model.moving = row.id
        model.moveNote = nil
        LocalSessions.move(x) { [model] ok, words in
            model.moving = nil
            model.moveNote = (ok, words, Date())
            model.changed()
        }
    }

    /// A working session's latest progress check-in, whole, with when the Kit wrote it.
    func checkin(_ n: Checkins.Note) -> some View {
        let ago = Waiting.ago(n.at)
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline) {
                Text("Last check-in").font(K.font(12.5, true))
                Spacer()
                Text((ago == "just now" ? "Just now" : ago + " ago") + ", at " + Limit.clock(n.at)).font(K.font(12)).foregroundColor(K.steel)
            }
            Box {
                Text(n.text).font(K.font(12.5)).fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 10).padding(.vertical, 7)
            }
            Text("A new one every 15 min while the work runs. Each one is also on the Events page.")
                .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.top, 20)
    }

    func effort(_ s: Session) -> some View {
        let auto = Binding<Bool>(get: { !s.manual }, set: { on in
            KitActions.setAuto(cse: s.id, on: on, origin: .window) { _ in
                model.controller?.refreshIcon()
                model.changed()
            }
        })
        return VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text("Effort").font(K.font(12.5, true))
                Spacer()
                Toggle(isOn: auto) { Text("Auto").font(K.font(12.5)) }
                    .toggleStyle(.switch).controlSize(.mini)
                    .help(s.manual ? "Manual: you set this session's effort. Turn on to let Claude pick it again."
                                   : "On: Claude picks this session's effort for each task.")
            }
            Segments(options: K.levels.map { ($0, levelNames[$0]!) }, value: s.level) { level in
                guard level != s.level || !s.manual else { return }
                // as in the Claude app's effort picker: the session goes to Manual at the level picked
                KitActions.setLevel(cse: s.id, level: level, origin: .window) { _ in
                    model.changed()
                    model.controller?.refreshIcon()
                }
            }
            Text(s.manual ? "Manual: you set the effort. Pick a level, or turn Auto on to let Claude pick it."
                 : s.reason.isEmpty ? "Auto: Claude picks the level for each task. Pick one to set it yourself."
                 : "Why \(levelNames[s.level] ?? s.level): \(s.reason)")
                .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.top, 20)
    }

    /// Levels Claude can pick for this session and the agents it starts: Same as Settings (on a builder, Same as its lead),
    /// with the range that has now (as the usage limit menu shows its setting), or its own From and To levels, which
    /// replace it. On a lead the line under it says how many builders have the same range.
    /// An end picked past the other end moves the other end with it, as in Settings (State.effortRange(_:from:to:)).
    func levelRange(_ s: Session) -> some View {
        let lead = row.lead
        let follows = lead?.range ?? model.snap.effortRange   // what Same as its lead, or Same as Settings, gives now
        func name(_ l: String) -> String { levelNames[l] ?? l }
        func words(_ r: (min: String, max: String)) -> String { r.min == r.max ? name(r.min) + " only" : name(r.min) + " to " + name(r.max) }
        func set(_ r: (min: String, max: String)?) {
            KitActions.setRange(cse: s.id, range: KitActions.Range(r), origin: .window) { _ in model.changed() }
        }
        // Its own levels starts from the range it has now; Same as Settings (or its lead) removes the session's own range
        let pick = Binding<String>(get: { s.ownRange == nil ? "follow" : "own" }, set: { v in
            if v == "follow" { set(nil) } else if s.ownRange == nil { set(follows) }
        })
        func end(from: String? = nil, to: String? = nil) {
            // from the state, not the row: the row loads off the main thread, and a quick second pick would undo the first
            set(State.effortRange(State.sessionEffortRange(s.id) ?? follows, from: from, to: to))
        }
        func menu(_ label: String, _ value: String, _ set: @escaping (String) -> Void) -> some View {
            Picker(label, selection: Binding(get: { value }, set: set)) {
                ForEach(K.levels, id: \.self) { Text(name($0)).tag($0) }
            }
            // shrinks with a narrow panel, so the From and to labels keep their room
            .labelsHidden().pickerStyle(.menu).frame(minWidth: 70, maxWidth: 160)
        }
        let r = s.ownRange ?? follows
        return VStack(alignment: .leading, spacing: 6) {
            Text("Levels Claude can pick").font(K.font(12.5, true))
            Picker("Levels Claude can pick", selection: pick) {
                Text("Same as \(lead == nil ? "Settings" : "its lead") (\(words(follows)))").tag("follow")
                Text("Its own levels").tag("own")
            }
            .labelsHidden()
            .pickerStyle(.menu)
            if let own = s.ownRange {
                HStack(spacing: 8) {
                    Text("From").foregroundColor(K.steel).lineLimit(1).fixedSize()
                    menu("From", own.min) { end(from: $0) }
                        .help("The lowest level Claude can pick for this session. Pick one above the highest level and the highest level moves up too.")
                    Text("to").foregroundColor(K.steel).lineLimit(1).fixedSize().padding(.leading, 4)
                    menu("To", own.max) { end(to: $0) }
                        .help("The highest level Claude can pick for this session. Pick one below the lowest level and the lowest level moves down too.")
                    Spacer()
                }
                .font(K.font(12.5))
            }
            let from: String = lead?.range != nil ? "its lead" : "Settings"
            let n = row.followers.range
            let who: String = s.ownRange == nil ? (from == "Settings" ? "Settings: " : "From its lead: ") : n > 0 ? "Its own: " : "Only this session: "
            let levels: String = r.min == r.max ? "only \(name(r.min))" : "from \(name(r.min)) to \(name(r.max))"
            let tail: String = s.ownRange == nil ? "." : ", whatever \(lead == nil ? "Settings" : "its lead") says."
            Text(who + "Auto effort and its agents pick " + levels + tail + " A level you pick yourself can be any level." + alsoBuilders(n))
                .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.top, 20)
    }

    /// On a builder: its lead, which a click shows. With no lead in the list, the name only.
    @ViewBuilder var builderOf: some View {
        if let up = row.leads.first(where: { model.snapHas($0.id) }) {
            Button { model.open(up.id) } label: {
                (Text("Builder of ").foregroundColor(K.steel) + Text(up.title).underline()).font(K.font(12.5))
                    .multilineTextAlignment(.leading).fixedSize(horizontal: false, vertical: true)
            }
            .buttonStyle(.plain)
            .help("Shows its lead.")
        } else if let up = row.leads.first, !up.title.isEmpty {
            Text("Builder of \(up.title), which is not in the list").font(K.font(12.5)).foregroundColor(K.steel)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    /// On a lead: its builders, idle ones too, each with its state, its time, what it says and its agents. A click shows
    /// its panel.
    @ViewBuilder var builders: some View {
        let mine = model.snap.builders(of: row)
        if !mine.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                HStack(alignment: .firstTextBaseline) {
                    Text("Builders").font(K.font(12.5, true))
                    Spacer()
                    Text(Inbox.states(mine)).font(K.font(12)).foregroundColor(K.steel)
                }
                Box {
                    ForEach(Array(mine.enumerated()), id: \.element.id) { i, b in
                        if i > 0 { Hairline() }
                        Button { model.open(b.id) } label: {
                            VStack(alignment: .leading, spacing: 3) {
                                HStack(alignment: .firstTextBaseline, spacing: 6) {
                                    StateMark(group: b.group)
                                    Text(b.work.nilIfEmpty ?? b.title).font(K.font(12.5, true)).multilineTextAlignment(.leading)
                                        .fixedSize(horizontal: false, vertical: true)
                                    Spacer(minLength: 6)
                                    Text(b.timeWords).font(K.font(12, b.late)).foregroundColor(b.late ? K.warnText : K.steel).fixedSize()
                                }
                                if !b.says.isEmpty {
                                    Text(b.says).font(K.font(12)).foregroundColor(b.group == .needs || b.subWarn ? K.warnText : K.steel)
                                        .multilineTextAlignment(.leading).lineLimit(2).padding(.leading, StateMark.width + 6)
                                }
                                if !b.agentsWords.isEmpty {
                                    Text(b.agentsWords + " running").font(K.font(12)).foregroundColor(K.steel).padding(.leading, StateMark.width + 6)
                                }
                            }
                            .padding(.horizontal, 10)
                            .padding(.vertical, 7)
                            .contentShape(Rectangle())
                        }
                        .buttonStyle(.plain)
                        .help("Shows this builder: " + b.title)
                    }
                }
            }
            .padding(.top, 20)
        }
    }

    /// The session's agents: each one's level, whether it runs, and why it has that level. Running ones first, then the
    /// newest finished (5, or all of them once opened).
    func agents(_ all: [Agents.Item]) -> some View {
        let open = model.agentsOpen.contains(row.id)
        let run = all.filter(\.running), fin = all.filter { !$0.running }
        let rows = run + (open ? fin : Array(fin.prefix(5)))
        return VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .firstTextBaseline) {
                Text("Agents").font(K.font(12.5, true))
                Spacer()
                Text(Agents.counts(all)).font(K.font(12)).foregroundColor(K.steel)
            }
            Box {
                ForEach(Array(rows.enumerated()), id: \.element.id) { i, a in
                    if i > 0 { Hairline() }
                    VStack(alignment: .leading, spacing: 3) {
                        HStack(alignment: .firstTextBaseline, spacing: 6) {
                            AgentMark(agent: a)
                            Text(a.desc.isEmpty ? a.typeName : a.desc).font(K.font(12.5, true))
                                .foregroundColor(a.running ? K.ink : K.steel).fixedSize(horizontal: false, vertical: true)
                            Spacer(minLength: 6)
                            if a.levelName != nil { LevelChip(level: a.level, manual: false, dim: !a.running, tip: a.tip).fixedSize() }
                        }
                        Text(a.typeName + " · " + (a.lost ? "ended; the Kit did not see when" : a.timeWords)).font(K.font(12)).foregroundColor(K.steel)
                            .padding(.leading, K.z(16))
                        if !a.why.isEmpty {
                            Text(a.why).font(K.font(12)).fixedSize(horizontal: false, vertical: true)
                                .padding(.leading, K.z(16))
                        }
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 7)
                    .help(a.tip)
                }
                if fin.count > 5 {
                    Hairline()
                    Button(open ? "Show the newest 5 finished" : "Show all \(fin.count) finished") { model.toggleAgents(row.id) }
                        .controlSize(.small)
                        .padding(.horizontal, 10).padding(.vertical, 7)
                }
            }
            Text(all.contains(where: \.isFork)
                 ? "A fork always runs at the session's level, also when that level changes. The Kit stops forks, except while Auto effort is off or the session is on Manual. Every other agent keeps the level it starts with until it ends."
                 : "Each agent keeps the level it starts with until it ends, also when the session's level changes.")
                .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.top, 20)
    }

    /// On a lead, after the line under a setting: that it counts for its builders too, and for how many.
    func alsoBuilders(_ n: Int) -> String { n == 0 ? "" : n == 1 ? " This setting also applies to its builder." : " This setting also applies to its \(n) builders." }

    func usage(_ t: Limit.Target) -> some View {
        let mode = Limit.mode(t)
        var choices = Limit.holdChoices
        if case .hold(let n) = mode, !choices.contains(n) { choices = (choices + [n]).sorted() }
        let pick = Binding<String>(get: { tag(mode) }, set: { v in
            let m: Limit.Mode = v == "follow" ? .follow : v == "credits" ? .credits : .hold(Int(v.dropFirst(5)) ?? Limit.defaultHold)
            KitActions.setLimit(cse: t.cse, sid: t.sid, mode: m, origin: .window) { _ in model.changed() }
        })
        return VStack(alignment: .leading, spacing: 6) {
            Text("At the usage limit").font(K.font(12.5, true))
            Picker("At the usage limit", selection: pick) {
                Text("Same as \(row.lead == nil ? "Settings" : "its lead") (" + (row.lead?.limit ?? .follow).short(creditsAll: model.snap.creditsAll) + ")").tag("follow")
                Text("Always use credits").tag("credits")
                Divider()
                ForEach(choices, id: \.self) { n in Text("Never use credits; hold at \(n)%").tag("hold:\(n)") }
            }
            .labelsHidden()
            .pickerStyle(.menu)
            Text(usageWords(mode) + alsoBuilders(row.followers.limit)).font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.top, 20)
    }

    /// The session's alerts, the same switch as the bell on its row: on, it reaches the person the Reach me by ways; off,
    /// nothing about it goes out.
    func alerts(_ on: Bool) -> some View {
        let pick = Binding<Bool>(get: { on }, set: { model.setAlerts(row, on: $0) })
        let ways = model.snap.reach.ways
        return VStack(alignment: .leading, spacing: 6) {
            HStack {
                Label { Text("Alerts").font(K.font(12.5, true)) } icon: {
                    Image(systemName: on ? "bell" : "bell.slash").font(.system(size: 12 * K.zoom)).foregroundColor(on ? K.steel : K.ink)
                }
                Spacer()
                Toggle(isOn: pick) { Text(on ? "On" : "Off").font(K.font(12.5)) }
                    .toggleStyle(.switch).controlSize(.mini)
                    .accessibilityLabel("Alerts")
                    .help(on ? "Turn off to keep this session's messages here, on the session." : "Turn on to let this session reach you the ways set under Reach me by.")
            }
            Text(!on ? "Off, as each session starts: nothing about it goes out, not even a Needs you reminder. Its messages stay here, on the session."
                 : !model.snap.reach.alerts ? "On, but Alerts are off for every session under Reach me by in Settings, so its messages stay here."
                 : ways.isEmpty ? "On, but no way is checked under Reach me by in Settings."
                 : "On: it reaches you by \(Reach.summary(model.snap.reach)), as set under Reach me by in Settings.")
                .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
        }
        .padding(.top, 20)
    }

    func tag(_ m: Limit.Mode) -> String {
        switch m { case .follow: return "follow"; case .credits: return "credits"; case .hold(let n): return "hold:\(n)" }
    }

    func usageWords(_ m: Limit.Mode) -> String {
        switch m {
        case .follow:
            if let its = row.lead?.limit, its != .follow {
                let w = its == .credits ? "goes on with usage credits at the limit." : usageWords(its)
                return "From its lead: " + w.prefix(1).lowercased() + w.dropFirst()
            }
            return model.snap.creditsAll ? "Settings: go on with usage credits at the limit."
                                         : "Settings: hold at the limit, and go on by itself when it resets."
        case .credits: return "Goes on with usage credits at the limit, whatever \(row.lead == nil ? "Settings" : "its lead") says."
        case .hold(let n): return n >= 100
            ? "Never uses usage credits. At the limit it holds with no model calls, and goes on by itself when the limit resets."
            : "Never uses usage credits. When the 5-hour or weekly limit reaches \(n)%, it holds with no model calls, and goes on by itself when the limit resets under \(n)%."
        }
    }
}

/// A session's facts in a box: a name on the left, its value on the right, a hairline between rows.
struct FactsBox: View {
    let pairs: [(String, String)]
    var body: some View {
        Box {
            ForEach(Array(pairs.enumerated()), id: \.offset) { i, p in
                if i > 0 { Hairline() }
                HStack(alignment: .top, spacing: 10) {
                    Text(p.0).foregroundColor(K.steel).frame(width: K.z(84), alignment: .leading)
                    Text(p.1).fixedSize(horizontal: false, vertical: true).textSelection(.enabled)
                    Spacer(minLength: 0)
                }
                .font(K.font(12.5))
                .padding(.horizontal, 10)
                .padding(.vertical, 7)
            }
        }
    }
}

struct TrailingIcon: LabelStyle {
    func makeBody(configuration: Configuration) -> some View {
        HStack(spacing: 5) { configuration.title; configuration.icon.font(.system(size: 11, weight: .semibold)) }
    }
}

struct StatusChip: View {
    let text: String
    var warn = false
    /// A thing that is done, such as a message the person replied to: the good status's dot and words.
    var good = false
    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(warn ? K.warnMark : good ? K.goodText : K.gray).frame(width: 6, height: 6)
            Text(text).font(K.font(12, true)).foregroundColor(warn ? K.warnText : good ? K.goodText : K.steel).lineLimit(1)
        }
        .padding(.horizontal, 9)
        .frame(height: 22)
        .background(K.card, in: Capsule())
        .overlay(Capsule().strokeBorder(K.line))
    }
}

/// A choice among a few, the chosen one in ink (the guide's mark for a chosen option).
struct Segments: View {
    let options: [(String, String)]
    let value: String
    let pick: (String) -> Void
    var body: some View {
        HStack(spacing: 2) {
            ForEach(options, id: \.0) { o in
                let on = o.0 == value
                Button { pick(o.0) } label: {
                    Text(o.1).font(K.font(12, on))
                        .foregroundColor(on ? Color(nsColor: Tokens.card) : K.ink)
                        .frame(maxWidth: .infinity).frame(height: K.z(24))
                        .background(on ? K.ink : .clear, in: RoundedRectangle(cornerRadius: 5))
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(on ? .isSelected : [])
            }
        }
        .padding(2)
        .background(K.track, in: RoundedRectangle(cornerRadius: 7))
    }
}

// MARK: search

/// The top bar's search, on every page: every session, archived ones too (Search). Its × and Escape clear it, and the
/// page it was on shows again; Edit > Search Sessions (Command-F) gives it the keyboard.
struct SearchField: View {
    @ObservedObject var model: KitModel
    @FocusState private var focused: Bool
    var body: some View {
        HStack(spacing: 6) {
            Image(systemName: "magnifyingglass").foregroundColor(K.steel)
            TextField("Search sessions", text: $model.search)
                .textFieldStyle(.plain).font(K.font(13))
                .focused($focused)
                .onExitCommand { model.clearSearch() }
                .accessibilityLabel("Search sessions")
            if !model.search.isEmpty {
                Button { model.clearSearch() } label: { Image(systemName: "xmark.circle.fill").foregroundColor(K.steel) }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Clear search")
                    .help("Clears the search, and \(Header.name(model.page)) shows again. Escape does the same.")
            }
        }
        .padding(.horizontal, 8)
        .frame(width: K.z(220), height: K.z(28))
        .background(K.card, in: RoundedRectangle(cornerRadius: 6))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(focused ? K.green : K.gray, lineWidth: focused ? 2 : 1))
        .help("Finds any session, archived ones too: by its name, folder, waits, check-in or messages. Command-F")
        .onChange(of: model.findTick) { focused = true }
    }
}

/// What the top bar's search found, over the page it was on: the Sessions page's groups and rows, with their counts,
/// then Archived, the archived sessions this Mac can bring back. The picked one shows on the right in its own panel: a
/// session as on the Sessions page, an archived one with Open and Unarchive, as on the Archived page.
struct SearchPage: View {
    @ObservedObject var model: KitModel
    var body: some View {
        let f = model.found
        let pick = model.picked?.key
        HStack(spacing: 0) {
            ScrollView {
                // lazy: only the rows on the screen are drawn, so a key typed stays quick with hundreds found
                LazyVStack(alignment: .leading, spacing: 0) {
                    MoveNote(model: model)
                    BackNote(model: model)
                    if f.isEmpty {
                        VStack(alignment: .leading, spacing: 8) {
                            Text("No session matches \u{201C}\(model.search.trimmingCharacters(in: .whitespaces))\u{201D}.")
                            Text("The search looks at every session, archived ones too: its name, folder, waits, last check-in and the messages kept in the Kit. An archived session from another computer or the cloud is not here: the Claude app's archive has it.")
                                .font(K.font(12)).fixedSize(horizontal: false, vertical: true)
                        }
                        .foregroundColor(K.steel).padding(.top, 24).padding(.horizontal, 8)
                    }
                    ForEach(f.groups, id: \.group) { g in
                        GroupHeader(group: g.group, count: Inbox.count(g.group, in: f.groups.flatMap(\.blocks)))
                        ForEach(Array(g.blocks.enumerated()), id: \.element.id) { i, b in
                            // each block one step in on its own (underHeading), so the list stays lazy
                            if i > 0 { BlockView.gap(g.blocks[i - 1], b, selected: pick, inSearch: true).underHeading() }
                            BlockView(model: model, block: b, selected: pick, inSearch: true) { model.searchPick = $0 }
                                .underHeading()
                        }
                    }
                    if !f.archived.isEmpty {
                        ListHeader(icon: "archivebox", title: "Archived", count: f.archived.count, column: "Last active", trailing: RowView.afterTime)
                        ForEach(Array(f.archived.enumerated()), id: \.element.id) { i, x in
                            let key = "archived:" + x.id
                            if i > 0 && key != pick && "archived:" + f.archived[i - 1].id != pick {
                                Hairline().padding(.horizontal, 10).underHeading()
                            } else if i > 0 { Color.clear.frame(height: 1) }
                            ArchivedRow(item: x, selected: key == pick, inSearch: true)
                                .underHeading()
                                .onTapGesture { model.searchPick = key }
                        }
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, 16)
            }
            DetailEdge()
            Group {
                switch model.picked {
                case .row(let r)?: DetailView(model: model, row: r).id(r.id)
                case .archived(let x)?: ArchivedDetail(model: model, item: x).id("archived:" + x.id)
                case nil: Color.clear
                }
            }
            .detailWidth()
            .frame(maxHeight: .infinity)
            .background(K.panel)
        }
    }
}

// MARK: archived

/// The archived sessions this Mac can bring back, by the day each was last active; the selected one on the right,
/// with Open and Unarchive, as on the Sessions page. The top bar's search finds them too, with every other session.
struct ArchivedPage: View {
    @ObservedObject var model: KitModel
    var body: some View {
        HStack(spacing: 0) {
            ScrollView {
                VStack(alignment: .leading, spacing: 0) {
                    BackNote(model: model)
                    let days = model.archivedDays
                    if days.isEmpty {
                        Text(model.archived.at == nil ? "Reading the archived sessions…" : "No archived sessions that this Mac can bring back.")
                            .foregroundColor(K.steel).padding(.top, 24).padding(.leading, 8)
                    }
                    ForEach(days, id: \.day) { d in
                        ListHeader(icon: "calendar", title: d.day, count: d.items.count, column: "Last active")
                        VStack(alignment: .leading, spacing: 0) {
                            ForEach(Array(d.items.enumerated()), id: \.element.id) { i, x in
                                if i > 0 && x.id != model.archivedSelected && d.items[i - 1].id != model.archivedSelected {
                                    Hairline().padding(.horizontal, 10)
                                } else if i > 0 { Color.clear.frame(height: 1) }
                                ArchivedRow(item: x, selected: x.id == model.archivedSelected).onTapGesture { model.archivedSelected = x.id }
                            }
                        }
                        .underHeading()
                    }
                    if model.archived.at != nil {
                        Text("A session from another computer or the cloud is not here: its conversation is not on this Mac. The Claude app's archive has it.")
                            .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
                            .padding(.top, 20).padding(.horizontal, 8)
                    }
                }
                .padding(.horizontal, 16)
                .padding(.top, 8)
                .padding(.bottom, 16)
            }
            DetailEdge()
            Group {
                if let x = model.archivedItem { ArchivedDetail(model: model, item: x).id(x.id) } else {
                    Text("Pick a session to see it here.")
                        .foregroundColor(K.steel).multilineTextAlignment(.center).padding(.horizontal, 16)
                        .frame(maxWidth: .infinity, maxHeight: .infinity)
                }
            }
            .detailWidth()
            .background(K.panel)
        }
    }
}

struct ArchivedRow: View {
    let item: Archived.Item
    let selected: Bool
    /// Among what the search found: the day with the time, since no day heading is over it, what it was doing (else its
    /// folder), and the time where the Sessions page's rows have theirs, before their bell's column.
    var inSearch = false
    var body: some View {
        let sub = inSearch ? item.doing.nilIfEmpty ?? Search.home(item.folder) : item.doing
        HStack(spacing: RowView.bellGap) {
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(item.title).font(K.font(13.5, true)).lineLimit(1)
                    if !sub.isEmpty {
                        Text(sub).font(K.font(12)).foregroundColor(K.steel).lineLimit(1).truncationMode(.tail)
                    }
                }
                Spacer(minLength: 8)
                Text(inSearch ? Inbox.day(item.at) : ArchivedRow.time(item.at)).font(K.font(12)).foregroundColor(K.steel)
            }
            if inSearch { Color.clear.frame(width: RowView.bellColumn, height: 1) }
        }
        .padding(.leading, RowView.lead)
        .padding(.trailing, inSearch ? RowView.edge : K.z(10))
        .padding(.vertical, K.z(6))
        .frame(minHeight: K.z(44))
        .background(selected ? K.wash : .clear, in: RoundedRectangle(cornerRadius: 6))
        .contentShape(Rectangle())
        .accessibilityElement(children: .combine)
        .accessibilityAddTraits(selected ? [.isButton, .isSelected] : .isButton)
    }

    /// The time of day: the day is the group's heading.
    static func time(_ d: Date) -> String {
        let f = DateFormatter()
        f.dateFormat = "h:mm a"
        return f.string(from: d)
    }
}

/// One archived session: Open, and Unarchive, which unarchives it on the same link with its whole conversation.
struct ArchivedDetail: View {
    @ObservedObject var model: KitModel
    let item: Archived.Item

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 0) {
                HStack(alignment: .top, spacing: 8) {
                    VStack(alignment: .leading, spacing: 6) {
                        Text(item.title).font(K.font(19, true)).fixedSize(horizontal: false, vertical: true)
                        StatusChip(text: "Archived")
                    }
                    Spacer()
                    Button { Waiting.open(item.url, id: item.id) } label: { Label("Open", systemImage: "arrow.up.right").labelStyle(TrailingIcon()) }
                        .controlSize(K.control)
                        .help("Opens this session in the Claude app. It stays archived.")
                }
                FactsBox(pairs: pairs).padding(.top, 12)
                actions
            }
            .padding(K.z(16))
            .textSelection(.enabled)
        }
        .controlSize(K.control)
    }

    var pairs: [(String, String)] {
        var p: [(String, String)] = [("Last active", Inbox.longDay(item.at))]
        if !item.doing.isEmpty { p.append(("Was doing", item.doing)) }
        p.append(("Folder", item.folderShort.isEmpty ? "Not known" : item.folderShort))
        return p
    }

    @ViewBuilder var actions: some View {
        let busy = model.bringing == item.id
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Button(busy ? "Unarchiving…" : "Unarchive") { model.bringBack(item) }
                    .buttonStyle(GreenButtonStyle())
                    .disabled(model.bringing != nil)
                    .help("Unarchives this session and starts it again on the same link, with its whole conversation.")
                if busy { ProgressView().controlSize(.small) }
            }
            Text("It goes back to your list in the Claude app and on the Sessions page, on the same link, with its whole conversation. Nothing is sent to it.")
                .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
        }
        .controlSize(K.control)
        .padding(.top, 12)
    }
}

// MARK: settings

struct SettingsPage: View {
    @ObservedObject var model: KitModel
    var f: MenuFacts { model.facts }
    var c: Controller? { model.controller }

    var body: some View {
        ScrollView {
            if !model.factsRead {
                ProgressView().controlSize(.small).padding(.top, 40).frame(maxWidth: .infinity)
            } else {
                HStack(alignment: .top, spacing: 24) {
                    VStack(alignment: .leading, spacing: 0) { effort; usage; reach; phone }.frame(maxWidth: .infinity)
                    VStack(alignment: .leading, spacing: 0) { sessions; chrome; mac }.frame(maxWidth: .infinity)
                }
                .padding(.horizontal, 28)
                .padding(.top, 8)
                .padding(.bottom, 24)
                .textSelection(.enabled)
            }
        }
    }

    func heading(_ s: String) -> some View {
        Text(s).font(K.font(12, true)).foregroundColor(K.steel).padding(.top, 16).padding(.bottom, 6).padding(.leading, 2)
    }

    /// A switch, saved at once through the menu's own action.
    func memoryGuardWords(_ m: MemoryGuard.Mode) -> String {
        switch m {
        case .on: return "Stops a new agent, builder or heavy job while this Mac is near its memory limit."
        case .critical: return "Stops a new agent, builder or heavy job only at critical memory pressure."
        case .off: return "Stops nothing. A full swap can restart this Mac."
        }
    }

    func toggle(_ title: String, _ desc: String?, _ on: Bool, enabled: Bool = true, help: String = "", _ act: @escaping () -> Void) -> some View {
        SettingRow(title: title, desc: desc) {
            Toggle(title, isOn: Binding(get: { on }, set: { _ in act(); model.changed() }))
                .labelsHidden().toggleStyle(.switch).controlSize(.small).disabled(!enabled)
        }
        .help(help)
    }

    @ViewBuilder var effort: some View {
        heading("Effort")
        Box {
            toggle("Auto effort", f.paused ? "Off: every session keeps the level it has." : "Claude picks each session's effort for each task.",
                   !f.paused) { c?.togglePaused() }
            Hairline()
            SettingRow(title: "Model that picks the level", desc: "Haiku is faster and cheaper; Sonnet is slower and smarter.") {
                if f.models.isEmpty { Text("Not listed yet").foregroundColor(K.steel) } else {
                    Picker("Model", selection: Binding(get: { f.model }, set: { State.setModel($0); model.changed() })) {
                        ForEach(f.models, id: \.id) { m in Text(m.label).tag(m.id) }
                    }
                    .labelsHidden().pickerStyle(.menu).frame(width: 150)
                }
            }
            Hairline()
            levelRange
            if !f.claudeFound {
                Hairline()
                SettingRow(title: "Claude Code isn't installed", desc: "Sttark Claude Kit needs it at ~/.local/bin/claude.", warn: true) { EmptyView() }
            }
        }
    }

    /// Levels Claude can pick: the lowest and highest level Auto effort and agents may get. An end picked past the
    /// other end moves the other end with it (State.effortRange(_:from:to:)).
    var levelRange: some View {
        let now = (min: f.effortMin, max: f.effortMax)
        func pick(from: String? = nil, to: String? = nil) {
            // from the state, not the facts: they load off the main thread, and a quick second pick would undo the first
            let r = State.effortRange(State.effortRange, from: from, to: to)
            State.setEffortRange(r.min, r.max)
            model.changed()
        }
        func menu(_ name: String, _ value: String, _ set: @escaping (String) -> Void) -> some View {
            Picker(name, selection: Binding(get: { value }, set: set)) {
                ForEach(K.levels, id: \.self) { Text(levelNames[$0]!).tag($0) }
            }
            .labelsHidden().pickerStyle(.menu).fixedSize()
        }
        // as a SettingRow, with the two menus on a line of their own under the words: beside them the words had no room
        return VStack(alignment: .leading, spacing: 2) {
            Text("Levels Claude can pick").font(K.font(13))
            Text("Auto effort and agents pick only levels in this range, except in a session with its own levels, and its builders. A level you pick yourself can be any level.")
                .font(K.font(12)).foregroundColor(K.steel).fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 8) {
                Text("From").foregroundColor(K.steel).lineLimit(1).fixedSize()
                menu("From", now.min) { pick(from: $0) }
                    .help("The lowest level Claude can pick. Pick one above the highest level and the highest level moves up too.")
                Text("to").foregroundColor(K.steel).lineLimit(1).fixedSize().padding(.leading, 4)
                menu("To", now.max) { pick(to: $0) }
                    .help("The highest level Claude can pick. Pick one below the lowest level and the lowest level moves down too.")
                Spacer()
            }
            .font(K.font(13))
            .controlSize(K.control)
            .padding(.top, 6)
        }
        .padding(.horizontal, K.z(12))
        .padding(.vertical, K.z(9))
        .fixedSize(horizontal: false, vertical: true)
    }

    @ViewBuilder var usage: some View {
        heading("Usage limit")
        Box {
            toggle("Use credits at the usage limit",
                   f.creditsAll ? "On: at your 5-hour or weekly limit, sessions go on with usage credits. A session with its own setting keeps it, and so do its builders."
                                : "Off: at your 5-hour or weekly limit, sessions hold and go on by themselves when it resets. A session with its own setting keeps it, and so do its builders.",
                   f.creditsAll) { c?.toggleCredits() }
        }
    }

    @ViewBuilder var reach: some View {
        heading("Reach me by")
        Box {
            let on = f.reach.alerts
            SettingRow(title: "Alerts", desc: on ? "When a session's wait ends, it tells you the ways checked below."
                                                 : "Off: nothing goes out. Each message stays here, on its session and on the Events page.") {
                Toggle("Alerts", isOn: Binding(get: { on }, set: { Reach.setAlerts($0); model.changed() }))
                    .labelsHidden().toggleStyle(.switch).controlSize(.small)
            }
            .help(on ? "Turn off to keep every message in the Kit. The ways and their settings stay as they are."
                     : "Turn on to send messages the ways checked below again.")
            ForEach(Reach.ways, id: \.self) { way in
                Hairline()
                reachRow(way, alerts: on)
            }
            Hairline()
            HStack {
                Spacer()
                Button("Send a test") { Reach.test() }
                    .disabled(f.reach.ways.isEmpty || !on)
                    .help(on ? "Sends a test message every way that's checked, then says how each went." : "Alerts are off, so nothing is sent.")
            }
            .controlSize(K.control)
            .padding(.horizontal, 12).padding(.vertical, 9)
        }
    }

    /// One way. With alerts off it shows as it is, dimmed and unchangeable, and a missing setting is not a warning.
    func reachRow(_ way: String, alerts: Bool) -> some View {
        let r = f.reach
        let need = Reach.missing(way, r)
        let detail: String = {
            switch way {
            case "email": return r.email
            case "push": return "push to your phone"
            case "chat": return "webhook set"
            case "text": return r.phone
            default: return "click it to open the session"
            }
        }()
        let ask: (() -> Bool)? = way == "email" ? Reach.askEmail : way == "text" ? Reach.askPhone : way == "chat" ? Reach.askChat : nil
        return HStack(spacing: 10) {
            Toggle(isOn: Binding(get: { r.ways.contains(way) }, set: { _ in Reach.pick(way); model.changed() })) {
                Text(Reach.names[way]!).foregroundColor(alerts ? K.ink : K.steel)
            }
            .toggleStyle(.checkbox).font(K.font(13))
            Spacer()
            if let need { Text(need).font(K.font(12)).foregroundColor(alerts ? K.warnText : K.steel) } else { Text(detail).font(K.font(12.5)).foregroundColor(K.steel).lineLimit(1) }
            if let ask {
                Button(need == nil ? "Change…" : "Set…") { _ = ask(); model.changed() }
            }
        }
        .disabled(!alerts)
        .padding(.horizontal, K.z(12))
        .frame(minHeight: K.z(40))
    }

    @ViewBuilder var phone: some View {
        heading("Phone")
        Box {
            PhoneRow(status: model.phone, link: { c?.linkPhone() }, toggle: { c?.toggleKitPhone() })
        }
    }

    @ViewBuilder var sessions: some View {
        heading("Sessions")
        Box {
            SettingRow(title: "Start sessions from the Claude app",
                       desc: f.serverElsewhere ? "A server set up outside Sttark Claude Kit already runs on this Mac."
                       : f.serverState?.0
                       ?? f.serverFolder.map { "Sessions start in " + $0.replacingOccurrences(of: FileManager.default.homeDirectoryForCurrentUser.path, with: "~") }
                       ?? "Start Claude Code sessions on this Mac from the Claude app on your phone or any computer.",
                       warn: f.serverState?.1 ?? false) {
                Toggle("Start sessions from the Claude app", isOn: Binding(get: { f.serverElsewhere || f.serverInstalled },
                                                                          set: { _ in c?.togglePhone(); model.changed() }))
                    .labelsHidden().toggleStyle(.switch).controlSize(.small)
            }
            Hairline()
            toggle("New sessions start on this Mac's server", "New Code sessions in the Claude app start on Remote Control, so your phone and the Kit see them.",
                   f.desktopDefault) { c?.toggleDesktopDefault() }
            Hairline()
            sessionModel
            Hairline()
            toggle("Bypass permissions for server sessions", "Lets sessions on this Mac's server run without asking. The Claude app doesn't offer it.",
                   f.bypass) { c?.toggleBypass() }
            Hairline()
            toggle("Messages from other sessions", "Other sessions on this Mac (a lead, a builder) can send Claude a message that it acts on before you read it.",
                   f.crossSession, help: "Sets Claude Code's crossSessionInbound to accept. Without it, a session in Bypass permissions holds such a message and drops it after 5 minutes. A hold in a repo's settings or in your organization's managed settings still wins.") { c?.toggleCrossSession() }
            Hairline()
            toggle("Name sessions automatically", "A short handle for each session's project or area. Never changes a name you set.",
                   f.names) { c?.toggleNames() }
            Hairline()
            toggle("One session for the same work", "When a new session's first prompt is the work of an open session, Claude asks to send it there.",
                   f.sameWork, help: "At a new session's first prompt only, while other sessions are open on this Mac: one short Haiku call compares them. Send to puts your prompt in that session as if you typed it there; Keep here goes on in the new session. No session is archived.") { c?.toggleSameWork() }
            Hairline()
            toggle("Progress check-ins in the Kit", "While a session works 15 min or more: a short note on its row here and on your phone. No alerts.",
                   f.checkins, help: "Every 15 minutes: what got done, what is next, and anything it is stuck on, with its age. It shows in Sessions and in Kit on your phone, never as a message or notice. Turn it off to save the short Haiku calls.") { c?.toggleCheckins() }
            Hairline()
            toggle("Check-ins in the session",
                   "While a session's work runs in the background: a short check-in in its own chat every 15 min. Each uses a short turn.",
                   f.checkinsChat,
                   help: "When a session sends an agent or a long command to the background, the Kit asks it to set a timer in Claude Code. Every 15 minutes, while its turn is idle, the timer puts a check-in in the session's chat, and the session answers in a line or two, with no new work. When its work ends, the session deletes the timer. This works in every session on this Mac. Turn it off to save those turns.") { c?.toggleCheckinsChat() }
            Hairline()
            toggle("Sttark working rules", "Rules in front of every prompt, and a check on every reply.",
                   f.workingRules, help: "Also puts the Sttark skills in ~/.claude/skills: rules for agents, repo work, waits, heavy jobs, purchases, message drafts, docs.sttark.com pages, drawings and CAD, UI reviews and supplier work, which Claude loads when that work starts. Off takes them out.") { c?.toggleWorkingRules() }
            Hairline()
            toggle("Simplified Technical English", "Claude writes its replies in short, controlled English. Off: in the style your own instructions ask for.",
                   f.simplifiedEnglish, enabled: f.workingRules,
                   help: "Part of the Sttark working rules. On: the rules ask for ASD-STE100 Simplified Technical English, and a check of each reply names words that are not in it. Off: write the style you want in your Claude profile instructions or in ~/.claude/CLAUDE.md. With no style there, Claude uses plain, conversational English. The other rules stay on.") { c?.toggleSimplifiedEnglish() }
            Hairline()
            toggle("Multiple choice questions", "When Claude has more than one question for you, it asks them on cards at the end of its turn.",
                   f.multipleChoice, enabled: f.workingRules,
                   help: "Part of the Sttark working rules, in the sessions you talk to. Each question has 2 or 3 choices, Claude's pick first, then Not now and Other for your own words. A question you put off stays in the status table, marked not now, and the turn ends with a line that says to type q to answer it on a card. Off: the questions stay in the status table.") { c?.toggleMultipleChoice() }
            Hairline()
            SettingRow(title: "Memory guard", desc: memoryGuardWords(f.memoryGuard)) {
                Picker("Memory guard", selection: Binding(get: { f.memoryGuard },
                                                          set: { c?.setMemoryGuard($0); model.changed() })) {
                    Text("On").tag(MemoryGuard.Mode.on)
                    Text("Critical only").tag(MemoryGuard.Mode.critical)
                    Text("Off").tag(MemoryGuard.Mode.off)
                }
                .labelsHidden().pickerStyle(.menu).fixedSize()
            }
            .help("Part of the Sttark working rules, for this Mac and your user. Before a session or an agent starts an agent, a builder, a background command or a heavy job such as a build or a solver, the Kit reads memory pressure and swap. Near the limit, it stops the start and tells the session to wait for running jobs or run fewer, so the swap does not fill and restart the Mac. Critical only stops a start only at critical pressure, the last level before macOS restarts the Mac.")
            Hairline()
            toggle("Sync Claude profile instructions",
                   f.profileSettingUp ? "Setting up…" : f.profile ? (f.profileLast.map { "Last sync: " + $0 } ?? "On") : "Copies your Claude profile instructions into Claude Code.",
                   f.profile, enabled: !f.profileSettingUp) { c?.toggleProfile() }
        }
    }

    /// Model for new sessions. The menu is on a line of its own under the words, as Levels Claude can pick: the line
    /// that says why a newer model is not used needs the width.
    var sessionModel: some View {
        let s = f.sessionModel
        func name(_ id: String) -> String { id == SessionModel.newest ? "the newest Opus" : s.models.first { $0.id == id }?.label ?? id }
        return VStack(alignment: .leading, spacing: 2) {
            Text("Model for new sessions").font(K.font(13))
            Text(s.line).font(K.font(12)).foregroundColor(s.warn ? K.warnText : K.steel).fixedSize(horizontal: false, vertical: true)
            Picker("Model for new sessions", selection: Binding(get: { s.pick }, set: { id in
                SessionModel.pick(id, name: name(id)) { model.changed() }
                model.changed()
            })) {
                Text("Newest Opus (recommended)").tag(SessionModel.newest)
                Divider()
                ForEach(s.models, id: \.id) { Text($0.label).tag($0.id) }
                Divider()
                Text("Leave it to Claude Code").tag(SessionModel.leave)
                if s.pick == SessionModel.own { Text("Your own: \(s.own)").tag(SessionModel.own) }
            }
            .labelsHidden().pickerStyle(.menu).fixedSize().controlSize(K.control).disabled(SessionModel.trying != nil)
            .padding(.top, 5)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(.horizontal, K.z(12)).padding(.vertical, K.z(9))
        .help("For a session that starts with no model of its own: on this Mac's server, as a builder, or in a terminal. A model picked in the Claude app or with /model stays, and so does the model of a session that runs. The Kit moves to a new Opus by itself after it checked that it does not cost more and that Claude Code on this Mac can run it.")
    }

    @ViewBuilder var chrome: some View {
        heading("Chrome and files")
        Box {
            SettingRow(title: "Claude window in Chrome",
                       desc: f.chromeWindowClosed ? "The Claude window is closed. Claude opens it again when it needs it." : "One window, a tab per session, never in front of you.") {
                HStack(spacing: 8) {
                    if f.chromeWindowClosed { Button("Open Claude window") { c?.openChromeWindow(); model.changed() } }
                    Toggle("Claude window in Chrome", isOn: Binding(get: { f.chromeWindow }, set: { _ in c?.toggleChromeWindow(); model.changed() }))
                        .labelsHidden().toggleStyle(.switch).controlSize(.small)
                }
            }
            Hairline()
            SettingRow(title: "Approve Claude in Chrome",
                       desc: f.needsAccessibility ? "Needs Accessibility permission for SttarkChromeApprover." : "Clicks Allow when Claude for Chrome asks to use a site.",
                       warn: f.needsAccessibility) {
                HStack(spacing: 8) {
                    if f.needsAccessibility { Button("Open Accessibility…") { c?.openAccessibility() } }
                    Toggle("Approve Claude in Chrome", isOn: Binding(get: { f.chromeApprover }, set: { _ in c?.toggleChrome(); model.changed() }))
                        .labelsHidden().toggleStyle(.switch).controlSize(.small)
                }
            }
            Hairline()
            toggle("Links to files", "A link instead of a file path, on this Mac or your phone.", f.fileLinks) { c?.toggleFileLinks() }
        }
    }

    @ViewBuilder var mac: some View {
        heading("This Mac")
        Box {
            SettingRow(title: "Sttark Claude Kit \(f.version)", desc: updateWords) {
                if f.installing { EmptyView() }
                else if let v = f.available { Button("Update to \(v)") { c?.update() } }
                else { Button("Check for updates") { c?.checkUpdates(); model.changed() } }
            }
            Hairline()
            SettingRow(title: "Claude Code login", desc: loginWords, warn: !f.signedIn || (f.loginEnds.map { $0.timeIntervalSinceNow < 3 * 86400 } ?? false)) {
                Button("Sign in…") { c?.signIn() }.help(f.loginTip)
            }
            Hairline()
            SettingRow(title: "Events", desc: "What the Kit did, in plain words, newest first") { Button("Show events") { model.page = .events; model.readEvents() } }
        }
    }

    var updateWords: String {
        if f.installing { return "Updating…" }
        if let v = f.available { return "Version \(v) is ready." }
        return "Up to date." + (f.lastCheck.map { " Checked \(Limit.clock($0))." } ?? "")
    }

    var loginWords: String {
        if !f.signedIn { return "Signed out: sessions and the server can't run." }
        guard let e = f.loginEnds else { return "Signed in" }
        let d = DateFormatter()
        d.dateFormat = "MMM d"
        return "Ends \(d.string(from: e))"
    }
}

/// Kit on your phone: the switch, what it does now (not linked, linking with this Mac's code, linked with the account
/// and when it last sent, and where Needs you notices go), and Link this Mac… while it is not linked. The window never
/// opens the browser by itself: only the button, or the link notice, does.
struct PhoneRow: View {
    let status: PhoneLink.Status
    var link: () -> Void
    var toggle: () -> Void
    var body: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Kit on your phone").font(K.font(13))
                Text(status.words).font(K.font(12)).foregroundColor(status.warn ? K.warnText : K.steel)
                    .fixedSize(horizontal: false, vertical: true)
                if let notices = status.notices {
                    Text(notices).font(K.font(12)).foregroundColor(K.steel)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if status.stage == .linking, let code = status.code {
                    HStack(alignment: .firstTextBaseline, spacing: 8) {
                        Text("Code").font(K.font(12)).foregroundColor(K.steel)
                        Text(code).font(K.font(17, true)).tracking(3).foregroundColor(K.ink)
                    }
                    .padding(.top, K.z(4))
                    .accessibilityElement(children: .combine)
                    .accessibilityLabel("This Mac's code: " + code.map(String.init).joined(separator: " "))
                }
            }
            Spacer(minLength: 8)
            HStack(spacing: 8) {
                if status.canLink {
                    // while the link page is open, the same button opens it again (a closed tab)
                    Button(status.stage == .linking ? "Open the page again" : "Link this Mac…", action: link)
                        .help("Opens the link page in your browser. Sign in with Google, then click Link.")
                }
                Toggle("Kit on your phone", isOn: Binding(get: { status.stage != .off }, set: { _ in toggle() }))
                    .labelsHidden().toggleStyle(.switch).controlSize(.small)
            }
            .controlSize(K.control)
        }
        .padding(.horizontal, K.z(12))
        .padding(.vertical, K.z(9))
        .frame(minHeight: K.z(44))
    }
}

/// A setting: its name and a line on what it does, and its control on the right.
struct SettingRow<Control: View>: View {
    let title: String
    let desc: String?
    var warn = false
    @ViewBuilder var control: Control
    var body: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 2) {
                Text(title).font(K.font(13))
                if let desc, !desc.isEmpty {
                    Text(desc).font(K.font(12)).foregroundColor(warn ? K.warnText : K.steel).fixedSize(horizontal: false, vertical: true)
                }
            }
            Spacer(minLength: 8)
            control.controlSize(K.control)
        }
        .padding(.horizontal, K.z(12))
        .padding(.vertical, K.z(9))
        .frame(minHeight: K.z(44))
        // the height its words need at its width, whatever height the box offers: offered less, a row of two lines
        // kept only the least height and its words ran over its padding
        .fixedSize(horizontal: false, vertical: true)
    }
}

// MARK: what's new

struct NewsPage: View {
    @ObservedObject var model: KitModel
    var body: some View {
        ScrollView {
            Group {
                if model.notes.isEmpty { Text("No changes in the last 7 days.").foregroundColor(K.steel).padding(.top, 24) } else { rows }
            }
            .textSelection(.enabled)
            .padding(.horizontal, K.z(32))
            .padding(.vertical, K.z(28))
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .background(K.card)
        .overlay { if let b = model.big { BigPicture(note: b) { model.big = nil } } }
    }

    /// A heading for each update; each note's icon and words on the left, its picture on the right (below them
    /// when the window is narrow).
    var rows: some View {
        VStack(alignment: .leading, spacing: 0) {
            ForEach(WhatsNew.releases(model.notes), id: \.build) { r in
                HStack(spacing: 10) {
                    Text("\(r.notes[0].day.uppercased())  ·  VERSION \(r.notes[0].version)").font(K.font(12, true)).tracking(0.7).foregroundColor(K.steel)
                    Rectangle().fill(K.hair).frame(height: 1)
                }
                .padding(.bottom, K.z(20))
                VStack(alignment: .leading, spacing: K.z(36)) {
                    ForEach(r.notes, id: \.id) { n in
                        ViewThatFits(in: .horizontal) {
                            HStack(alignment: .top, spacing: K.z(32)) { words(n).frame(width: K.z(360), alignment: .leading); NoteImage(note: n) { model.big = $0 } }
                            VStack(alignment: .leading, spacing: K.z(16)) { words(n).frame(maxWidth: K.z(560), alignment: .leading); NoteImage(note: n) { model.big = $0 } }
                        }
                    }
                }
                .padding(.bottom, K.z(44))
            }
        }
    }

    func words(_ n: WhatsNew.Note) -> some View {
        HStack(alignment: .top, spacing: K.z(14)) {
            Image(systemName: n.icon ?? "sparkles").font(.system(size: 20 * K.zoom)).foregroundColor(K.greenText)
                .frame(width: K.z(26)).padding(.top, 1).accessibilityHidden(true)
            NoteText(note: n)
        }
    }
}
