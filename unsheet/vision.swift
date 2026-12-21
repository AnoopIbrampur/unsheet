// Process images from stdin in memory. Emit only bounding boxes and recognized text.
import Foundation
import Vision
import ImageIO

struct Line: Encodable {
    let text: String
    let x, y, w, h: Double
    let confidence: Float
    let second: String?
}

func recognize(_ data: Data) throws -> [Line] {
    guard let source = CGImageSourceCreateWithData(data as CFData, nil),
          let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [CFString: Any],
          let width = properties[kCGImagePropertyPixelWidth] as? Int,
          let height = properties[kCGImagePropertyPixelHeight] as? Int,
          width > 0, height > 0, width <= 4096, height <= 4096, width * height <= 6000000
    else { return [] }
    let request = VNRecognizeTextRequest()
    request.recognitionLevel = .accurate
    request.recognitionLanguages = ["en-US"]
    request.usesLanguageCorrection = false
    request.minimumTextHeight = 0.006
    try VNImageRequestHandler(data: data, options: [:]).perform([request])
    // Small formula bars on wide displays can fall below the text detector's
    // effective size threshold. Retry only the top half of an empty frame.
    var fraction = 1.0
    if request.results?.isEmpty != false && width >= 960 {
        fraction = 0.5
        request.regionOfInterest = CGRect(x: 0, y: 0.5, width: 1, height: 0.5)
        try VNImageRequestHandler(data: data, options: [:]).perform([request])
    }
    // A second recognizer can disambiguate digits resembling Cyrillic characters.
    let alternate = VNRecognizeTextRequest()
    if request.results?.contains(where: {
        guard let text = $0.topCandidates(1).first?.string else { return false }
        return text.contains("=") && text.contains("З")
    }) == true {
        alternate.regionOfInterest = request.regionOfInterest
        alternate.recognitionLevel = .fast
        alternate.usesLanguageCorrection = false
        try? VNImageRequestHandler(data: data, options: [:]).perform([alternate])
    }
    return (request.results ?? []).prefix(650).compactMap { result in
        guard let candidate = result.topCandidates(1).first else { return nil }
        let b = result.boundingBox
        let second = alternate.results?.filter {
            abs($0.boundingBox.midY - b.midY) < b.height * 0.6 && b.intersects($0.boundingBox)
        }.compactMap { $0.topCandidates(1).first?.string }.max { $0.count < $1.count }
        return Line(text: String(candidate.string.prefix(500)), x: b.minX, y: (1-b.maxY)*fraction,
                    w: b.width, h: b.height*fraction, confidence: candidate.confidence, second: second.map {String($0.prefix(500))})
    }
}

while let input = readLine() {
    autoreleasepool {
        guard let image = Data(base64Encoded: input),
              let lines = try? recognize(image),
              let output = try? JSONEncoder().encode(lines)
        else { print("null"); return }
        print(String(decoding: output, as: UTF8.self))
    }
    fflush(stdout)
}
