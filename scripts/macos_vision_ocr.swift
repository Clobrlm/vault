import Foundation
import Vision
import AppKit

guard CommandLine.arguments.count > 1 else { exit(0) }
let imgPath = CommandLine.arguments[1]
let url = URL(fileURLWithPath: imgPath)
guard let img = NSImage(contentsOf: url),
      let tiff = img.tiffRepresentation,
      let rep = NSBitmapImageRep(data: tiff),
      let cgImg = rep.cgImage else {
    exit(0)
}
let req = VNRecognizeTextRequest()
req.recognitionLevel = .accurate
req.usesLanguageCorrection = true
let handler = VNImageRequestHandler(cgImage: cgImg, options: [:])
do {
    try handler.perform([req])
    let lines = (req.results ?? []).compactMap {
        $0.topCandidates(1).first?.string
    }
    print(lines.joined(separator: "\n"))
} catch {
    exit(0)
}
