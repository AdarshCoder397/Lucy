import AppKit
import AVFoundation
import Carbon.HIToolbox
import Speech

// MARK: - Models & Paths

struct HUDPayload {
    var state: HUDState = .idle
    var task: String = ""
    var transcript: String = ""
    var reply: String = ""
    var doneCount: Int = 0
    var totalCount: Int = 0
}

// The orb lives beside mc.py, so the folder can sit anywhere.
let baseDir = Bundle.main.bundleURL.deletingLastPathComponent().path
let configPath = NSString(string: "~/.jarvis/config.json").expandingTildeInPath
let jsonPath = "\(baseDir)/status.json"
let brainsPath = "\(baseDir)/brains.json"
let inboxJSONL = "\(baseDir)/inbox.jsonl"
let speakingFlag = "\(baseDir)/speaking.flag"

// MARK: - Parsing & Inbox

func parseStatusJSON(_ data: Data) -> HUDPayload? {
    guard let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else { return nil }
    var p = HUDPayload()
    if let raw = (obj["state"] as? String)?.uppercased() {
        if raw.contains("SPEAK") { p.state = .speaking }
        else if raw.contains("LISTEN") { p.state = .listening }
        else if raw.contains("PROCESS") { p.state = .processing }
        else if raw.contains("NEED") { p.state = .needsYou }
        else if raw.contains("DONE") { p.state = .done }
        else if raw.contains("IDLE") { p.state = .idle }
        else { p.state = .running }
    }
    p.task = (obj["task"] as? String) ?? (obj["subtitle"] as? String) ?? p.task
    p.transcript = (obj["transcript"] as? String) ?? ""
    p.reply = (obj["reply"] as? String) ?? ""
    p.doneCount = (obj["done"] as? Int) ?? 0
    p.totalCount = (obj["total"] as? Int) ?? 0
    return p
}

func appendPromptToInbox(_ text: String, source: String, locale: String, partial: Bool = false, ear: (kind: String, alt: String)? = nil, playing: String? = nil) {
    let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
    guard trimmed.count >= 2 else { return }
    try? FileManager.default.createDirectory(atPath: baseDir, withIntermediateDirectories: true)
    var entry: [String: Any] = [
        "ts": ISO8601DateFormatter().string(from: Date()),
        "epoch": Date().timeIntervalSince1970,
        "source": source,
        "locale": locale,
        "text": trimmed,
    ]
    if partial { entry["partial"] = true }
    if let playing { entry["playing"] = playing }
    if let ear { entry["ear"] = true; entry["kind"] = ear.kind; entry["alt"] = ear.alt }
    if let data = try? JSONSerialization.data(withJSONObject: entry),
       var line = String(data: data, encoding: .utf8) {
        line += "\n"
        if FileManager.default.fileExists(atPath: inboxJSONL),
           let fh = FileHandle(forWritingAtPath: inboxJSONL) {
            fh.seekToEndOfFile()
            if let ld = line.data(using: .utf8) { fh.write(ld) }
            try? fh.close()
        } else {
            try? line.write(toFile: inboxJSONL, atomically: true, encoding: .utf8)
        }
    }
}

// MARK: - Echo-Safe Built-in Speech Listener (zero model download)

final class SpeechListener {
    private var audioEngine: AVAudioEngine?
    private var recognitionRequest: SFSpeechAudioBufferRecognitionRequest?
    private var recognitionTask: SFSpeechRecognitionTask?
    private var recognizer: SFSpeechRecognizer?
    private(set) var armed = false       // user wants continuous listening on
    private(set) var micActive = false   // mic tap currently running
    private(set) var localeId = "en-IN"
    private var waitingForAgent = false
    private var lastCommitted = ""
    private var silenceTimer: Timer?
    private var previewTimer: Timer?       // a short pause: let the brain start thinking before the sentence is final
    private var restartWorkItem: DispatchWorkItem?
    private var waitFallbackTimer: Timer?
    private var speakCheckTimer: Timer?
    private var hasSpeechEnergy = false
    private var preferOnDevice = true
    private var generation = 0        // callbacks from a replaced engine are ignored

    private let commandHints = ["Jarvis", "WhatsApp", "YouTube", "LinkedIn", "Instagram", "Gmail", "open", "close", "stop", "cancel",
        "instead", "wait", "search", "profile", "scroll down", "scroll up", "volume up", "volume down", "screenshot", "new tab",
        "close tab", "send a message to", "what's on my screen", "click", "kholo", "band karo", "ruko", "haan", "nahi"]

    /// Commands plus installed apps and contacts, which the daemon writes to hints.json.
    private func hints() -> [String] {
        let extra = (try? Data(contentsOf: URL(fileURLWithPath: "\(baseDir)/hints.json")))
            .flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String] } ?? []
        return Array((commandHints + extra.reversed()).prefix(100))
    }

    var isListening: Bool { armed }

    // The always-open listener. The older one-sentence-at-a-time engine below is used only if this Mac or language lacks it.
    private var ear: AnyObject?
    private var earFailures = 0
    private var quietUntil = Date.distantPast
    private var older = false               // true only while the older engine is the one in use; the two must never run together
    private func useOlder() { older = true; beginEngine() }
    private func openEar() {
        older = false; speakCheckTimer?.invalidate(); pauseMic()
        guard #available(macOS 26.0, *) else { useOlder(); return }
        let id = localeId
        Task { @MainActor [weak self] in
            guard let self, self.armed, self.ear == nil else { return }
            guard self.earFailures < 3, await Ear.ready(id) else { NSLog("Jarvis: using the older listener for \(id)"); self.useOlder(); return }
            guard self.armed, self.ear == nil, id == self.localeId else { return }
            let e = Ear(locale: id, hints: { [weak self] in self?.hints() ?? [] }); self.ear = e; e.removeEcho = SpeechListener.ignoreMac
            e.onLevel = { [weak self] in self?.onLevel?($0) }
            e.onText = { [weak self] text, alt, kind in
                guard let self, self.armed else { return }
                self.earFailures = 0
                if kind == "final", self.isNoiseFragment(text) { return }
                appendPromptToInbox(text, source: "apple_speech", locale: id, partial: kind != "final", ear: (kind, alt), playing: e.clean ? nil : Playing.app())
                if FileManager.default.fileExists(atPath: speakingFlag) { self.quietUntil = Date().addingTimeInterval(1.5) }
                guard Date() > self.quietUntil else { return }          // probably Jarvis's own voice: don't show it as yours
                if kind == "final" { self.onFinal?(text) } else { self.onPartial?(text) }
            }
            e.onProblem = { [weak self] why in
                guard let self else { return }
                NSLog("Jarvis listener: \(why)")
                self.closeEar()
                if why != "refresh" { self.earFailures += 1; self.onStateChange?(false, why) }
                DispatchQueue.main.asyncAfter(deadline: .now() + (why == "refresh" ? 0.05 : 1.5)) { if self.armed && self.ear == nil { self.openEar() } }
            }
            do { try await e.start() } catch { self.closeEar(); self.earFailures = 3; NSLog("Jarvis listener: \(error)"); self.useOlder() }
        }
    }
    private func closeEar() {
        if #available(macOS 26.0, *) { (ear as? Ear)?.stop() }
        ear = nil
    }

    var onLevel: ((CGFloat) -> Void)?
    var onPartial: ((String) -> Void)?
    var onFinal: ((String) -> Void)?
    var onStateChange: ((Bool, String?) -> Void)?

    init() {
        recognizer = SFSpeechRecognizer(locale: Locale(identifier: localeId))
    }

    func setLocale(_ id: String) {
        localeId = id
        recognizer = SFSpeechRecognizer(locale: Locale(identifier: id))
        if armed {
            closeEar(); pauseMic(); openEar()
        }
    }

    static var ignoreMac: Bool { UserDefaults.standard.object(forKey: "ignoreMac") as? Bool ?? true }
    func toggleIgnoreMac() { UserDefaults.standard.set(!Self.ignoreMac, forKey: "ignoreMac"); if armed { closeEar(); pauseMic(); openEar() } }

    func toggle() {
        if armed { stop() } else { start() }
    }

    func start() {
        guard !armed else { return }
        let speechStatus = SFSpeechRecognizer.authorizationStatus()
        let micStatus = AVCaptureDevice.authorizationStatus(for: .audio)

        // Avoid stealing foreground focus when permissions are already granted
        if speechStatus == .notDetermined || micStatus == .notDetermined {
            NSApp.activate(ignoringOtherApps: true)
        }

        if speechStatus == .authorized && micStatus == .authorized {
            armed = true
            openEar()
            onStateChange?(true, nil)
            return
        }

        SFSpeechRecognizer.requestAuthorization { [weak self] auth in
            DispatchQueue.main.async {
                guard let self else { return }
                guard auth == .authorized else {
                    self.onStateChange?(false, "Enable Speech Recognition in System Settings → Privacy")
                    return
                }
                AVCaptureDevice.requestAccess(for: .audio) { micOk in
                    DispatchQueue.main.async {
                        guard micOk else {
                            self.onStateChange?(false, "Enable Microphone in System Settings → Privacy")
                            return
                        }
                        self.armed = true
                        self.openEar()
                        self.onStateChange?(true, nil)
                    }
                }
            }
        }
    }

    func setAgentSpeaking(_ speaking: Bool) {
        guard armed, older else { return }          // the always-open listener keeps going; the daemon removes Jarvis's own voice
        if speaking {
            waitingForAgent = true
            waitFallbackTimer?.invalidate()
            pauseMic()
        } else {
            waitingForAgent = false
            // Clean 0.45s room-reverb tail so speakers never echo back into mic
            scheduleResume(after: 0.45)
        }
    }

    func notifyAgentDone() {
        guard armed, older, waitingForAgent else { return }
        if FileManager.default.fileExists(atPath: speakingFlag) { return }
        waitingForAgent = false
        waitFallbackTimer?.invalidate()
        scheduleResume(after: 0.35)
    }

    private func startSpeakWatcher() {
        speakCheckTimer?.invalidate()
        speakCheckTimer = Timer.scheduledTimer(withTimeInterval: 0.08, repeats: true) { [weak self] _ in
            guard let self else { return }
            if !self.armed {
                self.speakCheckTimer?.invalidate()
                return
            }
            let speakingNow = FileManager.default.fileExists(atPath: speakingFlag)
            if speakingNow && self.micActive {
                self.waitingForAgent = true
                self.pauseMic()
            } else if !speakingNow && !self.micActive && !self.waitingForAgent && self.restartWorkItem == nil {
                self.scheduleResume(after: 0.35)
            }
        }
    }

    private func scheduleResume(after delay: TimeInterval) {
        restartWorkItem?.cancel()
        let item = DispatchWorkItem { [weak self] in
            guard let self else { return }
            self.restartWorkItem = nil
            guard self.armed, !self.waitingForAgent else { return }
            if FileManager.default.fileExists(atPath: speakingFlag) { return }
            self.beginEngine()
        }
        restartWorkItem = item
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: item)
    }

    private func beginEngine() {
        guard armed, older, !waitingForAgent, !FileManager.default.fileExists(atPath: speakingFlag) else { return }
        stopEngineOnly()
        startSpeakWatcher()
        let rec = (recognizer?.isAvailable == true ? recognizer : nil)
            ?? SFSpeechRecognizer(locale: Locale(identifier: "en-IN"))
            ?? SFSpeechRecognizer()
        guard let rec, rec.isAvailable else {
            onStateChange?(false, "Speech recognizer unavailable")
            return
        }

        let engine = AVAudioEngine()
        let req = SFSpeechAudioBufferRecognitionRequest()
        req.shouldReportPartialResults = true
        req.taskHint = .dictation
        req.contextualStrings = hints()
        if #available(macOS 13.0, *) {
            req.addsPunctuation = false // cleaner command text
        }
        // Prefer on-device recognition when available for much lower latency & less gibberish
        if preferOnDevice && rec.supportsOnDeviceRecognition {
            req.requiresOnDeviceRecognition = true
        }

        hasSpeechEnergy = false
        let inputNode = engine.inputNode
        inputNode.removeTap(onBus: 0)
        inputNode.installTap(onBus: 0, bufferSize: 1024, format: nil) { [weak self] buffer, _ in
            guard let self, !FileManager.default.fileExists(atPath: speakingFlag) else { return }
            req.append(buffer)
            guard let channel = buffer.floatChannelData?[0] else { return }
            let n = Int(buffer.frameLength)
            if n == 0 { return }
            var sum: Float = 0
            for i in stride(from: 0, to: n, by: 4) {
                let s = channel[i]
                sum += s * s
            }
            let rms = sqrt(sum / Float(max(1, n / 4)))
            let norm = CGFloat(min(1.0, max(0.0, rms * 14.0)))
            if rms > 0.014 { self.hasSpeechEnergy = true }
            DispatchQueue.main.async { self.onLevel?(norm) }
        }

        audioEngine = engine
        recognitionRequest = req
        generation += 1
        lastCommitted = ""          // the same command may be said again
        let mine = generation
        let began = Date()
        lastCommitted = ""

        recognitionTask = rec.recognitionTask(with: req) { [weak self] result, error in
            guard let self else { return }
            if let result {
                let txt = result.bestTranscription.formattedString.trimmingCharacters(in: .whitespacesAndNewlines)
                let segs = result.bestTranscription.segments
                let avgConf: Float = segs.isEmpty ? 1.0 : segs.map { $0.confidence }.reduce(0, +) / Float(segs.count)
                DispatchQueue.main.async {
                    guard mine == self.generation, self.armed, !self.waitingForAgent, !FileManager.default.fileExists(atPath: speakingFlag) else { return }
                    guard !txt.isEmpty, self.hasSpeechEnergy else { return }
                    // Filter low-confidence random room-noise gibberish
                    if avgConf > 0 && avgConf < 0.28 && txt.split(separator: " ").count <= 2 { return }
                    self.onPartial?(txt)
                    self.resetSilenceCommit(text: txt)
                    if result.isFinal {
                        self.commit(txt)
                    }
                }
            }
            if error != nil {
                DispatchQueue.main.async {
                    guard mine == self.generation, self.armed, !self.waitingForAgent else { return }
                    // Silence also ends in an error. Only an immediate failure means on-device speech is unavailable.
                    let instant = Date().timeIntervalSince(began) < 1.0
                    if instant { self.preferOnDevice = false }
                    self.lastCommitted = ""
                    self.stopEngineOnly()
                    self.scheduleResume(after: instant ? 0.6 : 0.12)
                }
            }
        }

        do {
            engine.prepare()
            try engine.start()
            micActive = true
        } catch {
            stopEngineOnly()
            onStateChange?(false, "Mic start failed: \(error.localizedDescription)")
        }
    }

    /// How long to wait for more words: short for complete commands, longer when the sentence sounds unfinished.
    private static func patience(for text: String) -> TimeInterval {
        let words = text.lowercased().split(whereSeparator: { !$0.isLetter && !$0.isNumber && $0 != "'" }).map(String.init)
        let quick: Set<String> = ["stop", "yes", "no", "cancel", "wait", "undo", "enter", "pause", "play", "next", "ruko", "haan", "nahi", "left", "right", "up", "down", "mute"]
        let open: Set<String> = ["and", "to", "the", "a", "an", "in", "on", "of", "for", "with", "then", "that", "my", "is", "or", "but", "so", "write", "open",
                                 "type", "send", "make", "aur", "ki", "ko", "mein", "pe", "ka", "ke", "about", "want", "you", "i"]
        guard let last = words.last else { return 0.9 }
        if words.count == 1 && quick.contains(last) { return 0.45 }
        if open.contains(last) { return 1.7 }
        return words.count <= 2 ? 1.15 : 0.85
    }

    private func resetSilenceCommit(text: String) {
        previewTimer?.invalidate()
        previewTimer = Timer.scheduledTimer(withTimeInterval: 0.28, repeats: false) { [weak self] _ in
            guard let self, text.split(separator: " ").count >= 3 else { return }
            appendPromptToInbox(text, source: "apple_speech", locale: self.localeId, partial: true)
        }
        silenceTimer?.invalidate()
        silenceTimer = Timer.scheduledTimer(withTimeInterval: Self.patience(for: text), repeats: false) { [weak self] _ in
            guard let self else { return }
            let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
            if clean.count >= 2 && clean != self.lastCommitted {
                self.commit(clean)
            }
        }
    }

    private func isNoiseFragment(_ text: String) -> Bool {
        let low = text.lowercased().trimmingCharacters(in: CharacterSet.alphanumerics.inverted)
        let junk: Set<String> = ["", "uh", "um", "hmm", "hm", "ah", "oh", "eh", "shh", "the", "a", "an", "and"]
        return junk.contains(low) || low.count < 2
    }

    private func commit(_ text: String) {
        let clean = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !isNoiseFragment(clean), clean != lastCommitted else { return }
        lastCommitted = clean
        silenceTimer?.invalidate()
        // Dispatch immediately and stay armed so the user can divert tasks in real time!
        // Only speaking.flag (actual speaker audio) pauses the mic to prevent self-echo.
        stopEngineOnly()
        appendPromptToInbox(clean, source: "apple_speech", locale: localeId)
        onFinal?(clean)
        if armed && !FileManager.default.fileExists(atPath: speakingFlag) {
            scheduleResume(after: 0.14)
        }
    }

    private func pauseMic() {
        restartWorkItem?.cancel()
        restartWorkItem = nil
        stopEngineOnly()
        onLevel?(0)
    }

    private func stopEngineOnly() {
        generation += 1
        micActive = false
        silenceTimer?.invalidate()
        silenceTimer = nil
        previewTimer?.invalidate()
        recognitionTask?.cancel()
        recognitionTask = nil
        recognitionRequest?.endAudio()
        recognitionRequest = nil
        if let engine = audioEngine {
            engine.inputNode.removeTap(onBus: 0)
            engine.stop()
        }
        audioEngine = nil
    }

    func stop() {
        armed = false; closeEar()
        waitingForAgent = false
        waitFallbackTimer?.invalidate()
        speakCheckTimer?.invalidate()
        pauseMic()
        onStateChange?(false, nil)
    }
}

// MARK: - Controller

final class KeyPanel: NSPanel { override var canBecomeKey: Bool { true } }

final class HoverView: NSView {
    var onHover: ((Bool) -> Void)?
    override func mouseEntered(with event: NSEvent) { onHover?(true) }
    override func mouseExited(with event: NSEvent) { onHover?(false) }
}

final class JarvisAppController: NSObject, NSTextFieldDelegate, NSMenuDelegate, NSWindowDelegate {
    private static func panel<P: NSPanel>(_ type: P.Type, _ size: NSSize) -> P {
        let p = P(contentRect: NSRect(origin: .zero, size: size), styleMask: [.borderless, .nonactivatingPanel], backing: .buffered, defer: false)
        p.isOpaque = false; p.backgroundColor = .clear; p.hasShadow = false; p.level = .statusBar; p.hidesOnDeactivate = false; p.isReleasedWhenClosed = false
        p.sharingType = ProcessInfo.processInfo.environment["JARVIS_ORB_CAPTURE"] == "1" ? .readOnly : .none      // Jarvis reads the screen, never its own words
        p.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary, .ignoresCycle]; return p
    }
    private let pad: CGFloat = 16
    private lazy var side = OrbView.size + pad * 2
    private lazy var panel = Self.panel(NSPanel.self, NSSize(width: side, height: side))
    private lazy var orb = OrbView(frame: NSRect(x: pad, y: pad, width: OrbView.size, height: OrbView.size))
    private let quit = NSButton(title: "", target: nil, action: nil)
    private let bubblePanel = JarvisAppController.panel(NSPanel.self, NSSize(width: 200, height: 40)), bubble = Bubble(frame: .zero)
    private let prompt = JarvisAppController.panel(KeyPanel.self, NSSize(width: 330, height: 38)), field = NSTextField()
    private let speech = SpeechListener(), menu = NSMenu()

    private var payload = HUDPayload(), hovered = false, pinned = UserDefaults.standard.bool(forKey: "pinned"), wasSpeaking = false, bubbleOn = false
    private var hideTimer: Timer?, settleTimer: Timer?
    private var dirSource: DispatchSourceFileSystemObject?, lastStatus = Data()
    private var brainName = ""

    override init() {
        super.init()
        let box = HoverView(frame: NSRect(x: 0, y: 0, width: side, height: side)); box.wantsLayer = true; panel.contentView = box
        box.addSubview(orb); panel.delegate = self
        box.addTrackingArea(NSTrackingArea(rect: box.bounds, options: [.mouseEnteredAndExited, .activeAlways], owner: box, userInfo: nil))
        box.onHover = { [weak self] inside in
            guard let self else { return }
            self.hovered = inside
            NSAnimationContext.runAnimationGroup { $0.duration = 0.16; self.quit.animator().alphaValue = inside ? 1 : 0 }
            if inside { self.refresh(); self.setBubble(true) } else { self.setBubble(self.pinned || self.wasSpeaking) }
        }
        orb.onClick = { [weak self] in self?.orbClicked() }
        orb.onDoubleClick = { [weak self] in self?.openPrompt() }
        orb.menu = menu; menu.delegate = self; menu.autoenablesItems = false

        quit.isBordered = false; quit.wantsLayer = true; quit.alphaValue = 0; quit.target = self; quit.action = #selector(quitApp); quit.toolTip = "Quit Jarvis"
        quit.image = NSImage(systemSymbolName: "xmark", accessibilityDescription: "Quit Jarvis")?.withSymbolConfiguration(.init(pointSize: 7.5, weight: .bold)); quit.contentTintColor = .white
        quit.frame = NSRect(x: pad + OrbView.size - 14, y: pad + OrbView.size - 14, width: 17, height: 17)
        quit.layer?.cornerRadius = 8.5; quit.layer?.backgroundColor = NSColor(white: 0.24, alpha: 1).cgColor; quit.layer?.borderWidth = 0.75; quit.layer?.borderColor = NSColor.white.withAlphaComponent(0.2).cgColor
        box.addSubview(quit)

        bubblePanel.contentView = bubble; bubblePanel.ignoresMouseEvents = true; bubblePanel.alphaValue = 0; bubblePanel.hasShadow = true
        let glass = NSVisualEffectView(frame: NSRect(x: 0, y: 0, width: 330, height: 38)); glass.material = .hudWindow; glass.state = .active; glass.appearance = NSAppearance(named: .darkAqua)
        glass.wantsLayer = true; glass.layer?.cornerRadius = 12; glass.layer?.cornerCurve = .continuous; glass.layer?.masksToBounds = true; glass.layer?.borderWidth = 0.75; glass.layer?.borderColor = NSColor.white.withAlphaComponent(0.15).cgColor
        prompt.contentView = glass; prompt.hasShadow = true; prompt.delegate = self
        field.placeholderString = "Ask Jarvis anything…"; field.font = .systemFont(ofSize: 13.5); field.textColor = .white; field.drawsBackground = false; field.isBordered = false; field.focusRingType = .none
        field.frame = NSRect(x: 14, y: 9, width: 302, height: 20); field.delegate = self; glass.addSubview(field)

        speech.onLevel = { [weak self] in self?.orb.setLevel($0) }
        speech.onPartial = { [weak self] txt in
            guard let self, !self.wasSpeaking, ![.processing, .running].contains(self.payload.state) else { return }
            self.payload = HUDPayload(state: .listening, transcript: txt); self.refresh(); self.flash(2.5)
        }
        speech.onFinal = { [weak self] txt in
            guard let self, ![.processing, .running].contains(self.payload.state) else { return }
            self.payload = HUDPayload(state: .listening, transcript: txt); self.refresh(); self.flash(2)
        }
        speech.onStateChange = { [weak self] active, problem in
            guard let self else { return }
            self.payload = problem.map { HUDPayload(state: .needsYou, task: $0) } ?? HUDPayload(state: active ? .listening : .idle)
            self.refresh(); self.flash(problem == nil ? 1.4 : 6)
        }

        place(); panel.orderFrontRegardless(); reloadBrain(); reloadStatus(); watchFiles(); registerHotKeys()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.35) { [weak self] in self?.speech.start() }
    }

    // MARK: Position: top centre at first, then wherever it was last left
    private func place() {
        let s = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        var p = NSPoint(x: s.midX - side / 2, y: s.maxY - side + pad - 8)
        if let saved = UserDefaults.standard.string(forKey: "place").map(NSPointFromString), NSScreen.screens.contains(where: { $0.visibleFrame.contains(NSPoint(x: saved.x + side / 2, y: saved.y + side / 2)) }) { p = saved }
        panel.setFrameOrigin(p); tellPlace()
    }
    /// Jarvis needs to know where the orb is, so it can ask it to step aside before clicking something underneath.
    private func tellPlace() {
        let top = NSScreen.screens.first?.frame.maxY ?? 0, f = panel.frame.insetBy(dx: pad - 2, dy: pad - 2)
        if let d = try? JSONSerialization.data(withJSONObject: ["x": f.minX, "y": top - f.maxY, "w": f.width, "h": f.height]) { try? d.write(to: URL(fileURLWithPath: "\(baseDir)/orb.json"), options: .atomic) }
    }
    private var lastAside: Date?
    private func stepAside() {
        guard let at = (try? FileManager.default.attributesOfItem(atPath: "\(baseDir)/aside"))?[.modificationDate] as? Date, at != lastAside else { return }
        lastAside = at; guard Date().timeIntervalSince(at) < 2 else { return }
        panel.ignoresMouseEvents = true
        NSAnimationContext.runAnimationGroup { $0.duration = 0.12; panel.animator().alphaValue = 0.12 }
        asideTimer?.invalidate()
        asideTimer = Timer.scheduledTimer(withTimeInterval: 1.1, repeats: false) { [weak self] _ in
            self?.panel.ignoresMouseEvents = false
            NSAnimationContext.runAnimationGroup { $0.duration = 0.3; self?.panel.animator().alphaValue = 1 }
        }
    }
    private var asideTimer: Timer?
    func windowDidMove(_ notification: Notification) {
        guard panel.isVisible else { return }
        UserDefaults.standard.set(NSStringFromPoint(panel.frame.origin), forKey: "place"); tellPlace(); if bubbleOn { refresh() }
    }

    // MARK: What it shows
    private func refresh() {
        let p = payload, ratio = p.totalCount > 0 ? Double(p.doneCount) / Double(p.totalCount) : 0
        orb.show(p.state, progress: ratio)
        let title: String, text: String
        switch p.state {
        case .idle: title = speech.armed ? "Ready" : "Muted"; text = speech.armed ? "" : "Click to start listening"
        case .listening: title = "Listening"; text = p.transcript
        case .processing: title = "Thinking"; text = p.transcript
        case .running: title = p.totalCount > 1 ? "Working  \(min(p.doneCount + 1, p.totalCount)) of \(p.totalCount)" : "Working"; text = p.task
        case .speaking: title = "Jarvis"; text = p.reply
        case .needsYou: title = "Needs you"; text = p.reply.isEmpty ? p.task : p.reply
        case .done: title = "Done"; text = p.reply == "Done" ? "" : p.reply
        }
        let size = bubble.set(title: title, color: p.state == .idle ? NSColor.white.withAlphaComponent(0.6) : orbColor(for: p.state), brain: brainName, text: text)
        let o = panel.frame, s = (panel.screen ?? NSScreen.main)?.visibleFrame ?? o
        let x = min(max(o.midX - size.width / 2, s.minX + 6), s.maxX - size.width - 6)
        let below = o.minY + pad - 7 - size.height, y = below > s.minY + 4 ? below : o.maxY - pad + 7
        let place = NSRect(origin: NSPoint(x: x, y: y), size: size)
        if bubbleOn, bubblePanel.alphaValue > 0.5, bubblePanel.frame.size != size {             // grows and shrinks smoothly instead of snapping
            NSAnimationContext.runAnimationGroup({ $0.duration = 0.18; $0.timingFunction = CAMediaTimingFunction(name: .easeOut); bubblePanel.animator().setFrame(place, display: true) }, completionHandler: { [weak self] in self?.bubblePanel.invalidateShadow() })
        } else { bubblePanel.setFrame(place, display: true); bubblePanel.invalidateShadow() }
    }
    private func setBubble(_ on: Bool) {
        guard on != bubbleOn else { return }
        bubbleOn = on
        if on { bubblePanel.orderFrontRegardless() }
        NSAnimationContext.runAnimationGroup({ $0.duration = on ? 0.14 : 0.22; bubblePanel.animator().alphaValue = on ? 1 : 0 }, completionHandler: { [weak self] in if self?.bubbleOn == false { self?.bubblePanel.orderOut(nil) } })
    }
    private func flash(_ seconds: TimeInterval) {
        setBubble(true); hideTimer?.invalidate()
        hideTimer = Timer.scheduledTimer(withTimeInterval: seconds, repeats: false) { [weak self] _ in
            guard let self, !self.hovered, !self.pinned, !self.wasSpeaking else { return }
            self.setBubble(false)
        }
    }

    private func orbClicked() { if wasSpeaking { send("stop") } else { speech.toggle() } }
    private func send(_ text: String) { appendPromptToInbox(text, source: "orb", locale: "en-US") }

    // Global shortcuts (no extra permission needed), all Control-Option: Space types, M mutes, B changes the brain.
    private func registerHotKeys() {
        var spec = EventTypeSpec(eventClass: OSType(kEventClassKeyboard), eventKind: UInt32(kEventHotKeyPressed))
        InstallEventHandler(GetApplicationEventTarget(), { _, event, ctx in
            var id = EventHotKeyID()
            GetEventParameter(event, EventParamName(kEventParamDirectObject), EventParamType(typeEventHotKeyID), nil, MemoryLayout<EventHotKeyID>.size, nil, &id)
            let me = Unmanaged<JarvisAppController>.fromOpaque(ctx!).takeUnretainedValue()
            switch id.id { case 1: me.prompt.isVisible ? me.prompt.orderOut(nil) : me.openPrompt(); case 2: me.orbClicked(); default: me.send("change brain") }
            return noErr
        }, 1, &spec, Unmanaged.passUnretained(self).toOpaque(), nil)
        for (id, key) in [(UInt32(1), kVK_Space), (UInt32(2), kVK_ANSI_M), (UInt32(3), kVK_ANSI_B)] {
            var ref: EventHotKeyRef?
            let err = RegisterEventHotKey(UInt32(key), UInt32(controlKey | optionKey), EventHotKeyID(signature: 0x4A525653, id: id), GetApplicationEventTarget(), 0, &ref)
            if err != noErr { NSLog("Jarvis: shortcut \(id) is taken by another app (\(err))") }
        }
    }

    // MARK: Menu, rebuilt each time it opens
    func menuNeedsUpdate(_ menu: NSMenu) {
        menu.removeAllItems()
        func add(_ title: String, _ action: Selector?, to m: NSMenu? = nil, on: Bool = false, note: String = "", key: String = "", value: Any? = nil) {
            let i = NSMenuItem(title: title, action: action, keyEquivalent: key); i.target = self; i.state = on ? .on : .off; i.representedObject = value; i.isEnabled = action != nil
            if !key.isEmpty { i.keyEquivalentModifierMask = [.control, .option] }
            if !note.isEmpty { if #available(macOS 14.4, *) { i.subtitle = note } else { i.title += "  (\(note))" } }
            (m ?? menu).addItem(i)
        }
        add(speech.armed ? "Mute" : "Start Listening", #selector(toggleMute), key: "m")
        add("Type a Request…", #selector(openPrompt), key: " ")
        menu.addItem(.separator())
        let info = json(brainsPath), brains = info["brains"] as? [[String: Any]] ?? []
        if !brains.isEmpty {
            menu.addItem(.sectionHeader(title: "AI Brain"))
            for b in brains {
                let id = b["id"] as? String ?? "", note = b["note"] as? String ?? ""
                add(b["name"] as? String ?? id, #selector(pickBrain(_:)), on: id == info["now"] as? String, note: note, value: id)
            }
            if brains.contains(where: { $0["id"] as? String == "claude" && ($0["note"] as? String ?? "").hasPrefix("Sign-in") }) { add("Sign In to Claude…", #selector(signInClaude)) }
            add("Switch When One Runs Out", #selector(toggleAuto), on: info["auto"] as? Bool ?? true)
            add("Plan Harder Tasks First", #selector(togglePlan), on: info["plan"] as? Bool ?? true)
            menu.addItem(.separator())
        }
        let more = NSMenu(); more.autoenablesItems = false
        for (id, name) in [("en-IN", "English (India) and Hinglish"), ("hi-IN", "Hindi"), ("en-US", "English (US)")] { add(name, #selector(selectLocale(_:)), to: more, on: speech.localeId == id, value: id) }
        more.addItem(.separator())
        add("Ignore Sound Playing on This Mac", #selector(toggleIgnore), to: more, on: SpeechListener.ignoreMac)
        add("Always Show Words", #selector(togglePin), to: more, on: pinned)
        add("Always Ask Before Sending Messages", #selector(toggleConfirm), to: more, on: json(configPath)["confirm_sends"] as? String != "inexact")
        more.addItem(.separator())
        add("Open Settings File", #selector(openConfig), to: more); add("Show Logs", #selector(openLogs), to: more); add("Clear Speech History", #selector(clearInbox), to: more)
        let settings = NSMenuItem(title: "Settings", action: nil, keyEquivalent: ""); settings.submenu = more; menu.addItem(settings)
        menu.addItem(.separator()); add("Quit Jarvis", #selector(quitApp))
    }
    private func json(_ path: String) -> [String: Any] { (try? Data(contentsOf: URL(fileURLWithPath: path))).flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] } ?? [:] }
    @objc private func toggleMute() { speech.toggle() }
    @objc private func pickBrain(_ i: NSMenuItem) { send("use \(i.representedObject as? String ?? "codex")") }
    @objc private func toggleAuto() { send("turn automatic switching " + (json(brainsPath)["auto"] as? Bool ?? true ? "off" : "on")) }
    @objc private func togglePlan() { send("turn planning " + (json(brainsPath)["plan"] as? Bool ?? true ? "off" : "on")) }
    @objc private func signInClaude() { send("use claude") }      // opens Claude's own sign-in page, and switches once the user has signed in
    @objc private func toggleConfirm() {
        var c = json(configPath); guard !c.isEmpty else { return }
        c["confirm_sends"] = c["confirm_sends"] as? String == "inexact" ? "always" : "inexact"
        // Written in place so the file keeps its private permissions.
        if let d = try? JSONSerialization.data(withJSONObject: c, options: [.prettyPrinted, .sortedKeys]), let h = FileHandle(forWritingAtPath: configPath) { h.truncateFile(atOffset: 0); h.write(d); try? h.close() }
    }
    @objc private func openConfig() {
        NSWorkspace.shared.open([URL(fileURLWithPath: configPath)], withApplicationAt: URL(fileURLWithPath: "/System/Applications/TextEdit.app"), configuration: NSWorkspace.OpenConfiguration())
    }
    @objc private func openLogs() { NSWorkspace.shared.activateFileViewerSelecting([URL(fileURLWithPath: "\(baseDir)/warm.log")]) }
    @objc private func selectLocale(_ i: NSMenuItem) { if let id = i.representedObject as? String { speech.setLocale(id) } }
    @objc private func toggleIgnore() { speech.toggleIgnoreMac() }
    @objc private func togglePin() { pinned.toggle(); UserDefaults.standard.set(pinned, forKey: "pinned"); setBubble(pinned || hovered) }
    @objc private func clearInbox() { try? "".write(toFile: inboxJSONL, atomically: true, encoding: .utf8) }
    @objc private func quitApp() {
        speech.stop(); panel.orderOut(nil); bubblePanel.orderOut(nil)
        let p = Process(); p.executableURL = URL(fileURLWithPath: "/usr/bin/python3"); p.arguments = ["\(baseDir)/mc.py", "stop"]
        p.standardOutput = FileHandle.nullDevice; p.standardError = FileHandle.nullDevice
        try? p.run(); p.waitUntilExit(); exit(0)
    }

    // MARK: Typing instead of talking
    @objc private func openPrompt() {
        let s = (panel.screen ?? NSScreen.main)?.visibleFrame ?? panel.frame, below = panel.frame.minY + pad - 46
        prompt.setFrameOrigin(NSPoint(x: min(max(panel.frame.midX - 165, s.minX + 6), s.maxX - 336), y: below > s.minY ? below : panel.frame.maxY))
        field.stringValue = ""; setBubble(false); prompt.makeKeyAndOrderFront(nil); prompt.makeFirstResponder(field)
    }
    func windowDidResignKey(_ notification: Notification) { if notification.object as? NSPanel === prompt { prompt.orderOut(nil) } }
    func control(_ control: NSControl, textView: NSTextView, doCommandBy commandSelector: Selector) -> Bool {
        if commandSelector == #selector(NSResponder.insertNewline(_:)) {
            let txt = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines); prompt.orderOut(nil);
            if !txt.isEmpty { appendPromptToInbox(txt, source: "wispr_or_typed", locale: speech.localeId); payload = HUDPayload(state: .processing, transcript: txt); refresh(); flash(2) }
            return true
        }
        if commandSelector == #selector(NSResponder.cancelOperation(_:)) { prompt.orderOut(nil); return true }
        return false
    }

    // MARK: Status from the command engine, by file events rather than polling
    private func watchFiles() {
        let fd = open(baseDir, O_EVTONLY); guard fd >= 0 else { return }
        let src = DispatchSource.makeFileSystemObjectSource(fileDescriptor: fd, eventMask: [.write, .rename, .extend], queue: .main)
        src.setEventHandler { [weak self] in self?.stepAside(); self?.syncSpeaking(); self?.reloadBrain(); self?.reloadStatus() }
        src.setCancelHandler { close(fd) }; src.resume(); dirSource = src
    }
    private func reloadBrain() {
        let i = json(brainsPath), now = i["now"] as? String
        brainName = (i["brains"] as? [[String: Any]])?.first { $0["id"] as? String == now }?["name"] as? String ?? ""
    }
    private func syncSpeaking() {
        let now = FileManager.default.fileExists(atPath: speakingFlag); guard now != wasSpeaking else { return }
        wasSpeaking = now; speech.setAgentSpeaking(now)
        if !now { settle(0.5) }
    }
    /// Back to resting once there is nothing more to show.
    private func settle(_ delay: TimeInterval) {
        settleTimer?.invalidate()
        settleTimer = Timer.scheduledTimer(withTimeInterval: delay, repeats: false) { [weak self] _ in
            guard let self, !self.wasSpeaking, [.speaking, .done].contains(self.payload.state) else { return }
            self.payload = HUDPayload(state: self.speech.armed ? .listening : .idle); self.orb.show(self.payload.state, progress: 0); self.flash(1.2)
        }
    }
    private func reloadStatus() {
        guard let data = try? Data(contentsOf: URL(fileURLWithPath: jsonPath)), data != lastStatus else { return }
        lastStatus = data
        guard var p = parseStatusJSON(data) else { return }
        if [.idle, .listening].contains(p.state) { p.state = speech.armed ? .listening : .idle }
        payload = p; refresh()
        switch p.state {
        case .done: speech.notifyAgentDone(); flash(2.2); settle(1.6)
        case .needsYou: flash(8)
        case .speaking, .running, .processing: flash(3.5)
        default: if !p.transcript.isEmpty { flash(2) }
        }
    }
}

// MARK: - Main

let app = NSApplication.shared
app.setActivationPolicy(.accessory)
if let i = CommandLine.arguments.firstIndex(of: "--sound-check"), i + 1 < CommandLine.arguments.count, #available(macOS 26.0, *) {
    Task { await soundCheck(CommandLine.arguments[i + 1]); exit(0) }; app.run()
}
let controller = JarvisAppController()
withExtendedLifetime(controller) { app.run() }
