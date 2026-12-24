// Jarvis's cursor and on-screen drawings: a click-through layer above every window.
// The daemon starts it and sends one JSON command per line on stdin. It quits when the daemon does.
import AppKit
import QuartzCore

func color(_ n: String?) -> NSColor {
    switch (n ?? "cyan").lowercased() {
    case "red": return NSColor(srgbRed: 1, green: 0.24, blue: 0.28, alpha: 1)
    case "blue": return NSColor(srgbRed: 0.24, green: 0.58, blue: 1, alpha: 1)
    case "green": return NSColor(srgbRed: 0.20, green: 0.92, blue: 0.52, alpha: 1)
    case "yellow": return NSColor(srgbRed: 1, green: 0.84, blue: 0.16, alpha: 1)
    case "orange": return NSColor(srgbRed: 1, green: 0.52, blue: 0.16, alpha: 1)
    case "purple": return NSColor(srgbRed: 0.74, green: 0.36, blue: 1, alpha: 1)
    case "pink": return NSColor(srgbRed: 1, green: 0.36, blue: 0.72, alpha: 1)
    case "white": return .white
    case "black": return .black
    default: return NSColor(srgbRed: 0.12, green: 0.90, blue: 1, alpha: 1)
    }
}

final class FlippedView: NSView { override var isFlipped: Bool { true } }

final class Canvas {
    let window: NSWindow, root = CALayer(), art = CALayer(), cursor = CALayer(), scale: CGFloat
    var items: [String: CALayer] = [:]
    var pos: CGPoint

    init() {
        let screen = NSScreen.screens.first!, f = screen.frame
        scale = screen.backingScaleFactor
        pos = CGPoint(x: f.width / 2, y: f.height / 2)
        window = NSWindow(contentRect: f, styleMask: .borderless, backing: .buffered, defer: false)
        window.isOpaque = false; window.backgroundColor = .clear; window.hasShadow = false
        window.ignoresMouseEvents = true
        window.level = .screenSaver
        window.sharingType = ProcessInfo.processInfo.environment["JARVIS_OVERLAY_CAPTURE"] == "1" ? .readOnly : .none  // Jarvis reads the screen, not its own drawings
        window.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .stationary, .ignoresCycle]
        let v = FlippedView(frame: NSRect(origin: .zero, size: f.size))   // top-left origin, like screen coordinates
        v.wantsLayer = true; root.frame = v.bounds; v.layer!.addSublayer(root)
        window.contentView = v
        art.frame = CGRect(origin: .zero, size: f.size); root.addSublayer(art)
        buildCursor(); root.addSublayer(cursor)
        window.orderFrontRegardless()
    }

    let pill = CALayer(), halo = CALayer()
    var trail: [CALayer] = [], rest: DispatchWorkItem?, glide: Timer?

    func buildCursor() {
        // There is one pointer: the Mac's own. Jarvis only lights it up while moving it.
        halo.contents = dot(NSColor(srgbRed: 0.38, green: 0.62, blue: 1, alpha: 1)); halo.bounds = CGRect(x: 0, y: 0, width: 70, height: 70); halo.position = CGPoint(x: 5, y: 8)
        let t = text("Jarvis", 11, .white); pill.frame = CGRect(x: 17, y: 23, width: t.bounds.width + 15, height: 19); pill.cornerRadius = 9.5
        pill.backgroundColor = NSColor(srgbRed: 0.40, green: 0.42, blue: 1, alpha: 0.96).cgColor
        pill.shadowColor = NSColor.black.cgColor; pill.shadowOpacity = 0.22; pill.shadowRadius = 4; pill.shadowOffset = CGSize(width: 0, height: 2)
        t.position = CGPoint(x: pill.bounds.midX, y: pill.bounds.midY); pill.addSublayer(t)
        for i in 0..<14 {                                   // a tail of light that follows along the same path and fades
            let f = 1 - CGFloat(i) / 14, d = CALayer(), w = 5 + 13 * f
            d.contents = dot(NSColor(srgbRed: 0.30 + 0.25 * (1 - f), green: 0.78 - 0.34 * (1 - f), blue: 1, alpha: 1)); d.bounds = CGRect(x: 0, y: 0, width: w, height: w); d.opacity = 0; d.zPosition = 5
            trail.append(d); root.addSublayer(d)
        }
        cursor.addSublayer(halo); cursor.addSublayer(pill); cursor.opacity = 0
        cursor.position = pos; cursor.zPosition = 10
    }
    /// A soft round light.
    func dot(_ c: NSColor) -> CGImage {
        let n = 64, g = CGContext(data: nil, width: n, height: n, bitsPerComponent: 8, bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(), bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue)!, m = CGPoint(x: 32, y: 32)
        g.drawRadialGradient(CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(), colors: [c.withAlphaComponent(0.95).cgColor, c.withAlphaComponent(0.35).cgColor, c.withAlphaComponent(0).cgColor] as CFArray, locations: [0, 0.35, 1])!, startCenter: m, startRadius: 0, endCenter: m, endRadius: 32, options: [])
        return g.makeImage()!
    }
    /// The glow shows while Jarvis works the pointer and goes away soon after.
    func calm() {
        rest?.cancel(); CATransaction.begin(); CATransaction.setAnimationDuration(0.15); cursor.opacity = 1; CATransaction.commit()
        let w = DispatchWorkItem { [weak self] in self?.leave() }
        rest = w; DispatchQueue.main.asyncAfter(deadline: .now() + 0.9, execute: w)
    }
    func leave() {
        rest?.cancel(); CATransaction.begin(); CATransaction.setAnimationDuration(0.3); cursor.opacity = 0; trail.forEach { $0.opacity = 0 }; CATransaction.commit()
    }

    func text(_ s: String, _ size: CGFloat, _ c: NSColor, shadow: Bool = false, strike: Bool = false, width: CGFloat? = nil) -> CATextLayer {
        var at: [NSAttributedString.Key: Any] = [.font: NSFont.systemFont(ofSize: size, weight: .semibold), .foregroundColor: c]
        if strike { at[.strikethroughStyle] = NSUnderlineStyle.single.rawValue }
        let a = NSAttributedString(string: s, attributes: at), l = CATextLayer()
        let max = width ?? 4000
        let b = a.boundingRect(with: NSSize(width: max, height: 4000), options: [.usesLineFragmentOrigin, .usesFontLeading])
        l.string = a; l.isWrapped = width != nil; l.contentsScale = scale
        l.bounds = CGRect(x: 0, y: 0, width: ceil(b.width) + 4, height: ceil(b.height) + 2)
        if shadow { l.shadowColor = NSColor.black.cgColor; l.shadowOpacity = 0.9; l.shadowRadius = 7; l.shadowOffset = .zero }
        return l
    }

    func pointer() -> CGPoint { CGEvent(source: nil)?.location ?? pos }

    func move(_ x: CGFloat, _ y: CGFloat, _ ms: Double) {
        glide?.invalidate()
        let from = pointer(), to = CGPoint(x: x, y: y), d = hypot(to.x - from.x, to.y - from.y); pos = to
        func put(_ l: CALayer, _ p: CGPoint) { CATransaction.begin(); CATransaction.setDisableActions(true); l.position = p; CATransaction.commit() }
        put(cursor, from); calm()
        guard d > 1 else { return }
        let secs = max(0.01, ms / 1000), u = CGPoint(x: (to.x - from.x) / d, y: (to.y - from.y) / d), side: CGFloat = u.x >= 0 ? 1 : -1, bend = min(90, d * 0.13) * side
        // leaves gently, sweeps along an arc, and settles in: two control points make the arrival straighter than the departure
        let c1 = CGPoint(x: from.x + u.x * d * 0.30 + u.y * bend, y: from.y + u.y * d * 0.30 - u.x * bend), c2 = CGPoint(x: from.x + u.x * d * 0.74 + u.y * bend * 0.75, y: from.y + u.y * d * 0.74 - u.x * bend * 0.75)
        func at(_ time: Double) -> CGPoint {
            let k = CGFloat(min(1, max(0, time / secs))), e = k * k * k * (k * (k * 6 - 15) + 10), r = 1 - e
            func mix(_ a: CGFloat, _ b: CGFloat, _ c: CGFloat, _ d: CGFloat) -> CGFloat { r * r * r * a + 3 * r * r * e * b + 3 * r * e * e * c + e * e * e * d }
            return CGPoint(x: mix(from.x, c1.x, c2.x, to.x), y: mix(from.y, c1.y, c2.y, to.y))
        }
        let t0 = CACurrentMediaTime(); var last = from, landed = false
        let timer = Timer(timeInterval: 1.0 / 120, repeats: true) { [weak self] t in
            guard let self = self else { t.invalidate(); return }
            let real = self.pointer()
            if !landed, hypot(real.x - last.x, real.y - last.y) > 12 { t.invalidate(); self.leave(); return }      // the user has taken the mouse: let go at once
            let now = CACurrentMediaTime() - t0, p = at(now)
            if !landed { CGWarpMouseCursorPosition(p); CGAssociateMouseAndMouseCursorPosition(1); last = self.pointer(); landed = now >= secs }
            put(self.cursor, p)
            for (i, dot) in self.trail.enumerated() where d > 60 {
                let late = now - 0.012 * Double(i + 1), f = Float(1 - Double(i) / Double(self.trail.count))
                put(dot, at(late)); CATransaction.begin(); CATransaction.setDisableActions(true); dot.opacity = late <= 0 || late >= secs ? 0 : 0.7 * f * Float(sin(late / secs * .pi)); CATransaction.commit()
            }
            if now >= secs + 0.18 { t.invalidate() }
        }
        RunLoop.main.add(timer, forMode: .common); glide = timer
    }

    func click() {
        calm()
        for (i, end) in [1.0, 1.55].enumerated() {                      // two soft ripples and a brief bloom
            let r = CAShapeLayer(); r.path = CGPath(ellipseIn: CGRect(x: -19, y: -19, width: 38, height: 38), transform: nil)
            r.fillColor = i == 0 ? NSColor(srgbRed: 0.38, green: 0.70, blue: 1, alpha: 0.26).cgColor : nil; r.strokeColor = NSColor(srgbRed: 0.45, green: 0.72, blue: 1, alpha: 1).cgColor; r.lineWidth = i == 0 ? 2 : 1.2
            r.position = pos; r.opacity = 0; r.zPosition = 6; root.addSublayer(r)
            let s = CABasicAnimation(keyPath: "transform.scale"); s.fromValue = 0.15; s.toValue = end
            let o = CABasicAnimation(keyPath: "opacity"); o.fromValue = i == 0 ? 0.95 : 0.6; o.toValue = 0
            let g = CAAnimationGroup(); g.animations = [s, o]; g.duration = 0.5 + 0.12 * Double(i); g.beginTime = CACurrentMediaTime() + 0.06 * Double(i); g.timingFunction = CAMediaTimingFunction(controlPoints: 0.15, 0.7, 0.3, 1); r.add(g, forKey: nil)
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) { r.removeFromSuperlayer() }
        }
    }

    func draw(_ c: [String: Any]) {
        func n(_ k: String, _ d: CGFloat = 0) -> CGFloat { (c[k] as? NSNumber).map { CGFloat($0.doubleValue) } ?? d }
        let id = c["id"] as? String ?? UUID().uuidString, kind = c["shape"] as? String ?? "text", col = color(c["color"] as? String)
        let label = c["text"] as? String ?? "", g = CALayer()
        let x = n("x"), y = n("y"), w = max(n("w", 120), 8), h = max(n("h", 60), 8)
        if kind == "text" {
            let t = text(label, max(12, min(300, n("size", 44))), col, shadow: true, width: root.bounds.width * 0.85)
            t.position = CGPoint(x: min(max(x, t.bounds.midX + 8), root.bounds.width - t.bounds.midX - 8), y: min(max(y, t.bounds.midY + 30), root.bounds.height - t.bounds.midY - 8))
            g.addSublayer(t)
        } else if kind == "checklist" {
            let rows = (c["items"] as? [[String: Any]] ?? []).prefix(14), card = CALayer(); var top: CGFloat = 14
            if !label.isEmpty { let t = text(label, 16, col, width: 290); t.anchorPoint = .zero; t.position = CGPoint(x: 16, y: top); card.addSublayer(t); top += t.bounds.height + 8 }
            for r in rows {
                let done = r["done"] as? Bool ?? false
                let t = text((done ? "✓  " : "○  ") + (r["text"] as? String ?? ""), 14, done ? color("green") : .white, strike: false, width: 290)
                t.anchorPoint = .zero; t.position = CGPoint(x: 16, y: top); card.addSublayer(t); top += t.bounds.height + 7
            }
            card.frame = CGRect(x: root.bounds.width - 346, y: 80, width: 322, height: top + 8); card.cornerRadius = 16
            card.backgroundColor = NSColor(srgbRed: 0.05, green: 0.07, blue: 0.12, alpha: 0.93).cgColor
            card.borderColor = col.withAlphaComponent(0.5).cgColor; card.borderWidth = 1.2
            g.addSublayer(card)
        } else {
            let p = CGMutablePath(), s = CAShapeLayer(), r = CGRect(x: x - w / 2, y: y - h / 2, width: w, height: h)
            switch kind {
            case "circle":                                   // drawn like a pen would: a little more than one turn, not quite closing on itself
                for i in 0...96 {
                    let t = -2.2 + Double(i) / 96 * 6.9, k = 1 + 0.045 * Double(i) / 96, q = CGPoint(x: x + CGFloat(cos(t) * k) * w / 2, y: y + CGFloat(sin(t) * k) * h / 2)
                    i == 0 ? p.move(to: q) : p.addLine(to: q)
                }
            case "underline":
                let a = CGPoint(x: r.minX, y: r.maxY + 3), b = CGPoint(x: r.maxX, y: r.maxY + 1)
                p.move(to: a); p.addCurve(to: b, control1: CGPoint(x: a.x + w * 0.35, y: a.y + 5), control2: CGPoint(x: a.x + w * 0.65, y: a.y - 4))
            case "line", "arrow":
                let a = CGPoint(x: x, y: y), b = CGPoint(x: n("x2", x + 100), y: n("y2", y))
                p.move(to: a); p.addLine(to: b)
                if kind == "arrow" {
                    let t = atan2(b.y - a.y, b.x - a.x)
                    for d in [-0.5, 0.5] { p.move(to: b); p.addLine(to: CGPoint(x: b.x - 24 * cos(t + d), y: b.y - 24 * sin(t + d))) }
                }
            default: p.addRoundedRect(in: r, cornerWidth: min(10, w / 2), cornerHeight: min(10, h / 2))
            }
            if kind == "focus" {                             // the rest of the screen dims, so the eye goes straight to it
                let hole = CGMutablePath(), dim = CAShapeLayer(); hole.addRect(root.bounds); hole.addRoundedRect(in: r, cornerWidth: min(10, w / 2), cornerHeight: min(10, h / 2))
                for o in c["also"] as? [[NSNumber]] ?? [] where o.count == 4 {
                    let q = CGRect(x: o[0].doubleValue - o[2].doubleValue / 2, y: o[1].doubleValue - o[3].doubleValue / 2, width: o[2].doubleValue, height: o[3].doubleValue)
                    guard q.width > 1, q.height > 1 else { continue }
                    for t in [hole, p] { t.addRoundedRect(in: q, cornerWidth: min(10, q.width / 2), cornerHeight: min(10, q.height / 2)) }
                }
                dim.path = hole; dim.fillRule = .evenOdd; dim.fillColor = NSColor(srgbRed: 0.02, green: 0.03, blue: 0.08, alpha: 0.5).cgColor; g.addSublayer(dim)
                let f = CABasicAnimation(keyPath: "opacity"); f.fromValue = 0; f.toValue = 1; f.duration = 0.28; dim.add(f, forKey: nil)
            }
            s.path = p; s.strokeColor = col.cgColor; s.lineWidth = 4.5; s.lineCap = .round
            s.fillColor = kind == "highlight" ? col.withAlphaComponent(0.22).cgColor : nil
            s.shadowColor = col.cgColor; s.shadowOpacity = 0.8; s.shadowRadius = 6; s.shadowOffset = .zero
            g.addSublayer(s)
            let e = CABasicAnimation(keyPath: "strokeEnd"); e.fromValue = 0; e.toValue = 1; e.duration = n("fade") > 0 ? 0.5 : 0.25; e.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut); s.add(e, forKey: nil)
            if n("fade") > 0 {                               // two slow breaths of light
                let b = CABasicAnimation(keyPath: "shadowRadius"); b.fromValue = 6; b.toValue = 17; b.duration = 0.55; b.autoreverses = true; b.repeatCount = 2; b.beginTime = CACurrentMediaTime() + 0.45; b.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut); s.add(b, forKey: nil)
            }
            if !label.isEmpty {
                let t = text(label, max(14, n("size", 20)), col, shadow: true)
                t.position = CGPoint(x: min(max(x, t.bounds.midX + 8), root.bounds.width - t.bounds.midX - 8), y: max(44, y - (kind == "line" || kind == "arrow" ? 0 : h / 2) - t.bounds.height))
                g.addSublayer(t)
            }
        }
        items[id]?.removeFromSuperlayer(); items[id] = g; art.addSublayer(g)
        let stay = Double(n("fade"))
        if stay > 0 {
            DispatchQueue.main.asyncAfter(deadline: .now() + stay) { [weak self, weak g] in
                guard let g = g else { return }
                CATransaction.begin(); CATransaction.setAnimationDuration(0.9); CATransaction.setCompletionBlock { g.removeFromSuperlayer(); if self?.items[id] === g { self?.items[id] = nil } }
                g.opacity = 0; CATransaction.commit()
            }
        }
    }

    func handle(_ c: [String: Any]) {
        func n(_ k: String) -> CGFloat { CGFloat((c[k] as? NSNumber)?.doubleValue ?? 0) }
        switch c["op"] as? String {
        case "move": move(n("x"), n("y"), max(1, Double(n("ms"))))
        case "click": click()
        case "draw": draw(c)
        case "remove": if let id = c["id"] as? String { items.removeValue(forKey: id)?.removeFromSuperlayer() }
        case "clear": items.values.forEach { $0.removeFromSuperlayer() }; items = [:]
        default: break
        }
    }
}

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
let canvas = Canvas()
Thread.detachNewThread {
    while let line = readLine() {
        guard let d = line.data(using: .utf8), let c = try? JSONSerialization.jsonObject(with: d) as? [String: Any] else { continue }
        DispatchQueue.main.async { canvas.handle(c) }
    }
    exit(0)
}
app.run()
