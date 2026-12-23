
import Foundation
import Vision
for path in CommandLine.arguments.dropFirst() {
    autoreleasepool {
        let req = VNRecognizeTextRequest()
        req.recognitionLevel = .accurate
        req.recognitionLanguages = ["zh-Hant", "en-US"]
        req.usesLanguageCorrection = true
        req.usesCPUOnly = true
        let h = VNImageRequestHandler(url: URL(fileURLWithPath:path))
        do {
            try h.perform([req])
            let rows = (req.results ?? []).compactMap { $0.topCandidates(1).first?.string }
            if let data = try? JSONSerialization.data(withJSONObject:rows) {
                print(String(decoding:data,as:UTF8.self))
            } else { print("[]") }
        } catch { print("[]") }
    }
}
