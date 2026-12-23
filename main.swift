import AppKit
import WebKit
import UniformTypeIdentifiers

typealias Message = [String:Any]
let manager = FileManager.default
let root = Bundle.main.resourceURL!
let localProject = Bundle.main.bundleURL.deletingLastPathComponent().appendingPathComponent("原厂双版本.tftproj")
let testURL = ProcessInfo.processInfo.environment["TFTSTUDIO_TEST_DIR"].map{ URL(fileURLWithPath:$0) }
func json(_ obj: Any) -> String {
    guard let data=try? JSONSerialization.data(withJSONObject:obj,options:[.fragmentsAllowed]) else{return "null"}
    return String(decoding:data,as:UTF8.self)
}
func python(_ args: [String]) -> (Process,Pipe,Pipe) {
    let p=Process(), input=Pipe(), output=Pipe()
    let rt=root.appendingPathComponent("runtime")
    p.executableURL=rt.appendingPathComponent("bin/python3")
    p.currentDirectoryURL=root
    p.environment=["PATH":"/usr/bin:/bin:/usr/sbin:/sbin","HOME":NSHomeDirectory(),
      "PYTHONHOME":rt.path,"PYTHONNOUSERSITE":"1","PYTHONUTF8":"1","TMPDIR":NSTemporaryDirectory()]
    p.arguments=["-B","-s","-u"]+args
    p.standardInput=input
    p.standardOutput=output
    return (p,input,output)
}
func compute(_ request: Message) throws -> Message {
    let (p,i,o)=python(["studio.py"])
    let data=try JSONSerialization.data(withJSONObject:request)
    try p.run()
    try i.fileHandleForWriting.write(contentsOf:data)
    try i.fileHandleForWriting.close()
    let result=o.fileHandleForReading.readDataToEndOfFile()
    p.waitUntilExit()
    return try JSONSerialization.jsonObject(with:result) as? Message ?? ["error":"编辑器返回了无效结果。"]
}
class Studio: NSObject, NSApplicationDelegate, WKScriptMessageHandler, WKNavigationDelegate, NSWindowDelegate {
    var window:NSWindow!
    var web:WKWebView!
    var paths=[String](), pending=[String]()
    var saved:URL?, session:URL?, pipe:FileHandle?, vm:Process?
    var ready=false, dirty=false, busy=false
    var testStep=0
    func applicationDidFinishLaunching(_ notification:Notification){
        NSApp.appearance=NSAppearance(named:.darkAqua)
        let bar=NSMenu()
        func menu(_ name:String,_ items:[(String,String,String)]) {
            let top=bar.addItem(withTitle:name,action:nil,keyEquivalent:"")
            let sub=NSMenu(title:name)
            top.submenu=sub
            for (title,action,key) in items {
                if action=="-" {sub.addItem(.separator());continue}
                let item=sub.addItem(withTitle:title,action:NSSelectorFromString(action),keyEquivalent:key)
                if action=="command:" {item.target=self}
            }
        }
        menu("TFT Studio",[("关于 TFT Studio","orderFrontStandardAboutPanel:",""),("隐藏 TFT Studio","hide:","h"),("退出 TFT Studio","terminate:","q")])
        menu("文件",[("打开…","command:","o"),("保存工程…","command:","s"),("导出…","command:","e"),("","-",""),("关闭窗口","performClose:","w")])
        menu("编辑",[("撤销","command:","z"),("重做","command:","Z"),("","-",""),("剪切","cut:","x"),("拷贝","copy:","c"),("粘贴","paste:","v"),("全选","selectAll:","a")])
        menu("预览",[("运行 QEMU","command:","r"),("停止预览","command:","."),("切换全屏","toggleFullScreen:","")])
        NSApp.mainMenu=bar
        let screen=NSScreen.main?.visibleFrame.size ?? NSSize(width:1380,height:880)
        window=NSWindow(contentRect:NSRect(x:0,y:0,width:min(1440,screen.width-24),height:min(880,screen.height-44)),styleMask:[.titled,.closable,.miniaturizable,.resizable],backing:.buffered,defer:false)
        window.minSize=NSSize(width:1000,height:650)
        window.isReleasedWhenClosed=false
        window.title="TFT Studio"
        window.delegate=self
        window.backgroundColor=NSColor(srgbRed:0.084,green:0.09,blue:0.108,alpha:1)
        let conf=WKWebViewConfiguration()
        conf.userContentController.add(self,name:"studio")
        conf.websiteDataStore=WKWebsiteDataStore.nonPersistent()
        conf.mediaTypesRequiringUserActionForPlayback=[]
        web=WKWebView(frame:window.contentView!.bounds,configuration:conf)
        web.navigationDelegate=self
        web.setValue(false,forKey:"drawsBackground")
        window.contentView=web
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        let files=root.appendingPathComponent("web")
        web.loadFileURL(files.appendingPathComponent("index.html"),allowingReadAccessTo:files)
    }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping (WKNavigationActionPolicy)->Void){
        decisionHandler(action.request.url?.standardizedFileURL == root.appendingPathComponent("web/index.html").standardizedFileURL ? .allow:.cancel)
    }
    func js(_ code:String) {
        web.evaluateJavaScript(code){ _,err in if let err=err {fputs("\(err)\n",stderr)}}
    }
    @objc func command(_ item:NSMenuItem){js("command("+json(item.keyEquivalent)+")")}
    func application(_ sender:NSApplication,openFiles filenames:[String]){
        pending=filenames
        if ready {js("command('files')")}
        sender.reply(toOpenOrPrint:.success)
    }
    func discard()->Bool {
        if !dirty {return true}
        let a=NSAlert()
        a.messageText="有尚未保存的修改"
        a.informativeText="如需保留编辑记录，请先取消并保存工程。"
        a.addButton(withTitle:"取消")
        a.addButton(withTitle:"放弃修改")
        return a.runModal() == .alertSecondButtonReturn
    }
    func windowShouldClose(_ sender:NSWindow)->Bool {if !discard(){return false};dirty=false;return true}
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool {true}
    func applicationShouldTerminate(_ sender:NSApplication)->NSApplication.TerminateReply {discard() ? .terminateNow:.terminateCancel}
    func applicationWillTerminate(_ notification:Notification){stop()}
    func stop(){
        session=nil
        try? pipe?.write(contentsOf:Data("{\"quit\":true}\n".utf8))
        try? pipe?.close()
        pipe=nil
        if let proc=vm { DispatchQueue.global().asyncAfter(deadline:.now()+2){if proc.isRunning{proc.terminate()}} }
        vm=nil
    }
    func start(_ dir:URL) throws {
        let (p,i,o)=python(["simulator.py",dir.appendingPathComponent("flash.img").path,dir.path])
        try p.run()
        vm=p
        session=dir
        pipe=i.fileHandleForWriting
        DispatchQueue.global(qos:.userInitiated).async {
            let frame=dir.appendingPathComponent("screen.png")
            var buffer=Data()
            while true {
                let chunk=o.fileHandleForReading.availableData
                if chunk.isEmpty { break }
                buffer.append(chunk)
                while let end=buffer.firstIndex(of:10) {
                    let line=buffer[..<end]
                    buffer.removeSubrange(...end)
                    guard var evt=(try? JSONSerialization.jsonObject(with:line)) as? Message else{continue}
                    if evt["event"] as? String=="frame" {
                        guard let png=try? Data(contentsOf:frame) else{continue}
                        evt["png"]=png.base64EncodedString()
                    }
                    let script="simEvent("+json(evt)+")"
                    DispatchQueue.main.async {if self.session==dir {self.js(script)}}
                }
            }
            p.waitUntilExit()
            try? manager.removeItem(at:dir)
            DispatchQueue.main.async {if self.session==dir {self.stop();self.js("simEvent({event:'exit'})")}}
        }
    }
    func choose(_ exts:[String],_ title:String,many:Bool=false)->[String] {
        let panel=NSOpenPanel()
        panel.title=title;panel.allowsMultipleSelection=many
        panel.allowedContentTypes=exts.compactMap{UTType(filenameExtension:$0)}
        panel.canChooseDirectories=false
        return panel.runModal() == .OK ? panel.urls.map{$0.path}:[]
    }
    func userContentController(_ u:WKUserContentController,didReceive m:WKScriptMessage){
        guard m.frameInfo.isMainFrame, let request=m.body as? Message, let op=request["op"] as? String,
              let rid=request["rid"] as? Int else{return}
        func reply(_ r:Message=[:]){js("receive(\(rid),"+json(r)+")")}
        let cancel:Message=["cancelled":true]
        let sample=manager.fileExists(atPath:localProject.path)
        var task:Message=["op":op,"paths":paths]
        let pictures=["png","jpeg","jpg","heic","webp","bmp"]
        switch op {
        case "ready":
            ready=true
            if let t=testURL,manager.fileExists(atPath:t.appendingPathComponent("input.tftproj").path) {pending=[t.appendingPathComponent("input.tftproj").path]}
            reply(["pending":!pending.isEmpty,"sample":sample,"test":testURL != nil]);return
        case "dirty":dirty=request["value"] as? Bool ?? false;window.isDocumentEdited=dirty;reply();return
        case "stop":stop();reply();return
        case "control":
            if let c=request["data"] as? Message {try? pipe?.write(contentsOf:Data((json(c)+"\n").utf8))}
            reply();return
        case "reveal":if let out=saved {NSWorkspace.shared.activateFileViewerSelecting([out])};reply();return
        case "capture":
            guard let t=testURL else{reply(cancel);return}
            testStep+=1
            let url=t.appendingPathComponent("screen\(testStep).png")
            web.takeSnapshot(with:nil) { img,_ in
                if let raw=img?.tiffRepresentation,let png=NSBitmapImageRep(data:raw)?.representation(using:.png,properties:[:]) {try? png.write(to:url)}
                reply()
            }
            return
        case "finish":
            guard let t=testURL else{return}
            try? json(request).write(to:t.appendingPathComponent("result.json"),atomically:true,encoding:.utf8)
            dirty=false;stop();NSApp.terminate(nil);return
        default:break
        }
        guard !busy else{reply(["error":"请等待当前操作完成。"]);return}
        var output:URL?, temp:URL?
        switch op {
        case "open":
            if request["attach"] as? Bool == true {
                guard paths.count<3,let more=choose(["bin","raw"],"选择另一版原厂 BIN").first else {reply(cancel);return}
                task["files"]=paths+[more]
                task["movie"]=request["movie"]
                break
            }
            guard discard() else{reply(cancel);return}
            var files=[String]()
            if request["pending"] as? Bool==true {files=pending;pending=[]}
            else if request["sample"] as? Bool==true && sample {files=[localProject.path]}
            else {files=choose(["bin","raw","tftproj"],"选择一至三个原厂 BIN，或打开工程",many:true)}
            if files.isEmpty {reply(cancel);return}
            task["files"]=files
        case "boot":
            let file=testURL?.appendingPathComponent("test.png").path ?? choose(pictures+["mp4","mov","m4v","mkv","gif"],"选择开机图片或视频").first
            guard let f=file else{reply(cancel);return};task["file"]=f
        case "assetImage":
            guard let file=choose(["png","jpg","jpeg","webp"],"选择替换图片").first else{reply(cancel);return}
            let url=URL(fileURLWithPath:file)
            guard let raw=try? Data(contentsOf:url),raw.count<=20000000 else{reply(["error":"请选择 20 MB 以下的图片。"]);return}
            let mime=UTType(filenameExtension:url.pathExtension)?.preferredMIMEType ?? "image/png"
            reply(["url":"data:"+mime+";base64,"+raw.base64EncodedString()]);return
        case "asset":for k in ["id","edit","rgba"]{task[k]=request[k]}
        case "save","export","preview":
            task["edits"]=request["edits"]
            if op=="preview" {
                stop()
                let dir=manager.temporaryDirectory.appendingPathComponent("tft-"+UUID().uuidString)
                do {try manager.createDirectory(at:dir,withIntermediateDirectories:false,attributes:[.posixPermissions:0o700])}
                catch {reply(["error":"无法创建预览目录。"]);return}
                task["dest"]=dir.appendingPathComponent("flash.img").path
                task["version"]=request["version"]
                temp=dir
            } else {
                let ext=op=="save" ? "tftproj":(paths.count>1 ? "zip":"bin")
                let panel=NSSavePanel()
                panel.nameFieldStringValue=(op=="save" ? "我的仪表":(paths.count>1 ? "TFT_Studio":"TFT_v"+(request["version"] as? String ?? "")+"_Studio"))+"."+ext
                panel.allowedContentTypes=[UTType(filenameExtension:ext) ?? .data]
                if let t=testURL {output=t.appendingPathComponent("test."+ext)}
                else if panel.runModal() == .OK {output=panel.url}
                guard let file=output else{reply(cancel);return}
                task["dest"]=file.path
            }
        default:reply(["error":"未知操作。"]);return
        }
        busy=true
        let job=task,dir=temp,resultURL=output
        DispatchQueue.global(qos:.userInitiated).async {
            let response:Message
            do {response=try compute(job)}
            catch {fputs("\(error)\n",stderr);response=["error":"本地处理程序启动失败，请检查应用是否完整。"]}
            DispatchQueue.main.async {
                self.busy=false
                if response["error"]==nil {
                    if let files=response["paths"] as? [String]{self.stop();self.paths=files}
                    if let url=resultURL {self.saved=url}
                    if let d=dir {
                        do {try self.start(d)} catch {try? manager.removeItem(at:d);reply(["error":"无法启动本机 QEMU。"]);return}
                    }
                } else if let d=dir {try? manager.removeItem(at:d)}
                reply(response)
            }
        }
    }
}
signal(SIGPIPE,SIG_IGN)
let app=NSApplication.shared
let delegate=Studio()
app.setActivationPolicy(.regular)
app.delegate=delegate
app.run()
