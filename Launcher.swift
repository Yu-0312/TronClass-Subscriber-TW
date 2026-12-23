import AppKit
import WebKit
import Foundation

let fm = FileManager.default
let home = fm.homeDirectoryForCurrentUser.appendingPathComponent("Library/Application Support/課讀")
let resources = Bundle.main.resourceURL!
let buildID = Bundle.main.object(forInfoDictionaryKey:"KDRelease") as! String
let installed = home.appendingPathComponent("versions/"+buildID)
let privateMode: [FileAttributeKey:Any] = [.posixPermissions:0o700]
let token = UUID().uuidString
let ready = home.appendingPathComponent("ui-"+token)
let verify = CommandLine.arguments.contains("--verify-panel")
let health = home.appendingPathComponent("panel-test.json")

struct Failure: LocalizedError {
    let reason: String
    var errorDescription: String? {reason}
}
func unpack() throws {
    let parent = installed.deletingLastPathComponent()
    try fm.createDirectory(at:parent,withIntermediateDirectories:true,attributes:privateMode)
    let marker=installed.appendingPathComponent(".installed")
    if fm.fileExists(atPath:marker.path){return}
    let temp=parent.appendingPathComponent(".install-"+token)
    try fm.createDirectory(at:temp,withIntermediateDirectories:false,attributes:privateMode)
    defer { if fm.fileExists(atPath:temp.path){try? fm.removeItem(at:temp)} }
    let p=Process()
    p.executableURL=URL(fileURLWithPath:"/usr/bin/tar")
    p.arguments=["-xzf",resources.appendingPathComponent("runtime.tar.gz").path,"-C",temp.path]
    p.environment=["COPYFILE_DISABLE":"1","LANG":"en_US.UTF-8","PATH":"/usr/bin:/bin:/usr/sbin:/sbin"]
    try p.run();p.waitUntilExit()
    guard p.terminationStatus==0,fm.isExecutableFile(atPath:temp.appendingPathComponent("python/bin/python3.12").path),
        fm.fileExists(atPath:temp.appendingPathComponent("core/desktop.py").path) else {
        throw Failure(reason:"元件解壓縮失敗。請確認磁碟可用空間，再重新啟動課讀。")
    }
    try Data(buildID.utf8).write(to:temp.appendingPathComponent(".installed"),options:.atomic)
    if !fm.fileExists(atPath:marker.path){try fm.moveItem(at:temp,to:installed)}
}
class App: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate {
    var window:NSWindow!
    var web:WKWebView!
    var spinner:NSProgressIndicator!
    var caption:NSTextField!
    var worker:Process?
    var stopping=false
    var panel:URL?
    func addMenu(){
        let top=NSMenu()
        func menu(_ title:String)->NSMenu{
            let item=NSMenuItem()
            top.addItem(item)
            let sub=NSMenu(title:title)
            item.submenu=sub
            return sub
        }
        let main=menu("課讀")
        main.addItem(withTitle:"關於課讀",action:#selector(NSApplication.orderFrontStandardAboutPanel(_:)),keyEquivalent:"")
        main.addItem(withTitle:"開啟使用說明",action:#selector(help),keyEquivalent:"?")
        main.addItem(withTitle:"開啟本機資料夾",action:#selector(dataFolder),keyEquivalent:"o")
        main.addItem(NSMenuItem.separator())
        main.addItem(withTitle:"隱藏課讀",action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        main.addItem(withTitle:"結束課讀",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let edit=menu("編輯")
        for (name,key,action) in [("復原","z","undo:"),("剪下","x","cut:"),("拷貝","c","copy:"),("貼上","v","paste:"),("全選","a","selectAll:")] {
            edit.addItem(withTitle:name,action:NSSelectorFromString(action),keyEquivalent:key)
        }
        let view=menu("視窗")
        view.addItem(withTitle:"最小化",action:#selector(NSWindow.performMiniaturize(_:)),keyEquivalent:"m")
        view.addItem(withTitle:"關閉",action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        NSApp.mainMenu=top
    }
    @objc func dataFolder(){ NSWorkspace.shared.open(home) }
    @objc func help(){ NSWorkspace.shared.open(resources.appendingPathComponent("使用說明.html")) }
    func applicationDidFinishLaunching(_ note:Notification) {
        addMenu()
        let bounds=NSScreen.main?.visibleFrame.size ?? CGSize(width:1200,height:900)
        let size=CGSize(width:min(1190,bounds.width-36),height:min(905,bounds.height-54))
        window=NSWindow(contentRect:NSRect(origin:.zero,size:size),styleMask:[.titled,.closable,.resizable,.miniaturizable],backing:.buffered,defer:false)
        window.title="課讀  ·  TronClass Subscriber TW"
        window.minSize=CGSize(width:680,height:540)
        window.isReleasedWhenClosed=false
        window.setFrameAutosaveName("KeduWindow")
        window.center()
        let content=window.contentView!
        window.backgroundColor=NSColor(calibratedRed:0.965,green:0.963,blue:0.94,alpha:1)
        let conf=WKWebViewConfiguration()
        conf.websiteDataStore=WKWebsiteDataStore.nonPersistent()
        web=WKWebView(frame:content.bounds,configuration:conf)
        web.navigationDelegate=self
        web.uiDelegate=self
        web.autoresizingMask=[.width,.height]
        web.isHidden=true
        content.addSubview(web)
        spinner=NSProgressIndicator()
        spinner.style = .spinning
        spinner.startAnimation(nil)
        caption=NSTextField(labelWithString:fm.fileExists(atPath:installed.path) ? "正在開啟課讀…" : "第一次開啟，正在準備課程工具…")
        caption.textColor=NSColor(calibratedRed:0.04,green:0.29,blue:0.24,alpha:1)
        caption.font=NSFont.systemFont(ofSize:16,weight:.medium)
        let stack=NSStackView(views:[spinner,caption])
        stack.orientation = .vertical
        stack.spacing=18;stack.translatesAutoresizingMaskIntoConstraints=false
        content.addSubview(stack)
        NSLayoutConstraint.activate([stack.centerXAnchor.constraint(equalTo:content.centerXAnchor),stack.centerYAnchor.constraint(equalTo:content.centerYAnchor)])
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        DispatchQueue.global(qos:.userInitiated).async {
            do {
                try unpack()
                DispatchQueue.main.async{self.start()}
            } catch {DispatchQueue.main.async{self.fail(error.localizedDescription)}}
        }
    }
    func start(){
        if stopping{return}
        let p=Process()
        worker=p
        caption.stringValue="正在連接本機控制台…"
        p.executableURL=installed.appendingPathComponent("python/bin/python3.12")
        p.arguments=["-E","-s","-B",installed.appendingPathComponent("core/desktop.py").path,"panel",token]
        p.currentDirectoryURL=home
        var env=ProcessInfo.processInfo.environment.filter{["TMPDIR","HOME","USER","LOGNAME","SHELL","__CF_USER_TEXT_ENCODING"].contains($0.key)}
        env["PATH"]="/usr/bin:/bin:/usr/sbin:/sbin"
        env["LANG"]="zh_TW.UTF-8"
        p.environment=env
        do {try p.run()} catch {fail(error.localizedDescription);return}
        waitReady(0)
    }
    func waitReady(_ n:Int){
        guard !stopping else{return}
        if let s=try? String(contentsOf:ready,encoding:.utf8),let u=URL(string:s),u.host=="127.0.0.1",u.scheme=="http",u.port != nil {
            try? fm.removeItem(at:ready)
            panel=u
            web.load(URLRequest(url:u))
            return
        }
        if n>600 || worker?.isRunning != true {fail("本機控制台無法啟動，請重新開啟課讀。");return}
        DispatchQueue.main.asyncAfter(deadline:.now()+0.1){self.waitReady(n+1)}
    }
    func fail(_ msg:String) {
        guard !stopping else{return}
        stopping=true
        if verify {try? Data(msg.utf8).write(to:health)}
        else {
            let a=NSAlert()
            a.messageText="課讀無法啟動"
            a.informativeText=msg
            a.runModal()
        }
        NSApp.terminate(nil)
    }
    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        guard frame.isMainFrame, webView.url == panel else { completionHandler(false); return }
        let alert = NSAlert()
        alert.messageText = "課讀"
        alert.informativeText = message
        alert.addButton(withTitle:"繼續")
        alert.addButton(withTitle:"取消")
        completionHandler(alert.runModal() == .alertFirstButtonReturn)
    }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void) {
        decisionHandler(action.request.url==panel ? .allow : .cancel)
    }
    func webView(_ webView:WKWebView,didFinish nav:WKNavigation!){
        spinner.superview?.isHidden=true
        web.isHidden=false
        window.makeFirstResponder(web)
        if verify {self.check(0)}
    }
    func check(_ n:Int){
        web.evaluateJavaScript("JSON.stringify({ready:typeof loaded!=='undefined' && loaded && !offline && ['login','save','enabled','time','courses','kOpen'].every(id=>!!document.getElementById(id)), login:!document.querySelector('#login').hidden, width:document.body.clientWidth, fit:document.body.scrollWidth<=document.body.clientWidth})"){value,_ in
            if let s=value as? String, s.contains("\"ready\":true"){
                try? Data(s.utf8).write(to:health,options:.atomic)
                NSApp.terminate(nil)
            } else if n<50 { DispatchQueue.main.asyncAfter(deadline:.now()+0.3){self.check(n+1)} }
            else {self.fail("控制台自測未通過")}
        }
    }
    func webView(_ webView:WKWebView,didFailProvisionalNavigation nav:WKNavigation!,withError error:Error) {fail(error.localizedDescription)}
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool {true}
    func applicationWillTerminate(_ note:Notification){
        stopping=true
        if worker?.isRunning==true {worker?.terminate()}
        try? fm.removeItem(at:ready)
    }
}
let app=NSApplication.shared
let delegate=App()
app.setActivationPolicy(.regular)
app.delegate=delegate
app.run()
