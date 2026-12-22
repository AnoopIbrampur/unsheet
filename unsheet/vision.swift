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

func recognize(_ data: Data, enlarge: Bool) throws -> [Line] {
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
    let handler: VNImageRequestHandler
    if enlarge {
        // One bounded second pass for small, unresolved worksheet controls.
        let w = width * 3 / 2, h = height * 3 / 2
        guard w * h <= 6000000, w <= 4096, h <= 4096,
              let original = CGImageSourceCreateImageAtIndex(source, 0, nil),
              let bitmap = CGContext(data: nil, width: w, height: h, bitsPerComponent: 8,
                                     bytesPerRow: 0, space: CGColorSpaceCreateDeviceRGB(),
                                     bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
        else { return [] }
        bitmap.interpolationQuality = .high
        bitmap.draw(original, in: CGRect(x: 0, y: 0, width: w, height: h))
        guard let scaled = bitmap.makeImage() else { return [] }
        handler = VNImageRequestHandler(cgImage: scaled, options: [:])
    } else {
        handler = VNImageRequestHandler(data: data, options: [:])
    }
    try handler.perform([request])
    // Small formula bars on wide displays can fall below the text detector's
    // effective size threshold. Retry only the top half of an empty frame.
    var fraction = 1.0
    if request.results?.isEmpty != false && width >= 960 {
        fraction = 0.5
        request.regionOfInterest = CGRect(x: 0, y: 0.5, width: 1, height: 0.5)
        try handler.perform([request])
    }
    // Re-read the start of long recorded macro statements at a different
    // scale when punctuation in a range was damaged. Retain both readings.
    let rangeCheck = VNRecognizeTextRequest()
    if request.results?.contains(where: {
        guard let text = $0.topCandidates(1).first?.string else { return false }
        return text.hasPrefix("Range(") && text.contains("CurrentRegion") && !text.hasPrefix("Range(\"")
    }) == true {
        rangeCheck.recognitionLevel = .accurate
        rangeCheck.usesLanguageCorrection = false
        rangeCheck.regionOfInterest = CGRect(x: 0, y: 0.4, width: 0.5, height: 0.6)
        try? handler.perform([rangeCheck])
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
        try? handler.perform([alternate])
    }
    return (request.results ?? []).prefix(650).compactMap { result in
        guard let candidate = result.topCandidates(1).first else { return nil }
        let b = result.boundingBox
        let rangeLine = rangeCheck.results?.first {
            abs((1-$0.boundingBox.midY)*0.6 - (1-b.midY)*fraction) < b.height*fraction*0.55
                && abs($0.boundingBox.minX*0.5 - b.minX) < 0.03
        }?.topCandidates(1).first?.string
        let second = rangeLine ?? alternate.results?.filter {
            abs($0.boundingBox.midY - b.midY) < b.height * 0.6 && b.intersects($0.boundingBox)
        }.compactMap { $0.topCandidates(1).first?.string }.max { $0.count < $1.count }
        return Line(text: String(candidate.string.prefix(500)), x: b.minX, y: (1-b.maxY)*fraction,
                    w: b.width, h: b.height*fraction, confidence: candidate.confidence, second: second.map {String($0.prefix(500))})
    }
}

while let input = readLine() {
    autoreleasepool {
        let enlarge = input.hasPrefix("zoom:")
        guard let image = Data(base64Encoded: enlarge ? String(input.dropFirst(5)) : input),
              let lines = try? recognize(image, enlarge: enlarge),
              let output = try? JSONEncoder().encode(lines)
        else { print("null"); return }
        print(String(decoding: output, as: UTF8.self))
    }
    fflush(stdout)
}
