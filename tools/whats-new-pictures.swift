// Draws the pictures of the What's new notes as short GIFs, in the brand's colors and the app's type, from made-up
// sessions: each frame with AppKit, then ffmpeg (brew install ffmpeg) joins them. A new note with a picture that
// moves can add a function here the same way; a still picture can be any PNG or SVG.
//   whats-new/hold-before-limit.gif   the usage fills to 80%, a session set to hold stops, the limit resets to 0%
//   whats-new/session-inbox.gif       a session that waits is archived, then comes back with a message
//   whats-new/browser-guard.png       a still: which browser steps the Kit stops and which it lets through
//   whats-new/own-claude-windows.png  a still: two sessions, each with its own Claude window; agents have tabs in it
//   whats-new/agent-windows.png       a still: a session and its agents, each with its own Claude window, and a spare one
//   whats-new/server-on-by-itself.png a still: the Claude app's Code menu with Remote Control > src picked
//   whats-new/shared-mailbox-waits.png a still: one sign-in, a wait on a shared mailbox, the Kit's free reads
//   whats-new/reply-watch.png         a still: what a session contacted, what the Kit watches, and the session back
//   whats-new/parallel-agents.png     a still: one build divided into agents that run at once; new work gets a new agent
//   whats-new/progress-check-ins.png  a still: a note every 15 minutes while an agent works, none at the end, and one note
//   whats-new/same-work.png           a still: a new session's first prompt, and the question Claude asks first, with its answers
//   whats-new/check-ins-in-the-chat.png a still: a session's chat, the Kit's check-in as a prompt in it, and the one-line answer
//   whats-new/archived-stays-archived.png a still: an answer comes for three sessions; the one archived with no wait stays archived
//   whats-new/check-ins-in-every-session.png a still: a session sets its check-in timer, the timer's prompt, the one-line answer
//   whats-new/secret-scan.png         a still: a clean push goes out, a push with a GitHub token is stopped, and the allow marker
//   whats-new/own-writing-style.png a still: the same reply with Simplified Technical English on, and off in the person's style
//   whats-new/multiple-choice-questions.png a still: two status rows that say on the card, and the card with its options and Not now
//   whats-new/cards-stay-while-answering.png a still: a card that stays while news waits, and what ends the wait
//   whats-new/one-live-question-card.png a still: a card that closes for news, the news, and the one new card
// Each also as <slug>-dark.gif, in the dark tokens, which the app shows in dark mode.
// Run from the repo root:
//   swiftc -o /tmp/pictures tools/whats-new-pictures.swift && /tmp/pictures [slug ...]   (slugs draw only those)
import AppKit

let W: CGFloat = 440, scale: CGFloat = 2

/// The brand's tokens, light or dark: each picture is drawn twice, <slug>.gif and <slug>-dark.gif, and the app
/// shows the one for the system's look.
enum C {
    static func hex(_ v: UInt32) -> NSColor {
        NSColor(srgbRed: CGFloat(v >> 16 & 255) / 255, green: CGFloat(v >> 8 & 255) / 255, blue: CGFloat(v & 255) / 255, alpha: 1)
    }
    static var dark = false
    static func t(_ l: UInt32, _ d: UInt32) -> NSColor { hex(dark ? d : l) }
    static var paper: NSColor { t(0xf8f5f2, 0x121417) }
    static var card: NSColor { t(0xffffff, 0x1a1d21) }
    static var line: NSColor { t(0xe6e1da, 0x2b2f34) }
    static var ink: NSColor { t(0x000000, 0xe6e8ea) }
    static var steel: NSColor { t(0x5b6570, 0x9aa3ad) }
    static var gray: NSColor { t(0xa3abb2, 0x5b6570) }
    static var green: NSColor { t(0x00892f, 0x00892f) }
    static var goodText: NSColor { t(0x007a2a, 0x3cc46a) }
    static var goodSoft: NSColor { t(0xe6f4ea, 0x17271e) }
    static var goodBorder: NSColor { t(0xb9dec4, 0x2e4a3a) }
    static var infoText: NSColor { t(0x035f93, 0x5aa9e0) }
    static var infoSoft: NSColor { t(0xe8f1f8, 0x16222d) }
    static var infoBorder: NSColor { t(0xb6d3e8, 0x24435c) }
    static var infoMark: NSColor { t(0x0473b1, 0x5aa9e0) }
}

func font(_ size: CGFloat, _ semibold: Bool = false) -> NSFont {
    let f = NSFont(name: "Helvetica Neue", size: size) ?? .systemFont(ofSize: size)
    return semibold ? NSFontManager.shared.convert(f, toHaveTrait: .boldFontMask).withSize(size) : f
}

/// Text at a point (top left), or wrapped in a box.
@discardableResult
func text(_ s: String, _ x: CGFloat, _ y: CGFloat, size: CGFloat = 14, bold: Bool = false, color: NSColor? = nil,
          width: CGFloat? = nil, alpha: CGFloat = 1) -> CGFloat {
    let para = NSMutableParagraphStyle()
    para.lineSpacing = 2
    let a = NSAttributedString(string: s, attributes: [.font: font(size, bold), .foregroundColor: (color ?? C.ink).withAlphaComponent(alpha),
                                                        .paragraphStyle: para])
    let w = width ?? ceil(a.size().width) + 2
    let r = a.boundingRect(with: NSSize(width: w, height: 400), options: [.usesLineFragmentOrigin])
    a.draw(with: NSRect(x: x, y: y, width: w, height: ceil(r.height) + 2), options: [.usesLineFragmentOrigin])
    return ceil(r.height)
}

func width(_ s: String, size: CGFloat, bold: Bool = false) -> CGFloat {
    NSAttributedString(string: s, attributes: [.font: font(size, bold)]).size().width
}

/// How tall `text` draws a string wrapped at a width, so a card can be measured to fit its words.
func tall(_ s: String, _ size: CGFloat, bold: Bool = false, width w: CGFloat) -> CGFloat {
    let para = NSMutableParagraphStyle()
    para.lineSpacing = 2
    return ceil(NSAttributedString(string: s, attributes: [.font: font(size, bold), .paragraphStyle: para])
        .boundingRect(with: NSSize(width: w, height: 400), options: [.usesLineFragmentOrigin]).height)
}

func card(_ r: NSRect, fill: NSColor? = nil, border: NSColor? = nil, radius: CGFloat = 6, lineWidth: CGFloat = 1) {
    (fill ?? C.card).setFill()
    let p = NSBezierPath(roundedRect: r, xRadius: radius, yRadius: radius)
    p.fill()
    (border ?? C.line).setStroke()
    let b = NSBezierPath(roundedRect: r.insetBy(dx: lineWidth / 2, dy: lineWidth / 2), xRadius: radius, yRadius: radius)
    b.lineWidth = lineWidth
    b.stroke()
}

/// A status chip: soft wash, 1 px border, a dot and the word, right edge at `right`.
func chip(_ word: String, right: CGFloat, midY: CGFloat, good: Bool, alpha: CGFloat = 1) {
    let w = width(word, size: 13, bold: true) + 30, h: CGFloat = 24
    let r = NSRect(x: right - w, y: midY - h / 2, width: w, height: h)
    card(r, fill: (good ? C.goodSoft : C.infoSoft).withAlphaComponent(alpha),
         border: (good ? C.goodBorder : C.infoBorder).withAlphaComponent(alpha), radius: h / 2)
    (good ? C.goodText : C.infoMark).withAlphaComponent(alpha).setFill()
    NSBezierPath(ovalIn: NSRect(x: r.minX + 10, y: midY - 3.5, width: 7, height: 7)).fill()
    text(word, r.minX + 21, midY - 8.5, size: 13, bold: true, color: good ? C.goodText : C.infoText, alpha: alpha)
}

/// One frame: a flipped context at 2x, the paper ground, then `draw`.
func frame(_ h: CGFloat, _ draw: () -> Void) -> NSBitmapImageRep {
    let rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(W * scale), pixelsHigh: Int(h * scale), bitsPerSample: 8,
                               samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB,
                               bytesPerRow: 0, bitsPerPixel: 0)!
    rep.size = NSSize(width: W, height: h)
    let base = NSGraphicsContext(bitmapImageRep: rep)!
    base.cgContext.translateBy(x: 0, y: h)   // the rep is already 2x: its size is in points
    base.cgContext.scaleBy(x: 1, y: -1)
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(cgContext: base.cgContext, flipped: true)
    NSAppearance(named: .aqua)!.performAsCurrentDrawingAppearance {
        C.paper.setFill()
        NSRect(x: 0, y: 0, width: W, height: h).fill()
        draw()
    }
    NSGraphicsContext.restoreGraphicsState()
    return rep
}

/// A frame and how long it shows, in seconds.
typealias Frame = (rep: NSBitmapImageRep, time: Double)

/// Moving parts play at 25 frames a second, so a bar fills with no jumps; a still part is one frame that shows as
/// long as it needs, so its words can be read.
let step = 0.04

/// Joins the frames into a looping GIF with ffmpeg, each frame with its own time. The last frame of a picture is
/// the state it holds before it starts again, so it shows long enough to see.
func gif(_ frames: [Frame], to path: String) {
    let dir = FileManager.default.temporaryDirectory.appendingPathComponent("whats-new-frames-\(getpid())")
    try? FileManager.default.removeItem(at: dir)
    try! FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
    defer { try? FileManager.default.removeItem(at: dir) }
    var list = "ffconcat version 1.0\n"
    for (i, f) in frames.enumerated() {
        let name = String(format: "f%04d.png", i)
        try! f.rep.representation(using: .png, properties: [:])!.write(to: dir.appendingPathComponent(name))
        list += "file '\(name)'\nduration \(String(format: "%.2f", f.time))\n"
    }
    // concat keeps the last frame's time only when the file is named again; that adds one same frame of 0.04 s
    list += "file '\(String(format: "f%04d.png", frames.count - 1))'\n"
    try! list.write(to: dir.appendingPathComponent("frames.txt"), atomically: true, encoding: .utf8)
    let p = Process()
    p.executableURL = URL(fileURLWithPath: "/usr/bin/env")
    p.arguments = ["ffmpeg", "-v", "error", "-y", "-f", "concat", "-i", dir.appendingPathComponent("frames.txt").path,
                   "-vf", "split[a][b];[a]palettegen=max_colors=96:stats_mode=full[p];[b][p]paletteuse=dither=none",
                   "-fps_mode", "vfr", "-loop", "0", path]
    try! p.run()
    p.waitUntilExit()
    guard p.terminationStatus == 0 else { fatalError("ffmpeg failed; is it installed? brew install ffmpeg") }
    let size = (try? FileManager.default.attributesOfItem(atPath: path)[.size] as? Int) ?? 0
    let total = frames.reduce(0) { $0 + $1.time }
    print("wrote \(path) (\(frames.count) frames, \(String(format: "%.1f", total)) s, \(size / 1024) KB)")
}

/// Even speed at the middle, a soft start and stop.
func ease(_ t: CGFloat) -> CGFloat { t * t * (3 - 2 * t) }

// MARK: hold before the limit

/// The 5-hour usage fills from 0 to 80%; at 80% the session set to hold goes on hold and the other stays active.
/// The limit resets: usage drops to 0 at once, as it does, and the held session is active again. Then it loops,
/// from the same state it ends in.
func holdPicture() -> [Frame] {
    let h: CGFloat = 232
    struct S { var usage: CGFloat; var held: Bool; var caption: String }
    func draw(_ s: S) -> NSBitmapImageRep {
        frame(h) {
            text("5-hour usage", 20, 16, size: 13, color: C.steel)
            let pct = "\(Int(s.usage.rounded()))%"
            text(pct, W - 20 - width(pct, size: 13, bold: true), 16, size: 13, bold: true)
            let bar = NSRect(x: 20, y: 38, width: W - 40, height: 14)
            card(bar, radius: 7)
            if s.usage > 0 {
                C.steel.setFill()
                let fill = bar.width * s.usage / 100
                // under the bar's height, the fill is a clipped pill, so it grows from 0 with no jump
                NSGraphicsContext.saveGraphicsState()
                NSBezierPath(roundedRect: bar, xRadius: 7, yRadius: 7).addClip()
                NSBezierPath(roundedRect: NSRect(x: bar.minX - max(0, 14 - fill), y: bar.minY, width: max(14, fill), height: bar.height),
                             xRadius: 7, yRadius: 7).fill()
                NSGraphicsContext.restoreGraphicsState()
            }
            let mx = bar.minX + bar.width * 0.8
            C.ink.setFill()
            NSRect(x: mx - 1, y: bar.minY - 5, width: 2, height: bar.height + 10).fill()
            text("Hold at 80%", mx - width("Hold at 80%", size: 12) / 2, 58, size: 12, color: C.ink)

            let rows: [(String, String?, Bool)] = [("Order page fix", nil, false), ("Shift schedule", "Hold 80%", s.held)]
            for (i, r) in rows.enumerated() {
                let rr = NSRect(x: 20, y: 84 + CGFloat(i) * 56, width: W - 40, height: 46)
                card(rr)
                text(r.0, rr.minX + 14, rr.midY - 9, size: 15)
                if let tag = r.1 { text(tag, rr.minX + 22 + width(r.0, size: 15), rr.midY - 8, size: 13, color: C.steel) }
                chip(r.2 ? "On hold" : "Active", right: rr.maxX - 12, midY: rr.midY, good: !r.2)
            }
            text(s.caption, 20, 200, size: 15, bold: true, width: W - 40)
        }
    }
    var out: [Frame] = []
    let fill = "The 5-hour usage goes up. Both sessions are active."
    let n = 75   // 3 s at 25 frames a second
    for i in 0...n { out.append((draw(S(usage: 80 * ease(CGFloat(i) / CGFloat(n)), held: false, caption: fill)), step)) }
    out[0].time = 0.6   // the start: 0%, a short look before it fills
    out.append((draw(S(usage: 80, held: true, caption: "The limit gets to 80%. This session stops and waits.")), 2.4))
    out.append((draw(S(usage: 0, held: false, caption: "The limit resets. The session starts again by itself.")), 2.0))
    return out
}

// MARK: the session list as an inbox

/// A session that waits says so; it is archived, and its row closes up while the Kit takes the wait. The reply comes,
/// and the row opens again with a Back tag and a message. Or no reply comes in time, and the message asks what to
/// do. Then it goes back to the start with a fade.
func inboxPicture() -> [Frame] {
    let h: CGFloat = 252
    enum Right { case bubble, kit, reply, ask }
    struct S {
        var rows: [(String, CGFloat)]; var selected: String?; var selAlpha: CGFloat = 1; var back: CGFloat
        var right: Right; var rightAlpha: CGFloat; var caption: String
    }
    let list = NSRect(x: 20, y: 16, width: 196, height: 176)
    let side = NSRect(x: 230, y: 16, width: W - 250, height: 176)
    func draw(_ s: S) -> NSBitmapImageRep {
        frame(h) {
            card(list)
            text("Sessions", list.minX + 14, list.minY + 12, size: 13, bold: true, color: C.steel)
            var y = list.minY + 38
            for (title, a) in s.rows {
                let r = NSRect(x: list.minX + 8, y: y, width: list.width - 16, height: 36 * a)
                if a > 0.05 {
                    if title == s.selected && s.selAlpha > 0.05 {
                        card(r, fill: C.card, border: C.ink.withAlphaComponent(a * s.selAlpha), radius: 6, lineWidth: 2)
                    }
                    text(title, r.minX + 8, r.minY + 9 * a, size: 14, alpha: a)
                    if title == "Supplier quote" && s.back > 0.05 { chip("Back", right: r.maxX - 6, midY: r.midY, good: false, alpha: a * s.back) }
                }
                y += 38 * a
            }
            let a = s.rightAlpha
            switch s.right {
            case .bubble:
                card(side, fill: C.card.withAlphaComponent(a), border: C.line.withAlphaComponent(a))
                text("Supplier quote", side.minX + 14, side.minY + 12, size: 13, bold: true, color: C.steel, alpha: a)
                text("I watch for the supplier's reply. If none comes in 2 days, I ask you what to do. You can archive this session.",
                     side.minX + 14, side.minY + 36, size: 14, width: side.width - 28, alpha: a)
            case .kit:
                card(side, fill: C.card.withAlphaComponent(a), border: C.line.withAlphaComponent(a))
                text("Sttark Claude Kit", side.minX + 14, side.minY + 12, size: 13, bold: true, color: C.steel, alpha: a)
                text("1 session waits on someone else", side.minX + 14, side.minY + 36, size: 14, width: side.width - 28, alpha: a)
                text("Supplier quote · Email reply", side.minX + 14, side.minY + 80, size: 13, color: C.steel, width: side.width - 28, alpha: a)
            case .reply, .ask:
                card(side, fill: C.card.withAlphaComponent(a), border: C.line.withAlphaComponent(a))
                text("Message · Reach me by", side.minX + 14, side.minY + 12, size: 13, bold: true, color: C.steel, alpha: a)
                text("Supplier quote", side.minX + 14, side.minY + 36, size: 14, bold: true, alpha: a)
                text(s.right == .reply ? "The supplier replied with the price. I update the order now. Nothing needed from you."
                                       : "The supplier did not reply. Should I send the follow-up now?",
                     side.minX + 14, side.minY + 58, size: 14, width: side.width - 28, alpha: a)
            }
            text(s.caption, 20, 208, size: 15, bold: true, width: W - 40)
        }
    }
    let all = ["Label press PR", "Supplier quote", "Shift schedule"]
    func rows(_ a: CGFloat) -> [(String, CGFloat)] { all.map { ($0, $0 == "Supplier quote" ? a : 1) } }
    var out: [Frame] = []
    /// `n` frames at 25 a second, `t` going from just over 0 to 1 with ease.
    func move(_ n: Int, _ f: (CGFloat) -> S) { for i in 1...n { out.append((draw(f(ease(CGFloat(i) / CGFloat(n)))), step)) } }
    func hold(_ s: S, _ seconds: Double) { out.append((draw(s), seconds)) }
    let c1 = "The session waits on a reply. It tells you so in one line."
    let c2 = "You archive it. The Kit watches for the reply."
    let c3 = "The reply comes. The session comes back and sends you a message."
    let c4 = "If no reply comes in time, the session asks you what to do."
    hold(S(rows: rows(1), selected: "Supplier quote", back: 0, right: .bubble, rightAlpha: 1, caption: c1), 5.0)
    // archived: the row closes up, and the Kit takes the wait
    move(12) { t in S(rows: rows(1 - t), selected: "Supplier quote", back: 0, right: .kit, rightAlpha: t, caption: c2) }
    hold(S(rows: rows(0), selected: nil, back: 0, right: .kit, rightAlpha: 1, caption: c2), 3.2)
    // the reply: the row opens again with its Back tag, and the message
    move(12) { t in S(rows: rows(t), selected: nil, back: 1, right: .reply, rightAlpha: t, caption: c3) }
    hold(S(rows: rows(1), selected: nil, back: 1, right: .reply, rightAlpha: 1, caption: c3), 4.4)
    // the other way it ends: no reply, and the message asks
    move(6) { t in S(rows: rows(1), selected: nil, back: 1, right: .reply, rightAlpha: 1 - t, caption: c4) }
    move(6) { t in S(rows: rows(1), selected: nil, back: 1, right: .ask, rightAlpha: t, caption: c4) }
    hold(S(rows: rows(1), selected: nil, back: 1, right: .ask, rightAlpha: 1, caption: c4), 3.6)
    // back to the start: the message and the Back tag fade, the session is selected and its words come back
    move(6) { t in S(rows: rows(1), selected: nil, back: 1 - t, right: .ask, rightAlpha: 1 - t, caption: c1) }
    move(6) { t in S(rows: rows(1), selected: "Supplier quote", selAlpha: t, back: 0, right: .bubble, rightAlpha: t, caption: c1) }
    return out
}

// MARK: the browser guard

/// A still: four browser steps a session (or its agent) can take. The two that take the person's Chrome are stopped;
/// the Claude window and the built-in browser pane go through. Under them, how to allow Claude in Chrome.
func browserGuardPicture() -> NSBitmapImageRep {
    let h: CGFloat = 280
    return frame(h) {
        text("A session or its agent wants a browser", 20, 16, size: 13, color: C.steel)
        let rows: [(String, String, Bool)] = [
            ("Claude in Chrome tools", "Stopped", false),
            ("open -a \"Google Chrome\" https://…", "Stopped", false),
            ("claude-window go https://…", "Claude window", true),
            ("Browser pane: localhost", "Allowed", true),
        ]
        let mono = NSFont(name: "Menlo", size: 13) ?? .monospacedSystemFont(ofSize: 13, weight: .regular)
        for (i, r) in rows.enumerated() {
            let rr = NSRect(x: 20, y: 40 + CGFloat(i) * 48, width: W - 40, height: 40)
            card(rr)
            let a = NSAttributedString(string: r.0, attributes: [.font: i == 0 || i == 3 ? font(14) : mono, .foregroundColor: C.ink])
            a.draw(at: NSPoint(x: rr.minX + 14, y: rr.midY - a.size().height / 2))
            chip(r.1, right: rr.maxX - 10, midY: rr.midY, good: r.2)
        }
        text("To allow Claude in Chrome for one session, type \"use Claude in Chrome\" in it.", 20, 234,
             size: 14, bold: true, width: W - 40)
    }
}

/// Two sessions, each with its own Chrome window named Claude. The second one has two agents, each with its own
/// tab in that window. A still, so one PNG.
func ownWindowsPicture() -> NSBitmapImageRep {
    let h: CGFloat = 280
    return frame(h) {
        text("Each session has its own Claude window in Chrome", 20, 16, size: 13, color: C.steel)
        let wins: [(String, [String])] = [("Session: Supplier quote", ["Session"]),
                                          ("Session: Order page", ["Session", "Agent 1", "Agent 2"])]
        for (i, wn) in wins.enumerated() {
            let r = NSRect(x: 20 + CGFloat(i) * ((W - 52) / 2 + 12), y: 44, width: (W - 52) / 2, height: 168)
            card(r)
            text(wn.0, r.minX + 14, r.minY + 12, size: 14, bold: true)
            var x = r.minX + 14, y = r.minY + 44
            for t in wn.1 {
                let w = width(t, size: 13) + 22
                if x + w > r.maxX - 14 { x = r.minX + 14; y += 36 }
                card(NSRect(x: x, y: y, width: w, height: 30), fill: t == "Session" ? C.goodSoft : nil)
                text(t, x + 11, y + 7, size: 13)
                x += w + 8
            }
            text(wn.1.count > 1 ? "Each agent has its own tab." : "No other session uses this window.",
                 r.minX + 14, y + 44, size: 13, color: C.steel, width: r.width - 28)
        }
        text("A session's page stays in front in its window while other sessions work.", 20, 234,
             size: 14, bold: true, width: W - 40)
    }
}

/// A session and its two agents, each with its own Chrome window named Claude, and a spare window that waits for
/// the next one. A still, so one PNG.
func agentWindowsPicture() -> NSBitmapImageRep {
    let h: CGFloat = 250
    return frame(h) {
        text("Each session and each agent has its own Claude window", 20, 16, size: 13, color: C.steel)
        let wins: [(String, String, Bool)] = [("Session", "Orders", true), ("Agent 1", "Prices", true),
                                              ("Agent 2", "Stock", true), ("Spare", "Blank", false)]
        let gap: CGFloat = 10, w = (W - 40 - gap * 3) / 4
        for (i, wn) in wins.enumerated() {
            let r = NSRect(x: 20 + CGFloat(i) * (w + gap), y: 44, width: w, height: 132)
            card(r, radius: 8)
            // the window's title bar: three dots and a line under them
            C.gray.setFill()
            for d in 0..<3 { NSBezierPath(ovalIn: NSRect(x: r.minX + 10 + CGFloat(d) * 9, y: r.minY + 9, width: 5, height: 5)).fill() }
            C.line.setFill(); NSRect(x: r.minX + 1, y: r.minY + 22, width: r.width - 2, height: 1).fill()
            text(wn.0, r.minX + 10, r.minY + 32, size: 14, bold: true)
            // its one page
            card(NSRect(x: r.minX + 10, y: r.minY + 60, width: width(wn.1, size: 13) + 22, height: 28),
                 fill: wn.2 ? C.goodSoft : nil, border: wn.2 ? C.goodBorder : nil)
            text(wn.1, r.minX + 21, r.minY + 66, size: 13, color: wn.2 ? C.goodText : C.steel)
            text(wn.2 ? "In use" : "Waits", r.minX + 10, r.minY + 100, size: 13, color: C.steel)
        }
        text("When an agent has finished, the next one uses its window. So fewer new windows come in front of you.",
             20, 192, size: 14, bold: true, width: W - 40)
    }
}

/// The Claude app's Code menu, with the Mac's server under Remote Control picked: where a person starts a session
/// that runs on their Mac. A still, so one PNG.
func serverPicture() -> NSBitmapImageRep {
    frame(250) {
        text("In the Claude app, under Code", 20, 18, size: 13, bold: true, color: C.steel)
        let menu = NSRect(x: 20, y: 44, width: 250, height: 150)
        card(menu, radius: 8)
        text("Local", menu.minX + 14, menu.minY + 12, size: 12, color: C.steel)
        text("This computer", menu.minX + 14, menu.minY + 32, size: 14)
        C.line.setFill(); NSRect(x: menu.minX + 1, y: menu.minY + 60, width: menu.width - 2, height: 1).fill()
        text("Remote Control", menu.minX + 14, menu.minY + 70, size: 12, color: C.steel)
        let row = NSRect(x: menu.minX + 6, y: menu.minY + 88, width: menu.width - 12, height: 30)
        card(row, fill: C.goodSoft, border: C.goodBorder, radius: 6)
        text("src", row.minX + 10, row.minY + 6, size: 14, bold: true, color: C.goodText)
        text("your Mac", row.maxX - 10 - width("your Mac", size: 13), row.minY + 7, size: 13, color: C.steel)
        text("Pick it, then type.", menu.minX + 14, menu.minY + 126, size: 12, color: C.steel)
        // what that gives: on the right
        text("The session runs on your Mac, with its files and tools.", 290, 70, size: 14, width: 130)
        text("It shows on your phone and in the Kit.", 290, 150, size: 14, width: 130)
        text("The Kit set this up for you. Turn it off in Settings.", 20, 210, size: 13, color: C.steel, width: W - 40)
    }
}

/// A wait on a shared mailbox: the one sign-in on each Mac, the wait, the Kit's own reads with no model, and the
/// session that comes back. A still, so one PNG.
func mailboxPicture() -> NSBitmapImageRep {
    frame(280) {
        text("A session waits for mail to a shared mailbox", 20, 16, size: 13, color: C.steel)
        let rows: [(String, Bool, String, Bool)] = [
            ("claude-mail sign-in team@…", true, "Once a Mac", false),
            ("claude-wait email-reply --mailbox team@…", true, "Wait", false),
            ("The Kit reads the mailbox every 5 min", false, "No model", true),
            ("New mail comes", false, "Session back", true),
        ]
        let mono = NSFont(name: "Menlo", size: 12) ?? .monospacedSystemFont(ofSize: 12, weight: .regular)
        for (i, r) in rows.enumerated() {
            let rr = NSRect(x: 20, y: 40 + CGFloat(i) * 48, width: W - 40, height: 40)
            card(rr)
            let a = NSAttributedString(string: r.0, attributes: [.font: r.1 ? mono : font(14), .foregroundColor: C.ink])
            a.draw(at: NSPoint(x: rr.minX + 14, y: rr.midY - a.size().height / 2))
            chip(r.2, right: rr.maxX - 10, midY: rr.midY, good: r.3)
        }
        text("Open the sign-in link on this Mac, select the mailbox and click Allow.", 20, 234,
             size: 14, bold: true, width: W - 40)
    }
}

func replyWatchPicture() -> NSBitmapImageRep {
    frame(280) {
        text("A session contacted someone, and set no wait", 20, 16, size: 13, color: C.steel)
        let rows: [(String, String, Bool)] = [
            ("Mail, a draft or a web form", "Address, domain", false),
            ("A comment on an Asana task", "The task", false),
            ("A post in a Chat space", "The space", false),
            ("Someone answers", "Session back", true),
        ]
        for (i, r) in rows.enumerated() {
            let rr = NSRect(x: 20, y: 40 + CGFloat(i) * 48, width: W - 40, height: 40)
            card(rr)
            let a = NSAttributedString(string: r.0, attributes: [.font: font(14), .foregroundColor: C.ink])
            a.draw(at: NSPoint(x: rr.minX + 14, y: rr.midY - a.size().height / 2))
            chip(r.1, right: rr.maxX - 10, midY: rr.midY, good: r.2)
        }
        text("The Kit watches each contact for 7 days after the last turn, and while a wait is open.", 20, 234,
             size: 14, bold: true, width: W - 40)
    }
}

/// One build divided into parts, each part an agent in its own worktree, all running at once; then the work the
/// person adds gets a new agent, not a queue on a running one. A still, so one PNG.
func parallelAgentsPicture() -> NSBitmapImageRep {
    frame(276) {
        text("One build, divided into parts", 20, 16, size: 13, color: C.steel)
        let parts: [(String, String)] = [("Data and API", "data-api"), ("Page", "page"), ("Import flow", "import")]
        let gap: CGFloat = 10, w = (W - 40 - gap * 2) / 3
        for (i, p) in parts.enumerated() {
            let r = NSRect(x: 20 + CGFloat(i) * (w + gap), y: 40, width: w, height: 88)
            card(r, radius: 8)
            text("Agent", r.minX + 12, r.minY + 12, size: 12, color: C.steel)
            text(p.0, r.minX + 12, r.minY + 38, size: 14, bold: true)
            text("worktree " + p.1, r.minX + 12, r.minY + 60, size: 12, color: C.steel)
            chip("Runs", right: r.maxX - 8, midY: r.minY + 20, good: true)
        }
        text("You add work while they run", 20, 138, size: 13, color: C.steel)
        let add = NSRect(x: 20, y: 160, width: W - 40, height: 44)
        card(add, fill: C.infoSoft, border: C.infoBorder)
        text("Photo of a label", add.minX + 14, add.minY + 13, size: 14, bold: true)
        chip("New agent", right: add.maxX - 10, midY: add.midY, good: false)
        text("Not a queue on a running agent. Their pull requests merge one at a time.", 20, 218,
             size: 14, bold: true, width: W - 40)
    }
}

// MARK: progress check-ins

/// A still: an agent that works for an hour in the background, with a note at 15, 30 and 45 minutes and none when it
/// ends; under it, the note at 45 minutes as an email shows it, with the links back to the session.
func checkinsPicture() -> NSBitmapImageRep {
    frame(280) {
        text("An agent works for an hour in the background", 20, 16, size: 13, color: C.steel)
        let x0: CGFloat = 36, x1 = W - 52, y: CGFloat = 70
        C.line.setFill(); NSRect(x: x0, y: y - 1, width: x1 - x0, height: 2).fill()
        let marks: [(CGFloat, String, String?, Bool)] = [(0, "Starts", nil, false), (15, "15 min", "Note", true),
                                                         (30, "30 min", "Note", true), (45, "45 min", "Note", true),
                                                         (60, "Ends", "No note", false)]
        for (m, label, word, good) in marks {
            let x = x0 + (x1 - x0) * m / 60
            (good ? C.green : C.gray).setFill()
            NSBezierPath(ovalIn: NSRect(x: x - 5, y: y - 5, width: 10, height: 10)).fill()
            text(label, x - width(label, size: 12) / 2, y - 27, size: 12, color: C.steel)
            if let word {
                let w = width(word, size: 13, bold: true) + 30
                if good { chip(word, right: x + w / 2, midY: y + 24, good: true) }
                else { text(word, x - width(word, size: 13) / 2, y + 15, size: 13, color: C.steel) }
            }
        }
        // the note at 45 minutes, as the email shows it
        let r = NSRect(x: 20, y: 118, width: W - 40, height: 150)
        card(r, radius: 8)
        var ty = r.minY + 12
        ty += text("Order page: Build the order form, working 45 min", r.minX + 14, ty, size: 14, bold: true, width: r.width - 28) + 6
        ty += text("It finished the form and its checks, and the tests pass. Next it opens a pull request.",
                   r.minX + 14, ty, size: 14, width: r.width - 28) + 10
        var bx = r.minX + 14
        for (i, b) in ["Open on phone", "Open on computer"].enumerated() {
            let w = width(b, size: 13, bold: true) + 24
            let br = NSRect(x: bx, y: ty, width: w, height: 28)
            if i == 0 { card(br, fill: C.green, border: C.green, radius: 5); text(b, br.minX + 12, br.minY + 6, size: 13, bold: true, color: .white) }
            else { card(br, fill: C.card, border: C.ink, radius: 5); text(b, br.minX + 12, br.minY + 6, size: 13, bold: true) }
            bx += w + 8
        }
        text("From the session Order page", r.minX + 14, ty + 40, size: 13, color: C.steel)
    }
}

// MARK: one session for the same work

/// A still: the first prompt of a new session, and the one question Claude asks first because an open session already
/// does that work: the session's name and age, and the two answers with the words the question gives them.
func sameWorkPicture() -> NSBitmapImageRep {
    frame(280) {
        // the person's first prompt in the new session
        let p = "Add a due date filter to the Press 2 job board"
        let pw = width(p, size: 14) + 28
        let pr = NSRect(x: W - 16 - pw, y: 8, width: pw, height: 30)
        card(pr, fill: C.infoSoft, border: C.infoBorder, radius: 10)
        text(p, pr.minX + 14, pr.minY + 6, size: 14)
        text("New session", 16, pr.minY + 7, size: 13, color: C.steel)
        // the one question Claude asks first, measured so the card fits its words
        let q = "This looks like the same work as \u{201C}Press 2 job board\u{201D}, a session that started 2 hours ago. Where do you want this prompt?"
        let options = [("Send to Press 2 job board", "The Kit sends your prompt to that session, as if you typed it there."),
                       ("Keep here", "This session does the work. The Kit does not ask again.")]
        let cx: CGFloat = 16, cw = W - 32, top: CGFloat = 48, inner = cw - 24
        let qh = tall(q, 13.5, bold: true, width: inner)
        let heights = options.map { 24 + tall($0.1, 12.5, width: inner - 40) + 7 }
        let ch = 40 + qh + 8 + heights.reduce(0, +) + CGFloat(options.count - 1) * 4 + 10
        card(NSRect(x: cx, y: top, width: cw, height: ch), radius: 8)
        let tag = "Same work"   // the question's header: a label, so no status dot
        let tr = NSRect(x: cx + 12, y: top + 10, width: width(tag, size: 12.5, bold: true) + 20, height: 22)
        card(tr, fill: C.infoSoft, border: C.infoBorder, radius: 11)
        text(tag, tr.minX + 10, tr.minY + 3, size: 12.5, bold: true, color: C.infoText)
        text(q, cx + 12, top + 40, size: 13.5, bold: true, width: inner)
        var y = top + 40 + qh + 8
        for ((label, words), h) in zip(options, heights) {
            let r = NSRect(x: cx + 12, y: y, width: inner, height: h)
            card(r, radius: 6)
            C.gray.setStroke()
            let ring = NSBezierPath(ovalIn: NSRect(x: r.minX + 11, y: r.minY + 8, width: 13, height: 13))
            ring.lineWidth = 1.5
            ring.stroke()
            text(label, r.minX + 32, r.minY + 5, size: 13.5, bold: true)
            text(words, r.minX + 32, r.minY + 24, size: 12.5, color: C.steel, width: inner - 40)
            y += h + 4
        }
        assert(top + ch <= 276, "the question's card must fit the picture")
    }
}

// MARK: multiple choice questions

/// A still: the end of a session's reply, its status table with two decisions marked "on the card", and under it the
/// multiple choice card (AskUserQuestion) for the first one: Claude's pick first and marked (Recommended), then Other.
func multipleChoicePicture() -> NSBitmapImageRep {
    frame(280) {
        // the status table: one row for each ask, each 🔴 row points to the card
        let tx: CGFloat = 16, tw = W - 32, rowH: CGFloat = 21, top: CGFloat = 8
        let cols: [CGFloat] = [tx + 10, tx + 34, tx + 222]
        let rows = [("#", "Ask", "Status"),
                    ("1", "Press for the 5,000 roll job", "\u{1F534} Needs you: on the card"),
                    ("2", "Ink supplier quote", "\u{1F534} Needs you: on the card")]
        card(NSRect(x: tx, y: top, width: tw, height: rowH * CGFloat(rows.count)), radius: 6)
        for (i, r) in rows.enumerated() {
            let y = top + CGFloat(i) * rowH
            if i > 0 { C.line.setFill(); NSRect(x: tx + 1, y: y, width: tw - 2, height: 1).fill() }
            let head = i == 0
            text(r.0, cols[0], y + 3, size: 12.5, bold: head, color: head ? C.steel : C.ink)
            text(r.1, cols[1], y + 3, size: 12.5, bold: head, color: head ? C.steel : C.ink)
            text(r.2, cols[2], y + 3, size: 12.5, bold: head, color: head ? C.steel : C.ink)
        }
        // the card, the last step of the turn: the header chip, the question, its options
        let q = "Which press runs the 5,000 roll job?"
        let options = [("Press 2 (Recommended)", "Free from 2 pm. It ran this label last time."),
                       ("Press 4", "The job ships one day late."),
                       ("Not now", "Keep it open and ask later"),
                       ("Other", "Type your own answer.")]
        let cx: CGFloat = 16, cw = W - 32, ctop = top + rowH * CGFloat(rows.count) + 10, inner = cw - 24
        // the options with short words: they sit beside the label, on one line
        let oneLine: Set<String> = ["Press 4", "Not now", "Other"]
        let heights = options.map { oneLine.contains($0.0) ? 28 : 22 + tall($0.1, 12, width: inner - 40) + 4 }
        let ch = 10 + 22 + 8 + heights.reduce(0, +) + CGFloat(options.count - 1) * 4 + 10
        card(NSRect(x: cx, y: ctop, width: cw, height: ch), radius: 8)
        let tag = "Press"   // the question's header: a label, so no status dot
        let tr = NSRect(x: cx + 12, y: ctop + 10, width: width(tag, size: 12.5, bold: true) + 20, height: 22)
        card(tr, fill: C.infoSoft, border: C.infoBorder, radius: 11)
        text(tag, tr.minX + 10, tr.minY + 3, size: 12.5, bold: true, color: C.infoText)
        text(q, tr.maxX + 10, tr.minY + 2, size: 13.5, bold: true)
        var y = ctop + 40
        for (i, ((label, words), h)) in zip(options, heights).enumerated() {
            let r = NSRect(x: cx + 12, y: y, width: inner, height: h)
            card(r, border: i == 0 ? C.infoBorder : nil, radius: 6)
            C.gray.setStroke()
            let ring = NSBezierPath(ovalIn: NSRect(x: r.minX + 11, y: r.minY + 7, width: 13, height: 13))
            ring.lineWidth = 1.5
            ring.stroke()
            text(label, r.minX + 32, r.minY + 4, size: 13, bold: true)
            if oneLine.contains(label) { text(words, r.minX + 40 + width(label, size: 13, bold: true), r.minY + 5, size: 12, color: C.steel) }
            else { text(words, r.minX + 32, r.minY + 22, size: 12, color: C.steel, width: inner - 40) }
            y += h + 4
        }
        assert(ctop + ch <= 276, "the card must fit the picture")
    }
}

// MARK: one live question card

/// A still: a card with two questions closes as news comes in, and one new card asks what is still open.
func liveCardPicture() -> NSBitmapImageRep {
    frame(280) {
        let x: CGFloat = 16, w = W - 32
        func arrow(_ from: CGFloat, _ to: CGFloat) {
            C.gray.setStroke()
            let p = NSBezierPath()
            p.move(to: NSPoint(x: W / 2, y: from)); p.line(to: NSPoint(x: W / 2, y: to))
            p.move(to: NSPoint(x: W / 2 - 4, y: to - 4)); p.line(to: NSPoint(x: W / 2, y: to)); p.line(to: NSPoint(x: W / 2 + 4, y: to - 4))
            p.lineWidth = 1.5
            p.stroke()
        }
        // the card that closes: gray words, and the word Closed
        card(NSRect(x: x, y: 10, width: w, height: 58), radius: 8)
        text("Which film?", x + 12, 18, size: 13, bold: true, color: C.steel)
        text("PET or PP", x + 104, 18, size: 13, color: C.steel)
        text("Which core?", x + 12, 41, size: 13, bold: true, color: C.steel)
        text("3 inch or 1 inch", x + 104, 41, size: 13, color: C.steel)
        text("Closed", x + w - 12 - width("Closed", size: 13, bold: true), 29, size: 13, bold: true, color: C.steel)
        arrow(71, 81)
        // the news
        card(NSRect(x: x, y: 85, width: w, height: 32), fill: C.infoSoft, border: C.infoBorder)
        text("News", x + 12, 92, size: 13, bold: true, color: C.infoText)
        text("The core supplier has only 3 inch cores.", x + 54, 92, size: 13)
        arrow(120, 130)
        // the one new card, with what is still open
        card(NSRect(x: x, y: 134, width: w, height: 136), radius: 8, lineWidth: 1.5)
        text("Which film for the 5,000 roll job?", x + 12, 145, size: 13.5, bold: true)
        chip("Live", right: x + w - 12, midY: 154, good: true)
        for (i, label) in ["PET (Recommended)", "PP", "Not now"].enumerated() {
            let r = NSRect(x: x + 12, y: 172 + CGFloat(i) * 31, width: w - 24, height: 27)
            card(r, border: i == 0 ? C.infoBorder : nil)
            C.gray.setStroke()
            let ring = NSBezierPath(ovalIn: NSRect(x: r.minX + 11, y: r.minY + 7, width: 13, height: 13))
            ring.lineWidth = 1.5
            ring.stroke()
            text(label, r.minX + 32, r.minY + 5, size: 13, bold: true)
        }
    }
}

// MARK: question cards stay while you answer

/// A still: a live card, the news that waits below it, and the two ways that the wait ends.
func cardStaysPicture() -> NSBitmapImageRep {
    frame(280) {
        let x: CGFloat = 16, w = W - 32
        card(NSRect(x: x, y: 10, width: w, height: 136), radius: 8, lineWidth: 1.5)
        text("Which film for the 5,000 roll job?", x + 12, 21, size: 13.5, bold: true)
        chip("Open", right: x + w - 12, midY: 30, good: true)
        for (i, label) in ["PET (Recommended)", "PP", "Not now"].enumerated() {
            let r = NSRect(x: x + 12, y: 48 + CGFloat(i) * 31, width: w - 24, height: 27)
            card(r, border: i == 0 ? C.infoBorder : nil)
            C.gray.setStroke()
            let ring = NSBezierPath(ovalIn: NSRect(x: r.minX + 11, y: r.minY + 7, width: 13, height: 13))
            ring.lineWidth = 1.5
            ring.stroke()
            text(label, r.minX + 32, r.minY + 5, size: 13, bold: true)
        }
        // the news waits
        card(NSRect(x: x, y: 156, width: w, height: 32), fill: C.infoSoft, border: C.infoBorder)
        text("News waits", x + 12, 163, size: 13, bold: true, color: C.infoText)
        text("The core supplier has only 3 inch cores.", x + 94, 163, size: 13)
        // what ends the wait
        card(NSRect(x: x, y: 198, width: w, height: 72), radius: 8)
        C.line.setFill(); NSRect(x: x + 1, y: 234, width: w - 2, height: 1).fill()
        text("You answer", x + 12, 208, size: 13, bold: true)
        text("The session reads the news", x + 186, 208, size: 13)
        text("10 minutes, no answer", x + 12, 244, size: 13, bold: true)
        text("The card closes for the news", x + 186, 244, size: 13)
    }
}

// MARK: your own writing style

/// A still: the same reply two times, first with the Simplified Technical English switch on, then with it off.
func ownStylePicture() -> NSBitmapImageRep {
    func toggle(_ on: Bool, right: CGFloat, midY: CGFloat) {
        let r = NSRect(x: right - 36, y: midY - 10, width: 36, height: 20)
        (on ? C.infoMark : C.gray).setFill()
        NSBezierPath(roundedRect: r, xRadius: 10, yRadius: 10).fill()
        NSColor.white.setFill()
        NSBezierPath(ovalIn: NSRect(x: on ? r.maxX - 18 : r.minX + 2, y: r.minY + 2, width: 16, height: 16)).fill()
    }
    return frame(236) {
        let samples = [(true, "Claude's reply", "The roll job is complete. No person waits for it."),
                       (false, "Claude's reply, in your own style", "The roll job finished this morning, so nobody's waiting on it.")]
        var y: CGFloat = 12
        for (on, label, reply) in samples {
            card(NSRect(x: 16, y: y, width: W - 32, height: 100), radius: 8)
            text("Simplified Technical English", 28, y + 11, size: 13.5, bold: true)
            toggle(on, right: W - 28, midY: y + 20)
            C.line.setFill(); NSRect(x: 17, y: y + 39, width: W - 34, height: 1).fill()
            text(label, 28, y + 48, size: 12, color: C.steel)
            text(reply, 28, y + 68, size: 13.5, width: W - 56)
            y += 112
        }
    }
}

// MARK: check-ins in the session's chat

/// A still: a session's chat in the Claude app. The session started an agent and said so; 15 minutes later the Kit's
/// check-in comes in as a prompt, on the person's side of the chat, and the session answers it in one line.
func chatCheckinPicture() -> NSBitmapImageRep {
    frame(280) {
        text("Bottle labels", 16, 12, size: 13, bold: true, color: C.steel)
        C.line.setFill(); NSRect(x: 16, y: 36, width: W - 32, height: 1).fill()
        // the session's turn that started the agent
        var y: CGFloat = 48
        y += text("I started an agent that checks the barcodes on the bottle labels. I tell you when it is done.",
                  16, y, size: 14, width: W - 56) + 12
        let later = "15 min later"
        text(later, (W - width(later, size: 12)) / 2, y, size: 12, color: C.steel)
        y += 24
        // the Kit's check-in, a prompt on the person's side of the chat
        let p = "[Sttark Claude Kit] Check-in: The label agent finished the barcode check and opened pull request 318. Next it adds the print test."
        let pw = W - 72, inner = pw - 28
        let ph = tall(p, 13.5, width: inner) + 18
        let pr = NSRect(x: W - 16 - pw, y: y, width: pw, height: ph)
        card(pr, fill: C.infoSoft, border: C.infoBorder, radius: 10)
        text(p, pr.minX + 14, pr.minY + 8, size: 13.5, width: inner)
        y += ph + 14
        // the session's answer: one line, no tools, no new work
        y += text("The barcode check is done, in pull request 318. The print test is next.", 16, y, size: 14, width: W - 56)
        assert(y <= 272, "the chat must fit the picture")
    }
}

/// An answer comes for three sessions that contacted someone: one in the list and one archived that waits on someone
/// else return to the list; one archived with no wait stays archived. A still, so one PNG.
func archivedWatchPicture() -> NSBitmapImageRep {
    frame(280) {
        text("Someone answers three sessions", 20, 16, size: 13, color: C.steel)
        let rows: [(String, String, String, Bool)] = [
            ("Press job 4417 proof", "In your list", "Starts again", true),
            ("Die order for job 5120", "Archived, waits on someone else", "Starts again", true),
            ("Ink quote", "Archived, no wait", "Stays archived", false),
        ]
        for (i, r) in rows.enumerated() {
            let rr = NSRect(x: 20, y: 40 + CGFloat(i) * 60, width: W - 40, height: 52)
            card(rr)
            text(r.0, rr.minX + 14, rr.minY + 8, size: 14, bold: true)
            text(r.1, rr.minX + 14, rr.minY + 28, size: 12.5, color: C.steel)
            chip(r.2, right: rr.maxX - 10, midY: rr.midY, good: r.3)
        }
        text("Archive a session with no wait, and an answer to it does not return it to your list.", 20, 228,
             size: 14, bold: true, width: W - 40)
    }
}

// MARK: check-ins in every session's chat

/// A still: a session's chat in the Claude app. The session started an agent and set its check-in timer (a tool step,
/// in steel); 15 minutes later the timer's prompt comes in on the person's side of the chat, word for word as
/// checkin-timer.py's PROMPT, and the session answers it in one line.
func chatTimerPicture() -> NSBitmapImageRep {
    frame(280) {
        text("Bottle labels", 16, 12, size: 13, bold: true, color: C.steel)
        C.line.setFill(); NSRect(x: 16, y: 36, width: W - 32, height: 1).fill()
        // the session's turn: the agent, then the timer it set when the Kit asked
        var y: CGFloat = 46
        y += text("I started an agent to check the label barcodes.", 16, y, size: 14, width: W - 56) + 6
        let step = "CronCreate: check-in timer, every 15 min"
        let sr = NSRect(x: 16, y: y, width: width(step, size: 12) + 20, height: 22)
        card(sr, radius: 11)
        text(step, sr.minX + 10, sr.minY + 3, size: 12, color: C.steel)
        y += 22 + 10
        let later = "15 min later"
        text(later, (W - width(later, size: 12)) / 2, y, size: 12, color: C.steel)
        y += 22
        // the timer's prompt, on the person's side of the chat
        let p = "[Sttark Claude Kit] Check-in: Tell me in one or two lines how your work in the background goes. Use no tool but CronDelete, and start no new work. When none of it still runs, delete this timer with CronDelete."
        let pw = W - 56, inner = pw - 28
        let ph = tall(p, 13, width: inner) + 16
        let pr = NSRect(x: W - 16 - pw, y: y, width: pw, height: ph)
        card(pr, fill: C.infoSoft, border: C.infoBorder, radius: 10)
        text(p, pr.minX + 14, pr.minY + 7, size: 13, width: inner)
        y += ph + 12
        // the session's answer: one line, no tools, no new work
        y += text("The label agent finished the barcode check and opened pull request 318. The print test is next.", 16, y, size: 14, width: W - 40)
        assert(y <= 274, "the chat must fit the picture")
    }
}

// MARK: secret scan

func monoFont(_ size: CGFloat) -> NSFont { NSFont(name: "Menlo", size: size) ?? .monospacedSystemFont(ofSize: size, weight: .regular) }

/// A command in the mono font, top left at a point.
func command(_ s: String, _ x: CGFloat, _ y: CGFloat, size: CGFloat = 13) {
    let a = NSAttributedString(string: s, attributes: [.font: monoFont(size), .foregroundColor: C.ink])
    a.draw(at: NSPoint(x: x, y: y))
}

/// A still: two pushes. The first has nothing in it and goes out. The second adds a GitHub token to a file, so the Kit
/// stops it before it leaves the Mac and shows the file, the line and the key masked. The allow marker for a false
/// alarm is under them.
func secretScanPicture() -> NSBitmapImageRep {
    frame(260) {
        text("The Kit reads every push before it leaves the Mac", 20, 16, size: 13, color: C.steel)
        let a = NSRect(x: 20, y: 40, width: W - 40, height: 40)
        card(a)
        command("git push origin supplier-quote", a.minX + 14, a.midY - 8)
        chip("Sent", right: a.maxX - 10, midY: a.midY, good: true)
        let b = NSRect(x: 20, y: 92, width: W - 40, height: 92)
        card(b)
        command("git push origin press-schedule", b.minX + 14, b.minY + 12)
        chip("Stopped", right: b.maxX - 10, midY: b.minY + 20, good: false)
        C.line.setFill(); NSRect(x: b.minX + 1, y: b.minY + 40, width: b.width - 2, height: 1).fill()
        text("config/press-schedule.js, line 12", b.minX + 14, b.minY + 50, size: 13, bold: true)
        text("GitHub token: ghp_***", b.minX + 14, b.minY + 68, size: 13, color: C.steel)
        text("If it is not a secret, put \"secret-scan: allow\" on that line and push again.", 20, 200, size: 14, bold: true, width: W - 40)
    }
}

func png(_ rep: NSBitmapImageRep, to path: String) {
    try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: path))
    print("wrote \(path)")
}

let only = Set(CommandLine.arguments.dropFirst())
func wanted(_ slug: String) -> Bool { only.isEmpty || only.contains(slug) }

for dark in [false, true] {
    C.dark = dark
    let end = dark ? "-dark.gif" : ".gif"
    if wanted("hold-before-limit") { gif(holdPicture(), to: "whats-new/hold-before-limit" + end) }
    if wanted("session-inbox") { gif(inboxPicture(), to: "whats-new/session-inbox" + end) }
    if wanted("server-on-by-itself") { png(serverPicture(), to: "whats-new/server-on-by-itself" + (dark ? "-dark.png" : ".png")) }
    if wanted("new-sessions-on-server") { png(serverPicture(), to: "whats-new/new-sessions-on-server" + (dark ? "-dark.png" : ".png")) }
    if wanted("own-claude-windows") { png(ownWindowsPicture(), to: "whats-new/own-claude-windows" + (dark ? "-dark.png" : ".png")) }
    if wanted("agent-windows") { png(agentWindowsPicture(), to: "whats-new/agent-windows" + (dark ? "-dark.png" : ".png")) }
    if wanted("browser-guard") { png(browserGuardPicture(), to: "whats-new/browser-guard" + (dark ? "-dark.png" : ".png")) }
    if wanted("shared-mailbox-waits") { png(mailboxPicture(), to: "whats-new/shared-mailbox-waits" + (dark ? "-dark.png" : ".png")) }
    if wanted("parallel-agents") { png(parallelAgentsPicture(), to: "whats-new/parallel-agents" + (dark ? "-dark.png" : ".png")) }
    if wanted("reply-watch") { png(replyWatchPicture(), to: "whats-new/reply-watch" + (dark ? "-dark.png" : ".png")) }
    if wanted("progress-check-ins") { png(checkinsPicture(), to: "whats-new/progress-check-ins" + (dark ? "-dark.png" : ".png")) }
    if wanted("same-work") { png(sameWorkPicture(), to: "whats-new/same-work" + (dark ? "-dark.png" : ".png")) }
    if wanted("check-ins-in-the-chat") { png(chatCheckinPicture(), to: "whats-new/check-ins-in-the-chat" + (dark ? "-dark.png" : ".png")) }
    if wanted("archived-stays-archived") { png(archivedWatchPicture(), to: "whats-new/archived-stays-archived" + (dark ? "-dark.png" : ".png")) }
    if wanted("check-ins-in-every-session") { png(chatTimerPicture(), to: "whats-new/check-ins-in-every-session" + (dark ? "-dark.png" : ".png")) }
    if wanted("secret-scan") { png(secretScanPicture(), to: "whats-new/secret-scan" + (dark ? "-dark.png" : ".png")) }
    if wanted("own-writing-style") { png(ownStylePicture(), to: "whats-new/own-writing-style" + (dark ? "-dark.png" : ".png")) }
    if wanted("cards-stay-while-answering") { png(cardStaysPicture(), to: "whats-new/cards-stay-while-answering" + (dark ? "-dark.png" : ".png")) }
    if wanted("one-live-question-card") { png(liveCardPicture(), to: "whats-new/one-live-question-card" + (dark ? "-dark.png" : ".png")) }
    if wanted("multiple-choice-questions") { png(multipleChoicePicture(), to: "whats-new/multiple-choice-questions" + (dark ? "-dark.png" : ".png")) }
}
