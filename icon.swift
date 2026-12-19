import AppKit
let dest=URL(fileURLWithPath:"Studio.iconset")
try FileManager.default.createDirectory(at:dest,withIntermediateDirectories:true)
for size in [16,32,128,256,512] {
 for scale in [1,2] {
    let n=size*scale
    let bm=NSBitmapImageRep(bitmapDataPlanes:nil,pixelsWide:n,pixelsHigh:n,bitsPerSample:8,samplesPerPixel:4,hasAlpha:true,isPlanar:false,colorSpaceName:.deviceRGB,bytesPerRow:0,bitsPerPixel:0)!
    let g=NSGraphicsContext(bitmapImageRep:bm)!
    NSGraphicsContext.saveGraphicsState()
    NSGraphicsContext.current=g
    g.cgContext.scaleBy(x:CGFloat(n)/1024,y:CGFloat(n)/1024)
    let outer=NSBezierPath(roundedRect:NSRect(x:90,y:90,width:844,height:844),xRadius:194,yRadius:194)
    NSGradient(starting:NSColor(srgbRed:0.04,green:0.66,blue:0.61,alpha:1),ending:NSColor(srgbRed:0.54,green:1,blue:0.82,alpha:1))!.draw(in:outer,angle:64)
    NSColor(srgbRed:0.03,green:0.17,blue:0.18,alpha:1).set()
    let p=NSBezierPath();p.lineCapStyle = .round;p.lineWidth=67
    p.appendArc(withCenter:NSPoint(x:512,y:440),radius:269,startAngle:180,endAngle:0,clockwise:true)
    p.move(to:NSPoint(x:512,y:435));p.line(to:NSPoint(x:641,y:581))
    p.move(to:NSPoint(x:310,y:307));p.line(to:NSPoint(x:714,y:307))
    p.stroke()
    NSBezierPath(ovalIn:NSRect(x:453,y:376,width:118,height:118)).fill()
    NSGraphicsContext.restoreGraphicsState()
    try bm.representation(using:.png,properties:[:])!.write(to:dest.appendingPathComponent("icon_\(size)x\(size)"+(scale==1 ? "":"@2x")+".png"))
 }
}
