// Eigenes Programmfenster für die CamImport-Oberfläche (WKWebView), unabhängig von Browser-Einstellungen.
// Aufruf: osascript -l JavaScript ui_window.js <url>
ObjC.import('Cocoa');
ObjC.import('WebKit');

function run(argv) {
  var url = argv[0];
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
  var delegate = $.CamImportDelegate.alloc.init;
  app.delegate = delegate;

  // Minimales Menü, damit Cmd+Q, Cmd+W, Cmd+C/V funktionieren
  var menubar = $.NSMenu.alloc.init;
  var appItem = $.NSMenuItem.alloc.init;
  menubar.addItem(appItem);
  var appMenu = $.NSMenu.alloc.init;
  appMenu.addItem($.NSMenuItem.alloc.initWithTitleActionKeyEquivalent('CamImport beenden', 'terminate:', 'q'));
  appItem.submenu = appMenu;
  var editItem = $.NSMenuItem.alloc.init;
  menubar.addItem(editItem);
  var editMenu = $.NSMenu.alloc.initWithTitle('Bearbeiten');
  editMenu.addItem($.NSMenuItem.alloc.initWithTitleActionKeyEquivalent('Kopieren', 'copy:', 'c'));
  editMenu.addItem($.NSMenuItem.alloc.initWithTitleActionKeyEquivalent('Einsetzen', 'paste:', 'v'));
  editMenu.addItem($.NSMenuItem.alloc.initWithTitleActionKeyEquivalent('Alles auswählen', 'selectAll:', 'a'));
  editItem.submenu = editMenu;
  var winItem = $.NSMenuItem.alloc.init;
  menubar.addItem(winItem);
  var winMenu = $.NSMenu.alloc.initWithTitle('Fenster');
  winMenu.addItem($.NSMenuItem.alloc.initWithTitleActionKeyEquivalent('Fenster schließen', 'performClose:', 'w'));
  winItem.submenu = winMenu;
  app.mainMenu = menubar;

  // 15 = Titel + Schließen + Minimieren + Größe ändern
  var win = $.NSWindow.alloc.initWithContentRectStyleMaskBackingDefer(
    $.NSMakeRect(0, 0, 760, 920), 15, $.NSBackingStoreBuffered, false);
  win.title = 'CamImport';
  var cfg = $.WKWebViewConfiguration.alloc.init;
  var wv = $.WKWebView.alloc.initWithFrameConfiguration(win.contentView.bounds, cfg);
  wv.autoresizingMask = 18; // Breite + Höhe flexibel
  win.contentView.addSubview(wv);
  wv.loadRequest($.NSURLRequest.requestWithURL($.NSURL.URLWithString(url)));
  win.center;
  win.makeKeyAndOrderFront(null);
  app.activateIgnoringOtherApps(true);
  app.run;
}
