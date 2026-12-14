// subjectcut.swift IN OUT.png : the picture's subject (people, an object) on a transparent ground, made on this Mac —
// free, offline: Vision's subject lifting (VNGenerateForegroundInstanceMaskRequest, macOS 14+), the person
// segmentation on macOS 12-13. removebg.py's last remover, after WaveSpeed and kie.ai (10-21: both out of credit).
// exit 0 + OUT.png, else exit 1 with the reason on stderr.
// build (universal, macOS 12+): xedit/tools/build.sh
import Foundation
import Vision
import CoreImage
import ImageIO

func fail(_ why: String) -> Never {
    FileHandle.standardError.write((why + "\n").data(using: .utf8)!)
    exit(1)
}

let args = CommandLine.arguments
if args.count != 3 { fail("usage: subjectcut IN OUT.png") }
guard let src = CGImageSourceCreateWithURL(URL(fileURLWithPath: args[1]) as CFURL, nil),
      let cg = CGImageSourceCreateImageAtIndex(src, 0, nil) else { fail("cannot read \(args[1])") }
let image = CIImage(cgImage: cg)
let handler = VNImageRequestHandler(cgImage: cg, options: [:])
var mask: CIImage
do {
    if #available(macOS 14.0, *) {
        let req = VNGenerateForegroundInstanceMaskRequest()
        try handler.perform([req])
        guard let obs = req.results?.first, !obs.allInstances.isEmpty else { fail("no subject in the picture") }
        mask = CIImage(cvPixelBuffer: try obs.generateScaledMaskForImage(forInstances: obs.allInstances, from: handler))
    } else {
        let req = VNGeneratePersonSegmentationRequest()
        req.qualityLevel = .accurate
        req.outputPixelFormat = kCVPixelFormatType_OneComponent8
        try handler.perform([req])
        guard let buf = req.results?.first?.pixelBuffer else { fail("no person in the picture") }
        let m = CIImage(cvPixelBuffer: buf)
        mask = m.transformed(by: CGAffineTransform(scaleX: image.extent.width / m.extent.width,
                                                   y: image.extent.height / m.extent.height))
    }
} catch {
    fail("vision: \(error.localizedDescription)")
}
let blend = CIFilter(name: "CIBlendWithMask", parameters: [
    kCIInputImageKey: image,
    kCIInputBackgroundImageKey: CIImage(color: CIColor.clear).cropped(to: image.extent),
    kCIInputMaskImageKey: mask])
guard let out = blend?.outputImage,
      let rgba = CIContext().createCGImage(out, from: image.extent, format: .RGBA8,
                                           colorSpace: CGColorSpace(name: CGColorSpace.sRGB)) else { fail("render") }
guard let dest = CGImageDestinationCreateWithURL(URL(fileURLWithPath: args[2]) as CFURL, "public.png" as CFString, 1, nil)
else { fail("cannot write \(args[2])") }
CGImageDestinationAddImage(dest, rgba, nil)
if !CGImageDestinationFinalize(dest) { fail("cannot write \(args[2])") }
