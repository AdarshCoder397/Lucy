import AppKit
import CoreGraphics
import Foundation
import Vision

// Fast local macOS Vision OCR with exact logical screen-point coordinates.
// Zero downloads — uses Apple Silicon Neural Engine via VNRecognizeTextRequest.
//
// Usage:
//   ocr [--fast|--accurate] [--screen-w W --screen-h H] [--query TEXT] <image_path>

let args = Array(CommandLine.arguments.dropFirst())
var fastMode = true
var query: String? = nil
var screenW: Double = Double(CGDisplayPixelsWide(CGMainDisplayID()))
var screenH: Double = Double(CGDisplayPixelsHigh(CGMainDisplayID()))
var imagePath: String? = nil

var i = 0
while i < args.count {
    switch args[i] {
    case "--fast": fastMode = true
    case "--accurate": fastMode = false
    case "--query":
        if i + 1 < args.count { query = args[i + 1]; i += 1 }
    case "--screen-w":
        if i + 1 < args.count { screenW = Double(args[i + 1]) ?? screenW; i += 1 }
    case "--screen-h":
        if i + 1 < args.count { screenH = Double(args[i + 1]) ?? screenH; i += 1 }
    default:
        imagePath = args[i]
    }
    i += 1
}

guard let path = imagePath,
      let nsImg = NSImage(contentsOfFile: path),
      let cgImg = nsImg.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    fputs("{\"error\":\"failed to load image\"}\n", stderr)
    exit(1)
}

/// Where each word is, so a click lands on the word itself and not on a guess along the line.
func words(_ t: VNRecognizedText) -> [[Any]] {
    var out: [[Any]] = []
    t.string.enumerateSubstrings(in: t.string.startIndex..., options: .byWords) { w, r, _, _ in
        guard let w, let b = try? t.boundingBox(for: r)?.boundingBox else { return }
        let box: [Double] = [Double(b.minX) * screenW, (1.0 - Double(b.maxY)) * screenH, Double(b.width) * screenW, Double(b.height) * screenH]
        var row: [Any] = [w]; for v in box { row.append((v * 10).rounded() / 10) }
        out.append(row)
    }
    return out
}

var lines: [[String: Any]] = []
let req = VNRecognizeTextRequest { request, _ in
    guard let results = request.results as? [VNRecognizedTextObservation] else { return }
    for obs in results {
        guard let best = obs.topCandidates(1).first else { continue }
        let text = best.string.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !text.isEmpty else { continue }
        let b = obs.boundingBox
        // Vision boundingBox is normalized with bottom-left origin; convert to top-left screen points
        let x = b.origin.x * screenW
        let y = (1.0 - b.origin.y - b.size.height) * screenH
        let w = b.size.width * screenW
        let h = b.size.height * screenH
        lines.append([
            "text": text,
            "conf": round(Double(best.confidence) * 100) / 100,
            "x": round(x * 10) / 10,
            "y": round(y * 10) / 10,
            "w": round(w * 10) / 10,
            "h": round(h * 10) / 10,
            "cx": round((x + w / 2.0) * 10) / 10,
            "cy": round((y + h / 2.0) * 10) / 10,
            "words": words(best),
        ])
    }
}
req.recognitionLevel = fastMode ? .fast : .accurate
req.usesLanguageCorrection = !fastMode
req.recognitionLanguages = ["en-US"]

let handler = VNImageRequestHandler(cgImage: cgImg, options: [:])
try? handler.perform([req])

// Sort top-to-bottom, left-to-right
lines.sort {
    let y0 = ($0["y"] as? Double) ?? 0
    let y1 = ($1["y"] as? Double) ?? 0
    if abs(y0 - y1) > 14 { return y0 < y1 }
    return (($0["x"] as? Double) ?? 0) < (($1["x"] as? Double) ?? 0)
}

var matches: [[String: Any]] = []
if let q = query?.lowercased().trimmingCharacters(in: .whitespacesAndNewlines), !q.isEmpty {
    matches = lines.filter {
        let t = (($0["text"] as? String) ?? "").lowercased()
        return t == q || t.contains(q)
    }
    matches.sort {
        let t0 = (($0["text"] as? String) ?? "").lowercased()
        let t1 = (($1["text"] as? String) ?? "").lowercased()
        let s0 = (t0 == q ? 0 : (t0.hasPrefix(q) ? 1 : 2)) * 1000 + t0.count
        let s1 = (t1 == q ? 0 : (t1.hasPrefix(q) ? 1 : 2)) * 1000 + t1.count
        return s0 < s1
    }
}

let out: [String: Any] = [
    "screen_w": screenW,
    "screen_h": screenH,
    "count": lines.count,
    "matches": matches,
    "lines": lines,
]
if let data = try? JSONSerialization.data(withJSONObject: out),
   let str = String(data: data, encoding: .utf8) {
    print(str)
}
