// Offline native integration test for ISO Adaptive and Apple legacy Gain Maps.
import Foundation
import CoreImage
import ImageIO

guard CommandLine.arguments.count == 4,
      ["adaptive", "legacy"].contains(CommandLine.arguments[1]) else {
    fatalError("usage: inspect_gainmap <adaptive|legacy> <image> <output-prefix>")
}
let kind = CommandLine.arguments[1]
let url = URL(fileURLWithPath: CommandLine.arguments[2])
let prefix = CommandLine.arguments[3]
let auxiliaryType = kind == "adaptive" ? kCGImageAuxiliaryDataTypeISOGainMap : kCGImageAuxiliaryDataTypeHDRGainMap
guard let source = CGImageSourceCreateWithURL(url as CFURL, nil),
      let auxiliary = CGImageSourceCopyAuxiliaryDataInfoAtIndex(source, 0, auxiliaryType) as? [String: Any],
      let metadata = auxiliary[kCGImageAuxiliaryDataInfoMetadata as String],
      let gain = CIImage(contentsOf: url, options: [.auxiliaryHDRGainMap: true]),
      let sdr = CIImage(contentsOf: url, options: [.expandToHDR: false]),
      let hdr = CIImage(contentsOf: url, options: [.expandToHDR: true]),
      let p3 = CGColorSpace(name: CGColorSpace.extendedLinearDisplayP3) else {
    fatalError("image does not contain a readable gain map and both renditions")
}
let nativeMetadata = metadata as! CGImageMetadata
if let xmp = CGImageMetadataCreateXMPData(nativeMetadata, nil) {
    try (xmp as Data).write(to: URL(fileURLWithPath: prefix + ".xmp"))
}
let properties = CGImageSourceCopyPropertiesAtIndex(source, 0, nil) as? [String: Any] ?? [:]
let makerApple = properties[kCGImagePropertyMakerAppleDictionary as String] as? [String: Any] ?? [:]
let context = CIContext(options: [.workingColorSpace: p3, .outputColorSpace: p3])
let partial = sdr.applyingGainMap(gain, headroom: 2.0)
for (name, image) in [("sdr", sdr), ("hdr", hdr), ("headroom2", partial)] {
    let width = Int(image.extent.width)
    let height = Int(image.extent.height)
    var data = Data(count: width * height * 16)
    data.withUnsafeMutableBytes {
        context.render(image, toBitmap: $0.baseAddress!, rowBytes: width * 16,
                       bounds: image.extent, format: .RGBAf, colorSpace: p3)
    }
    try data.write(to: URL(fileURLWithPath: prefix + "." + name + ".rgbaf32"))
}
let report: [String: Any] = [
    "width": Int(sdr.extent.width), "height": Int(sdr.extent.height),
    "gainmap_width": Int(gain.extent.width), "gainmap_height": Int(gain.extent.height),
    "headroom": hdr.contentHeadroom, "gainmap_type": kind, "maker_apple": makerApple,
]
try JSONSerialization.data(withJSONObject: report, options: [.sortedKeys]).write(
    to: URL(fileURLWithPath: prefix + ".json"))
