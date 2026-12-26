// CamImport.app: startet bei Bedarf den lokalen Oberflächen-Server und zeigt die Oberfläche in einem eigenen Fenster.
// Gebaut mit: osacompile -l JavaScript -o CamImport.app CamImportApp.js
ObjC.import('Cocoa');
ObjC.import('WebKit');

function run() {
  var sa = Application.currentApplication();
  sa.includeStandardAdditions = true;
  var home = ObjC.unwrap($.NSHomeDirectory());
  var appdir = home + '/Library/Application Support/CamImport';

  function readInfo() {
    var s = $.NSString.stringWithContentsOfFileEncodingError(appdir + '/ui.json', $.NSUTF8StringEncoding, null);
    if (!s || s.isNil()) return null;
    try { return JSON.parse(ObjC.unwrap(s)); } catch (e) { return null; }
  }
  function alive(info) {
    if (!info) return false;
    try {
      return sa.doShellScript('/usr/bin/curl -s -m 2 -o /dev/null -w "%{http_code}" "http://localhost:' +
        info.port + '/ping?t=' + info.token + '"') === '200';
    } catch (e) { return false; }
  }

  var info = readInfo();
  if (!alive(info)) {
    sa.doShellScript('/usr/bin/python3 ' + "'" + appdir + "/ui_server.py' --no-open >/dev/null 2>&1 &");
    for (var i = 0; i < 40; i++) {
      delay(0.25);
      info = readInfo();
      if (alive(info)) break;
    }
  }
  if (!alive(info)) {
    sa.displayDialog('CamImport konnte die Oberfläche nicht starten. Bitte install.sh erneut ausführen.',
      { buttons: ['OK'], withIcon: 'stop' });
    return;
  }
  var url = 'http://localhost:' + info.port + '/?t=' + info.token;

  var app = $.NSApplication.sharedApplication;
  app.setActivationPolicy($.NSApplicationActivationPolicyRegular);

  ObjC.registerSubclass({
    name: 'CamImportDelegate',
    superclass: 'NSObject',
    methods: {
      'applicationShouldTerminateAfterLastWindowClosed:': {
        types: ['bool', ['id']],
        implementation: function () { return true; }
      }
    }
  });
  app.delegate = $.CamImportDelegate.alloc.init;

  var menubar = $.NSMenu.alloc.init;
  function addMenu(title, items) {
    var holder = $.NSMenuItem.alloc.init;
    menubar.addItem(holder);
    var m = $.NSMenu.alloc.initWithTitle(title);
    items.forEach(function (it) {
      m.addItem($.NSMenuItem.alloc.initWithTitleActionKeyEquivalent(it[0], it[1], it[2]));
    });
    holder.submenu = m;
  }
  addMenu('CamImport', [['CamImport beenden', 'terminate:', 'q']]);
  addMenu('Bearbeiten', [['Kopieren', 'copy:', 'c'], ['Einsetzen', 'paste:', 'v'], ['Alles auswählen', 'selectAll:', 'a']]);
  addMenu('Fenster', [['Minimieren', 'performMiniaturize:', 'm'], ['Fenster schließen', 'performClose:', 'w']]);
  app.mainMenu = menubar;

  var win = $.NSWindow.alloc.initWithContentRectStyleMaskBackingDefer(
    $.NSMakeRect(0, 0, 640, 900), 15, $.NSBackingStoreBuffered, false);
  win.title = 'CamImport';
  win.minSize = $.NSMakeSize(520, 560);
  var wv = $.WKWebView.alloc.initWithFrameConfiguration(win.contentView.bounds, $.WKWebViewConfiguration.alloc.init);
  wv.autoresizingMask = 18;
  win.contentView.addSubview(wv);
  wv.loadRequest($.NSURLRequest.requestWithURL($.NSURL.URLWithString(url)));
  win.center;
  win.setFrameAutosaveName('CamImportFenster');
  win.makeKeyAndOrderFront(null);
  app.activateIgnoringOtherApps(true);
  app.run;
}
