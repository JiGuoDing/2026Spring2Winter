import { spawn } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'

const BASE = 'http://127.0.0.1:18090'
const DEMO_KEY = (process.env.DEMO_KEY || '').trim()
if (!DEMO_KEY) throw new Error('DEMO_KEY env var required')

const EDGE_PATH = 'C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe'
const CDP_PORT = Number(process.env.CDP_PORT || 9364)
const VW = Number(process.env.VW || 1440)
const VH = Number(process.env.VH || 900)
const TAG = `${VW}x${VH}`
const shotDir = path.resolve(process.env.SHOT_DIR || path.join(os.tmpdir(), 'r34_ux_shots'))
fs.mkdirSync(shotDir, { recursive: true })
const userDataDir = fs.mkdtempSync(path.join(os.tmpdir(), 'edge-r34-ux-'))

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
function assert(cond, msg) { if (!cond) throw new Error(`[${TAG}] ASSERT FAIL: ${msg}`) }

async function waitJson(url) {
  for (let i = 0; i < 60; i++) {
    try { const r = await fetch(url); if (r.ok) return await r.json() } catch {}
    await sleep(200)
  }
  throw new Error('timeout ' + url)
}

class CDP {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl)
    this.seq = 0
    this.pending = new Map()
    this.consoleErrors = []
    this.pageErrors = []
    this.ws.addEventListener('message', (ev) => {
      const msg = JSON.parse(ev.data)
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id)
        this.pending.delete(msg.id)
        if (msg.error) reject(new Error(msg.error.message || JSON.stringify(msg.error)))
        else resolve(msg.result)
      } else if (msg.method === 'Runtime.consoleAPICalled' && msg.params.type === 'error') {
        const text = (msg.params.args || []).map((a) => a.value ?? a.description ?? '').join(' ')
        this.consoleErrors.push(text)
      } else if (msg.method === 'Runtime.exceptionThrown') {
        this.pageErrors.push(msg.params.exceptionDetails?.text || 'exception')
      }
    })
  }
  async open() {
    if (this.ws.readyState === WebSocket.OPEN) return
    await new Promise((res, rej) => {
      this.ws.addEventListener('open', res, { once: true })
      this.ws.addEventListener('error', rej, { once: true })
    })
  }
  send(method, params = {}) {
    const id = ++this.seq
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject })
      this.ws.send(JSON.stringify({ id, method, params }))
    })
  }
  async eval(expression) {
    const res = await this.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true })
    if (res.exceptionDetails) throw new Error('JS Error: ' + (res.exceptionDetails.exception?.description || res.exceptionDetails.text))
    return res.result?.value
  }
  async waitFor(fnExpr, timeoutMs = 15000, label = fnExpr) {
    const end = Date.now() + timeoutMs
    while (Date.now() < end) {
      const ok = await this.eval(`Boolean(${fnExpr})`)
      if (ok) return true
      await sleep(120)
    }
    throw new Error(`[${TAG}] waitFor timeout (${timeoutMs}ms): ${label}`)
  }
  async shot(name) {
    const { data } = await this.send('Page.captureScreenshot', { format: 'png' })
    const out = path.join(shotDir, `${TAG}_${name}.png`)
    fs.writeFileSync(out, Buffer.from(data, 'base64'))
    return out
  }
  async pressKey(key, code = key, keyCode = 27) {
    await this.send('Input.dispatchKeyEvent', { type: 'keyDown', key, code, windowsVirtualKeyCode: keyCode, nativeVirtualKeyCode: keyCode })
    await this.send('Input.dispatchKeyEvent', { type: 'keyUp', key, code, windowsVirtualKeyCode: keyCode, nativeVirtualKeyCode: keyCode })
  }
  async close() {
    try { this.ws.close() } catch {}
  }
}

async function resetDemoViaApi() {
  const r1 = await fetch(`${BASE}/api/demo/unlock`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ key: DEMO_KEY }) })
  const c1 = (r1.headers.getSetCookie?.() || []).map((x) => x.split(';')[0]).join('; ')
  const r2 = await fetch(`${BASE}/api/auth/login-as`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Cookie: c1, 'X-Demo-Key': DEMO_KEY },
    body: JSON.stringify({ user_id: 'u-super' }),
  })
  const d2 = await r2.json()
  const c2 = [c1, ...(r2.headers.getSetCookie?.() || []).map((x) => x.split(';')[0])].filter(Boolean).join('; ')
  const r3 = await fetch(`${BASE}/api/demo/reset`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Cookie: c2, 'X-Demo-Key': DEMO_KEY, 'X-CSRF-Token': d2.csrf_token || '' },
  })
  assert(r3.ok, `API reset failed: ${r3.status}`)
}

async function main() {
  await resetDemoViaApi()
  const seenSelectIds = new Set()

  const edge = spawn(EDGE_PATH, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    `--remote-debugging-port=${CDP_PORT}`, `--user-data-dir=${userDataDir}`, `--window-size=${VW},${VH}`, 'about:blank'
  ], { stdio: 'ignore' })

  let cdp
  try {
    await waitJson(`http://127.0.0.1:${CDP_PORT}/json/version`)
    const list = await waitJson(`http://127.0.0.1:${CDP_PORT}/json/list`)
    const target = list.find((t) => t.type === 'page') || list[0]
    cdp = new CDP(target.webSocketDebuggerUrl)
    await cdp.open()
    await cdp.send('Page.enable')
    await cdp.send('Runtime.enable')
    await cdp.send('Emulation.setDeviceMetricsOverride', { width: VW, height: VH, deviceScaleFactor: 1, mobile: false })

    const recordSelects = async () => {
      const ids = await cdp.eval(`[...document.querySelectorAll('[data-select-id]')].map(el => el.getAttribute('data-select-id'))`)
      for (const id of ids) if (id) seenSelectIds.add(id)
    }

    const assertNoOverflow = async (label) => {
      const ov = await cdp.eval(`({ sw: document.documentElement.scrollWidth, cw: document.documentElement.clientWidth })`)
      assert(ov.sw <= ov.cw + 1, `${label} horizontal overflow: ${ov.sw} > ${ov.cw}`)
    }

    const assertZeroNativeSelect = async (label) => {
      const cnt = await cdp.eval(`document.querySelectorAll('select').length`)
      assert(cnt === 0, `${label} has ${cnt} native <select> elements!`)
      await recordSelects()
    }

    const loginAs = async (name) => {
      const needOpenModal = await cdp.eval(`Boolean(document.querySelector('.topbar-btn')) && !document.body.innerText.includes('选择演示登录身份')`)
      if (needOpenModal) {
        await cdp.eval(`document.querySelector('.topbar-btn')?.click()`)
        await cdp.waitFor(`document.querySelector('.modal-box .role-card')`, 5000, 'role modal')
      }
      await cdp.eval(`(() => {
        const cards = [...document.querySelectorAll('.role-card')];
        const hit = cards.find(c => c.innerText.includes(${JSON.stringify(name)}));
        if (!hit) throw new Error('role card not found: ' + ${JSON.stringify(name)});
        hit.click();
      })()`)
      await sleep(500)
      await cdp.waitFor(`!document.body.innerText.includes('正在核验并切换身份')`, 10000, 'switch done')
    }

    // 1. Navigate & unlock
    await cdp.send('Page.navigate', { url: BASE })
    await cdp.waitFor(`document.querySelector('input[type="password"]')`, 10000, 'unlock password input')
    await cdp.eval(`(() => {
      const inp = document.querySelector('input[type="password"]');
      const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
      setter.call(inp, ${JSON.stringify(DEMO_KEY)});
      inp.dispatchEvent(new Event('input', { bubbles: true }));
      document.querySelector('button[type="submit"]').click();
    })()`)
    await cdp.waitFor(`document.body.innerText.includes('管理员A')`, 10000, 'role picker')

    const np = `((location.pathname.replace(/\\/+$/, '')) || '/')`
    // 2. Admin A -> Overview accordion, Metering accordion, Tenants AppSelects
    await loginAs('管理员A')
    await cdp.waitFor(`${np} === '/admin'`, 8000, 'admin overview')
    await assertNoOverflow('admin-overview')
    await assertZeroNativeSelect('admin-overview')

    await cdp.eval(`document.getElementById('province-toggle-js01000000')?.click()`)
    await sleep(320)
    assert(await cdp.eval(`document.getElementById('province-detail-js01000000')?.classList.contains('is-open')`), 'AdminOverview province accordion did not open')

    await cdp.eval(`[...document.querySelectorAll('.sidebar-nav-item')].find(b => b.innerText.includes('用量与成本'))?.click()`)
    await cdp.waitFor(`document.querySelector('.context-back-btn')?.innerText.includes('返回平台总览')`, 8000, 'admin metering back btn')
    await sleep(380)
    await cdp.eval(`document.querySelector('[id^="metering-toggle-"]')?.click()`)
    await sleep(320)
    assert(await cdp.eval(`Boolean(document.querySelector('[id^="metering-detail-"].is-open'))`), 'AdminMetering accordion did not open')
    await cdp.eval(`document.querySelector('.context-back-btn')?.click()`)
    await cdp.waitFor(`${np} === '/admin'`, 6000, 'back to /admin')

    await cdp.eval(`[...document.querySelectorAll('.sidebar-nav-item')].find(b => b.innerText.includes('租户管理'))?.click()`)
    await cdp.waitFor(`document.querySelector('[data-select-id="admin-tenants-tier"]')`, 8000, 'admin tenants selects')
    await assertZeroNativeSelect('admin-tenants')
    await assertNoOverflow('admin-tenants')

    await cdp.eval(`document.querySelector('[data-select-id="admin-tenants-tier"]').click()`)
    await cdp.waitFor(`document.querySelector('[data-select-menu="admin-tenants-tier"]')`, 4000, 'tier select menu')
    await cdp.pressKey('ArrowDown', 'ArrowDown', 40)
    await sleep(100)
    await cdp.pressKey('Escape', 'Escape', 27)
    await sleep(220)
    assert(await cdp.eval(`!document.querySelector('[data-select-menu="admin-tenants-tier"]')`), 'Escape did not close AppSelect')

    // 3. Wizard Step 1 height stability (0, 1, 3, 5 veto flags) + AppSelect Escape
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('新建租户'))?.click()`)
    await cdp.waitFor(`document.querySelector('.modal-box.tenant-wizard')`, 6000, 'wizard open')
    await sleep(300)
    await assertZeroNativeSelect('wizard-step1')

    await cdp.eval(`document.querySelector('[data-select-id="wizard-industry"]').click()`)
    await cdp.waitFor(`document.querySelector('[data-select-menu="wizard-industry"]')`, 4000, 'wizard industry menu')
    await sleep(200)
    await cdp.shot('wizard_step1_appselect_open')
    const menuRect = await cdp.eval(`(() => { const r = document.querySelector('[data-select-menu="wizard-industry"]').getBoundingClientRect(); return { top: r.top, bottom: r.bottom, left: r.left, right: r.right, vh: innerHeight, vw: innerWidth }; })()`)
    assert(menuRect.top >= 0 && menuRect.bottom <= menuRect.vh && menuRect.left >= 0 && menuRect.right <= menuRect.vw, `wizard-industry menu clipped: ${JSON.stringify(menuRect)}`)
    await cdp.pressKey('Escape', 'Escape', 27)
    await sleep(240)
    assert(await cdp.eval(`!document.querySelector('[data-select-menu="wizard-industry"]')`), 'AppSelect menu should close on Escape')
    assert(await cdp.eval(`Boolean(document.querySelector('.modal-box.tenant-wizard'))`), 'Wizard modal closed when pressing Escape on AppSelect!')

    // P1-05: Second Escape MUST close the wizard modal cleanly (withDefaults closeOnEscape=true) + reopen for rest of flow
    await cdp.pressKey('Escape', 'Escape', 27)
    await sleep(280)
    assert(await cdp.eval(`!document.querySelector('.modal-box.tenant-wizard')`), 'P1-05 FAIL: second Escape did NOT close wizard modal!')
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('新建租户'))?.click()`)
    await cdp.waitFor(`document.querySelector('.modal-box.tenant-wizard')`, 6000, 'wizard reopen')
    await sleep(280)

    // P1-05: Verify Tab stays trapped inside open modal dialog
    const focusInsideAfterTab = await cdp.eval(`(() => {
      const dlg = document.querySelector('.modal-box.tenant-wizard');
      return Boolean(dlg && dlg.contains(document.activeElement));
    })()`)
    assert(focusInsideAfterTab, 'P1-05 FAIL: focus not placed inside modal on open')
    await cdp.pressKey('Tab', 'Tab', 9)
    await sleep(60)
    assert(await cdp.eval(`Boolean(document.querySelector('.modal-box.tenant-wizard')?.contains(document.activeElement))`), 'P1-05 FAIL: Tab escaped modal!')
    // P1-05 reverse Shift+Tab when dialog root itself holds focus MUST wrap to last focusable element inside modal
    await cdp.eval(`document.querySelector('.modal-box.tenant-wizard').focus()`)
    await cdp.send('Input.dispatchKeyEvent', { type: 'keyDown', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9, modifiers: 8 })
    await cdp.send('Input.dispatchKeyEvent', { type: 'keyUp', key: 'Tab', code: 'Tab', windowsVirtualKeyCode: 9, nativeVirtualKeyCode: 9, modifiers: 8 })
    await sleep(80)
    assert(await cdp.eval(`Boolean(document.querySelector('.modal-box.tenant-wizard')?.contains(document.activeElement) && document.activeElement !== document.querySelector('.modal-box.tenant-wizard'))`), 'P1-05 FAIL: Shift+Tab from dialog root escaped modal!')

    const measureStep1 = () => cdp.eval(`(() => {
      const box = document.querySelector('.modal-box.tenant-wizard').getBoundingClientRect();
      const body = document.querySelector('.modal-box.tenant-wizard .modal-body');
      return { w: Math.round(box.width), h: Math.round(box.height), sh: body.scrollHeight, ch: body.clientHeight };
    })()`)

    const m0 = await measureStep1()
    assert(m0.sh <= m0.ch + 2, `Step 1 vertical scrollbar at 0 veto flags: ${JSON.stringify(m0)}`)

    await cdp.eval(`document.querySelector('[data-select-id="wizard-trust-class"]').click()`)
    await cdp.waitFor(`document.querySelector('[data-select-menu="wizard-trust-class"]')`, 4000, 'trust menu')
    await cdp.eval(`document.querySelector('[data-select-menu="wizard-trust-class"] [data-opt-value="B"]').click()`)
    await sleep(250)

    for (const targetCnt of [1, 3, 5]) {
      for (let i = 0; i < 5; i++) {
        await cdp.eval(`(() => {
          const cb = document.querySelectorAll('.wizard-veto-item input[type="checkbox"]')[${i}];
          if (cb && (${i} < ${targetCnt}) !== cb.checked) cb.click();
        })()`)
        await sleep(30)
      }
      await sleep(300)
      const checkedCount = await cdp.eval(`[...document.querySelectorAll('.wizard-veto-item input[type="checkbox"]')].filter(c => c.checked).length`)
      console.log(`[${TAG}] Step 1 targetCnt=${targetCnt}, actualChecked=${checkedCount}`)
      const mt = await measureStep1()
      assert(mt.w === m0.w && mt.h === m0.h, `Step 1 box resized at ${targetCnt} flags: ${JSON.stringify(m0)} -> ${JSON.stringify(mt)}`)
      assert(mt.sh <= mt.ch + 2, `Step 1 scrollbar appeared at ${targetCnt} flags: ${JSON.stringify(mt)}`)
    }
    await cdp.shot('wizard_step1_veto5')

    for (let i = 0; i < 5; i++) {
      await cdp.eval(`(() => {
        const cb = document.querySelectorAll('.wizard-veto-item input[type="checkbox"]')[${i}];
        if (cb && cb.checked) cb.click();
      })()`)
      await sleep(30)
    }
    await sleep(200)
    await cdp.eval(`document.querySelector('[data-select-id="wizard-trust-class"]').click()`)
    await cdp.waitFor(`document.querySelector('[data-select-menu="wizard-trust-class"]')`, 4000, 'trust menu A')
    await cdp.eval(`document.querySelector('[data-select-menu="wizard-trust-class"] [data-opt-value="A"]').click()`)
    await sleep(350)
    const trustTxt = await cdp.eval(`document.querySelector('[data-select-id="wizard-trust-class"]').innerText.trim()`)
    console.log(`[${TAG}] Step 1 trust after reset to A: ${trustTxt}`)
    assert(trustTxt.startsWith('A 类'), `Failed to reset trust class to A, got ${trustTxt}`)

    // 4. Wizard Step 2: Zero-flicker + compact split + expanded isolation
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.includes('下一步'))?.click()`)
    await cdp.waitFor(`document.querySelector('.wizard-step2-split')`, 8000, 'wizard step 2 split')
    await cdp.waitFor(`document.querySelector('.wizard-diag-list')`, 8000, 'wizard diag list')
    await sleep(250)
    await assertZeroNativeSelect('wizard-step2')

    // P1-05: Service pick cards MUST be semantic <button> with aria-pressed
    const cardA11y = await cdp.eval(`(() => {
      const cards = [...document.querySelectorAll('.svc-pick-card')];
      return { total: cards.length, allButtons: cards.every(c => c.tagName === 'BUTTON' && c.hasAttribute('aria-pressed')) };
    })()`)
    assert(cardA11y.total > 0 && cardA11y.allButtons, `P1-05 FAIL: svc-pick-card not button/aria-pressed: ${JSON.stringify(cardA11y)}`)

    const m2 = await cdp.eval(`(() => {
      const box = document.querySelector('.modal-box.tenant-wizard').getBoundingClientRect();
      const body = document.querySelector('.modal-box.tenant-wizard .modal-body');
      return { w: Math.round(box.width), h: Math.round(box.height), sw: body.scrollWidth, cw: body.clientWidth };
    })()`)
    assert(m2.w === m0.w && m2.h === m0.h, `Step 2 box delta != 0: ${JSON.stringify(m0)} -> ${JSON.stringify(m2)}`)
    assert(m2.sw <= m2.cw + 2, `Step 2 horizontal overflow: ${JSON.stringify(m2)}`)

    await cdp.eval(`(() => {
      window.__diagUnmounted = 0;
      const diagCol = document.querySelector('.wizard-diag-col');
      window.__mo = new MutationObserver(() => {
        if (!diagCol.querySelector('.wizard-diag-list')) window.__diagUnmounted++;
      });
      window.__mo.observe(diagCol, { childList: true, subtree: true });
    })()`)
    for (let i = 0; i < 4; i++) {
      await cdp.eval(`[...document.querySelectorAll('.svc-pick-card')][${i}].click()`)
      await sleep(70)
    }
    for (let i = 3; i >= 0; i--) {
      await cdp.eval(`[...document.querySelectorAll('.svc-pick-card')][${i}].click()`)
      await sleep(70)
    }
    await sleep(550)
    const unmounted = await cdp.eval(`(() => { window.__mo?.disconnect(); return window.__diagUnmounted || 0; })()`)
    assert(unmounted === 0, `Wizard Step 2 diagnostics list unmounted ${unmounted} times!`)

    await cdp.eval(`document.querySelector('.wizard-iso-summary')?.click()`)
    await sleep(300)
    const m2iso = await cdp.eval(`(() => { const b = document.querySelector('.modal-box.tenant-wizard').getBoundingClientRect(); return { w: Math.round(b.width), h: Math.round(b.height) }; })()`)
    assert(m2iso.w === m0.w && m2iso.h === m0.h, `Expanding isolation changed modal size: ${JSON.stringify(m2iso)}`)
    await cdp.shot('wizard_step2_compact_split')

    // 5. Wizard Step 3: 开通中… (disabled) -> 完成 (enabled)
    await cdp.waitFor(`[...document.querySelectorAll('.modal-footer button')].some(b => b.innerText.includes('创建并开通') && !b.disabled)`, 8000, 'canCreate enabled')
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.includes('创建并开通')).click()`)
    await cdp.waitFor(`document.querySelector('.wizard-step3')`, 8000, 'wizard step 3')
    await sleep(250)
    const midBtn = await cdp.eval(`(() => {
      const b = [...document.querySelectorAll('.modal-footer button')].find(x => x.classList.contains('btn-primary'));
      return { text: b?.innerText?.trim(), disabled: Boolean(b?.disabled) };
    })()`)
    assert(midBtn.text === '开通中…' && midBtn.disabled, `Expected disabled 开通中…, got ${JSON.stringify(midBtn)}`)
    await cdp.waitFor(`[...document.querySelectorAll('.modal-footer button')].some(b => b.innerText.trim() === '完成' && !b.disabled)`, 25000, '完成 button enabled')
    await cdp.shot('wizard_step3_done')
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.trim() === '完成').click()`)
    await cdp.waitFor(`!document.querySelector('.modal-box.tenant-wizard')`, 5000, 'Wizard did not close on 完成')

    // 6. AdminQuotas QuotaAdjustModal
    await cdp.eval(`[...document.querySelectorAll('.sidebar-nav-item')].find(b => b.innerText.includes('配额与资源池'))?.click()`)
    await cdp.waitFor(`document.body.innerText.includes('调整配额')`, 8000, 'quotas page')
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('调整配额'))?.click()`)
    await cdp.waitFor(`document.querySelector('[data-select-id="quota-target-tier"]')`, 5000, 'quota adjust select')
    await assertZeroNativeSelect('quota-adjust-modal')
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.trim() === '取消')?.click()`)
    await sleep(260)

    // P1-07: Early-close Step 3 via × on simulated failure -> open TenantDetailDrawer -> 已订购服务 shows fresh Failed & 重试恢复
    await cdp.eval(`[...document.querySelectorAll('.sidebar-nav-item')].find(b => b.innerText.includes('租户管理'))?.click()`)
    await cdp.waitFor(`document.querySelector('[data-select-id="admin-tenants-tier"]')`, 8000, 'tenants for P1-07')
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('新建租户'))?.click()`)
    await cdp.waitFor(`document.querySelector('.modal-box.tenant-wizard')`, 6000, 'wizard P1-07')
    await sleep(300)
    await cdp.eval(`(() => {
      const inp = document.querySelector('.modal-box.tenant-wizard input[placeholder*="盐城"]');
      Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(inp, '山东提前关闭测试站');
      inp.dispatchEvent(new Event('input', { bubbles: true }));
    })()`)
    await cdp.eval(`document.querySelector('[data-select-id="wizard-parent"]').click()`)
    await cdp.waitFor(`document.querySelector('[data-select-menu="wizard-parent"]')`, 4000, 'parent menu')
    await sleep(120)
    await cdp.eval(`(() => {
      const menu = document.querySelector('[data-select-menu="wizard-parent"]');
      const opts = [...(menu?.querySelectorAll('[data-opt-value]') || [])];
      const hit = opts.find(o => o.getAttribute('data-opt-value') === 'sd02000000' || o.innerText.includes('山东'));
      if (!hit) throw new Error('sd02000000 not found in ' + JSON.stringify(opts.map(o => o.getAttribute('data-opt-value'))));
      hit.click();
    })()`)
    await sleep(200)
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.includes('下一步'))?.click()`)
    await cdp.waitFor(`document.querySelector('[data-select-id="wizard-sim-fail"]')`, 8000, 'step 2 P1-07')
    await cdp.waitFor(`document.querySelector('.wizard-diag-list')`, 8000, 'diag P1-07')
    await cdp.eval(`document.querySelector('[data-select-id="wizard-sim-fail"]').click()`)
    await cdp.waitFor(`document.querySelector('[data-select-menu="wizard-sim-fail"]')`, 4000, 'sim fail menu')
    await cdp.eval(`document.querySelector('[data-select-menu="wizard-sim-fail"] [data-opt-value="svc-recalc"]').click()`)
    await sleep(200)
    await cdp.waitFor(`[...document.querySelectorAll('.modal-footer button')].some(b => b.innerText.includes('创建并开通') && !b.disabled)`, 8000, 'canCreate P1-07')
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.includes('创建并开通')).click()`)
    await cdp.waitFor(`document.querySelector('.wizard-step3')`, 8000, 'step 3 P1-07')
    // Close immediately via × while provisioning is in flight
    await cdp.eval(`document.querySelector('.modal-box.tenant-wizard button[aria-label="关闭弹窗"]').click()`)
    await sleep(6000)
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('刷新'))?.click()`)
    await cdp.waitFor(`document.body.innerText.includes('山东提前关闭测试站')`, 8000, 'new sd tenant listed')
    await cdp.eval(`(() => {
      const row = [...document.querySelectorAll('tbody tr')].find(r => r.innerText.includes('山东提前关闭测试站'));
      [...row.querySelectorAll('button')].find(b => b.innerText.trim() === '详情').click();
    })()`)
    await cdp.waitFor(`document.querySelector('.drawer-panel')`, 6000, 'drawer P1-07')
    await sleep(350)
    await cdp.eval(`[...document.querySelectorAll('.drawer-panel .sub-tab')].find(b => b.innerText.includes('已订购服务')).click()`)
    await cdp.waitFor(`(document.querySelector('.drawer-panel')?.innerText || '').includes('重试恢复')`, 8000, 'P1-07 重试恢复 visible')
    // P1-07: If a subsequent /progress refresh fails (500), keep last valid Failed/重试恢复 snapshot and show warning banner!
    await cdp.eval(`(() => {
      window.__origFetch = window.fetch;
      window.fetch = async (input, init) => {
        const u = String(input);
        if (u.includes('/progress')) return new Response(JSON.stringify({ detail: '模拟进度接口临时失败' }), { status: 500, headers: { 'Content-Type': 'application/json' } });
        return window.__origFetch(input, init);
      };
      [...document.querySelectorAll('.drawer-panel button')].find(b => b.innerText.includes('刷新状态')).click();
    })()`)
    await sleep(350)
    const p107Retained = await cdp.eval(`(() => {
      const txt = document.querySelector('.drawer-panel')?.innerText || '';
      window.fetch = window.__origFetch;
      return { hasRetry: txt.includes('重试恢复'), hasWarn: txt.includes('模拟进度接口临时失败') };
    })()`)
    assert(p107Retained.hasRetry && p107Retained.hasWarn, `P1-07 FAIL: refresh failure lost retry snapshot or banner: ${JSON.stringify(p107Retained)}`)
    await cdp.eval(`document.querySelector('.drawer-panel button[aria-label="关闭抽屉"]').click()`)
    await cdp.waitFor(`!document.querySelector('.drawer-panel')`, 4000, 'Drawer close P1-07')

    // 7. Admin B: Strict cross-tenant history stack + Yancheng back button + dual-portal isolation
    await loginAs('管理员B')
    await cdp.waitFor(`${np} === '/t/js01000000'`, 8000, 'Admin B L1 home')
    await sleep(450)

    // 7a: Click into newly created 江苏盐城海上风电有限公司 -> verify ← 返回江苏省公司 + screenshot + WO breadcrumb
    await cdp.eval(`(() => {
      const btn = [...document.querySelectorAll('button')].find(b => b.parentElement?.innerText.includes('江苏盐城海上风电有限公司') && b.innerText.includes('进入工作台'));
      if (!btn) throw new Error('Yancheng enter button not found');
      btn.click();
    })()`)
    await cdp.waitFor(`${np}.startsWith('/t/js01ne') && ${np} !== '/t/js01ne0001'`, 8000, 'Yancheng home')
    await sleep(450)
    assert(await cdp.eval(`document.querySelector('.context-back-btn')?.innerText.includes('返回江苏省公司')`), 'Missing ← 返回江苏省公司 on Yancheng home')
    await cdp.shot('admin_b_yancheng_back_btn')
    await cdp.eval(`[...document.querySelectorAll('.sidebar-nav-item')].find(b => b.innerText.includes('工单与设备'))?.click()`)
    await cdp.waitFor(`${np}.endsWith('/work-orders')`, 8000, 'Yancheng WO')
    await sleep(300)
    const ycCrumb = await cdp.eval(`document.querySelector('.context-breadcrumbs')?.innerText || ''`)
    assert(ycCrumb.includes('江苏省公司') && ycCrumb.includes('江苏盐城海上风电有限公司') && ycCrumb.includes('工单与设备'), `Yancheng WO breadcrumb mismatch: ${ycCrumb}`)
    assert(await cdp.eval(`document.querySelector('.context-back-btn')?.innerText.includes('返回工作台')`), 'Missing ← 返回工作台 on Yancheng WO')
    // Return via breadcrumb to 江苏省公司
    await cdp.eval(`[...document.querySelectorAll('.breadcrumb-link')].find(b => b.innerText.includes('江苏省公司')).click()`)
    await cdp.waitFor(`${np} === '/t/js01000000'`, 8000, 'breadcrumb back to L1')
    await sleep(400)

    // 7b: Strict L1 -> NE -> TH -> Back(-2) to L1 -> Fwd NE -> Fwd TH (NO Role Picker flash!)
    await cdp.eval(`(() => {
      const btn = [...document.querySelectorAll('button')].find(b => b.parentElement?.innerText.includes('js01ne0001') && b.innerText.includes('进入工作台'));
      if (!btn) throw new Error('NE enter button not found');
      btn.click();
    })()`)
    await cdp.waitFor(`${np} === '/t/js01ne0001'`, 8000, 'NE home')
    await cdp.waitFor(`Boolean([...document.querySelectorAll('button')].find(b => b.innerText.includes('js01th0001')))`, 8000, 'L2 switcher TH btn')
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('js01th0001')).click()`)
    await cdp.waitFor(`${np} === '/t/js01th0001'`, 8000, 'TH home')
    await sleep(400)
    assert(await cdp.eval(`document.querySelector('.context-back-btn')?.innerText.includes('返回江苏省公司')`), 'Missing ← 返回江苏省公司 on TH home')

    await cdp.eval(`(() => {
      window.__sawRolePicker = false;
      window.__rpMo = new MutationObserver(() => {
        if (document.body.innerText.includes('选择演示登录身份')) window.__sawRolePicker = true;
      });
      window.__rpMo.observe(document.body, { childList: true, subtree: true });
    })()`)
    await cdp.eval(`document.querySelector('.context-back-btn').click()`)
    await cdp.waitFor(`${np} === '/t/js01000000'`, 8000, 'history.go(-2) back to L1')
    await sleep(350)
    assert(await cdp.eval(`(() => { window.__rpMo?.disconnect(); return !window.__sawRolePicker; })()`), 'Role Picker flashed during cross-tenant back!')

    await cdp.eval(`history.forward()`)
    await cdp.waitFor(`${np} === '/t/js01ne0001'`, 8000, 'forward #1 -> NE')
    await sleep(350)
    await cdp.eval(`history.forward()`)
    await cdp.waitFor(`${np} === '/t/js01th0001'`, 8000, 'forward #2 -> TH')
    await sleep(350)
    await cdp.eval(`history.back()`)
    await cdp.waitFor(`${np} === '/t/js01ne0001'`, 8000, 'back to NE for WO')
    await sleep(350)
    console.log(`[${TAG}] Cross-tenant stack strictly PASSED: L1 -> NE -> TH -> Back(-2)->L1 -> Fwd->NE -> Fwd->TH`)

    // 8. Work Orders accordion, cancel/confirm in-place update, Create WO description + org switch clears asset
    await cdp.eval(`[...document.querySelectorAll('.sidebar-nav-item')].find(b => b.innerText.includes('工单与设备'))?.click()`)
    await cdp.waitFor(`document.querySelector('.wo-data-row')`, 8000, 'WO rows loaded')
    await sleep(300)
    await assertNoOverflow('work-orders')
    await assertZeroNativeSelect('work-orders')

    const crumbB = await cdp.eval(`document.querySelector('.context-breadcrumbs')?.innerText || ''`)
    assert(crumbB.includes('江苏省公司') && crumbB.includes('工单与设备'), `Admin B breadcrumb missing parent L1: ${crumbB}`)
    const lastTh = await cdp.eval(`[...document.querySelectorAll('.wo-table thead th')].pop()?.innerText.trim()`)
    assert(lastTh === '操作', `Expected last th 操作, got ${lastTh}`)

    await cdp.eval(`document.getElementById('wo-toggle-WO-JS-0186').click()`)
    await sleep(320)
    const detailText = await cdp.eval(`document.getElementById('wo-detail-WO-JS-0186')?.innerText || ''`)
    assert(detailText.includes('待处理') && detailText.includes('检修说明') && detailText.includes('齿轮箱油温') && detailText.includes('WF-RD-T12'), `WO detail incomplete: ${detailText}`)
    await cdp.shot('wo_detail_expanded')

    await cdp.eval(`[...document.querySelectorAll('#wo-detail-WO-JS-0186 button')].find(b => b.innerText.includes('开始处理')).click()`)
    await cdp.waitFor(`document.body.innerText.includes('确认工单状态流转')`, 5000, 'WO confirm modal')
    await sleep(240)
    await cdp.shot('wo_confirm_modal')
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.trim() === '取消').click()`)
    await sleep(260)
    assert(await cdp.eval(`document.getElementById('wo-toggle-WO-JS-0186').closest('tr').querySelector('.badge').innerText.trim()`) === '待处理', 'Cancel mutated status')

    await cdp.eval(`[...document.querySelectorAll('#wo-detail-WO-JS-0186 button')].find(b => b.innerText.includes('开始处理')).click()`)
    await cdp.waitFor(`document.body.innerText.includes('确认工单状态流转')`, 5000, 'WO confirm modal 2')
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.trim() === '确认流转').click()`)
    await sleep(450)
    assert(await cdp.eval(`document.getElementById('wo-toggle-WO-JS-0186').closest('tr').querySelector('.badge').innerText.trim()`) === '执行中', 'Confirm did not update status')
    assert(await cdp.eval(`document.getElementById('wo-detail-WO-JS-0186')?.classList.contains('is-open')`), 'Detail panel collapsed after transition')

    // Create Work Order modal: verify org change clears stale asset_id + description saves & renders in expanded panel
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('新建工单'))?.click()`)
    await cdp.waitFor(`document.querySelector('[data-select-id="wo-create-org"]')`, 5000, 'create wo modal')
    await assertZeroNativeSelect('create-wo-modal')
    await cdp.eval(`document.querySelector('[data-select-id="wo-create-asset"]').click()`)
    await cdp.waitFor(`document.querySelector('[data-select-menu="wo-create-asset"]')`, 4000, 'wo asset menu')
    await cdp.eval(`document.querySelector('[data-select-menu="wo-create-asset"] [data-opt-idx="1"]').click()`)
    await sleep(120)
    await cdp.eval(`document.querySelector('[data-select-id="wo-create-org"]').click()`)
    await cdp.waitFor(`document.querySelector('[data-select-menu="wo-create-org"]')`, 4000, 'wo org menu')
    await cdp.eval(`document.querySelector('[data-select-menu="wo-create-org"] [data-opt-idx="1"]').click()`)
    await sleep(150)
    const assetAfterOrgSwitch = await cdp.eval(`document.querySelector('[data-select-id="wo-create-asset"] .app-select-value')?.innerText.trim()`)
    assert(assetAfterOrgSwitch === '不关联', `Expected asset reset to 不关联 after org switch, got ${assetAfterOrgSwitch}`)

    const customDesc = 'R34 浏览器端到端核验检修说明'
    await cdp.eval(`(() => {
      const titleInp = [...document.querySelectorAll('.modal-body input')].find(i => i.placeholder?.includes('风机主轴'));
      const ta = document.querySelector('.modal-body textarea');
      const setI = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
      const setT = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set;
      setI.call(titleInp, 'R34界面新建工单');
      titleInp.dispatchEvent(new Event('input', { bubbles: true }));
      setT.call(ta, ${JSON.stringify(customDesc)});
      ta.dispatchEvent(new Event('input', { bubbles: true }));
      [...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.includes('确认创建')).click();
    })()`)
    await cdp.waitFor(`document.body.innerText.includes('R34界面新建工单') && document.body.innerText.includes(${JSON.stringify(customDesc)})`, 8000, 'new WO with desc rendered')

    // Create Asset modal: record remaining 2 selects (asset-create-org, asset-create-type)
    await cdp.eval(`[...document.querySelectorAll('.sub-tab')].find(b => b.innerText.includes('设备档案'))?.click()`)
    await sleep(250)
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('登记设备'))?.click()`)
    await cdp.waitFor(`document.querySelector('[data-select-id="asset-create-org"]')`, 5000, 'create asset modal')
    await assertZeroNativeSelect('create-asset-modal')
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.trim() === '取消')?.click()`)
    await sleep(220)

    // TenantMembers: record remaining 3 selects (member-add-user, member-add-role, member-edit-role)
    await cdp.eval(`[...document.querySelectorAll('.sidebar-nav-item')].find(b => b.innerText.includes('组织与成员'))?.click()`)
    await cdp.waitFor(`document.body.innerText.includes('添加成员')`, 8000, 'members page')
    await sleep(300)
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('添加成员'))?.click()`)
    await cdp.waitFor(`document.querySelector('[data-select-id="member-add-user"]')`, 5000, 'member add modal')
    await assertZeroNativeSelect('member-add-modal')
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.trim() === '取消')?.click()`)
    await sleep(220)
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('编辑权限'))?.click()`)
    await cdp.waitFor(`document.querySelector('[data-select-id="member-edit-role"]')`, 5000, 'member edit modal')
    await assertZeroNativeSelect('member-edit-modal')
    await cdp.eval(`[...document.querySelectorAll('.modal-footer button')].find(b => b.innerText.trim() === '取消')?.click()`)
    await sleep(220)

    // Assert ALL 15 data-select-id controls were verified!
    const expectedSelects = [
      'admin-tenants-tier', 'admin-tenants-status',
      'wizard-parent', 'wizard-industry', 'wizard-trust-class', 'wizard-template', 'wizard-sim-fail',
      'quota-target-tier',
      'member-add-user', 'member-add-role', 'member-edit-role',
      'wo-create-org', 'wo-create-asset', 'asset-create-org', 'asset-create-type'
    ]
    const missing = expectedSelects.filter((id) => !seenSelectIds.has(id))
    assert(missing.length === 0, `Missing AppSelect ids: ${missing.join(', ')}`)

    // 9. Dual-portal isolation check: navigating directly to /admin while logged in as portal user MUST show Role Picker (no auto login-as)
    await cdp.send('Page.navigate', { url: `${BASE}/admin` })
    await cdp.waitFor(`(document.body?.innerText || '').includes('选择演示登录身份')`, 8000, 'dual-portal isolation prompt on /admin')

    // 10. User A deep-link permission isolation: NO 江苏省公司 breadcrumb!
    await loginAs('用户A')
    await cdp.send('Page.navigate', { url: `${BASE}/t/js01ne0001/work-orders` })
    await cdp.waitFor(`document.querySelector('.context-breadcrumbs')`, 8000, 'User A WO breadcrumb')
    await sleep(300)
    const crumbA = await cdp.eval(`document.querySelector('.context-breadcrumbs')?.innerText || ''`)
    assert(!crumbA.includes('江苏省公司') && crumbA.includes('工单与设备'), `User A leaked parent L1 in breadcrumb: ${crumbA}`)

    // Capture User A masked WO table at 1280x800 to inspect 估算报价 column width
    await cdp.shot('wo_user_a_masked')

    // 11. Reduced motion preference sanity check
    await cdp.send('Emulation.setEmulatedMedia', { features: [{ name: 'prefers-reduced-motion', value: 'reduce' }] })
    await cdp.eval(`document.querySelector('.context-back-btn')?.click()`)
    await cdp.waitFor(`location.pathname === '/t/js01ne0001' || ${np} === '/t/js01ne0001'`, 8000, 'User A back home under reduced-motion')

    // P1-01: Rapid back while switching NE -> TH must leave URL, DOM, and /api/auth/me in complete agreement!
    await loginAs('管理员B')
    await cdp.waitFor(`${np} === '/t/js01000000'`, 8000, 'Admin B for P1-01')
    await cdp.eval(`(() => { const b=[...document.querySelectorAll('button')].find(x=>x.parentElement?.innerText.includes('js01ne0001')&&x.innerText.includes('进入工作台')); b.click(); })()`)
    await cdp.waitFor(`${np} === '/t/js01ne0001'`, 8000, 'P1-01 NE')
    await cdp.waitFor(`Boolean([...document.querySelectorAll('button')].find(b => b.innerText.includes('js01th0001')))`, 8000, 'P1-01 TH btn')
    await cdp.eval(`[...document.querySelectorAll('button')].find(b => b.innerText.includes('js01th0001')).click()`)
    await sleep(15)
    await cdp.eval(`history.back()`)
    await sleep(900)
    const p101State = await cdp.eval(`(async () => {
      const me = await (await fetch('/api/auth/me')).json();
      return {
        path: location.pathname.replace(/\\/+$/, ''),
        active: me?.portal?.active_tenant || '',
        title: document.querySelector('.page-title')?.innerText?.trim() || '',
        stuckSwitching: document.body.innerText.includes('正在核验并切换身份')
      };
    })()`)
    assert(p101State.path === '/t/' + p101State.active && !p101State.stuckSwitching, `P1-01 FAIL: ${JSON.stringify(p101State)}`)

    // P1-02: While User A stays on Work Orders with WO-JS-0186 expanded (NO relogin!), revoke svc-asset & click IN-PAGE 刷新
    await loginAs('用户A')
    await cdp.send('Page.navigate', { url: `${BASE}/t/js01ne0001/work-orders` })
    await cdp.waitFor(`document.body.innerText.includes('设备档案 (3)')`, 8000, 'P1-02 User A starts with 3 assets')
    await cdp.eval(`document.getElementById('wo-toggle-WO-JS-0186')?.click()`)
    await sleep(300)
    assert(await cdp.eval(`document.getElementById('wo-detail-WO-JS-0186')?.innerText.includes('健康状态')`), 'P1-02 precondition: linked asset card visible')
    const jar = new Map()
    const saveCookies = (res) => {
      for (const raw of (res.headers.getSetCookie?.() || [])) {
        const pair = raw.split(';')[0]
        const eq = pair.indexOf('=')
        if (eq > 0) jar.set(pair.slice(0, eq).trim(), pair.slice(eq + 1).trim())
      }
    }
    const cookieHdr = () => [...jar.entries()].map(([k, v]) => `${k}=${v}`).join('; ')
    const rA = await fetch(`${BASE}/api/demo/unlock`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ key: DEMO_KEY }) })
    saveCookies(rA)
    const rB = await fetch(`${BASE}/api/auth/login-as`, { method: 'POST', headers: { 'Content-Type': 'application/json', Cookie: cookieHdr(), 'X-Demo-Key': DEMO_KEY }, body: JSON.stringify({ user_id: 'u-js-admin' }) })
    saveCookies(rB)
    const dB = await rB.json()
    let csrfB = dB.csrf_token
    const rSw = await fetch(`${BASE}/api/auth/switch-tenant`, { method: 'POST', headers: { 'Content-Type': 'application/json', Cookie: cookieHdr(), 'X-Demo-Key': DEMO_KEY, 'X-CSRF-Token': csrfB }, body: JSON.stringify({ target_tenant_id: 'js01ne0001' }) })
    saveCookies(rSw)
    const dSw = await rSw.json()
    if (dSw.csrf_token) csrfB = dSw.csrf_token
    const memResp = await fetch(`${BASE}/t/js01ne0001/api/members`, { headers: { Cookie: cookieHdr(), 'X-Demo-Key': DEMO_KEY } })
    const memRes = await memResp.json()
    assert(memResp.ok && Array.isArray(memRes.members), `P1-02 members fetch failed: ${memResp.status}`)
    const opsM = memRes.members.find((m) => m.user_id === 'u-rd-ops')
    const rRevoke = await fetch(`${BASE}/t/js01ne0001/api/members/u-rd-ops`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json', Cookie: cookieHdr(), 'X-Demo-Key': DEMO_KEY, 'X-CSRF-Token': csrfB },
      body: JSON.stringify({ role_code: 'field_operator', org_ids: opsM.org_ids, service_ids: opsM.service_ids.filter((s) => s !== 'svc-asset') })
    })
    assert(rRevoke.ok, `P1-02 revoke failed: ${rRevoke.status}`)
    // Click IN-PAGE 刷新 button directly (NO relogin / NO Page.navigate!)
    await cdp.eval(`[...document.querySelectorAll('.page-actions button')].find(b => b.innerText.trim() === '刷新').click()`)
    await cdp.waitFor(`document.body.innerText.includes('设备档案 (0)')`, 8000, 'P1-02 stale assets cleared via in-page refresh')
    await sleep(300)
    const revAssetCard = await cdp.eval(`[...document.querySelectorAll('#wo-detail-WO-JS-0186 .wo-detail-card')][1]?.innerText || ''`)
    assert(!revAssetCard.includes('海上升压站') && !revAssetCard.includes('健康状态') && revAssetCard.includes('未匹配到可查看的设备档案记录'), `P1-02 FAIL: stale asset card leaked: ${revAssetCard}`)
    await sleep(250)

    assert(cdp.consoleErrors.length === 0, `console.error detected: ${cdp.consoleErrors.join(' | ')}`)
    assert(cdp.pageErrors.length === 0, `pageerror detected: ${cdp.pageErrors.join(' | ')}`)

    console.log(`[${TAG}] PASS ALL R34 BROWSER UX CHECKS (15/15 AppSelect, consoleErr=0, pageErr=0, shots=${shotDir})`)
  } catch (err) {
    if (cdp) {
      try {
        const diag = await cdp.eval(`({ path: location.pathname + location.search, text: (document.body?.innerText || '').slice(0, 300) })`)
        console.error(`[${TAG}] DIAG:`, JSON.stringify(diag), 'consoleErrors:', cdp.consoleErrors, 'pageErrors:', cdp.pageErrors)
      } catch {}
    }
    throw err
  } finally {
    await cdp?.close()
    edge.kill()
    try { fs.rmSync(userDataDir, { recursive: true, force: true }) } catch {}
    await resetDemoViaApi()
  }
}

main().catch((err) => { console.error(err); process.exit(1) })
