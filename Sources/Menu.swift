import AppKit

let levels = ["low", "medium", "high", "xhigh", "max"]
let levelNames = ["low": "Low", "medium": "Medium", "high": "High", "xhigh": "Extra", "max": "Max"]

/// What the menu shows besides the sessions and the usage limit, read once each time it opens. The drawing tool
/// (tools/screenshot.swift) passes made-up facts instead, so it draws the menu with this same code and runs nothing.
struct MenuFacts {
    var version = Updater.version
    var installing = false
    /// The version of an update that waits to install.
    var available: String? = nil
    var loginWarning: String? = nil
    var loginTip = ""
    var claudeFound = true
    var serverElsewhere = false
    var serverInstalled = false
    /// The server's state in plain words for Settings, and whether it needs attention.
    var serverState: (String, Bool)? = nil
    var serverFolder: String? = nil
    /// "Sessions run on another computer" (Elsewhere), and the folder of the server it stopped.
    var sessionsElsewhere = false
    var serverStoppedIn: String? = nil
    var bypass = false
    var crossSession = true
    var chromeApprover = false
    var needsAccessibility = false
    var chromeWindow = false
    var chromeWindowClosed = false
    var fileLinks = false
    var desktopDefault = false
    var names = false
    var profile = false
    var profileSettingUp = false
    var profileLast: String? = nil
    var workingRules = false
    var multipleChoice = true
    var reach = Reach.Settings(ways: ["email"], email: "name@sttark.com", phone: "", chat: "")
    var checkins = true
    var checkinsChat = true
    var sameWork = true
    var memoryGuard = MemoryGuard.Mode.on
    /// What's new: how many notes there are, and how many this person hasn't seen.
    var whatsNew = 0
    var whatsNewUnseen = 0
    /// For the window's Settings page.
    var paused = false
    var creditsAll = false
    var models: [(id: String, label: String)] = []
    var model = ""
    /// The levels Auto effort and agents may get (state.effort_range); the full range when not set.
    var effortMin = "low"
    var effortMax = "max"
    var loginEnds: Date? = nil
    var signedIn = true
    var lastCheck: Date? = nil

    /// The real facts. Some of them run commands, which lets the update check's answer land part way through, so
    /// the update state is read first.
    static func current(_ u: Updater) -> MenuFacts {
        var f = MenuFacts()
        f.installing = u.installing
        f.available = u.available?.version
        f.loginWarning = Login.urgent
        f.loginTip = Login.tip
        f.claudeFound = Setup.claudeFound
        f.serverElsewhere = Server.otherRunning
        f.serverInstalled = Server.installed
        f.serverFolder = Server.folder
        f.sessionsElsewhere = Elsewhere.on
        f.serverStoppedIn = Elsewhere.stoppedFolder
        f.serverState = Server.installed ? ServerHealth.settingsText
            : f.sessionsElsewhere ? (Elsewhere.serverWords(stoppedIn: f.serverStoppedIn), false)
            : (Server.lastSkip.isEmpty || Server.lastSkip == "already on" || Server.lastSkip == "turned off in Settings" || (Server.turnedOff && Server.lastSkip == "Claude Code isn't installed") || Server.lastSkip.hasPrefix("a server set up")) ? nil
            : ("Not started: " + Server.lastSkip + ". The Kit tries again by itself.", true)
        f.bypass = Bypass.on
        f.crossSession = KitDefaults.crossSessionOn
        f.chromeApprover = ChromeApprover.on
        f.needsAccessibility = ChromeApprover.needsAccessibility
        f.chromeWindow = ChromeWindow.on
        f.chromeWindowClosed = f.chromeWindow && ChromeWindow.chromeRunning && !ChromeWindow.exists
        f.fileLinks = FileLinks.on
        f.desktopDefault = DesktopDefault.on
        f.names = Names.on
        f.profile = ProfileSync.on
        f.profileSettingUp = ProfileSync.settingUp
        f.profileLast = ProfileSync.lastResult
        f.workingRules = WorkingRules.on
        f.multipleChoice = MultipleChoice.on
        f.reach = Reach.settings()
        f.checkins = Checkins.on
        f.checkinsChat = Checkins.chatOn
        f.sameWork = SameWork.on
        f.memoryGuard = MemoryGuard.mode
        f.whatsNew = WhatsNew.shown.count
        f.whatsNewUnseen = WhatsNew.unseen.count
        f.paused = State.paused
        f.creditsAll = Limit.creditsAll
        f.models = State.models
        f.model = State.model ?? f.models.first(where: { $0.id.contains("sonnet") })?.id ?? f.models.first?.id ?? ""
        (f.effortMin, f.effortMax) = State.effortRange
        if let i = Login.read() { f.loginEnds = i.ends; f.signedIn = i.signedIn }
        f.lastCheck = u.lastCheck == .distantPast ? nil : u.lastCheck
        return f
    }
}

/// The menu bar icon and its menu: the on/off switch for every session, each recent session with its level and
/// its own usage setting, and the sessions holding at the usage limit.
final class Controller: NSObject, NSMenuDelegate {
    /// Made in start(), so the drawing tool can use the menu code without putting an icon in the menu bar.
    lazy var item: NSStatusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let updater = Updater()
    var setupResult = ""
    var menuOpen = false
    /// Where the tags on the right of the rows line up.
    static let tab: CGFloat = 380

    func start() {
        setupResult = Setup.install()
        Alerts.migrate()   // once: each session's alerts are off unless turned on; choices by hand stay
        if ChromeApprover.on { ChromeApprover.copyHelper() }
        if ChromeWindow.on { ChromeWindow.installTool() }
        ChromeWindow.tellHooks()
        Checkins.tellHooks()
        SameWork.tellHooks()
        Elsewhere.tellHooks()
        MemoryGuard.tellHooks()
        FileLinks.refresh()
        KitDefaults.apply()
        NotificationCenter.default.addObserver(forName: .init("kitOpenSettings"), object: nil, queue: .main) { [weak self] _ in
            guard let self else { return }
            KitWindow.shared.show(.settings, controller: self)
        }
        Stable.keep(Server.installed)
        let menu = NSMenu()
        menu.delegate = self
        menu.autoenablesItems = false
        item.menu = menu
        updater.changed = { [weak self] in self?.refreshIcon() }
        updater.busy = { [weak self] in self?.menuOpen == true || NSApp.modalWindow != nil || KitWindow.shared.inUse }
        updater.start()
        State.refreshModels()
        Timer.scheduledTimer(withTimeInterval: 24 * 3600, repeats: true) { _ in State.refreshModels() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 30) { Login.check() }
        DispatchQueue.main.asyncAfter(deadline: .now() + 40) { Server.autoStart() }
        Timer.scheduledTimer(withTimeInterval: 3600, repeats: true) { _ in Server.autoStart() }
        ServerHealth.start()
        DesktopDefault.start()
        Waiting.watchFront()
        Waiting.refresh()
        Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in Waiting.refresh() }
        Timer.scheduledTimer(withTimeInterval: 15, repeats: true) { _ in Server.keepChats() }
        Server.haltChatsAtPowerOff()
        Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { _ in ChromeWindow.cleanTabs() }
        Timer.scheduledTimer(withTimeInterval: 600, repeats: true) { _ in KitDefaults.applyBypassSettings() }
        Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { _ in Reach.poll() }
        Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in Waits.check() }
        // the Archived page's list: keep() writes it where the server runs; with no server, read it every 10 minutes
        DispatchQueue.main.asyncAfter(deadline: .now() + 60) { Archived.refresh(olderThan: 540) }
        Timer.scheduledTimer(withTimeInterval: 600, repeats: true) { _ in Archived.refresh(olderThan: 540) }
        // Usage by session: read the sessions' records once in the background, so the page opens at once; each later
        // read takes only what they gained
        DispatchQueue.main.asyncAfter(deadline: .now() + 120) { SessionUsage.refresh(olderThan: 3600) }
        LocalSessions.scan()
        Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { _ in LocalSessions.scan() }
        Timer.scheduledTimer(withTimeInterval: 3600, repeats: true) { _ in Login.check() }
        KitLogs.start()
        WhatsNew.start(changed: { [weak self] in self?.refreshIcon(); KitWindow.shared.model.unseen = WhatsNew.unseen.count })
        refreshIcon()
        Timer.scheduledTimer(withTimeInterval: 5, repeats: true) { [weak self] _ in self?.refreshIcon() }
        // a change on disk shows at once: the icon, the open menu and the window (Sync.swift); the Claude app's list is
        // read every 10 seconds while the person looks, here or on a phone page (PhoneLink.watching)
        Sync.watching = { [weak self] in self?.menuOpen == true || KitWindow.shared.window?.isVisible == true || PhoneLink.watching }
        NotificationCenter.default.addObserver(forName: .kitStateChanged, object: nil, queue: .main) { [weak self] _ in
            guard let self else { return }
            self.refreshIcon()
            if self.menuOpen, let menu = self.item.menu { self.rebuildOpen(menu) }
        }
        Sync.start()
        // Kit on your phone: the link and the socket; Settings shows its state as it changes
        PhoneLink.changed = { KitWindow.shared.model.phone = $0 }
        PhoneLink.start()
        KitWindow.shared.model.phone = PhoneLink.status
    }

    /// What the menu shows of the sessions.
    static func signature(_ snap: Inbox.Snapshot) -> String {
        snap.rows.map { r in "\(r.id)|\(r.group.rawValue)|\(r.title)|\(r.work)|\(r.timeLabel)|\(r.leads.map(\.id).joined(separator: ","))" }.joined(separator: ";")
    }

    /// The open menu again, only when what it shows changed, so it doesn't flicker on a write that changed nothing.
    private var shown = ""
    func rebuildOpen(_ menu: NSMenu) {
        let snap = Inbox.snapshot()
        let sig = Controller.signature(snap)
        guard sig != shown else { return }
        shown = sig
        build(menu, MenuFacts.current(updater), snap)
    }

    /// A gauge showing the level of the session used last; a pause sign when auto effort is off. A dot while a
    /// What's new note is unseen.
    func refreshIcon() {
        guard let b = item.button else { return }
        let last = State.sessions(hours: 1).first
        let new = WhatsNew.unseen
        if State.paused && new.isEmpty {
            let img = NSImage(systemSymbolName: "pause.circle", accessibilityDescription: "Sttark Claude Kit: off")
            img?.isTemplate = true
            b.image = img
        } else {
            b.image = GaugeIcon.image(State.paused ? nil : last?.level, dot: !new.isEmpty)
        }
        b.toolTip = (State.paused ? "Sttark Claude Kit: off for every session"
            : last.map { "Sttark Claude Kit: \($0.title) at \(levelNames[$0.level] ?? $0.level)\($0.manual ? " (Manual)" : "")" }
            ?? "Sttark Claude Kit")
            + (new.isEmpty ? "" : "\n\nWhat's new: " + new.map(\.title).joined(separator: "; ") + ". Click What's new in the menu.")
        b.appearsDisabled = State.paused && new.isEmpty
    }

    func menuWillOpen(_ menu: NSMenu) {
        menuOpen = true
        updater.check()
        let snap = Inbox.snapshot()
        shown = Controller.signature(snap)
        build(menu, MenuFacts.current(updater), snap)
        // the Claude app's list now, unless it was read in the last 3 seconds; the menu updates when it changes
        Sync.readList(minGap: 3)
    }

    func menuDidClose(_ menu: NSMenu) {
        menuOpen = false
    }

    func build(_ menu: NSMenu) { build(menu, MenuFacts.current(updater)) }

    func build(_ menu: NSMenu, _ f: MenuFacts) { build(menu, f, Inbox.snapshot()) }

    /// A short glance: the sessions that need the person, one row for each other group with its sessions in a
    /// submenu, and the way into the window, where every session and every setting is.
    func build(_ menu: NSMenu, _ f: MenuFacts, _ snap: Inbox.Snapshot) {
        menu.removeAllItems()
        // what to do now goes first; the version goes at the bottom
        if !f.installing, let v = f.available {
            let u = action("Update to \(v)", #selector(update))
            u.attributedTitle = NSAttributedString(string: "Update to \(v)", attributes: [.font: font(14, true), .foregroundColor: NSColor.labelColor])
            menu.addItem(u)
        }
        if let warn = f.loginWarning {
            let l = action(warn, #selector(signIn))
            l.attributedTitle = NSAttributedString(string: warn, attributes: [.font: font(14, true), .foregroundColor: NSColor.labelColor])
            l.toolTip = f.loginTip
            menu.addItem(l)
        }
        if f.needsAccessibility {
            menu.addItem(action("Needs Accessibility permission…", #selector(openAccessibility)))
        }
        if !f.claudeFound { menu.addItem(caption("Claude Code isn't installed at ~/.local/bin/claude.")) }
        if !menu.items.isEmpty { menu.addItem(.separator()) }

        if snap.rows.isEmpty {
            menu.addItem(caption("No sessions in the last 12 hours"))
        }
        // the most urgent first; only Needs you lists its sessions here, every other group opens them in a submenu
        let blocks = snap.blocks
        for g in Controller.menuGroups {
            let here = blocks.filter { $0.group == g }
            guard !here.isEmpty else { continue }
            menu.addItem(groupRow(g, here))
            guard g == .needs else { continue }
            let rows = snap.rows(.needs)
            for r in rows.prefix(5) {
                let i = sessionRow(r)
                i.image = Controller.spacer   // its name starts under the group's name, one step in
                i.indentationLevel = 1
                menu.addItem(i)
            }
            if rows.count > 5 { menu.addItem(caption("and \(rows.count - 5) more", indent: 1)) }
            // a project is in one group only: what else it has at work shows here, not under Claude working
            for b in here {
                let n = b.rows.filter { $0.group == .working }.count
                guard n > 0 else { continue }
                let i = quiet(fit(b.lead.title, font(14), 250) + ": \(n) more at work", b.lead.id)
                i.image = Controller.spacer
                i.indentationLevel = 1
                menu.addItem(i)
            }
        }

        menu.addItem(.separator())
        let open = action("Open Sttark Claude Kit", #selector(openWindow))
        open.toolTip = "Every session, with its settings, and every setting of the Kit."
        menu.addItem(open)
        let unseen = f.whatsNewUnseen
        let news = action("What's new", #selector(showWhatsNew))
        if unseen > 0 { news.badge = NSMenuItemBadge.newItems(count: unseen) }
        news.toolTip = unseen > 0 ? "What changed in the Kit since you last looked." : "Short notes on the changes you notice, newest first."
        news.isEnabled = f.whatsNew > 0
        menu.addItem(news)
        menu.addItem(.separator())
        menu.addItem(caption("Sttark Claude Kit \(f.version)" + (f.installing ? " · updating…" : "")))
        menu.addItem(action("Quit", #selector(quit), key: "q"))
    }

    /// The menu's groups, most urgent first.
    static let menuGroups: [Inbox.Group] = [.needs, .held, .working, .waits, .local, .idle]

    /// The most sessions a group's submenu lists; the window has the rest.
    static let submenuRows = 25

    /// One row for a group: its icon, its name and its count, as in the window. Needs you opens the window at its first
    /// session; every other group has its sessions in a submenu, a lead's builders under it, one step in.
    func groupRow(_ g: Inbox.Group, _ blocks: [Inbox.Block]) -> NSMenuItem {
        let i = action("", #selector(openGroup(_:)))
        let t = NSMutableAttributedString(string: g.title, attributes: [.font: font(14), .foregroundColor: NSColor.labelColor])
        t.append(NSAttributedString(string: " (\(Inbox.count(g, in: blocks)))", attributes: [.font: font(14), .foregroundColor: NSColor.secondaryLabelColor]))
        // a wait whose check fails shows on the group's row, so it never fails silently
        let failing = blocks.flatMap(\.rows).filter(\.subWarn).count
        if failing > 0 {
            t.append(NSAttributedString(string: " · \(failing) check\(failing == 1 ? "" : "s") failing",
                                        attributes: [.font: font(14, true), .foregroundColor: Tokens.warnText]))
        }
        i.attributedTitle = t
        i.image = Controller.groupIcon(g)
        i.representedObject = blocks.first?.rows.first { $0.group == g }?.id
        i.toolTip = g == .needs ? "Opens Sttark Claude Kit at what needs you." : nil
        if g != .needs {
            let sub = NSMenu()
            sub.autoenablesItems = false
            // whole blocks, up to the most rows
            var left = blocks[...]
            while let b = left.first, sub.items.isEmpty || sub.items.count + 1 + b.shown.count + (b.idle.isEmpty ? 0 : 1) <= Controller.submenuRows {
                sub.addItem(sessionRow(b.lead, in: g))
                for r in b.shown {
                    let i = sessionRow(r, in: g, builder: true)
                    i.indentationLevel = 1
                    sub.addItem(i)
                }
                if !b.idle.isEmpty {
                    let i = quiet(b.idleWords, b.idle[0].id)
                    i.indentationLevel = 1
                    sub.addItem(i)
                }
                left = left.dropFirst()
            }
            if let next = left.first { sub.addItem(quiet("\(left.count) more in Sttark Claude Kit", next.id)) }
            i.submenu = sub
        }
        return i
    }

    /// A line in steel that opens the window at a session.
    func quiet(_ words: String, _ id: String) -> NSMenuItem {
        let i = action(words, #selector(openGroup(_:)))
        i.attributedTitle = NSAttributedString(string: words, attributes: [.font: font(14), .foregroundColor: NSColor.secondaryLabelColor])
        i.representedObject = id
        return i
    }

    /// One session: its name, then what its time is ("waiting 15 min", "continues Sat 2:00 AM") in steel. A wait
    /// whose check fails says so instead. Click it to open the session in the Claude app (the window when it has no link).
    /// `in`: the group that its block shows in; one in another state says which ("idle 2 hr"). `builder`: under its lead,
    /// by its work only, without its lead's name.
    func sessionRow(_ r: Inbox.Row, in g: Inbox.Group? = nil, builder: Bool = false, width: CGFloat = 360) -> NSMenuItem {
        let i = action("", #selector(openSession(_:)))
        let warn = r.subWarn
        let time = warn && r.group == .waits ? "" : g == nil || g == r.group ? r.timeLabel : r.timeWords
        let tail = [time, warn ? "check failing" : ""].filter { !$0.isEmpty }.joined(separator: " · ")
        let right = NSAttributedString(string: tail.isEmpty ? "" : " · " + tail,
                                       attributes: [.font: font(14, r.late || warn),
                                                    .foregroundColor: warn ? Tokens.warnText : NSColor.secondaryLabelColor])
        let t = NSMutableAttributedString(string: fit(builder ? r.work.nilIfEmpty ?? r.title : r.title, font(14), width - right.size().width),
                                          attributes: [.font: font(14), .foregroundColor: NSColor.labelColor])
        t.append(right)
        i.attributedTitle = t
        let rc = r.session?.id ?? r.wait?.cse ?? r.hold?.cse ?? ""
        i.representedObject = [r.id, rc, r.url]
        let inApp = Waiting.appLink(id: rc, url: r.url) != nil
        i.toolTip = (warn ? (r.waits.first { !$0.failing.isEmpty }?.failing ?? r.sub) : r.sub)
            + (inApp ? ". Click to open it in the Claude app." : ". Click to see it in Sttark Claude Kit.")
        return i
    }

    /// An empty image as wide as a group's icon, so a session under Needs you lines up with the group's name.
    static let spacer = NSImage(size: NSSize(width: 18, height: 16), flipped: false) { _ in true }

    /// The group's icon, the one the window shows. Needs you keeps the attention mark, as in the window; the others
    /// follow the menu's text color, so they stay readable on the highlighted row and in light and dark.
    static func groupIcon(_ g: Inbox.Group) -> NSImage? {
        let cfg = NSImage.SymbolConfiguration(pointSize: 13, weight: .medium)
        guard let sym = NSImage(systemSymbolName: g.symbol, accessibilityDescription: nil)?.withSymbolConfiguration(cfg) else { return nil }
        let img = NSImage(size: NSSize(width: 18, height: 16), flipped: false) { r in
            let s = sym.size
            let rect = NSRect(x: (r.width - s.width) / 2, y: (r.height - s.height) / 2, width: s.width, height: s.height)
            sym.draw(in: rect)
            if g == .needs {
                Tokens.warnMark.set()
                rect.fill(using: .sourceAtop)
            }
            return true
        }
        img.isTemplate = g != .needs
        img.accessibilityDescription = g.title
        return img
    }

    // MARK: the window

    @objc func openWindow() { KitWindow.shared.show(.sessions, controller: self) }
    @objc func openRow(_ sender: NSMenuItem) { KitWindow.shared.show(.sessions, select: sender.representedObject as? String, controller: self) }
    /// A session row: opens the session in the Claude desktop app, as the window's Open button does. A session the app
    /// can't open (no Remote Control link) opens in the window instead.
    @objc func openSession(_ sender: NSMenuItem) {
        guard let p = sender.representedObject as? [String] else { return openRow(sender) }
        let (id, rc, url) = (p[0], p[1], p[2])
        if let app = Waiting.appLink(id: rc, url: url) {
            note("menu   open \(app.absoluteString)")
            NSWorkspace.shared.open(app)
        } else {
            KitWindow.shared.show(.sessions, select: id, controller: self)
        }
    }
    @objc func openGroup(_ sender: NSMenuItem) { openRow(sender) }

    // MARK: rows

    /// Brand type: Helvetica Neue (the guide's fallback for Founders Grotesk), 400 and 600 only.
    func font(_ size: CGFloat, _ semibold: Bool = false) -> NSFont {
        let f = NSFont(name: "Helvetica Neue", size: size) ?? .systemFont(ofSize: size)
        return semibold ? NSFontManager.shared.convert(f, toHaveTrait: .boldFontMask).withSize(size) : f
    }

    /// The text, cut with "…" to fit the width.
    func fit(_ s: String, _ f: NSFont, _ width: CGFloat) -> String {
        func w(_ x: String) -> CGFloat { NSAttributedString(string: x, attributes: [.font: f]).size().width }
        guard w(s) > width else { return s }
        var t = s
        while !t.isEmpty && w(t.trimmingCharacters(in: .whitespaces) + "…") > width { t.removeLast() }
        return t.trimmingCharacters(in: .whitespaces) + "…"
    }

    /// Lines of at most `width` characters, broken between words.
    func wrap(_ s: String, _ width: Int) -> [String] {
        var lines: [String] = [], line = ""
        for word in s.split(separator: " ") {
            if !line.isEmpty && line.count + 1 + word.count > width { lines.append(line); line = "" }
            line += (line.isEmpty ? "" : " ") + word
        }
        if !line.isEmpty { lines.append(line) }
        return lines
    }

    func action(_ title: String, _ sel: Selector, key: String = "", enabled: Bool = true) -> NSMenuItem {
        let i = NSMenuItem(title: title, action: sel, keyEquivalent: key)
        i.attributedTitle = NSAttributedString(string: title, attributes: [.font: font(14), .foregroundColor: NSColor.labelColor])
        i.target = self
        i.isEnabled = enabled
        return i
    }

    func header(_ text: String) -> NSMenuItem {
        if #available(macOS 14.0, *) { return NSMenuItem.sectionHeader(title: text) }
        return caption(text)
    }

    func caption(_ text: String, indent: Int = 0) -> NSMenuItem {
        let i = NSMenuItem(title: "", action: nil, keyEquivalent: "")
        i.attributedTitle = NSAttributedString(string: text.count > 70 ? String(text.prefix(69)) + "…" : text, attributes: [
            .font: font(12), .foregroundColor: NSColor.secondaryLabelColor])
        i.indentationLevel = indent
        i.isEnabled = false
        return i
    }

    // MARK: actions

    @objc func toggleBypass() {
        let on = !Bypass.on
        KitDefaults.chose("bypass", on: on)
        Bypass.set(on)
        if on { KitDefaults.applyBypassSettings() } else { KitDefaults.bypassOff() }
    }
    @objc func toggleCrossSession() { KitDefaults.setCrossSession(!KitDefaults.crossSessionOn) }
    @objc func toggleCredits() { Limit.setCreditsAll(!Limit.creditsAll) }

    @objc func toggleChrome() {
        if ChromeApprover.on { ChromeApprover.stop(); KitDefaults.chose("chrome", on: false) } else { ChromeApprover.start(); KitDefaults.chose("chrome", on: true) }
    }

    @objc func signIn() { Login.signIn() }
    @objc func toggleChromeWindow() { ChromeWindow.set(!ChromeWindow.on) }
    @objc func openChromeWindow() { ChromeWindow.open() }

    @objc func toggleDesktopDefault() { let on = !DesktopDefault.on; KitDefaults.chose(DesktopDefault.id, on: on); if on { DesktopDefault.now() } }
    @objc func toggleElsewhere() { Elsewhere.set(!Elsewhere.on) }
    @objc func toggleFileLinks() { let on = !FileLinks.on; FileLinks.set(on); KitDefaults.chose("fileLinks", on: on) }
    @objc func toggleNames() { let on = !Names.on; Names.set(on); KitDefaults.chose("names", on: on) }
    @objc func toggleWorkingRules() { WorkingRules.set(!WorkingRules.on) }
    @objc func toggleMultipleChoice() { MultipleChoice.set(!MultipleChoice.on) }
    @objc func toggleCheckins() { Checkins.set(!Checkins.on) }
    @objc func toggleCheckinsChat() { Checkins.setChat(!Checkins.chatOn) }
    @objc func toggleSameWork() { SameWork.set(!SameWork.on) }
    func setMemoryGuard(_ m: MemoryGuard.Mode) { MemoryGuard.set(m) }

    @objc func toggleProfile() {
        if ProfileSync.on { ProfileSync.stop(); KitDefaults.chose("profile", on: false); return }
        guard ProfileSync.claudeAppSignedIn else {
            let a = NSAlert()
            a.messageText = "Needs the Claude app"
            a.informativeText = "The sync reads your profile with the Claude desktop app's sign-in. Install the Claude app, sign in, then turn this on."
            NSApp.activate(ignoringOtherApps: true)
            a.runModal()
            return
        }
        ProfileSync.start { err in
            guard let err else { KitDefaults.chose("profile", on: true); return }
            let a = NSAlert()
            a.messageText = "Couldn't turn on the sync"
            a.informativeText = err
            NSApp.activate(ignoringOtherApps: true)
            a.runModal()
        }
    }

    @objc func openAccessibility() { ChromeApprover.openAccessibility() }

    @objc func togglePhone() {
        if Server.otherRunning {
            let a = NSAlert()
            a.messageText = "Already set up"
            a.informativeText = "A Remote Control server set up outside Sttark Claude Kit already runs on this Mac, so it's left as it is."
            NSApp.activate(ignoringOtherApps: true)
            a.runModal()
            return
        }
        if Server.installed { Server.stop(); KitDefaults.chose("server", on: false) }
        else { Server.setUp(); if Server.installed { KitDefaults.chose("server", on: true) } }
    }

    @objc func togglePaused() { State.setPaused(!State.paused); refreshIcon() }

    /// Kit on your phone in Settings: off unlinks this Mac and records the choice; on lets the person link it.
    @objc func toggleKitPhone() { PhoneLink.set(!PhoneLink.on) }
    /// Link this Mac… in Settings: opens the link page in the browser, from the person's click.
    @objc func linkPhone() { PhoneLink.link() }

    /// The window's Events page: what the Kit did, in plain words, newest first.
    @objc func openLog() { KitWindow.shared.show(.events, controller: self) }

    @objc func update() { updater.install() }
    @objc func showWhatsNew() { KitWindow.shared.show(KitWindow.shared.window?.isVisible == true ? KitWindow.shared.model.page : .sessions, sheet: true, controller: self) }

    /// A new version installs right away; otherwise a dialog says why not.
    @objc func checkUpdates() {
        updater.check(force: true) { _, msg in
            if self.updater.available != nil { self.updater.install(); return }
            let a = NSAlert()
            a.messageText = "No update"
            a.informativeText = msg
            NSApp.activate(ignoringOtherApps: true)
            a.runModal()
        }
    }

    @objc func quit() { NSApp.terminate(nil) }
}

/// The menu bar gauge: the app icon's gauge (tools/make-icon.py) drawn small, with the needle on the dot
/// for the level. No level (no session lately) draws no needle, so it can't be mistaken for one.
enum GaugeIcon {
    static let angles: [String: CGFloat] = ["low": 170, "medium": 130, "high": 90, "xhigh": 50, "max": 10]

    /// `dot`: a What's new note is unseen. The dot is the brand's information blue, so the image can't be a
    /// template one; it draws the gauge in the menu bar's own ink for its light or dark look instead.
    static func image(_ level: String?, dot: Bool = false) -> NSImage {
        let gw: CGFloat = 22, w: CGFloat = dot ? 27 : 22, h: CGFloat = 15
        let img = NSImage(size: NSSize(width: w, height: h), flipped: false) { _ in
            let dark = NSAppearance.currentDrawing().bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            let ink: NSColor = dot ? (dark ? .white : .black) : .black
            let s: CGFloat = 19 / 556          // the icon's 1024 grid, fitted to the menu bar
            let c = NSPoint(x: gw / 2, y: 2.6)
            let r = 250 * s
            func at(_ deg: CGFloat, _ len: CGFloat) -> NSPoint {
                NSPoint(x: c.x + len * cos(deg * .pi / 180), y: c.y + len * sin(deg * .pi / 180))
            }
            ink.set()
            let arc = NSBezierPath()
            arc.appendArc(withCenter: c, radius: r, startAngle: 0, endAngle: 180)
            arc.lineWidth = 56 * s
            arc.lineCapStyle = .round
            arc.stroke()
            ink.withAlphaComponent(0.45).set()
            for d in angles.values {
                let p = at(d, r - 80 * s), dr = 18 * s
                NSBezierPath(ovalIn: NSRect(x: p.x - dr, y: p.y - dr, width: 2 * dr, height: 2 * dr)).fill()
            }
            ink.set()
            if let level, let d = angles[level] {
                let n = NSBezierPath()
                n.move(to: c)
                n.line(to: at(d, r - 70 * s))
                n.lineWidth = 52 * s
                n.lineCapStyle = .round
                n.stroke()
            }
            let hr = 58 * s
            NSBezierPath(ovalIn: NSRect(x: c.x - hr, y: c.y - hr, width: 2 * hr, height: 2 * hr)).fill()
            if dot {
                Tokens.infoMark.resolved(dark).setFill()
                NSBezierPath(ovalIn: NSRect(x: w - 7.5, y: h - 8, width: 7, height: 7)).fill()
            }
            return true
        }
        img.isTemplate = !dot
        img.accessibilityDescription = "Sttark Claude Kit" + (level.map { ": \($0)" } ?? "") + (dot ? ", What's new" : "")
        return img
    }
}
