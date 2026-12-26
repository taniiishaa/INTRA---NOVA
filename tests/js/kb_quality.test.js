// Runs the REAL frontend/static/js/kb-quality.js inside jsdom against pages rendered by the real Flask templates.
// usage: node kb_quality.test.js <dir with policy.html group.html index.html>
const fs = require('fs'), path = require('path'), assert = require('assert');
const { JSDOM } = require('jsdom');
const dir = process.argv[2];
const code = fs.readFileSync(path.join(__dirname, '..', '..', 'frontend', 'static', 'js', 'kb-quality.js'), 'utf8') + '\n;window.KBQ = KBQ;';

function load(page, responder) {
  const dom = new JSDOM(fs.readFileSync(path.join(dir, page), 'utf8'), { runScripts: 'outside-only', url: 'http://localhost/x' });
  const w = dom.window, calls = [], timers = [];
  w.fetch = async (url, opts) => { calls.push({ url, body: opts && opts.body ? JSON.parse(opts.body) : null, method: opts && opts.method || 'GET' });
    const r = responder(url, opts); return { ok: r.ok, json: async () => r.json }; };
  w.setTimeout = fn => { timers.push(fn); return 0; };          // the UI reloads the page after success; capture instead of navigating
  w.eval(code);
  return { w, calls, timers, doc: w.document };
}
const tick = () => new Promise(r => setImmediate(r));
const click = async (el) => { el.click(); await tick(); await tick(); };
const ok = () => ({ ok: true, json: { ok: true } });
let passed = 0;
async function test(name, fn) { try { await fn(); passed++; console.log('ok  -', name); } catch (e) { console.error('FAIL -', name, '\n', e.message); process.exitCode = 1; } }

(async () => {
  await test('approve sends action, note and the confirmation boxes; success shows Saved and schedules a reload', async () => {
    const p = load('policy.html', ok); p.w.KBQ.initCards();
    const card = p.doc.querySelector('.kbq-member');
    card.querySelector('[data-kbq-note]').value = 'Checked with the owner today';
    card.querySelector('[data-kbq-synthetic]').checked = true;
    card.querySelector('[data-kbq-generic]').checked = true;
    card.querySelector('[data-kbq-date]').value = '2031-01-31';
    await click(card.querySelector('[data-kbq="approve_publish"]'));
    assert.strictEqual(p.calls.length, 1);
    assert.strictEqual(p.calls[0].url, '/api/admin/kb/policies/' + card.dataset.code + '/review');
    assert.deepStrictEqual(p.calls[0].body, { action: 'approve_publish', note: 'Checked with the owner today', confirm_synthetic: true, confirm_generic: true, review_date: '2031-01-31' });
    assert.strictEqual(card.querySelector('.kbq-msg').textContent, 'Saved.');
    assert.strictEqual(p.timers.length, 1);
  });

  await test('an API error is shown to the reviewer in red text and the page is NOT reloaded', async () => {
    const p = load('policy.html', () => ({ ok: false, json: { error: 'a review note (>= 10 characters) is required' } })); p.w.KBQ.initCards();
    const card = p.doc.querySelector('.kbq-member');
    await click(card.querySelector('[data-kbq="reject"]'));
    const msg = card.querySelector('.kbq-msg');
    assert.strictEqual(msg.textContent, 'a review note (>= 10 characters) is required');
    assert.ok(msg.style.color, 'error text must be styled differently');
    assert.strictEqual(p.timers.length, 0);
  });

  await test('boxes left unticked are sent as false (never as undefined)', async () => {
    const p = load('policy.html', ok); p.w.KBQ.initCards();
    const card = p.doc.querySelector('.kbq-member');
    await click(card.querySelector('[data-kbq="approve_publish"]'));
    assert.strictEqual(p.calls[0].body.confirm_synthetic, false);
    assert.strictEqual(p.calls[0].body.confirm_generic, false);
  });

  await test('revise needs at least one field; with fields it posts them plus the optional review date', async () => {
    const p = load('policy.html', ok); p.w.KBQ.initCards();
    const card = p.doc.querySelector('.kbq-member');
    await click(card.querySelector('[data-kbq="revise"]'));
    assert.strictEqual(p.calls.length, 0);
    assert.match(card.querySelector('.kbq-msg').textContent, /at least one field/);
    card.querySelector('[data-kbq-rev="solution_steps"]').value = 'Collect badge\nSign the log';
    card.querySelector('[data-kbq-rev-date]').value = '2031-02-01';
    card.querySelector('[data-kbq-note]').value = 'Steps supplied by the facilities owner';
    await click(card.querySelector('[data-kbq="revise"]'));
    assert.deepStrictEqual(p.calls[0].body, { action: 'revise', note: 'Steps supplied by the facilities owner',
      fields: { solution_steps: 'Collect badge\nSign the log' }, review_date: '2031-02-01' });
  });

  await test('set review date refuses to send without a date', async () => {
    const p = load('policy.html', ok); p.w.KBQ.initCards();
    const card = p.doc.querySelector('.kbq-member');
    await click(card.querySelector('[data-kbq="set_review_date"]'));
    assert.strictEqual(p.calls.length, 0);
    assert.match(card.querySelector('.kbq-msg').textContent, /Choose a review date/);
    card.querySelector('[data-kbq-setdate]').value = '2031-03-01';
    card.querySelector('[data-kbq-note]').value = 'Date agreed with the policy owner';
    await click(card.querySelector('[data-kbq="set_review_date"]'));
    assert.deepStrictEqual(p.calls[0].body, { action: 'set_review_date', note: 'Date agreed with the policy owner', review_date: '2031-03-01' });
  });

  await test('group page: every member gets its own working card and the close-group box posts the key and note', async () => {
    const p = load('group.html', ok); p.w.KBQ.initCards(); p.w.KBQ.initGroup();
    const cards = [...p.doc.querySelectorAll('.kbq-member')];
    assert.ok(cards.length >= 2);
    cards[1].querySelector('[data-kbq-note]').value = 'Contradicts the approved version';
    await click(cards[1].querySelector('[data-kbq="reject"]'));
    assert.strictEqual(p.calls[0].url, '/api/admin/kb/policies/' + cards[1].dataset.code + '/review');
    const box = p.doc.getElementById('kbq-group');
    box.querySelector('#kbq-group-note').value = 'Owner confirmed both apply';
    await click(box.querySelector('#kbq-group-close'));
    assert.deepStrictEqual(p.calls[1].body, { key: box.dataset.key, note: 'Owner confirmed both apply' });
    assert.strictEqual(p.calls[1].url, '/api/admin/kb/groups/resolve');
  });

  await test('flag list renders text safely (no HTML injection) and resolve/dismiss post the flag id, status and note', async () => {
    const evil = '<img src=x onerror="window.pwned=1">';
    const flags = { total: 1, flags: [{ id: 7, policy_code: 'POL0001', type: 'GENERIC_STEPS', status: 'OPEN', detail: evil, note: '' }] };
    const p = load('index.html', url => url.startsWith('/api/admin/kb/flags?') ? { ok: true, json: flags } : ok());
    await p.w.KBQ.initFlags(); await tick(); await tick();
    const box = p.doc.getElementById('kbq-flags');
    assert.strictEqual(box.querySelectorAll('img').length, 0, 'markup in a flag detail must stay text');
    assert.ok(box.textContent.includes(evil));
    assert.ok(!p.w.pwned);
    assert.match(p.doc.getElementById('kbq-flags-msg').textContent, /1 open/);
    box.querySelector('input').value = 'Dismissed after review of the steps';
    const dismiss = [...box.querySelectorAll('button')].find(b => b.textContent === 'Dismiss');
    await click(dismiss);
    const post = p.calls.find(c => c.method === 'POST');
    assert.strictEqual(post.url, '/api/admin/kb/flags/7/resolve');
    assert.deepStrictEqual(post.body, { status: 'DISMISSED', note: 'Dismissed after review of the steps' });
  });

  console.log(`\n${passed} JS checks passed`);
})();
