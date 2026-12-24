import AppKit

let outDir = NSString(string: "~/MultiCursor/Jarvis.iconset").expandingTildeInPath
let fm = FileManager.default
try? fm.removeItem(atPath: outDir)
try fm.createDirectory(atPath: outDir, withIntermediateDirectories: true)

func renderIcon(size: Int) -> Data {
    let s = CGFloat(size)
    let rep = NSBitmapImageRep(
        bitmapDataPlanes: nil, pixelsWide: size, pixelsHigh: size,
        bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
        colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0
    )!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: rep)
    let ctx = NSGraphicsContext.current!.cgContext
    ctx.setAllowsAntialiasing(true)
    ctx.setShouldAntialias(true)

    let pad = s * 0.06
    let rect = CGRect(x: pad, y: pad, width: s - pad * 2, height: s - pad * 2)
    let center = CGPoint(x: s / 2, y: s / 2)

    // Rounded dark-glass macOS squircle background
    let bgPath = CGPath(roundedRect: rect, cornerWidth: s * 0.22, cornerHeight: s * 0.22, transform: nil)
    ctx.saveGState()
    ctx.addPath(bgPath)
    ctx.clip()
    let bgGrad = CGGradient(
        colorsSpace: CGColorSpaceCreateDeviceRGB(),
        colors: [
            NSColor(srgbRed: 0.04, green: 0.07, blue: 0.14, alpha: 1.0).cgColor,
            NSColor(srgbRed: 0.02, green: 0.03, blue: 0.08, alpha: 1.0).cgColor,
        ] as CFArray,
        locations: [0.0, 1.0]
    )!
    ctx.drawLinearGradient(bgGrad, start: CGPoint(x: s/2, y: s), end: CGPoint(x: s/2, y: 0), options: [])

    // Subtle radial cyan aura behind orb
    let auraGrad = CGGradient(
        colorsSpace: CGColorSpaceCreateDeviceRGB(),
        colors: [
            NSColor(srgbRed: 0.12, green: 0.88, blue: 1.0, alpha: 0.42).cgColor,
            NSColor(srgbRed: 0.42, green: 0.38, blue: 1.0, alpha: 0.18).cgColor,
            NSColor(srgbRed: 0.0, green: 0.0, blue: 0.0, alpha: 0.0).cgColor,
        ] as CFArray,
        locations: [0.0, 0.45, 1.0]
    )!
    ctx.drawRadialGradient(auraGrad, startCenter: center, startRadius: 0, endCenter: center, endRadius: s * 0.44, options: [])
    ctx.restoreGState()

    // Crisp hairline border on squircle
    ctx.addPath(bgPath)
    ctx.setStrokeColor(NSColor(srgbRed: 0.25, green: 0.85, blue: 1.0, alpha: 0.32).cgColor)
    ctx.setLineWidth(max(1.0, s * 0.012))
    ctx.strokePath()

    // Outer Arc Reactor ring
    let r1 = s * 0.30
    ctx.setStrokeColor(NSColor(srgbRed: 0.16, green: 0.88, blue: 1.0, alpha: 0.85).cgColor)
    ctx.setLineWidth(max(1.5, s * 0.028))
    ctx.setLineCap(.round)
    for deg in stride(from: 0.0, to: 360.0, by: 90.0) {
        let a0 = (deg + 14.0) * .pi / 180.0
        let a1 = (deg + 76.0) * .pi / 180.0
        ctx.addArc(center: center, radius: r1, startAngle: a0, endAngle: a1, clockwise: false)
        ctx.strokePath()
    }

    // Inner segmented micro ring
    let r2 = s * 0.21
    ctx.setStrokeColor(NSColor.white.withAlphaComponent(0.75).cgColor)
    ctx.setLineWidth(max(1.0, s * 0.016))
    for deg in stride(from: 0.0, to: 360.0, by: 60.0) {
        let a0 = (deg + 10.0) * .pi / 180.0
        let a1 = (deg + 42.0) * .pi / 180.0
        ctx.addArc(center: center, radius: r2, startAngle: a0, endAngle: a1, clockwise: false)
        ctx.strokePath()
    }

    // Glowing core sphere
    let coreR = s * 0.13
    let coreGrad = CGGradient(
        colorsSpace: CGColorSpaceCreateDeviceRGB(),
        colors: [
            NSColor.white.cgColor,
            NSColor(srgbRed: 0.18, green: 0.90, blue: 1.0, alpha: 1.0).cgColor,
            NSColor(srgbRed: 0.38, green: 0.42, blue: 1.0, alpha: 0.95).cgColor,
        ] as CFArray,
        locations: [0.0, 0.45, 1.0]
    )!
    ctx.saveGState()
    ctx.addEllipse(in: CGRect(x: center.x - coreR, y: center.y - coreR, width: coreR * 2, height: coreR * 2))
    ctx.clip()
    ctx.drawRadialGradient(coreGrad, startCenter: CGPoint(x: center.x - coreR * 0.2, y: center.y + coreR * 0.2), startRadius: 0, endCenter: center, endRadius: coreR * 1.15, options: [])
    ctx.restoreGState()

    NSGraphicsContext.restoreGraphicsState()
    return rep.representation(using: .png, properties: [:])!
}

let specs: [(String, Int)] = [
    ("icon_16x16.png", 16), ("icon_16x16@2x.png", 32),
    ("icon_32x32.png", 32), ("icon_32x32@2x.png", 64),
    ("icon_128x128.png", 128), ("icon_128x128@2x.png", 256),
    ("icon_256x256.png", 256), ("icon_256x256@2x.png", 512),
    ("icon_512x512.png", 512), ("icon_512x512@2x.png", 1024),
]
for (name, sz) in specs {
    try renderIcon(size: sz).write(to: URL(fileURLWithPath: "\(outDir)/\(name)"))
}
print("ICONSET OK")
