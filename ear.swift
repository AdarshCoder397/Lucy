import AVFoundation
import CoreAudio
import CoreMedia
import Speech

/// One continuous listening session. The microphone and both speech engines stay open, so no words are lost between sentences,
/// while Jarvis is thinking, or while it is talking. Words are tracked by the time they were spoken.
@available(macOS 26.0, *)
final class Ear {
    struct Word { let start, end: Double; let text: String }
    /// What one engine has heard since the last finished sentence.
    final class Track {
        var fixed: [Word] = [], loose: [Word] = []
        func take(_ words: [Word], final: Bool) {
            if final { if let s = words.first?.start, let e = words.last?.end { fixed.removeAll { ($0.start + $0.end) / 2 > s - 0.03 }; _ = e }      // a later result replaces what it overlaps
                fixed += words; loose.removeAll { w in words.last.map { w.start < $0.end - 0.02 } ?? false } }
            else { loose = words }
        }
        func words(after t: Double) -> [Word] {
            let edge = fixed.last?.end ?? -1
            return (fixed + loose.filter { $0.start >= edge - 0.05 }).filter { ($0.start + $0.end) / 2 > t }
        }
        func forget(before t: Double) { fixed.removeAll { $0.end < t - 5 } }
    }
    /// (text, second opinion, kind). kind: "words" while talking, "pause" at a short pause, "final" when the sentence is over.
    var onText: ((String, String, String) -> Void)?
    var onLevel: ((CGFloat) -> Void)?
    var onProblem: ((String) -> Void)?

    private let locale: Locale, hints: () -> [String], q = DispatchQueue.main
    private let main = Track(), second = Track()
    private var analyzer: SpeechAnalyzer?, feed: AsyncStream<AnalyzerInput>.Continuation?, format: AVAudioFormat?, converter: AVAudioConverter?
    private var engine: AVAudioEngine?, timer: Timer?, tasks: [Task<Void, Never>] = [], observer: NSObjectProtocol?
    private var spent = (text: "", at: -9.0), lastText = "", changed = Date(), paused = false, cut = -1.0, lastHints: [String] = [], began = Date()
    private var heard = Date.distantPast, floor: Float = 0.002, fed = 0.0, loud = 0.0     // fed, loud: seconds of sound so far
    private(set) var running = false
    var removeEcho = true                   // while a video or music plays, listen through Apple's voice processing, which takes the speakers out of the microphone
    private var cleaner: AVAudioEngine?, useClean = false, cleanFrom = Date.distantFuture, playedLast = Date.distantPast, looked = Date.distantPast, playingNow = false
    private let gate = NSLock(); private var mono: AVAudioFormat?
    /// False while something plays that this microphone isn't filtering (yet).
    var clean: Bool { !playingNow || (useClean && Date().timeIntervalSince(cleanFrom) > 0.8) }
    var filtering: Bool { useClean }
    /// The filtered microphone costs more and can't run beside the ordinary one, so they take turns: filtered while another app makes sound, ordinary otherwise.
    private func watchSpeakers() {
        guard Date().timeIntervalSince(looked) > 0.2 else { return }
        looked = Date(); playingNow = Playing.app() != nil
        if playingNow { playedLast = Date(); if removeEcho, cleaner == nil { openCleaner() } }
        else if cleaner != nil, Date().timeIntervalSince(playedLast) > 3 { closeCleaner(); openMic() }
    }
    private func openCleaner() {
        let e = AVAudioEngine(); var got = 0
        do {
            try e.inputNode.setVoiceProcessingEnabled(true)
            e.inputNode.voiceProcessingOtherAudioDuckingConfiguration = .init(enableAdvancedDucking: false, duckingLevel: .min)     // leaves the video's own volume alone as far as macOS allows
            e.inputNode.isVoiceProcessingAGCEnabled = true
            e.inputNode.installTap(onBus: 0, bufferSize: 1024, format: nil) { [weak self] b, _ in
                guard let self else { return }
                got += Int(b.frameLength)
                if !self.useClean, Double(got) > b.format.sampleRate * 0.1 { self.gate.lock(); self.useClean = true; self.cleanFrom = Date(); self.gate.unlock() }      // settled: take over from the ordinary one
                self.hear(b, clean: true)
            }
            cleaner = e; closeMic(); e.prepare(); try e.start(); opened = Date()
        } catch { NSLog("Jarvis: no speaker filter on this microphone: \(error.localizedDescription)"); e.inputNode.removeTap(onBus: 0); e.stop(); cleaner = nil; removeEcho = false; openMic() }
    }
    private var opened = Date.distantPast
    private func closeMic() { engine?.inputNode.removeTap(onBus: 0); engine?.stop(); engine = nil }
    private func closeCleaner() {
        gate.lock(); useClean = false; cleanFrom = .distantFuture; gate.unlock()
        cleaner?.inputNode.removeTap(onBus: 0); cleaner?.stop(); cleaner = nil
    }
    private(set) var energy = (sum: 0.0, n: 0.0)      // used by the sound check only
    func resetEnergy() { energy = (0, 0) }

    init(locale: String, hints: @escaping () -> [String]) { self.locale = Locale(identifier: locale); self.hints = hints }

    /// True if this Mac already has what is needed. Nothing is downloaded.
    static func ready(_ id: String) async -> Bool {
        let want = Locale(identifier: id).identifier(.bcp47)
        return await DictationTranscriber.installedLocales.contains { $0.identifier(.bcp47) == want }
    }

    func start(microphone: Bool = true) async throws {
        let a = DictationTranscriber(locale: locale, contentHints: [.shortForm], transcriptionOptions: [], reportingOptions: [.volatileResults, .frequentFinalization], attributeOptions: [.audioTimeRange])
        var modules: [any SpeechModule] = [a]
        var b: SpeechTranscriber?
        // Apple's newer Hindi model writes Hinglish in Roman letters and is strong at Indian English, so it is the preferred second listener.
        let have = await SpeechTranscriber.installedLocales
        if let l = ["hi-IN", locale.identifier(.bcp47)].compactMap({ id in have.first { $0.identifier(.bcp47) == id } }).first {
            b = SpeechTranscriber(locale: l, transcriptionOptions: [], reportingOptions: [.volatileResults, .fastResults], attributeOptions: [.audioTimeRange]); modules.append(b!)
        }
        let an = SpeechAnalyzer(modules: modules, options: .init(priority: .userInitiated, modelRetention: .processLifetime))
        format = await SpeechAnalyzer.bestAvailableAudioFormat(compatibleWith: modules)
        let (stream, cont) = AsyncStream<AnalyzerInput>.makeStream()
        analyzer = an; feed = cont; running = true; began = Date(); fed = 0; loud = 0; cut = -1; spent = ("", -9)
        await refreshHints()
        try await an.prepareToAnalyze(in: format)
        tasks = [Task { [weak self] in
            do { for try await r in a.results { self?.took(r.text, r.range, r.isFinal, 0) } } catch { self?.broke(error) } }]
        if let b { tasks.append(Task { [weak self] in
            do { for try await r in b.results { self?.took(r.text, r.range, r.isFinal, 1) } } catch {} }) }
        try await an.start(inputSequence: stream)
        await MainActor.run {
            self.timer = Timer.scheduledTimer(withTimeInterval: 0.05, repeats: true) { [weak self] _ in self?.tick() }
            if microphone { self.openMic() }
        }
    }

    // ---- sound in ----
    private func openMic() {
        guard running else { return }
        closeMic(); let e = AVAudioEngine(); engine = e
        e.inputNode.installTap(onBus: 0, bufferSize: 1024, format: nil) { [weak self] b, _ in self?.hear(b) }
        if observer == nil {            // headphones plugged in or out: reopen the microphone, keep the session
            observer = NotificationCenter.default.addObserver(forName: .AVAudioEngineConfigurationChange, object: nil, queue: .main) { [weak self] n in
                guard let self, self.running, let who = n.object as? AVAudioEngine else { return }
                if who === self.cleaner, Date().timeIntervalSince(self.opened) > 1.5 { self.closeCleaner(); self.openMic(); return }      // opens again by itself if something still plays
                guard who === self.engine, self.cleaner == nil else { return }
                self.engine?.inputNode.removeTap(onBus: 0); self.engine?.stop()
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.25) { if self.cleaner == nil { self.openMic() } }
            }
        }
        do { e.prepare(); try e.start() } catch { onProblem?("Mic start failed: \(error.localizedDescription)") }
    }
    /// Voice processing can deliver several channels; the cleaned voice is the first one.
    private func firstChannel(_ b: AVAudioPCMBuffer) -> AVAudioPCMBuffer {
        guard b.format.channelCount > 1, let src = b.floatChannelData else { return b }
        if mono?.sampleRate != b.format.sampleRate { mono = AVAudioFormat(standardFormatWithSampleRate: b.format.sampleRate, channels: 1) }
        guard let mono, let out = AVAudioPCMBuffer(pcmFormat: mono, frameCapacity: b.frameLength) else { return b }
        out.frameLength = b.frameLength; let step = b.stride
        for i in 0..<Int(b.frameLength) { out.floatChannelData![0][i] = src[0][i * step] }
        return out
    }
    func hear(_ raw: AVAudioPCMBuffer, clean: Bool = false) {
        gate.lock(); defer { gate.unlock() }
        guard clean == useClean else { return }                 // only one of the two microphones is listened to at a time
        let b = firstChannel(raw)
        guard let format, let feed, b.frameLength > 0 else { return }
        if converter == nil || converter!.inputFormat != b.format { converter = AVAudioConverter(from: b.format, to: format); converter?.primeMethod = .none }
        let room = AVAudioFrameCount(Double(b.frameLength) * format.sampleRate / b.format.sampleRate) + 64
        guard let converter, let out = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: room) else { return }
        var given = false; var err: NSError?
        converter.convert(to: out, error: &err) { _, s in if given { s.pointee = .noDataNow; return nil }; given = true; s.pointee = .haveData; return b }
        guard err == nil, out.frameLength > 0 else { return }
        feed.yield(AnalyzerInput(buffer: out)); let secs = Double(out.frameLength) / format.sampleRate
        var rms: Float = 0
        if let c = b.floatChannelData?[0] { var s: Float = 0; for i in stride(from: 0, to: Int(b.frameLength), by: 4) { s += c[i] * c[i] }; rms = sqrt(s / Float(max(1, b.frameLength / 4))) }
        q.async {
            self.fed += secs; self.energy.sum += Double(rms * rms); self.energy.n += 1
            self.floor = rms < self.floor ? self.floor * 0.9 + rms * 0.1 : min(0.015, self.floor * 1.0006)      // follows the room's own noise
            if rms > max(0.0014, self.floor * 2.2) { self.heard = Date(); self.loud = self.fed }
            self.onLevel?(CGFloat(min(1, rms * 14)))
        }
    }

    // ---- words out ----
    private func took(_ text: AttributedString, _ range: CMTimeRange, _ final: Bool, _ which: Int) {
        var words: [Word] = []
        for r in text.runs {
            let t = String(text[r.range].characters), tr = r.audioTimeRange ?? range
            let parts = t.split(separator: " ").map(String.init).filter { $0.contains { $0.isLetter || $0.isNumber } }; guard !parts.isEmpty else { continue }
            let step = tr.duration.seconds / Double(parts.count)
            for (i, p) in parts.enumerated() { words.append(Word(start: tr.start.seconds + step * Double(i), end: tr.start.seconds + step * Double(i + 1), text: p)) }
        }
        q.async { (which == 0 ? self.main : self.second).take(words, final: final) }
    }
    private func join(_ w: [Word]) -> String { w.map(\.text).joined(separator: " ") }
    private func tick() {
        guard running else { return }
        watchSpeakers()
        let a = main.words(after: cut), b = second.words(after: cut), now = Date()
        var text = join(a); let other = join(b).trimmingCharacters(in: CharacterSet(charactersIn: ".,?! "))
        let spoke = loud > cut                                             // real sound since the last sentence ended
        let onlySecond = text.isEmpty && spoke && now.timeIntervalSince(heard) > 0.7 && b.count > 1
        if onlySecond { text = other }
        if text == spent.text, fed < spent.at + 1.2 { text = "" }          // the sentence just finished, reported again
        if text != lastText { lastText = text; changed = now; paused = false; if !text.isEmpty { onText?(text, other, "words") } }
        guard !text.isEmpty else {
            if now.timeIntervalSince(began) > 1500, now.timeIntervalSince(heard) > 20 { began = now; onProblem?("refresh") }
            return
        }
        let still = now.timeIntervalSince(changed), quiet = min(still + 0.15, now.timeIntervalSince(heard)), wait = Ear.patience(text)
        if !paused, still > 0.12, quiet > 0.26 { paused = true; onText?(text, other, "pause") }
        if (still > 0.2 && quiet > wait) || still > wait + 0.9 {
            // Everything heard up to this moment is used up. Judged by the sound clock, because the engines re-time words later
            // and quiet speech may not register as loud.
            cut = max(cut, fed - (quiet > wait ? 0.1 : 0.5))
            let ends = max(a.last?.end ?? cut, b.last?.end ?? cut) + 0.01
            cut = max(cut, ends)                                            // whatever was used can never come back as a new sentence
            spent = (text, cut)
            let through = CMTime(seconds: cut, preferredTimescale: 16000)
            Task { try? await self.analyzer?.finalize(through: through) }
            main.forget(before: cut); second.forget(before: cut); lastText = ""; paused = false
            onText?(text, other, "final"); Task { await self.refreshHints() }
        }
    }
    /// Seconds of silence that end a sentence: short for complete commands, longer when it sounds unfinished.
    static func patience(_ text: String) -> TimeInterval {
        let w = text.lowercased().split(whereSeparator: { !$0.isLetter && !$0.isNumber && $0 != "'" }).map(String.init)
        guard let last = w.last else { return 0.8 }
        if w.count <= 2, ["stop", "yes", "no", "cancel", "wait", "undo", "enter", "pause", "play", "next", "ruko", "haan", "nahi", "left", "right", "up", "down", "mute"].contains(last) { return 0.35 }
        if ["and", "to", "the", "a", "an", "in", "on", "of", "for", "with", "then", "that", "my", "is", "or", "but", "so", "write", "open", "type", "send", "make", "named", "called", "saying", "says", "say", "from", "by", "at", "not",
            "aur", "ki", "ko", "mein", "pe", "ka", "ke", "se", "about", "want", "you", "i", "just", "because", "search", "um", "uh", "like", "her", "him", "if"].contains(last) { return 1.8 }
        return w.count <= 2 ? 0.9 : 0.65
    }
    private func refreshHints() async {
        let h = hints(); guard h != lastHints, let analyzer else { return }
        lastHints = h; let c = AnalysisContext(); c.contextualStrings = [.general: h]; try? await analyzer.setContext(c)
    }
    private func broke(_ e: Error) { q.async { if self.running { self.onProblem?("refresh") } } }
    func stop() {
        running = false; timer?.invalidate(); timer = nil; closeCleaner()
        engine?.inputNode.removeTap(onBus: 0); engine?.stop(); engine = nil
        if let observer { NotificationCenter.default.removeObserver(observer) }; observer = nil
        feed?.finish(); let an = analyzer; analyzer = nil; tasks.forEach { $0.cancel() }
        Task { await an?.cancelAndFinishNow() }
    }
}

/// Is another app (a video, music, a call) making sound right now? Needs no permission: macOS only says who is playing, not what.
enum Playing {
    private static func ids() -> [AudioObjectID] {
        var a = AudioObjectPropertyAddress(mSelector: kAudioHardwarePropertyProcessObjectList, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain)
        var size: UInt32 = 0; let sys = AudioObjectID(kAudioObjectSystemObject)
        guard AudioObjectGetPropertyDataSize(sys, &a, 0, nil, &size) == noErr, size > 0 else { return [] }
        var out = [AudioObjectID](repeating: 0, count: Int(size) / MemoryLayout<AudioObjectID>.size)
        return AudioObjectGetPropertyData(sys, &a, 0, nil, &size, &out) == noErr ? out : []
    }
    private static func number(_ id: AudioObjectID, _ what: AudioObjectPropertySelector) -> UInt32 {
        var a = AudioObjectPropertyAddress(mSelector: what, mScope: kAudioObjectPropertyScopeGlobal, mElement: kAudioObjectPropertyElementMain), v: UInt32 = 0, n = UInt32(4)
        return AudioObjectGetPropertyData(id, &a, 0, nil, &n, &v) == noErr ? v : 0
    }
    /// Who is sounding. Background services that hold the speakers open without playing anything are left out.
    private static let silent: Set<String> = ["corespeechd", "coreaudiod", "systemsoundserverd", "audiomxd", "avconferenced", "callservicesd", "assistantd", "replayd", "controlcenter"]
    private static func names() -> [String] {
        ids().filter { number($0, kAudioProcessPropertyIsRunningOutput) == 1 }.compactMap { id in
            let pid = pid_t(bitPattern: number(id, kAudioProcessPropertyPID)); guard pid != getpid(), pid > 0 else { return nil }
            var buf = [CChar](repeating: 0, count: 1024); proc_name(pid, &buf, 1024); let name = String(cString: buf)
            return name.isEmpty || silent.contains(name.lowercased()) || name.hasPrefix("Wispr Flow") ? nil : name
        }
    }
    private static func voice(_ n: String) -> Bool { n == "say" || n.lowercased().contains("speechsynth") || n.hasPrefix("com.apple.speech") }
    static func app() -> String? { names().first { !voice($0) } }    // a video, music or a call
}

/// JarvisOrb --sound-check FILE: plays a known sentence through the speakers and reports how much of it the microphone still picks up: with the filter off,
/// with it on, and once the sound is over (when the ordinary microphone must hear again). Saves only loudness and word counts, never what was heard.
@available(macOS 26.0, *)
func soundCheck(_ file: String) async {
    let line = "the quick brown fox jumped over the lazy dog while seven yellow balloons floated above the mountain village and the old farmer counted his silver coins"
    let known = Set(line.split(separator: " ").map(String.init)), clip = NSTemporaryDirectory() + "jarvis-check.aiff"
    var report: [String: Any] = ["mic": AVCaptureDevice.authorizationStatus(for: .audio).rawValue, "playing": Playing.app() ?? "nothing"]
    func save() { if let d = try? JSONSerialization.data(withJSONObject: report, options: [.prettyPrinted, .sortedKeys]) { try? d.write(to: URL(fileURLWithPath: file)) } }
    func run(_ tool: String, _ a: [String]) -> Process { let p = Process(); p.executableURL = URL(fileURLWithPath: "/usr/bin/" + tool); p.arguments = a; try? p.run(); return p }
    func rest(_ s: Double) async { try? await Task.sleep(for: .seconds(s)) }
    guard AVCaptureDevice.authorizationStatus(for: .audio) == .authorized else { save(); return }
    run("say", ["-v", "Samantha", "-o", clip, line]).waitUntilExit(); defer { try? FileManager.default.removeItem(atPath: clip) }
    for filter in [false, true] {
        let ear = Ear(locale: "en-IN", hints: { [] }); ear.removeEcho = filter; var words = Set<String>()
        ear.onText = { t, alt, _ in for w in (t + " " + alt).lowercased().split(whereSeparator: { !$0.isLetter }).map(String.init) where known.contains(w) { words.insert(w) } }
        do { try await ear.start() } catch { report["error"] = "\(error)"; save(); return }
        func level() -> Double { (sqrt(ear.energy.sum / max(1, ear.energy.n)) * 100000).rounded() / 100000 }
        func measure(_ name: String, _ tool: String, _ a: [String]) async {
            words = []; ear.resetEnergy(); await rest(0.8); let quiet = level(), p = run(tool, a); await rest(2); ear.resetEnergy(); await rest(4); let loud = level(), on = ear.filtering
            while p.isRunning { await rest(0.1) }; await rest(1.2)
            report[name] = ["quiet": quiet, "speakers": loud, "words heard of \(known.count)": words.count, "filter on": on]; save()
        }
        await rest(1); await measure(filter ? "2 filter on" : "1 filter off", "afplay", [clip])
        if filter { await rest(3); await measure("3 after it ends, ordinary mic", "say", ["-v", "Samantha", line]) }
        ear.stop(); await rest(0.3)
    }
}
