// Gives the page its files, commands and menus through the local server (server.py).
(() => {
  const KEY = 'ld.token';
  const launch = (location.hash.match(/^#launch=([\w-]+)$/) || [])[1];
  if (launch) history.replaceState(null, '', location.pathname); // keep the code out of the address bar and history

  let token = null, leaving = null;
  // sessionStorage belongs to this window only, so a reload keeps working and nothing is left on disk for others.
  async function signIn() {
    if (launch) {
      const r = await fetch('/api/session', {method: 'POST', headers: {'X-Launch-Code': launch}}).catch(() => null);
      if (r?.ok) { token = (await r.json()).token; sessionStorage.setItem(KEY, token); }
    }
    token ??= sessionStorage.getItem(KEY);
    if (!token) return false;
    try { await call('homedir'); return true; } catch (e) { sessionStorage.removeItem(KEY); return false; }
  }

  async function call(name, args = {}, raw = false) {
    const body = JSON.stringify(args);
    const small = body.length < 20000; // browsers refuse keepalive above 64 KB
    if (leaving && !small && name === 'writeFile') { leaving.preventDefault(); leaving.returnValue = true; } // ask before closing, so a large save can finish
    let r;
    try { r = await fetch('/api/' + name, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Desk-Token': token}, body, keepalive: !!leaving && small}); }
    catch (e) { throw Error('EIO: LaTeX Desk has stopped. Run latex-desk in Terminal again.'); }
    if (!r.ok) throw Error((await r.json().catch(() => ({}))).error || 'EIO: request failed');
    return raw ? new Uint8Array(await r.arrayBuffer()) : (await r.json()).value;
  }
  // Runs before the page's own listener, which saves the open file.
  addEventListener('beforeunload', e => { leaving = e; setTimeout(() => { leaving = null; }, 0); }, true);

  const toBase64 = b => { let s = ''; for (let i = 0; i < b.length; i += 32768) s += String.fromCharCode(...b.subarray(i, i + 32768)); return btoa(s); };
  const fs = {
    async readFile(path, encoding) {
      const b = await call('readFile', {path}, true);
      return encoding === 'utf8' ? new TextDecoder('utf-8', {ignoreBOM: true}).decode(b) : encoding === 'base64' ? toBase64(b) : b;
    },
    writeFile: (path, data, encoding = 'utf8') => data instanceof Uint8Array ? call('writeFile', {path, data: toBase64(data), encoding: 'base64'}) : call('writeFile', {path, data, encoding}),
    readdir: path => call('readdir', {path}),
    stat: path => call('stat', {path}),
    exists: path => call('exists', {path}),
    realpath: path => call('realpath', {path}),
    mkdir: (path, o = {}) => call('mkdir', {path, recursive: !!o.recursive}),
    rm: (path, o = {}) => call('rm', {path, recursive: !!o.recursive}),
    rename: (src, dst) => call('rename', {src, dst}),
    copyFile: (src, dst) => call('copyFile', {src, dst})
  };

  // ---------- right-click menus ----------
  let at = {x: 0, y: 0}, close = () => {};
  for (const t of ['pointerdown', 'contextmenu']) addEventListener(t, e => {
    if (e.target.closest?.('#deskmenu')) return;
    close(); at = {x: e.clientX, y: e.clientY};
  }, true);
  addEventListener('blur', () => close());
  addEventListener('resize', () => close());

  function popup(items) {
    close();
    return new Promise(done => {
      const back = document.activeElement, box = document.createElement('div');
      box.id = 'deskmenu'; box.setAttribute('role', 'menu');
      const buttons = () => [...box.querySelectorAll('button:not(:disabled)')].filter(b => b.offsetParent);
      const keys = e => {
        const list = buttons(), i = list.indexOf(document.activeElement);
        if (e.key === 'Escape') { close(); back?.focus?.(); }
        else if (e.key === 'ArrowDown') list[(i + 1) % list.length]?.focus();
        else if (e.key === 'ArrowUp') list[(i - 1 + list.length) % list.length]?.focus();
        else return;
        e.preventDefault(); e.stopImmediatePropagation();
      };
      close = () => { close = () => {}; removeEventListener('keydown', keys, true); box.remove(); done(); };
      const fill = (into, list) => list.forEach(item => {
        if (item.type === 'separator') { into.append(document.createElement('hr')); return; }
        const b = document.createElement('button');
        b.type = 'button'; b.setAttribute('role', 'menuitem'); b.textContent = item.label + (item.submenu ? ' ▸' : ''); b.disabled = item.enabled === false;
        into.append(b);
        if (item.submenu) {
          const sub = document.createElement('div'); sub.className = 'sub'; sub.hidden = true;
          fill(sub, item.submenu); into.append(sub);
          b.onclick = () => { sub.hidden = !sub.hidden; b.textContent = item.label + (sub.hidden ? ' ▸' : ' ▾'); place(); };
        } else b.onclick = () => { close(); item.click?.(item); };
      });
      const place = () => {
        box.style.left = Math.max(4, Math.min(at.x, innerWidth - box.offsetWidth - 4)) + 'px';
        box.style.top = Math.max(4, Math.min(at.y, innerHeight - box.offsetHeight - 4)) + 'px';
      };
      fill(box, items); document.body.append(box); place();
      addEventListener('keydown', keys, true);
      buttons()[0]?.focus({preventScroll: true});
    });
  }

  const allowed = {'full-access': 'granted'};
  const desktop = {
    fs,
    childProcess: {exec: (command, o = {}) => call('exec', {command, cwd: o.cwd, timeout: o.timeout, input: o.input})},
    shell: {
      openPath: path => call('openPath', {path}),
      showItemInFolder: path => call('showItemInFolder', {path}),
      trashItem: path => call('trashItem', {path})
    },
    os: {homedir: () => call('homedir')},
    permissions: {state: async name => name ? allowed[name] || 'unavailable' : allowed, request: async () => allowed},
    Menu: {popup, setApplicationMenu: async () => {}},
    window: {setOptions: async () => {}},
    app: {dock: {setIcon: async png => {
      const l = document.createElement('link'); l.rel = 'icon'; l.href = png; document.head.append(l);
    }}}
  };

  const ready = signIn();
  window.claude = {use: async name => name === 'desktop' && await ready ? desktop : null};
})();
