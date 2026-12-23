import Foundation
import PDFKit
import Vision
guard CommandLine.arguments.count==2, let doc=PDFDocument(url:URL(fileURLWithPath:CommandLine.arguments[1])),
    doc.allowsCopying, !doc.isLocked, (1...600).contains(doc.pageCount) else {
    FileHandle.standardError.write(Data("講義受保護、無法開啟或超過 600 頁".utf8))
    exit(1)
}
var result=[[String:String]]()
for i in 0..<doc.pageCount {
    autoreleasepool {
        var row=["page":String(i+1),"text":""]
        defer {result.append(row)}
        guard let p=doc.page(at:i) else {return}
        let t=(p.string ?? "").trimmingCharacters(in:.whitespacesAndNewlines)
        if !t.isEmpty {row["text"]=t;return}
        let image=p.thumbnail(of:NSSize(width:1600,height:1600),for:.cropBox)
        guard let cg=image.cgImage(forProposedRect:nil,context:nil,hints:nil) else {return}
        let req=VNRecognizeTextRequest()
        req.recognitionLanguages=["zh-Hant","en-US"]
        req.recognitionLevel = .accurate
        try? VNImageRequestHandler(cgImage:cg).perform([req])
        let lines=(req.results ?? []).compactMap{$0.topCandidates(1).first?.string}
        if !lines.isEmpty {
            row["text"]="〔OCR 待核對〕"+lines.joined(separator:" ")
            row["ocr"]="Vision"
        }
    }
}
FileHandle.standardOutput.write(try JSONSerialization.data(withJSONObject:result))
