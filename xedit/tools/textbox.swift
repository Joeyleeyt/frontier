// textbox.swift <img>... : macOS Vision text lines, one JSON line per image (R7/R8 text-on-flat gate):
// {"file":..., "w":W, "h":H, "lines":[[x,y,w,h,"text"],...]} — fractions of the image, origin TOP-left
import Foundation
import Vision
import CoreImage
func esc(_ s: String) -> String {
    return s.replacingOccurrences(of: "\\", with: "\\\\").replacingOccurrences(of: "\"", with: "\\\"")
        .replacingOccurrences(of: "\n", with: " ")
}
for path in CommandLine.arguments.dropFirst() {
    let url = URL(fileURLWithPath: path)
    guard let ci = CIImage(contentsOf: url) else { print("{\"file\":\"\(esc(path))\",\"error\":\"load\"}"); continue }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .fast
    req.usesLanguageCorrection = false
    let h = VNImageRequestHandler(ciImage: ci)
    do { try h.perform([req]) } catch { print("{\"file\":\"\(esc(path))\",\"error\":\"vision\"}"); continue }
    var out: [String] = []
    for r in (req.results ?? []) {
        guard let best = r.topCandidates(1).first else { continue }
        let b = r.boundingBox
        out.append(String(format: "[%.4f,%.4f,%.4f,%.4f,", b.minX, 1 - b.maxY, b.width, b.height) + "\"" + esc(best.string) + "\"]")
    }
    print("{\"file\":\"\(esc(path))\",\"w\":\(Int(ci.extent.width)),\"h\":\(Int(ci.extent.height)),\"lines\":[\(out.joined(separator: ","))]}")
}
