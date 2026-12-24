import AppKit
import QuartzCore

// How Jarvis looks: a dark-glass ball holding a swarm of light, and the bubble under it. No behaviour lives here.

enum HUDState: String {
    case idle, listening, processing, running, speaking, needsYou, done
}

extension NSColor {
    static let orbBlue = NSColor(srgbRed: 0.36, green: 0.67, blue: 1.0, alpha: 1)
    static let orbGreen = NSColor(srgbRed: 0.27, green: 0.84, blue: 0.55, alpha: 1)
    static let orbAmber = NSColor(srgbRed: 1.0, green: 0.70, blue: 0.25, alpha: 1)
}

func orbColor(for state: HUDState) -> NSColor {
    switch state {
    case .idle: return NSColor.white.withAlphaComponent(0.38)
    case .needsYou: return .orbAmber
    case .done: return .orbGreen
    case .listening, .speaking: return NSColor(srgbRed: 0.55, green: 0.90, blue: 1, alpha: 1)
    case .processing, .running: return .orbBlue
    }
}

/// How the swarm moves and looks in one state. Everything between two moods is blended, so nothing jumps.
struct Mood {
    var a: SIMD3<Double>, b: SIMD3<Double>          // the two colours the dots run between
    var radius = 0.70, spin = 0.5, wobble = 0.06, bright = 0.9, ring = 0.0, tick = 0.0, beat = 0.0
    static func of(_ s: HUDState) -> Mood {
        switch s {
        case .idle: return Mood(a: [0.62, 0.68, 0.78], b: [0.42, 0.46, 0.56], radius: 0.66, spin: 0.12, wobble: 0.03, bright: 0.45)
        case .listening: return Mood(a: [0.38, 0.88, 1.0], b: [0.58, 0.46, 1.0], radius: 0.76, spin: 0.42, wobble: 0.07, bright: 1.1)
        case .processing: return Mood(a: [0.70, 0.48, 1.0], b: [1.0, 0.45, 0.78], radius: 0.78, spin: 2.3, wobble: 0.10, bright: 1, ring: 0.55)
        case .running: return Mood(a: [0.30, 0.62, 1.0], b: [0.35, 0.95, 0.95], radius: 0.80, spin: 1.7, wobble: 0.05, bright: 1, ring: 0.85)
        case .speaking: return Mood(a: [0.75, 0.97, 1.0], b: [0.30, 0.80, 0.95], radius: 0.74, spin: 0.7, wobble: 0.10, bright: 1, beat: 1)
        case .needsYou: return Mood(a: [1.0, 0.78, 0.32], b: [1.0, 0.48, 0.25], radius: 0.76, spin: 0.35, wobble: 0.05, bright: 1, beat: 0.45)
        case .done: return Mood(a: [0.45, 1.0, 0.70], b: [0.25, 0.85, 0.62], radius: 0.70, spin: 0.3, wobble: 0.0, bright: 1, tick: 1)
        }
    }
    mutating func ease(to m: Mood, _ k: Double) {
        a += (m.a - a) * k; b += (m.b - b) * k
        for p in [\Mood.radius, \.spin, \.wobble, \.bright, \.ring, \.tick, \.beat] { self[keyPath: p] += (m[keyPath: p] - self[keyPath: p]) * k }
    }
}

final class SwarmLayer: CALayer {
    static let count = 90
    private let home: [SIMD3<Double>] = (0..<count).map { i in          // evenly spread over a ball
        let y = 1 - 2 * (Double(i) + 0.5) / Double(count), r = (1 - y * y).squareRoot(), t = Double(i) * 2.399963
        return [cos(t) * r, y, sin(t) * r]
    }
    var mood = Mood.of(.idle), level = 0.0, turn = 0.0, clock = 0.0
    override func draw(in g: CGContext) {
        let s = Double(bounds.width), c = s / 2, R = s / 2
        g.setBlendMode(.plusLighter)
        let mid = (mood.a + mood.b) / 2, glow = CGGradient(colorsSpace: CGColorSpaceCreateDeviceRGB(), colors: [CGColor(srgbRed: mid.x, green: mid.y, blue: mid.z, alpha: (0.30 + 0.35 * level) * mood.bright), CGColor(srgbRed: mid.x, green: mid.y, blue: mid.z, alpha: 0)] as CFArray, locations: [0, 1])!
        g.drawRadialGradient(glow, startCenter: CGPoint(x: c, y: c), startRadius: 0, endCenter: CGPoint(x: c, y: c), endRadius: R * (0.72 + 0.2 * level), options: [])
        let pulse = mood.beat * (0.5 + 0.5 * sin(clock * 6.3)) * 0.13, ca = cos(turn), sa = sin(turn), tilt = 0.42, ct = cos(tilt), st = sin(tilt)
        for (i, h) in home.enumerated() {
            let f = Double(i) / Double(Self.count), n = sin(h.x * 4.1 + clock * 1.7 + f * 9) * sin(h.y * 3.7 - clock * 1.3 + f * 5)
            var x = h.x * ca + h.z * sa, z = -h.x * sa + h.z * ca, y = h.y
            (y, z) = (y * ct - z * st, y * st + z * ct)
            let r = mood.radius + mood.wobble * n + level * 0.16 * (0.55 + 0.75 * n) + pulse
            x *= r; y *= r; z *= r
            if mood.ring > 0.01 {                                       // gathers into a turning, tilted ring while working
                let t = f * 2 * .pi * 3 + turn * (1 + 0.35 * sin(Double(i))), rr = mood.radius + 0.07 * sin(t * 2 + clock * 2 + Double(i % 3) * 2.1), k = mood.ring
                x += (cos(t) * rr - x) * k; y += (sin(t) * rr * 0.92 - y) * k; z += (sin(t + 1) * 0.6 - z) * k
            }
            if mood.tick > 0.01 {                                       // and into a tick when finished
                let p = f < 0.36 ? SIMD2(-0.40 + f / 0.36 * 0.27, 0.0 - f / 0.36 * 0.28) : SIMD2(-0.13 + (f - 0.36) / 0.64 * 0.55, -0.28 + (f - 0.36) / 0.64 * 0.60), k = mood.tick
                x += (p.x + 0.025 * sin(Double(i) * 7 + clock * 3) - x) * k; y += (p.y + 0.025 * cos(Double(i) * 5 + clock * 3) - y) * k; z += (0.6 - z) * k
            }
            let near = min(1, max(0, (z + 1) / 2)), d = s * (0.016 + 0.026 * near), mix = min(1, max(0, 0.5 + x * 0.6)), col = mood.a * (1 - mix) + mood.b * mix, al = (0.22 + 0.78 * near * near) * mood.bright
            let q = CGPoint(x: c + x * R * 0.98, y: c + y * R * 0.98)
            if near > 0.45 { g.setFillColor(CGColor(srgbRed: col.x, green: col.y, blue: col.z, alpha: al * 0.22)); g.fillEllipse(in: CGRect(x: q.x - d * 1.5, y: q.y - d * 1.5, width: d * 3, height: d * 3)) }
            g.setFillColor(CGColor(srgbRed: col.x, green: col.y, blue: col.z, alpha: al)); g.fillEllipse(in: CGRect(x: q.x - d / 2, y: q.y - d / 2, width: d, height: d))
        }
    }
}

final class OrbView: NSView {
    static let size: CGFloat = 58
    private let base = CAGradientLayer(), shade = CALayer(), shine = CAGradientLayer(), ring = CAShapeLayer(), swarm = SwarmLayer()
    private(set) var state: HUDState = .idle
    private var target = Mood.of(.idle), heard = 0.0, timer: Timer?, last = CACurrentMediaTime(), changed = CACurrentMediaTime(), skip = false
    var onClick: (() -> Void)?, onDoubleClick: (() -> Void)?
    private var pending: DispatchWorkItem?

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.masksToBounds = false
        let r = bounds.width / 2, c = CGPoint(x: r, y: r)
        func circle(_ radius: CGFloat) -> CGPath {          // starts at 12 o'clock and runs clockwise
            let p = CGMutablePath(); p.addArc(center: c, radius: radius, startAngle: .pi / 2, endAngle: -.pi * 1.5, clockwise: true); return p
        }
        shade.frame = bounds; shade.cornerRadius = r; shade.backgroundColor = NSColor.black.cgColor
        shade.shadowColor = NSColor.black.cgColor; shade.shadowOpacity = 0.42; shade.shadowRadius = 9; shade.shadowOffset = CGSize(width: 0, height: -3); shade.shadowPath = circle(r)
        base.frame = bounds; base.cornerRadius = r; base.masksToBounds = true; base.type = .radial
        base.colors = [NSColor(srgbRed: 0.10, green: 0.11, blue: 0.19, alpha: 1).cgColor, NSColor(srgbRed: 0.025, green: 0.03, blue: 0.06, alpha: 1).cgColor]
        base.startPoint = CGPoint(x: 0.5, y: 0.55); base.endPoint = CGPoint(x: 1.05, y: 1.1)
        shine.frame = bounds; shine.cornerRadius = r; shine.masksToBounds = true                // light falling on glass
        shine.colors = [NSColor.white.withAlphaComponent(0.17).cgColor, NSColor.clear.cgColor]; shine.startPoint = CGPoint(x: 0.4, y: 1); shine.endPoint = CGPoint(x: 0.5, y: 0.62)
        shine.borderWidth = 0.75; shine.borderColor = NSColor.white.withAlphaComponent(0.20).cgColor
        swarm.frame = bounds.insetBy(dx: 4, dy: 4); swarm.contentsScale = NSScreen.main?.backingScaleFactor ?? 2; swarm.actions = ["contents": NSNull()]; swarm.contentsFormat = .RGBA8Uint; swarm.drawsAsynchronously = true
        ring.frame = bounds; ring.path = circle(r - 2.2); ring.fillColor = nil; ring.lineWidth = 1.8; ring.lineCap = .round; ring.opacity = 0; ring.strokeEnd = 0
        for l in [shade, base, swarm, shine, ring] as [CALayer] { layer?.addSublayer(l) }
        wake()
    }
    required init?(coder: NSCoder) { fatalError() }

    private func wake() {
        guard timer == nil else { return }
        last = CACurrentMediaTime()
        let t = Timer(timeInterval: 1.0 / 30, repeats: true) { [weak self] _ in self?.step() }; t.tolerance = 0.004; RunLoop.main.add(t, forMode: .common); timer = t
    }
    private func step() {
        let calm = (state == .listening && heard < 0.03 && swarm.level < 0.02) && CACurrentMediaTime() - changed > 1.5
        skip.toggle(); if calm && skip { return }                       // half the frames while nothing is happening
        let now = CACurrentMediaTime(), dt = min(0.1, now - last); last = now
        swarm.mood.ease(to: target, 1 - exp(-dt * 6.5)); swarm.level += (heard - swarm.level) * (1 - exp(-dt * (heard > swarm.level ? 20 : 6))); heard *= exp(-dt * 5)
        swarm.turn += dt * swarm.mood.spin; swarm.clock += dt; swarm.setNeedsDisplay()
        if state == .idle, now - changed > 2 { timer?.invalidate(); timer = nil }           // muted: rests completely
    }
    func setLevel(_ v: CGFloat) { if state == .listening { heard = max(heard, min(1, Double(v))) } }

    /// Moves to a state. Repeating the same state only updates the progress, so nothing ever jumps or restarts.
    func show(_ s: HUDState, progress: Double) {
        if s != state { state = s; target = Mood.of(s); changed = CACurrentMediaTime(); if s != .listening { heard = 0 }; wake() }
        CATransaction.begin(); CATransaction.setAnimationDuration(0.45); CATransaction.setAnimationTimingFunction(CAMediaTimingFunction(name: .easeInEaseOut))
        ring.strokeColor = orbColor(for: s).cgColor; ring.opacity = s == .running && progress > 0 ? 0.95 : 0; ring.strokeEnd = CGFloat(min(1, max(0.03, progress)))
        CATransaction.commit()
    }

    // One click, two clicks and dragging are told apart here, so a double-click never also counts as a click.
    override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }
    override func mouseDown(with event: NSEvent) { layer?.opacity = 0.8 }
    override func mouseDragged(with event: NSEvent) { layer?.opacity = 1; pending?.cancel(); window?.performDrag(with: event) }
    override func mouseUp(with event: NSEvent) {
        layer?.opacity = 1; pending?.cancel()
        if event.clickCount >= 2 { onDoubleClick?(); return }
        let w = DispatchWorkItem { [weak self] in self?.onClick?() }; pending = w
        DispatchQueue.main.asyncAfter(deadline: .now() + (state == .speaking ? 0 : 0.24), execute: w)
    }
}

/// The words under the button. It fits itself to what it says.
final class Bubble: NSVisualEffectView {
    static let maxWidth: CGFloat = 310
    private let head = NSTextField(labelWithString: ""), side = NSTextField(labelWithString: ""), body = NSTextField(wrappingLabelWithString: "")
    override init(frame: NSRect) {
        super.init(frame: frame)
        material = .hudWindow; blendingMode = .behindWindow; state = .active; appearance = NSAppearance(named: .darkAqua)
        wantsLayer = true; layer?.cornerRadius = 14; layer?.cornerCurve = .continuous; layer?.masksToBounds = true
        layer?.borderWidth = 0.75; layer?.borderColor = NSColor.white.withAlphaComponent(0.13).cgColor
        head.font = .systemFont(ofSize: 11, weight: .semibold); side.font = .systemFont(ofSize: 11); side.textColor = NSColor.white.withAlphaComponent(0.42); side.alignment = .right
        body.font = .systemFont(ofSize: 13); body.textColor = NSColor.white.withAlphaComponent(0.94); body.maximumNumberOfLines = 3; body.cell?.truncatesLastVisibleLine = true
        [head, side, body].forEach(addSubview)
    }
    required init?(coder: NSCoder) { fatalError() }
    /// Returns the size it needs.
    func set(title: String, color: NSColor, brain: String, text: String) -> NSSize {
        head.stringValue = title; head.textColor = color; side.stringValue = brain; body.stringValue = text
        let pad: CGFloat = 14, hw = ceil(head.intrinsicContentSize.width) + 5, sw = ceil(side.intrinsicContentSize.width) + 5, inner = Self.maxWidth - pad * 2
        let t = text.isEmpty ? .zero : body.cell!.cellSize(forBounds: NSRect(x: 0, y: 0, width: inner, height: 240))
        let w = min(inner, max(hw + sw + 18, ceil(t.width))), bh = text.isEmpty ? 0 : min(ceil(t.height), 50)
        let size = NSSize(width: w + pad * 2, height: 10 + 14 + (bh > 0 ? 4 + bh : 0) + 10)
        head.frame = NSRect(x: pad - 2, y: size.height - 24, width: hw, height: 14); side.frame = NSRect(x: size.width - pad - sw + 2, y: size.height - 24, width: sw, height: 14)
        body.frame = NSRect(x: pad - 2, y: 10, width: w + 4, height: bh)
        return size
    }
}
