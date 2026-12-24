import AppKit
// Draws every state to a picture: swiftc tests/draw_look.swift look.swift -o x && x out.png
@main struct Draw { @MainActor static func main() {
    _ = NSApplication.shared
    let states: [(HUDState, String, String, Double)] = [(.idle, "Muted", "Click to start listening", 0), (.listening, "Listening", "open Notes and write a two-line poem about chai", 0), (.processing, "Thinking", "make it funnier", 0),
        (.running, "Working  2 of 3", "Typing", 0.4), (.speaking, "Jarvis", "Codex hit its limit, so I'm using Claude now.", 0), (.needsYou, "Needs you", "Send “main late aaunga” to Priya? Yes or no.", 0), (.done, "Done", "", 1)]
    let w: CGFloat = 280, h: CGFloat = 130, rep = NSBitmapImageRep(bitmapDataPlanes: nil, pixelsWide: Int(w * 4) * 2, pixelsHigh: Int(h * 2) * 2, bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false, colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0)!
    let g = NSGraphicsContext(bitmapImageRep: rep)!, c = g.cgContext; c.scaleBy(x: 2, y: 2)
    for (n, s) in states.enumerated() {
        let x = CGFloat(n % 4) * w, y = CGFloat(1 - n / 4) * h
        c.setFillColor(NSColor(white: n % 2 == 0 ? 0.93 : 0.30, alpha: 1).cgColor); c.fill(CGRect(x: x, y: y, width: w, height: h))
        let o = OrbView(frame: NSRect(x: 0, y: 0, width: 36, height: 36)); o.show(s.0, progress: s.3); if s.0 == .listening { for _ in 0..<9 { o.setLevel(0.8) } }
        c.saveGState(); c.translateBy(x: x + w / 2 - 18, y: y + 82); o.layer!.render(in: c); c.restoreGState()
        let b = Bubble(frame: .zero), size = b.set(title: s.1, color: s.0 == .idle ? NSColor.white.withAlphaComponent(0.6) : orbColor(for: s.0), brain: "Codex", text: s.2); b.frame.size = size; b.layoutSubtreeIfNeeded()
        c.saveGState(); c.translateBy(x: x + (w - size.width) / 2, y: y + 74 - size.height)
        c.setFillColor(NSColor(white: 0.16, alpha: 0.96).cgColor); c.addPath(CGPath(roundedRect: CGRect(origin: .zero, size: size), cornerWidth: 11, cornerHeight: 11, transform: nil)); c.fillPath()
        NSGraphicsContext.current = NSGraphicsContext(cgContext: c, flipped: false)
        for v in b.subviews { c.saveGState(); c.translateBy(x: v.frame.minX, y: v.frame.minY); (v as? NSTextField)?.cell?.draw(withFrame: v.bounds, in: v); c.restoreGState() }
        c.restoreGState()
    }
    try! rep.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: CommandLine.arguments[1]))
} }
