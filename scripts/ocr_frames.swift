import Foundation
import Vision
import AppKit

let args = CommandLine.arguments
guard args.count >= 2 else { print("用法: ocr_frames.swift <图片或目录> [步长=1]"); exit(1) }
let path = args[1]
let step = args.count > 2 ? (Int(args[2]) ?? 1) : 1

var files: [String] = []
var isDir: ObjCBool = false
if FileManager.default.fileExists(atPath: path, isDirectory: &isDir), isDir.boolValue {
    let all = (try? FileManager.default.contentsOfDirectory(atPath: path))?.filter { $0.hasSuffix(".jpg") }.sorted() ?? []
    files = all.enumerated().filter { $0.offset % step == 0 }.map { path + "/" + $0.element }
} else {
    files = [path]
}

for f in files {
    guard let img = NSImage(contentsOfFile: f),
          let cg = img.cgImage(forProposedRect: nil, context: nil, hints: nil) else { continue }
    let req = VNRecognizeTextRequest()
    req.recognitionLevel = .accurate
    req.recognitionLanguages = ["zh-Hans", "en-US"]
    req.usesLanguageCorrection = true
    let handler = VNImageRequestHandler(cgImage: cg, options: [:])
    try? handler.perform([req])
    let lines = (req.results ?? []).compactMap { $0.topCandidates(1).first?.string }
    if lines.isEmpty { continue }
    print("== \(URL(fileURLWithPath: f).lastPathComponent)")
    for l in lines { print("   \(l)") }
}
