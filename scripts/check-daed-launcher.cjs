const assert = require('node:assert/strict');
const fs = require('node:fs');

const viewPath = process.argv[2] || 'PATCH/luci-app-daed/htdocs/luci-static/resources/view/daed/console.js';
const menuPath = process.argv[3] || 'PATCH/luci-app-daed/root/usr/share/luci/menu.d/luci-app-daed.json';
const aclPath = process.argv[4] || 'PATCH/luci-app-daed/root/usr/share/rpcd/acl.d/luci-app-daed.json';
const source = fs.readFileSync(viewPath, 'utf8');

function makeNode(tag, attrs = {}, children = []) {
  const listeners = {};
  const node = {
    tag,
    attrs: { ...attrs },
    children,
    style: {},
    disabled: false,
    getAttribute(name) {
      return Object.prototype.hasOwnProperty.call(this.attrs, name) ? this.attrs[name] : null;
    },
    setAttribute(name, value) {
      this.attrs[name] = value;
    },
    addEventListener(type, fn) {
      (listeners[type] ||= []).push(fn);
    },
    dispatch(type) {
      for (const fn of listeners[type] || []) fn();
    },
    getBoundingClientRect() {
      return { top: 100 };
    },
  };
  return node;
}

function findNodes(root, predicate, acc = []) {
  if (!root || typeof root !== 'object') return acc;
  if (predicate(root)) acc.push(root);
  for (const child of root.children || []) findNodes(child, predicate, acc);
  return acc;
}

function instantiate({ protocol, hostname, pathname, listen, initCalls = [], listResult = { daed: { running: true } } }) {
  const rpc = {
    declare(spec) {
      return (...args) => {
        if (spec.object === 'rc' && spec.method === 'list') return Promise.resolve(listResult);
        if (spec.object === 'rc' && spec.method === 'init') {
          initCalls.push(args);
          return Promise.resolve({ result: true });
        }
        throw new Error(`Unexpected rpc call: ${spec.object}.${spec.method}`);
      };
    },
  };
  const uci = {
    load: () => Promise.resolve(),
    get: (pkg, sec, opt) => (pkg === 'daed' && sec === 'main' && opt === 'listen' ? listen : undefined),
  };
  const notifications = [];
  const ui = {
    addNotification(_title, content, type) {
      notifications.push({ content, type });
    },
  };
  const L = {
    resolveDefault(promise, fallback) {
      return Promise.resolve(promise).catch(() => fallback);
    },
  };
  const win = {
    location: { protocol, hostname, pathname },
    innerHeight: 900,
    addEventListener() {},
    requestAnimationFrame(cb) { cb(); },
    setTimeout(cb) { cb(); },
  };
  const page = new Function('view', 'rpc', 'uci', 'ui', 'L', 'window', 'E', source)(
    { extend: x => x },
    rpc,
    uci,
    ui,
    L,
    win,
    makeNode,
  );
  return { page, initCalls, notifications };
}

const httpCases = [
  ['192.168.2.1', '/cgi-bin/luci/admin/status/daed', undefined, 'http://192.168.2.1:2023/?embed=1#/'],
  ['192.168.2.1', '/cgi-bin/luci/admin/status/daed/overview', undefined, 'http://192.168.2.1:2023/?embed=1#/'],
  ['192.168.2.1', '/cgi-bin/luci/admin/status/daed/log', '0.0.0.0:12023', 'http://192.168.2.1:12023/?embed=1#/?panel=log'],
  ['192.168.2.1', '/cgi-bin/luci/admin/status/daed/config', '0.0.0.0:2023', 'http://192.168.2.1:2023/?embed=1#/?panel=config'],
  ['192.168.2.1', '/cgi-bin/luci/admin/status/daed/dns', '0.0.0.0:2023', 'http://192.168.2.1:2023/?embed=1#/?panel=dns'],
  ['192.168.2.1', '/cgi-bin/luci/admin/status/daed/routing', '[::]:12023', 'http://192.168.2.1:12023/?embed=1#/?panel=routing'],
  ['fd00::1', '/cgi-bin/luci/admin/status/daed/group', '[::]:2023', 'http://[fd00::1]:2023/?embed=1#/?panel=group'],
  ['router.example', '/cgi-bin/luci/admin/status/daed/node', '0.0.0.0:0', 'http://router.example:2023/?embed=1#/?panel=node'],
  ['router.example', '/cgi-bin/luci/admin/status/daed/subscription', '0.0.0.0:70000', 'http://router.example:2023/?embed=1#/?panel=subscription'],
  ['router.example', '/cgi-bin/luci/admin/status/daed/unknown', '0.0.0.0:2023', 'http://router.example:2023/?embed=1#/'],
];

for (const [hostname, pathname, listen, expected] of httpCases) {
  const { page } = instantiate({ protocol: 'http:', hostname, pathname, listen });
  const dom = page.render({ daed: { running: true } });
  const iframes = findNodes(dom, n => n.tag === 'iframe');
  assert.equal(iframes.length, 1);
  assert.equal(iframes[0].getAttribute('src'), expected);
  assert.equal(iframes[0].style.display, 'block');
}

// Stopped service state: iframe stays about:blank and Start button triggers rc.init('daed', 'start').
{
  const { page, initCalls } = instantiate({
    protocol: 'http:',
    hostname: '192.168.2.1',
    pathname: '/cgi-bin/luci/admin/status/daed/routing',
    listen: '0.0.0.0:2023',
    listResult: { daed: { running: true } },
  });
  const dom = page.render({ daed: { running: false } });
  const iframes = findNodes(dom, n => n.tag === 'iframe');
  assert.equal(iframes.length, 1);
  assert.equal(iframes[0].getAttribute('src'), 'about:blank');
  assert.equal(iframes[0].style.display, 'none');
  const buttons = findNodes(dom, n => n.tag === 'button');
  assert.equal(buttons.length, 1);
  buttons[0].dispatch('click');
  assert.deepEqual(initCalls, [['daed', 'start']]);
}

// HTTPS downgrade: no HTTP iframe, provides target=_blank standalone link without ?embed=1.
const httpsCases = [
  ['router.example', '/cgi-bin/luci/admin/status/daed/dns', '0.0.0.0:12023', 'http://router.example:12023/#/?panel=dns'],
  ['fd00::1', '/cgi-bin/luci/admin/status/daed/overview', '[::]:2023', 'http://[fd00::1]:2023/#/'],
];
for (const [hostname, pathname, listen, expected] of httpsCases) {
  const { page } = instantiate({ protocol: 'https:', hostname, pathname, listen });
  const dom = page.render({ daed: { running: true } });
  assert.equal(findNodes(dom, n => n.tag === 'iframe').length, 0);
  const links = findNodes(dom, n => n.tag === 'a');
  assert.equal(links.length, 1);
  assert.equal(links[0].getAttribute('href'), expected);
  assert.equal(links[0].getAttribute('target'), '_blank');
  assert.equal(links[0].getAttribute('href').includes('embed=1'), false);
}

// Validate 8-panel LuCI menu under admin/status/daed.
const menu = JSON.parse(fs.readFileSync(menuPath, 'utf8'));
assert.equal(Object.prototype.hasOwnProperty.call(menu, 'admin/services/daed'), false);
const expectedMenus = {
  'admin/status/daed': 'Rust DAED',
  'admin/status/daed/overview': '总览',
  'admin/status/daed/log': '日志',
  'admin/status/daed/config': '配置',
  'admin/status/daed/dns': 'DNS',
  'admin/status/daed/routing': '路由',
  'admin/status/daed/group': '群组',
  'admin/status/daed/node': '节点',
  'admin/status/daed/subscription': '订阅',
};
assert.deepEqual(Object.keys(menu).sort(), Object.keys(expectedMenus).sort());
for (const [key, title] of Object.entries(expectedMenus)) {
  assert.equal(menu[key].title, title);
  assert.equal(menu[key].action.type, 'view');
  assert.equal(menu[key].action.path, 'daed/console');
  assert.deepEqual(menu[key].depends.acl, ['luci-app-daed']);
}

// Validate RPCD ACL grants.
const acl = JSON.parse(fs.readFileSync(aclPath, 'utf8'));
assert.deepEqual(acl['luci-app-daed'].read.ubus.rc, ['list']);
assert.deepEqual(acl['luci-app-daed'].read.uci, ['daed']);
assert.deepEqual(acl['luci-app-daed'].write.ubus.rc, ['init']);

console.log('PASS: LuCI 8-panel console, UCI port, IPv4/IPv6, HTTP ?embed=1 iframe, stopped-service start, HTTPS fallback, menu and ACL.');
