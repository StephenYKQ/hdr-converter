// ImageIO export approach adapted from chemharuka/toGainMapHDR (MIT).
// This writer preserves an existing ISO RGB gain map and its metadata instead
// of deriving a new map or choosing a different SDR tone curve.
import CoreImage
import CoreGraphics
import CoreVideo
import Foundation
import ImageIO

func fail(_ message: String) -> Never {
    fputs("Apple Gain Map HEIC: \(message)\n", stderr)
    exit(1)
}

func writeHEIC(sourceURL: URL, destinationURL: URL, quality: Double) throws {
    guard let source = CGImageSourceCreateWithURL(sourceURL as CFURL, nil),
          let base = CGImageSourceCreateImageAtIndex(source, 0, nil),
          var auxiliary = CGImageSourceCopyAuxiliaryDataInfoAtIndex(
              source, 0, kCGImageAuxiliaryDataTypeISOGainMap) as? [String: Any],
          auxiliary[kCGImageAuxiliaryDataInfoMetadata as String] != nil else {
        fail("the Ultra HDR reference does not contain an ISO gain map")
    }

    // ImageIO can report a YUV RGB map without exposing its bitmap data.
    // Core Image can decode that map. Render the encoded samples with color
    // management disabled, then give ImageIO an explicit ARGB layout.
    guard let decodedGainMap = CIImage(contentsOf: sourceURL, options: [.auxiliaryHDRGainMap: true]) else {
        fail("could not decode the Ultra HDR gain map")
    }
    // ImageIO writes the RGB map with 4:2:0 chroma. For a full-resolution
    // map, duplicate samples before encoding so its chroma retains the source
    // resolution. Already reduced maps retain their original sampling grid.
    let fullResolution = Int(decodedGainMap.extent.width) >= base.width &&
                         Int(decodedGainMap.extent.height) >= base.height
    let scale: CGFloat = fullResolution ? 2 : 1
    let gainMap = decodedGainMap.samplingNearest().transformed(
        by: CGAffineTransform(scaleX: scale, y: scale))
    let width = Int(gainMap.extent.width)
    let height = Int(gainMap.extent.height)
    guard width > 0, height > 0, width <= 32768, height <= 32768 else {
        fail("invalid gain-map dimensions")
    }
    let rowBytes = width * 4
    var pixels = Data(count: rowBytes * height)
    let context = CIContext(options: [.cacheIntermediates: false])
    pixels.withUnsafeMutableBytes { buffer in
        context.render(gainMap, toBitmap: buffer.baseAddress!, rowBytes: rowBytes,
                       bounds: gainMap.extent, format: .ARGB8, colorSpace: nil)
    }
    auxiliary[kCGImageAuxiliaryDataInfoData as String] = pixels
    auxiliary[kCGImageAuxiliaryDataInfoDataDescription as String] = [
        kCGImagePropertyPixelFormat as String: kCVPixelFormatType_32ARGB,
        kCGImagePropertyWidth as String: width,
        kCGImagePropertyHeight as String: height,
        kCGImagePropertyBytesPerRow as String: rowBytes,
    ]
    if auxiliary[kCGImageAuxiliaryDataInfoColorSpace as String] == nil {
        guard let colorSpace = base.colorSpace else { fail("the SDR base has no color space") }
        auxiliary[kCGImageAuxiliaryDataInfoColorSpace as String] = colorSpace
    }
    guard let destination = CGImageDestinationCreateWithURL(
        destinationURL as CFURL, "public.heic" as CFString, 1, nil) else {
        fail("could not create the HEIC destination")
    }
    CGImageDestinationAddImage(destination, base, [
        kCGImageDestinationLossyCompressionQuality: quality,
        kCGImagePropertyOrientation: 1,
    ] as CFDictionary)
    CGImageDestinationAddAuxiliaryDataInfo(destination, kCGImageAuxiliaryDataTypeISOGainMap,
                                          auxiliary as CFDictionary)
    guard CGImageDestinationFinalize(destination) else { fail("HEIC encoding failed") }

    // A successful file write alone does not confirm an HDR image was produced.
    guard let output = CGImageSourceCreateWithURL(destinationURL as CFURL, nil),
          let properties = CGImageSourceCopyPropertiesAtIndex(output, 0, nil) as? [String: Any],
          (properties[kCGImagePropertyPixelWidth as String] as? Int) == base.width,
          (properties[kCGImagePropertyPixelHeight as String] as? Int) == base.height,
          let outputAuxiliary = CGImageSourceCopyAuxiliaryDataInfoAtIndex(
              output, 0, kCGImageAuxiliaryDataTypeISOGainMap) as? [String: Any],
          outputAuxiliary[kCGImageAuxiliaryDataInfoMetadata as String] != nil,
          CIImage(contentsOf: destinationURL, options: [.auxiliaryHDRGainMap: true]) != nil else {
        fail("output verification failed: missing ISO gain map or incorrect dimensions")
    }
}

func writeLegacyHEIC(sourceURL: URL, destinationURL: URL, quality: Double, mapScale: Int) throws {
    guard let source = CGImageSourceCreateWithURL(sourceURL as CFURL, nil),
          let base = CGImageSourceCreateImageAtIndex(source, 0, nil),
          let sdr = CIImage(contentsOf: sourceURL, options: [.expandToHDR: false]),
          let hdr = CIImage(contentsOf: sourceURL, options: [.expandToHDR: true]),
          let linearP3 = CGColorSpace(name: CGColorSpace.extendedLinearDisplayP3),
          let baseColorSpace = base.colorSpace,
          let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any] else {
        fail("could not decode the Ultra HDR reference for legacy export")
    }
    let width = base.width, height = base.height
    let context = CIContext(options: [.workingColorSpace: linearP3, .cacheIntermediates: false])
    var ratios = [Float](repeating: 1, count: width * height)
    var headroom: Float = max(1.01, hdr.contentHeadroom)
    // Decode in strips and compare both renditions in the same linear P3 space.
    // A single-channel gain can only brighten all three channels together.
    for top in stride(from: 0, to: height, by: 64) {
        let rows = min(64, height - top)
        let bounds = CGRect(x: 0, y: top, width: width, height: rows)
        var sdrPixels = [Float](repeating: 0, count: width * rows * 4)
        var hdrPixels = [Float](repeating: 0, count: width * rows * 4)
        sdrPixels.withUnsafeMutableBytes {
            context.render(sdr, toBitmap: $0.baseAddress!, rowBytes: width * 16,
                           bounds: bounds, format: .RGBAf, colorSpace: linearP3)
        }
        hdrPixels.withUnsafeMutableBytes {
            context.render(hdr, toBitmap: $0.baseAddress!, rowBytes: width * 16,
                           bounds: bounds, format: .RGBAf, colorSpace: linearP3)
        }
        for pixel in 0..<(width * rows) {
            let i = pixel * 4
            let s = max(0, 0.2289746 * sdrPixels[i] + 0.6917385 * sdrPixels[i+1] + 0.0792869 * sdrPixels[i+2])
            let h = max(0, 0.2289746 * hdrPixels[i] + 0.6917385 * hdrPixels[i+1] + 0.0792869 * hdrPixels[i+2])
            let gain: Float = s > 0.00000001 ? max(1, h / s) : 1
            guard gain.isFinite else { fail("non-finite legacy gain") }
            // Rendered bitmap rows run from the top of each strip. Place the
            // bottom-origin Core Image strips in top-to-bottom bitmap order.
            ratios[(height - top - rows) * width + pixel] = gain
            headroom = max(headroom, gain)
        }
    }
    var encoded = Data(count: width * height)
    encoded.withUnsafeMutableBytes { raw in
        let pixels = raw.bindMemory(to: UInt8.self)
        for i in ratios.indices {
            let normalized = min(1, max(0, (ratios[i] - 1) / (headroom - 1)))
            let code: Float = normalized < 0.018 ? 4.5 * normalized : 1.099 * pow(normalized, 0.45) - 0.099
            pixels[i] = UInt8(min(255, max(0, (code * 255).rounded())))
        }
    }
    var gainMap = CIImage(bitmapData: encoded, bytesPerRow: width,
                          size: CGSize(width: width, height: height), format: .L8, colorSpace: nil)
    if mapScale > 1 {
        let mapWidth = max(1, width / mapScale), mapHeight = max(1, height / mapScale)
        gainMap = gainMap.transformed(by: CGAffineTransform(scaleX: CGFloat(mapWidth) / CGFloat(width),
                                                           y: CGFloat(mapHeight) / CGFloat(height)))
                        .cropped(to: CGRect(x: 0, y: 0, width: mapWidth, height: mapHeight))
    }
    let stops = log2(Double(headroom))
    // Inverse of Apple's documented MakerApple 33/48 headroom mapping.
    let makerApple: [String: Any]
    switch stops {
    case 2.3...:
        makerApple = ["33": 1.0, "48": (3.0 - stops) / 70.0]
    case 1.8..<2.3:
        makerApple = ["33": 1.0, "48": (2.30303 - stops) / 0.303]
    case 1.6..<1.8:
        makerApple = ["33": 0.0, "48": (1.80 - stops) / 20.0]
    default:
        makerApple = ["33": 0.0, "48": (1.60101 - stops) / 0.101]
    }
    var outputProperties = properties
    outputProperties[kCGImagePropertyMakerAppleDictionary as String] = makerApple
    let taggedBase = CIImage(cgImage: base).settingProperties(outputProperties)
    let options = NSDictionary(dictionary: [
        kCGImageDestinationLossyCompressionQuality: quality,
        CIImageRepresentationOption.hdrGainMapImage: gainMap,
    ]) as! [CIImageRepresentationOption: Any]
    // Core Image supplies Apple's complete legacy auxiliary metadata. Reuse
    // that auxiliary item with the original CGImage, avoiding a Core Image
    // render of the SDR base and any resulting change in its pixel values.
    guard let container = context.heifRepresentation(of: taggedBase, format: .RGBA8,
                                                      colorSpace: baseColorSpace, options: options),
          let mapSource = CGImageSourceCreateWithData(container as CFData, nil),
          let mapInfo = CGImageSourceCopyAuxiliaryDataInfoAtIndex(mapSource, 0, kCGImageAuxiliaryDataTypeHDRGainMap),
          let destination = CGImageDestinationCreateWithURL(destinationURL as CFURL,
                                                           "public.heic" as CFString, 1, nil) else {
        fail("could not create Apple's legacy gain-map metadata")
    }
    CGImageDestinationAddImage(destination, base, [
        kCGImageDestinationLossyCompressionQuality: quality,
        kCGImagePropertyMakerAppleDictionary: makerApple,
        kCGImagePropertyOrientation: 1,
    ] as CFDictionary)
    CGImageDestinationAddAuxiliaryDataInfo(destination, kCGImageAuxiliaryDataTypeHDRGainMap, mapInfo)
    guard CGImageDestinationFinalize(destination) else { fail("legacy HEIC encoding failed") }
    guard let output = CGImageSourceCreateWithURL(destinationURL as CFURL, nil),
          let outProperties = CGImageSourceCopyPropertiesAtIndex(output, 0, nil) as? [String: Any],
          (outProperties[kCGImagePropertyPixelWidth as String] as? Int) == width,
          (outProperties[kCGImagePropertyPixelHeight as String] as? Int) == height,
          let auxiliary = CGImageSourceCopyAuxiliaryDataInfoAtIndex(
              output, 0, kCGImageAuxiliaryDataTypeHDRGainMap) as? [String: Any],
          auxiliary[kCGImageAuxiliaryDataInfoData as String] is Data,
          auxiliary[kCGImageAuxiliaryDataInfoMetadata as String] != nil else {
        fail("legacy output verification failed: missing Apple gain map or incorrect dimensions")
    }
}

guard #available(macOS 15.0, *) else { fail("macOS 15 or newer is required") }
let arguments = CommandLine.arguments
guard arguments.count >= 5, ["adaptive", "legacy"].contains(arguments[1]),
      let quality = Double(arguments[4]), quality.isFinite, (0.0...1.0).contains(quality) else {
    fail("usage: apple_gainmap_writer <adaptive|legacy> <reference.uhdr.jpg> <output.heic> <quality 0...1> [legacy-map-scale]")
}
let sourceURL = URL(fileURLWithPath: arguments[2])
let destinationURL = URL(fileURLWithPath: arguments[3])
guard sourceURL.standardizedFileURL != destinationURL.standardizedFileURL else {
    fail("reference and output must use different paths")
}
do {
    if arguments[1] == "adaptive" {
        guard arguments.count == 5 else { fail("unexpected Adaptive HDR argument") }
        try writeHEIC(sourceURL: sourceURL, destinationURL: destinationURL, quality: quality)
    } else {
        guard arguments.count == 6, let scale = Int(arguments[5]), (1...128).contains(scale) else {
            fail("legacy gain-map scale must be 1...128")
        }
        try writeLegacyHEIC(sourceURL: sourceURL, destinationURL: destinationURL, quality: quality, mapScale: scale)
    }
} catch { fail(error.localizedDescription) }
