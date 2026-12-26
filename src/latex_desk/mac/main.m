// LaTeX Desk.app: a Mac window around the page that server.py serves.
// It starts the Python server, shows the page, and stops the server when it quits.
#import <Cocoa/Cocoa.h>
#import <WebKit/WebKit.h>

@interface Desk : NSObject <NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler>
@property(strong) NSWindow *window;
@property(strong) WKWebView *web;
@property(strong) NSTask *server;
@property(strong) NSPipe *keepAlive;
@property(strong) NSURL *home;
@property BOOL ready, saving, saved;
@end

@implementation Desk

- (NSMenuItem *)add:(NSString *)title action:(SEL)action key:(NSString *)key to:(NSMenu *)menu {
  return [menu addItemWithTitle:title action:action keyEquivalent:key];
}

- (NSMenu *)submenu:(NSString *)title of:(NSMenu *)bar {
  NSMenu *menu = [[NSMenu alloc] initWithTitle:title];
  menu.autoenablesItems = YES;
  NSMenuItem *item = [bar addItemWithTitle:title action:nil keyEquivalent:@""];
  item.submenu = menu;
  return menu;
}

// One item of the page's own. Picking it runs the page's command.
- (void)addPageItem:(NSDictionary *)i to:(NSMenu *)menu {
  NSMenuItem *item = [self add:i[@"label"] action:@selector(pick:) key:i[@"key"] ?: @"" to:menu];
  item.target = self;
  item.tag = [i[@"id"] integerValue];
  NSEventModifierFlags f = 0;
  if ([i[@"cmd"] boolValue]) f |= NSEventModifierFlagCommand;
  if ([i[@"shift"] boolValue]) f |= NSEventModifierFlagShift;
  if ([i[@"alt"] boolValue]) f |= NSEventModifierFlagOption;
  item.keyEquivalentModifierMask = f;
}

// The page's own menus sit between Edit and Window, and Settings under LaTeX Desk. Both come from desktop.js.
- (void)buildMenus:(NSArray *)extra settings:(NSDictionary *)settings {
  NSMenu *bar = [NSMenu new];
  NSMenu *app = [self submenu:@"LaTeX Desk" of:bar];
  [self add:@"About LaTeX Desk" action:@selector(orderFrontStandardAboutPanel:) key:@"" to:app];
  [app addItem:NSMenuItem.separatorItem];
  if (settings[@"id"]) {
    [self addPageItem:settings to:app];
    [app addItem:NSMenuItem.separatorItem];
  }
  [self add:@"Hide LaTeX Desk" action:@selector(hide:) key:@"h" to:app];
  [self add:@"Hide Others" action:@selector(hideOtherApplications:) key:@"h" to:app].keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagOption;
  [self add:@"Show All" action:@selector(unhideAllApplications:) key:@"" to:app];
  [app addItem:NSMenuItem.separatorItem];
  [self add:@"Quit LaTeX Desk" action:@selector(terminate:) key:@"q" to:app];

  NSMenu *edit = [self submenu:@"Edit" of:bar];
  [self add:@"Undo" action:@selector(undo:) key:@"z" to:edit];
  [self add:@"Redo" action:@selector(redo:) key:@"Z" to:edit];
  [edit addItem:NSMenuItem.separatorItem];
  [self add:@"Cut" action:@selector(cut:) key:@"x" to:edit];
  [self add:@"Copy" action:@selector(copy:) key:@"c" to:edit];
  [self add:@"Paste" action:@selector(paste:) key:@"v" to:edit];
  [self add:@"Select All" action:@selector(selectAll:) key:@"a" to:edit];

  for (NSDictionary *m in extra) {
    NSMenu *menu = [self submenu:m[@"label"] of:bar];
    for (NSDictionary *i in m[@"items"]) {
      if (i[@"id"]) [self addPageItem:i to:menu];
      else [menu addItem:NSMenuItem.separatorItem];
    }
  }

  NSMenu *window = [self submenu:@"Window" of:bar];
  [self add:@"Minimize" action:@selector(performMiniaturize:) key:@"m" to:window];
  [self add:@"Zoom" action:@selector(performZoom:) key:@"" to:window];
  [self add:@"Enter Full Screen" action:@selector(toggleFullScreen:) key:@"f" to:window].keyEquivalentModifierMask = NSEventModifierFlagCommand | NSEventModifierFlagControl;
  [self add:@"Close" action:@selector(performClose:) key:@"w" to:window];
  NSApp.mainMenu = bar;
  NSApp.windowsMenu = window;
}

- (void)pick:(NSMenuItem *)item {
  [self.web evaluateJavaScript:[NSString stringWithFormat:@"window.latexDesk.pick(%ld)", (long)item.tag] completionHandler:nil];
}

- (void)fail:(NSString *)why {
  NSAlert *a = [NSAlert new];
  a.messageText = @"LaTeX Desk couldn’t start";
  a.informativeText = why;
  [a runModal];
  self.saved = YES;
  [NSApp terminate:nil];
}

- (void)applicationDidFinishLaunching:(NSNotification *)n {
  [self buildMenus:@[] settings:nil];

  WKWebViewConfiguration *c = [WKWebViewConfiguration new];
  [c.userContentController addScriptMessageHandler:self name:@"desk"];
  self.web = [[WKWebView alloc] initWithFrame:NSMakeRect(0, 0, 1440, 900) configuration:c];
  self.web.navigationDelegate = self;
  self.web.UIDelegate = self;

  self.window = [[NSWindow alloc] initWithContentRect:NSMakeRect(0, 0, 1440, 900)
    styleMask:NSWindowStyleMaskTitled | NSWindowStyleMaskClosable | NSWindowStyleMaskMiniaturizable | NSWindowStyleMaskResizable
    backing:NSBackingStoreBuffered defer:NO];
  self.window.title = @"LaTeX Desk";
  self.window.releasedWhenClosed = NO;
  self.window.contentMinSize = NSMakeSize(980, 600);
  self.window.tabbingMode = NSWindowTabbingModeDisallowed;
  self.window.contentView = self.web;
  self.window.delegate = self;
  [self.window center];
  [self.window setFrameAutosaveName:@"main"];
  [self.window makeKeyAndOrderFront:nil];
  [NSApp activateIgnoringOtherApps:YES];
  [self startServer];
}

- (void)startServer {
  NSString *python = [NSBundle.mainBundle objectForInfoDictionaryKey:@"LDPython"];
  NSString *again = @"Install it again with pip, then run latex-desk in Terminal.";
  if (![NSFileManager.defaultManager isExecutableFileAtPath:python]) {
    [self fail:[NSString stringWithFormat:@"Its Python is no longer at %@. %@", python, again]];
    return;
  }
  self.server = [NSTask new];
  self.server.executableURL = [NSURL fileURLWithPath:python];
  self.server.arguments = @[@"-m", @"latex_desk", @"--for-app"];
  self.server.currentDirectoryURL = NSFileManager.defaultManager.homeDirectoryForCurrentUser;
  self.keepAlive = [NSPipe pipe]; // the server stops when this closes, even if the app crashes
  NSPipe *out = [NSPipe pipe], *err = [NSPipe pipe];
  self.server.standardInput = self.keepAlive;
  self.server.standardOutput = out;
  self.server.standardError = err;
  NSError *e = nil;
  if (![self.server launchAndReturnError:&e]) { [self fail:e.localizedDescription]; return; }

  dispatch_async(dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0), ^{
    NSMutableData *line = [NSMutableData data];
    for (;;) {
      NSData *d = out.fileHandleForReading.availableData;
      if (!d.length) break;
      [line appendData:d];
      if (memchr(line.bytes, '\n', line.length)) break;
    }
    NSString *text = [[NSString alloc] initWithData:line encoding:NSUTF8StringEncoding] ?: @"";
    NSURL *url = [NSURL URLWithString:[text componentsSeparatedByString:@"\n"].firstObject];
    if ([url.scheme isEqual:@"http"] && [url.host isEqual:@"127.0.0.1"]) {
      dispatch_async(dispatch_get_main_queue(), ^{
        self.home = url;
        [self.web loadRequest:[NSURLRequest requestWithURL:url]];
      });
      while (err.fileHandleForReading.availableData.length) {} // keep the pipe from filling up
      return;
    }
    NSString *why = [[NSString alloc] initWithData:[err.fileHandleForReading readDataToEndOfFile] encoding:NSUTF8StringEncoding] ?: @"";
    if (why.length > 600) why = [why substringFromIndex:why.length - 600];
    dispatch_async(dispatch_get_main_queue(), ^{ [self fail:[NSString stringWithFormat:@"%@\n%@", why, again]]; });
  });
}

// ---------- messages from the page ----------
- (void)userContentController:(WKUserContentController *)u didReceiveScriptMessage:(WKScriptMessage *)m {
  if (!m.frameInfo.mainFrame || ![m.body isKindOfClass:NSDictionary.class]) return;
  NSArray *menus = m.body[@"menus"];
  NSDictionary *settings = m.body[@"settings"];
  if (![settings isKindOfClass:NSDictionary.class]) settings = nil;
  if ([menus isKindOfClass:NSArray.class]) { self.ready = YES; [self buildMenus:menus settings:settings]; }
}

// ---------- pages, links and file pickers ----------
- (void)webView:(WKWebView *)w decidePolicyForNavigationAction:(WKNavigationAction *)a decisionHandler:(void (^)(WKNavigationActionPolicy))decide {
  NSURL *u = a.request.URL;
  if ([u.scheme isEqual:self.home.scheme] && [u.host isEqual:self.home.host] && [u.port isEqual:self.home.port]) { decide(WKNavigationActionPolicyAllow); return; }
  if (a.navigationType == WKNavigationTypeLinkActivated && [@[@"http", @"https"] containsObject:u.scheme.lowercaseString ?: @""]) [NSWorkspace.sharedWorkspace openURL:u];
  decide(WKNavigationActionPolicyCancel);
}

- (WKWebView *)webView:(WKWebView *)w createWebViewWithConfiguration:(WKWebViewConfiguration *)c forNavigationAction:(WKNavigationAction *)a windowFeatures:(WKWindowFeatures *)f {
  NSURL *u = a.request.URL;
  if (a.navigationType == WKNavigationTypeLinkActivated && [@[@"http", @"https"] containsObject:u.scheme.lowercaseString ?: @""]) [NSWorkspace.sharedWorkspace openURL:u];
  return nil;
}

- (void)webView:(WKWebView *)w runOpenPanelWithParameters:(WKOpenPanelParameters *)p initiatedByFrame:(WKFrameInfo *)f completionHandler:(void (^)(NSArray<NSURL *> *))done {
  NSOpenPanel *panel = [NSOpenPanel openPanel];
  panel.allowsMultipleSelection = p.allowsMultipleSelection;
  panel.canChooseDirectories = p.allowsDirectories;
  panel.canChooseFiles = YES;
  [panel beginSheetModalForWindow:self.window completionHandler:^(NSModalResponse r) { done(r == NSModalResponseOK ? panel.URLs : nil); }];
}

- (void)webViewWebContentProcessDidTerminate:(WKWebView *)w { [w reload]; }

// ---------- closing ----------
// Let the page save the open file first. If that fails, ask.
- (void)saveThen:(void (^)(BOOL))done {
  if (self.saved || !self.ready) { done(YES); return; }
  if (self.saving) { done(NO); return; }
  self.saving = YES;
  __block BOOL answered = NO;
  void (^finish)(BOOL) = ^(BOOL ok) {
    if (answered) return;
    answered = YES;
    self.saving = NO;
    if (!ok) {
      NSAlert *a = [NSAlert new];
      a.messageText = @"Your latest edits couldn’t be saved";
      a.informativeText = @"If you quit now, they will be lost.";
      [a addButtonWithTitle:@"Keep Open"];
      [a addButtonWithTitle:@"Quit Anyway"];
      ok = [a runModal] == NSAlertSecondButtonReturn;
    }
    self.saved = ok;
    done(ok);
  };
  [self.web callAsyncJavaScript:@"return await window.latexDesk.saveAll()" arguments:@{} inFrame:nil inContentWorld:WKContentWorld.pageWorld
              completionHandler:^(id r, NSError *e) { finish(!e && [r isEqual:@YES]); }];
  // Common modes, because a quitting app may be in a modal loop.
  NSTimer *t = [NSTimer timerWithTimeInterval:8 repeats:NO block:^(NSTimer *t) { finish(NO); }];
  [NSRunLoop.mainRunLoop addTimer:t forMode:NSRunLoopCommonModes];
}

- (BOOL)windowShouldClose:(NSWindow *)w {
  [NSApp terminate:nil];
  return NO;
}

- (NSApplicationTerminateReply)applicationShouldTerminate:(NSApplication *)a {
  if (self.saved || !self.ready) return NSTerminateNow;
  if (self.saving) return NSTerminateCancel;
  [self saveThen:^(BOOL ok) {
    // Reply on a later turn: the save can finish before this method returns.
    [NSRunLoop.mainRunLoop performInModes:@[NSRunLoopCommonModes, NSModalPanelRunLoopMode] block:^{ [NSApp replyToApplicationShouldTerminate:ok]; }];
  }];
  return NSTerminateLater;
}

- (void)applicationWillTerminate:(NSNotification *)n {
  [self.keepAlive.fileHandleForWriting closeFile];
}

- (BOOL)applicationShouldHandleReopen:(NSApplication *)a hasVisibleWindows:(BOOL)v {
  if (!v) [self.window deminiaturize:nil];
  return YES;
}

- (BOOL)applicationSupportsSecureRestorableState:(NSApplication *)a { return YES; }
@end

int main(void) {
  @autoreleasepool {
    NSApplication *app = NSApplication.sharedApplication;
    static Desk *desk;
    desk = [Desk new];
    app.delegate = desk;
    app.activationPolicy = NSApplicationActivationPolicyRegular;
    [app run];
  }
  return 0;
}
