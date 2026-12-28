// 按固定间隔从视频抽关键帧（macOS 自带 AVFoundation，零外部依赖）
//
// 用法：
//   swift extract_frames.swift <视频路径> <输出目录> [间隔秒=4.0] [最大宽度=720]
//
// 输出：f_<序号3位>_<秒数4位>.jpg，例如 f_000_0000.jpg、f_001_0004.jpg
// 说明：appliesPreferredTrackTransform 会按视频方向自动旋转帧，竖屏视频不会躺倒。

import AVFoundation
import AppKit
import Foundation

let args = CommandLine.arguments
guard args.count >= 3 else {
    print("用法: swift extract_frames.swift <视频路径> <输出目录> [间隔秒=4.0] [最大宽度=720]")
    exit(1)
}

let videoPath = args[1]
let outDir = args[2]
let interval = args.count > 3 ? (Double(args[3]) ?? 4.0) : 4.0
let maxWidth = args.count > 4 ? (Double(args[4]) ?? 720) : 720

let fm = FileManager.default
if !fm.fileExists(atPath: videoPath) {
    print("ERR: 视频不存在 \(videoPath)")
    exit(2)
}
try? fm.createDirectory(atPath: outDir, withIntermediateDirectories: true)

let url = URL(fileURLWithPath: videoPath)
let asset = AVAsset(url: url)
let dur = CMTimeGetSeconds(asset.duration)
guard dur > 0 else {
    print("ERR: 读不到时长，可能不是视频文件")
    exit(3)
}
print("时长 \(String(format: "%.2f", dur)) 秒，间隔 \(interval) 秒")

let gen = AVAssetImageGenerator(asset: asset)
gen.appliesPreferredTrackTransform = true
gen.requestedTimeToleranceBefore = .zero
gen.requestedTimeToleranceAfter = .zero
gen.maximumSize = CGSize(width: maxWidth, height: maxWidth * 2)

var t = 0.0
var idx = 0
var saved = 0
while t < dur {
    let time = CMTime(seconds: t, preferredTimescale: 600)
    if let cg = try? gen.copyCGImage(at: time, actualTime: nil) {
        let rep = NSBitmapImageRep(cgImage: cg)
        if let data = rep.representation(using: .jpeg, properties: [.compressionFactor: 0.8]) {
            let name = String(format: "%@/f_%03d_%04d.jpg", outDir, idx, Int(t))
            try? data.write(to: URL(fileURLWithPath: name))
            saved += 1
        }
    }
    t += interval
    idx += 1
}

print("完成: 抽出 \(saved) 帧到 \(outDir)")
