#!/usr/bin/env swift
// From v05: swift build_icon.swift. No image assets or third-party packages required.
import Foundation
import CoreGraphics
import ImageIO

let fm = FileManager.default
let root = URL(fileURLWithPath: CommandLine.arguments[0]).standardizedFileURL.deletingLastPathComponent()
let build = root.appendingPathComponent("build",isDirectory:true)
try fm.createDirectory(at:build,withIntermediateDirectories:true)
let set = build.appendingPathComponent("AppIcon-"+UUID().uuidString+".iconset",isDirectory:true)
try fm.createDirectory(at:set,withIntermediateDirectories:false)
defer {try? fm.removeItem(at:set)}
let space = CGColorSpace(name:CGColorSpace.sRGB)!
func c(_ n:Int,_ opacity:CGFloat=1) -> CGColor {
    CGColor(colorSpace:space,components:[CGFloat(n>>16)/255,CGFloat((n>>8)&255)/255,CGFloat(n&255)/255,opacity])!
}
func pt(_ x:CGFloat,_ y:CGFloat) -> CGPoint {CGPoint(x:x,y:y)}
func path(_ x:CGFloat,_ y:CGFloat,_ parts:[[CGFloat]]) -> CGPath {
    let p=CGMutablePath()
    p.move(to:pt(x,y))
    for a in parts {
        if a.count==2 {p.addLine(to:pt(a[0],a[1]))}
        else {p.addCurve(to:pt(a[4],a[5]),control1:pt(a[0],a[1]),control2:pt(a[2],a[3]))}
    }
    p.closeSubpath()
    return p
}
func draw(_ pixels:Int) -> CGImage {
    let scale=CGFloat(pixels)/1024
    let g=CGContext(data:nil,width:pixels,height:pixels,bitsPerComponent:8,bytesPerRow:0,
        space:space,bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)!
    g.translateBy(x:0,y:CGFloat(pixels))
    g.scaleBy(x:scale,y:-scale)
    g.setAllowsAntialiasing(true)
    func fill(_ p:CGPath,_ color:CGColor){
        g.addPath(p);g.setFillColor(color);g.fillPath()
    }
    func gradient(_ p:CGPath,_ colors:[CGColor],_ start:CGPoint,_ end:CGPoint){
        g.saveGState();g.addPath(p);g.clip()
        let grad=CGGradient(colorsSpace:space,colors:colors as CFArray,locations:nil)!
        g.drawLinearGradient(grad,start:start,end:end,options:[.drawsBeforeStartLocation,.drawsAfterEndLocation])
        g.restoreGState()
    }
    func shadow(_ p:CGPath,_ o:CGFloat,_ b:CGFloat,_ a:CGFloat){
        g.saveGState();g.setShadow(offset:CGSize(width:0,height:-o*scale),blur:b*scale,color:c(0x001f18,a))
        fill(p,c(0x103e32));g.restoreGState()
    }
    // Continuous corners and optical margins for a macOS application tile.
    let tile=path(391,100,[[633,100],[738,100,791,100,843,137],[885,166,904,201,915,248],
        [924,286,924,326,924,391],[924,633],[924,738,924,791,887,843],[858,885,823,904,776,915],
        [738,924,698,924,633,924],[391,924],[286,924,233,924,181,887],[139,858,120,823,109,776],
        [100,738,100,698,100,633],[100,391],[100,286,100,233,137,181],[166,139,201,120,248,109],
        [286,100,326,100,391,100]])
    shadow(tile,15,22,0.31)
    gradient(tile,[c(0x13866b),c(0x06513f),c(0x03342f)],pt(338,85),pt(657,935))
    g.saveGState();g.addPath(tile);g.clip()
    let glow=CGGradient(colorsSpace:space,colors:[c(0x5fedaa,0.32),c(0x5fedaa,0)] as CFArray,locations:nil)!
    g.drawRadialGradient(glow,startCenter:pt(681,121),startRadius:0,endCenter:pt(681,121),endRadius:505,options:[])
    g.setLineWidth(7);g.addPath(tile);g.setStrokeColor(c(0xccffe4,0.22));g.strokePath()
    g.restoreGState()
    // Two broad leaves of an open book, with a separate curved paper edge.
    let left=path(230,400,[[230,393,236,387,244,387],[318,388,429,426,500,501],
        [500,782],[500,795,494,795,487,789],[425,737,338,696,245,696],[236,696,230,689,230,680]])
    let right=path(794,400,[[794,393,788,387,780,387],[706,388,595,426,524,501],
        [524,782],[524,795,530,795,537,789],[599,737,686,696,779,696],[788,696,794,689,794,680]])
    let leftEdge=path(208,448,[[208,440,217,435,228,437],[300,449,427,495,496,551],[496,800],
        [433,761,355,725,224,729],[212,729,208,721,208,714]])
    let rightEdge=path(816,448,[[816,440,807,435,796,437],[724,449,597,495,528,551],[528,800],
        [591,761,669,725,800,729],[812,729,816,721,816,714]])
    for p in [leftEdge,rightEdge] {
        shadow(p,12,15,0.52)
        gradient(p,[c(0x98d6b5),c(0x4ca184)],pt(330,479),pt(352,763))
    }
    shadow(left,7,9,0.33);shadow(right,7,9,0.33)
    gradient(left,[c(0xf5f5dd),c(0xfffff2),c(0xc9e8cf)],pt(228,507),pt(504,605))
    gradient(right,[c(0x5ada9e),c(0x99f5be),c(0xb1fbd0)],pt(520,592),pt(790,491))
    // A folded leaf doubles as a flame above the spine.
    let leaf=path(499,455,[[388,370,417,269,564,189],[572,184,578,188,580,196],
        [619,324,588,401,512,455],[508,458,504,458,499,455]])
    shadow(leaf,9,14,0.33)
    gradient(leaf,[c(0xf4f4c4),c(0xaff9ba),c(0x72e4a8)],pt(560,204),pt(478,448))
    let fold=path(512,455,[[588,401,619,324,580,196],[568,298,471,341,512,455]])
    gradient(fold,[c(0xddffb7),c(0x4cd69a)],pt(594,198),pt(514,451))
    return g.makeImage()!
}
func writePNG(_ image:CGImage,_ url:URL){
    let dst=CGImageDestinationCreateWithURL(url as CFURL,"public.png" as CFString,1,nil)!
    CGImageDestinationAddImage(dst,image,nil)
    precondition(CGImageDestinationFinalize(dst))
}
let preview=draw(1024)
writePNG(preview,build.appendingPathComponent("icon.png"))
for n in [16,32,128,256,512] {
    for factor in [1,2] {
        let suffix=factor == 2 ? "@2x":""
        let file=set.appendingPathComponent("icon_\(n)x\(n)\(suffix).png")
        writePNG(n*factor == 1024 ? preview : draw(n*factor),file)
    }
}
let tool=Process()
tool.executableURL=URL(fileURLWithPath:"/usr/bin/iconutil")
tool.arguments=["-c","icns",set.path,"-o",build.appendingPathComponent("AppIcon.icns").path]
try tool.run()
tool.waitUntilExit()
precondition(tool.terminationStatus==0)
print("Created build/AppIcon.icns and build/icon.png")
