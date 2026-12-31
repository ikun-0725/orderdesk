import { test, expect } from '@playwright/test'
import { randomUUID } from 'node:crypto'

const btn = (scope, name) => scope.getByRole('button', { name, exact: true })
const badge = (page) => page.locator('.reader-head .badge')
const dialog = (page) => page.getByRole('dialog')
let pageErrors

test.beforeEach(async ({ page }) => {
  pageErrors = []
  page.on('pageerror', (error) => pageErrors.push(error.message))
})
test.afterEach(() => expect(pageErrors).toEqual([]))

async function createMail(request, order, body) {
  const response = await request.post('/api/requests', {
    data: {
      source_id: randomUUID(),
      order_code: order,
      subject: '测试来信 ' + body,
      sender: '演示采购员',
      body,
    },
  })
  expect(response.ok()).toBeTruthy()
  return (await response.json()).id
}
async function approve(page, note = '') {
  await btn(page, '审核通过').click()
  await expect(btn(page, '确认更新订单')).toBeDisabled()
  await dialog(page).getByRole('checkbox').check()
  if (note) {
    await expect(btn(page, '确认更新订单')).toBeDisabled()
    await dialog(page).getByRole('textbox').fill(note)
  }
  await btn(page, '确认更新订单').click()
}

test('核对原文、变更、还原和未提交提醒，笔记本首屏能看到总额', async ({ page }) => {
  await page.goto('/inbox/1?group=pending')
  await expect(badge(page)).toHaveText('待审核')
  await expect(page.locator('.origin')).toContainText('原文引用 3 处')
  await expect(page.locator('.grand')).toContainText('¥67,980')
  await expect(page.locator('.grand')).toBeInViewport({ ratio: 1 })
  await page.locator('[data-quote="LT-042"]').click()
  await expect(page.locator('[data-row="LT-042"]')).toHaveClass(/focused/)
  await btn(page, '24').click()
  await expect(page.locator('[data-quote="PD-116"]')).toHaveClass(/highlight/)
  await page.getByLabel('只看变更').check()
  await expect(page.locator('.rows [data-row]')).toHaveCount(2)
  await btn(page, '编辑').click()
  await page.getByLabel('折光台灯数量').fill('121')
  await expect(page.locator('.grand')).toContainText('¥68,248')
  page.once('dialog', (message) => message.dismiss())
  await btn(page, '下一封').click()
  await expect(page.getByLabel('折光台灯数量')).toHaveValue('121')
  await btn(page, '还原建议').click()
  await expect(page.locator('.grand')).toContainText('¥67,980')
})

test('录入新信，等待后台提取，修改后审批并从台账回看', async ({ page }) => {
  await page.goto('/')
  await btn(page, '录入来信').click()
  await page.getByLabel('关联订单').selectOption('PO-2612-045')
  await btn(page, '填入示例').click()
  await btn(page, '提交提取').click()
  await expect(page.locator('h1')).toContainText('PO-2612-045 数量调整申请')
  await expect(badge(page)).toHaveText('待审核')
  await btn(page, '编辑').click()
  await page.getByLabel('半月壁灯数量').fill('41')
  await btn(page, '完成编辑').click()
  await approve(page)
  await expect(badge(page)).toHaveText('已通过')
  await expect(page.locator('.corrections')).toContainText('半月壁灯 40 → 41')
  await page.getByText('查看订单台账').click()
  await expect(page.locator('h1')).toContainText('v2')
  await expect(page.locator('tbody tr').first()).toContainText('41')
  await page.locator('.ledger-row').filter({ hasText: '数量调整申请' }).click()
  await page.reload()
  await expect(badge(page)).toHaveText('已通过')
  await btn(page, '处理记录').click()
  await expect(page.locator('.events')).toContainText('审核通过')
})

test('模糊来信重新提取后仍需手填数量、核实依据', async ({ page, request }) => {
  const id = await createMail(request, 'PO-2612-047', '半月壁灯可能还需要增加一些，待确认。')
  await page.goto('/inbox/' + id)
  await expect(badge(page)).toHaveText('待核实')
  await expect(btn(page, '审核通过')).toBeDisabled()
  await btn(page, '重新提取').click()
  await btn(dialog(page), '重新提取').click()
  await expect
    .poll(async () => (await (await request.get('/api/requests/' + id)).json()).attempt)
    .toBe(2)
  await expect(badge(page)).toHaveText('待核实')
  await btn(page, '编辑').click()
  await page.getByLabel('半月壁灯数量').fill('134')
  await approve(page, '模拟客户电话确认 134 盏')
  await expect(page.locator('.decision-note')).toContainText('模拟客户电话确认 134 盏')
})

test('驳回需要原因，保留原订单和申请记录', async ({ page, request }) => {
  const id = await createMail(request, 'PO-2612-044', '请修改材质。')
  await page.goto('/inbox/' + id)
  await btn(page, '驳回').click()
  await expect(btn(page, '确认驳回')).toBeDisabled()
  await page.getByLabel('驳回原因').fill('规格变更另行处理')
  await btn(page, '确认驳回').click()
  await expect(badge(page)).toHaveText('已驳回')
  await expect(page.locator('.decision-note')).toContainText('规格变更另行处理')
  const order = (await (await request.get('/api/orders/PO-2612-044')).json()).order
  expect(order.version).toBe(1)
})

test('另一审批抢先提交，旧页面收到 409，核对最新版本后保留前一次改动', async ({
  page,
  request,
}) => {
  const id = await createMail(request, 'PO-2612-046', '折光台灯改为 45 盏。')
  await page.goto('/inbox/' + id)
  await expect(badge(page)).toHaveText('待审核')
  const first = (await (await request.get('/api/requests/3')).json()).base
  const result = await request.post('/api/requests/3/decision', {
    data: {
      action: 'approve',
      attempt: 1,
      version: 1,
      acknowledge: true,
      due: first.due,
      quantities: { 'LT-042': 40, 'WL-008': 0, 'LT-071': 65 },
    },
  })
  expect(result.ok()).toBeTruthy()
  await approve(page)
  await expect(dialog(page).getByRole('alert')).toContainText('订单已被其他申请修改')
  await btn(page, '重新加载').click()
  await expect(badge(page)).toHaveText('版本冲突')
  await btn(page, '重新核对').click()
  await expect(dialog(page)).toContainText('26 → 0')
  await btn(page, '更新基准').click()
  await expect(badge(page)).toHaveText('待核实')
  await approve(page, '核对新基准后仅改台灯')
  await expect(badge(page)).toHaveText('已通过')
  const order = (await (await request.get('/api/orders/PO-2612-046')).json()).order
  expect(order.version).toBe(3)
  expect(order.items.map((x) => x.qty)).toEqual([45, 0, 65])
})

test('切换只读角色，隐藏所有写入口，允许搜索和查看历史', async ({ page }) => {
  await page.goto('/inbox/1')
  await btn(page, '当前账号').click()
  await btn(page, '周文 · 只读').click()
  await expect(page.getByText('只读视图')).toBeVisible()
  for (const text of ['编辑', '审核通过', '驳回', '录入来信'])
    await expect(btn(page, text)).toHaveCount(0)
  await page.getByLabel('搜索来信').fill('栖木')
  await expect(page.locator('.letter')).toHaveCount(1)
  await btn(page, '处理记录').click()
  await expect(page.locator('.events')).toContainText('录入来信')
})

test('手机端从列表核对、编辑、打开确认框、还原、返回和查看台账', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto('/')
  await page.locator('.letter').filter({ hasText: '栖木空间设计' }).click()
  await expect(page.locator('h1')).toContainText('春熙路')
  await page.locator('[data-quote="LT-042"]').click()
  await btn(page, '编辑').click()
  await page.getByLabel('折光台灯数量').fill('115')
  await btn(page, '审核通过').click()
  await expect(dialog(page)).toContainText('80 → 115')
  await btn(dialog(page), '取消').click()
  await btn(page, '还原建议').click()
  await btn(page, '返回来信').click()
  await expect(page.locator('.letter').first()).toBeVisible()
  await page.getByRole('link', { name: '订单台账' }).click()
  await page.getByRole('link', { name: 'PO-2612-048' }).click()
  await expect(page.locator('h1')).toContainText('栖木空间设计')
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})

test('手工改到两倍必须写依据，调回阈值下方解除限制', async ({ page, request }) => {
  const id = await createMail(request, 'PO-2612-043', '折光台灯改为20盏。')
  await page.goto('/inbox/' + id)
  await expect(badge(page)).toHaveText('待审核')
  await btn(page, '编辑').click()
  const qty = page.getByLabel('折光台灯数量')
  const confirm = btn(dialog(page), '确认更新订单')
  await page.setViewportSize({ width: 390, height: 844 })
  await qty.fill('32')
  await btn(page, '审核通过').click()
  await expect(dialog(page).getByRole('status')).toContainText('折光台灯从 16 调至 32')
  await dialog(page).getByRole('checkbox').check()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
  await dialog(page).getByRole('textbox').fill('   ')
  await expect(confirm).toBeDisabled()
  await btn(dialog(page), '取消').click()
  await qty.fill('31')
  await btn(page, '审核通过').click()
  await dialog(page).getByRole('checkbox').check()
  await expect(confirm).toBeEnabled()
  await btn(dialog(page), '取消').click()
  await qty.fill('33')
  await approve(page, '已确认门店追加需求')
  await expect(badge(page)).toHaveText('已通过')
  await page.reload()
  await expect(page.locator('.decision-note')).toContainText('已确认门店追加需求')
  const detail = await (await request.get('/api/requests/' + id)).json()
  expect(detail.order.version).toBe(2)
  expect(detail.order.items.find((x) => x.sku === 'LT-042').qty).toBe(33)
  const approvals = detail.events.filter((ev) => ev.action === 'approved')
  expect(approvals).toHaveLength(1)
  expect(approvals[0].payload.command.note).toBe('已确认门店追加需求')
})

test('部分取消不能清零，重新提取和还原建议都保留原数量', async ({ page, request }) => {
  const id = await createMail(request, 'PO-2612-048', '请取消折光台灯。只取消其中10盏。')
  const detail = async () => (await request.get('/api/requests/' + id)).json()
  await page.goto('/inbox/' + id)
  await expect(badge(page)).toHaveText('待核实')
  const row = page.locator('[data-row="LT-042"] .after')
  await expect(row).toHaveText('80')
  await expect(btn(page, '审核通过')).toBeDisabled()
  await btn(page, '重新提取').click()
  await btn(dialog(page), '重新提取').click()
  await expect.poll(async () => (await detail()).attempt).toBe(2)
  await expect(badge(page)).toHaveText('待核实')
  await expect(row).toHaveText('80')
  await btn(page, '编辑').click()
  await page.getByLabel('折光台灯数量').fill('70')
  await btn(page, '还原建议').click()
  await expect(row).toHaveText('80')
  const result = await detail()
  expect(result.proposal.lines).toEqual([])
  expect(result.order).toEqual(result.base)
  expect(result.decision).toBeNull()
})

test('同一句的两项变更分别高亮对应商品和数量', async ({ page, request }) => {
  const id = await createMail(request, 'PO-2612-048', '折光台灯改为108盏，浮岛吊灯改为26盏。')
  await page.goto('/inbox/' + id)
  await expect(badge(page)).toHaveText('待审核')
  for (const [sku, quote, qty] of [
    ['LT-042', '折光台灯改为108盏', '108'],
    ['PD-116', '浮岛吊灯改为26盏', '26'],
  ]) {
    const source = page.locator('[data-quote="' + sku + '"]')
    await expect(source).toHaveText(quote)
    await source.click()
    const product = page.locator('[data-row="' + sku + '"]')
    await expect(product).toHaveClass(/focused/)
    await expect(product.locator('.after')).toHaveText(qty)
  }
})

test('后文更正数量后，编辑和还原都使用原订单数量', async ({ page, request }) => {
  const id = await createMail(request, 'PO-2612-048', '折光台灯改为120盏。实际改为90盏。')
  await page.goto('/inbox/' + id)
  await expect(badge(page)).toHaveText('待核实')
  const row = page.locator('[data-row="LT-042"] .after')
  await expect(row).toHaveText('80')
  await btn(page, '编辑').click()
  await page.getByLabel('折光台灯数量').fill('90')
  await btn(page, '还原建议').click()
  await expect(row).toHaveText('80')
  const result = await (await request.get('/api/requests/' + id)).json()
  expect(result.proposal.raw.lines[0].qty).toBe(120)
  expect(result.proposal.lines).toEqual([])
  expect(result.order).toEqual(result.base)
  expect(result.decision).toBeNull()
})

test('仅撤回交期时保留已核实的台灯建议', async ({ page, request }) => {
  const due = new Date(Date.now() + 30 * 86400000).toISOString().slice(0, 10)
  const body = '折光台灯改为120盏。交期改为' + due + '。取消交期调整。'
  const id = await createMail(request, 'PO-2612-048', body)
  await page.goto('/inbox/' + id)
  await expect(badge(page)).toHaveText('待核实')
  const result = await (await request.get('/api/requests/' + id)).json()
  expect(result.proposal.raw.delivery.due).toBe(due)
  expect(result.proposal.delivery).toBeNull()
  expect(result.order).toEqual(result.base)
  await btn(page, '编辑').click()
  await expect(page.getByLabel('折光台灯数量')).toHaveValue('120')
  await expect(page.getByLabel('交付日期')).toHaveValue(result.base.due)
})

test('整单取消按数量判断，保留一件零单价商品仍可审核', async ({ page, request }) => {
  const path = '/api/requests/1'
  const before = await (await request.get(path)).json()
  expect(before.state).toBe('review')
  await page.route('**/api/requests/1', async (route) => {
    const response = await route.fetch()
    const detail = await response.json()
    const lamp = detail.base.items.find((x) => x.sku === 'LT-042')
    lamp.price = 0
    await route.fulfill({ response, json: detail })
  })
  await page.goto('/inbox/1')
  await expect(badge(page)).toHaveText('待审核')
  await btn(page, '编辑').click()
  for (const name of ['折光台灯', '浮岛吊灯', '半月壁灯', '林间落地灯']) {
    await page.getByLabel(name + '数量').fill('0')
  }
  const warning = page.getByText('不能取消整单，请保留至少一项商品', { exact: true })
  await expect(warning).toBeVisible()
  await expect(btn(page, '审核通过')).toBeDisabled()
  await page.getByLabel('折光台灯数量').fill('1')
  await expect(page.locator('.grand')).toContainText('¥0')
  await expect(warning).toHaveCount(0)
  await expect(btn(page, '审核通过')).toBeEnabled()
  await btn(page, '还原建议').click()
  const after = await (await request.get(path)).json()
  expect(after.order).toEqual(before.order)
  expect(after.decision).toBeNull()
})

test('数量和交期共用原文时支持双向定位，正文只显示一次', async ({ page, request }) => {
  const due = new Date(Date.now() + 45 * 86400000).toISOString().slice(0, 10)
  const body = '折光台灯改为120盏，交期改为' + due + '。'
  const id = await createMail(request, 'PO-2612-048', body)
  await page.goto('/inbox/' + id)
  await expect(badge(page)).toHaveText('待审核')
  await expect(page.locator('.body-copy')).toHaveText(body)
  await expect(page.locator('.origin')).toContainText('原文引用 1 处 · 对应 2 项')
  const quote = page.locator('[data-quote~="LT-042"][data-quote~="date"]')
  const dateRow = page.locator('[data-row="date"]')
  await btn(page, '处理记录').click()
  await dateRow.locator('button').click()
  await expect(quote).toHaveClass(/highlight/)
  await quote.click()
  await expect(page.locator('[data-row="LT-042"]')).toHaveClass(/focused/)
  await quote.click()
  await expect(dateRow).toHaveClass(/focused/)
  await btn(page, '120').click()
  await expect(quote).toHaveClass(/highlight/)
})

test('部分重叠的引文只高亮所选字段的范围', async ({ page }) => {
  const first = '折光台灯改为120盏'
  const last = '交期改为2028-02-25'
  await page.route('**/api/requests/1', async (route) => {
    const response = await route.fetch()
    const detail = await response.json()
    detail.body = first + '，' + last + '。'
    detail.proposal.lines = [{ sku: 'LT-042', qty: 120, quote: first + '，交期' }]
    detail.proposal.delivery = { due: '2028-02-25', quote: last }
    await route.fulfill({ response, json: detail })
  })
  await page.goto('/inbox/1')
  const highlighted = page.locator('.body-copy .highlight')
  await expect(page.locator('.body-copy')).toHaveText(first + '，' + last + '。')
  await page.locator('[data-row="date"] button').click()
  await expect(highlighted).toHaveText(['交期', '改为2028-02-25'])
  await btn(page, '120').click()
  await expect(highlighted).toHaveText([first + '，', '交期'])
})

test('台账及录入按页查询，搜索后不自动换单', async ({ page }) => {
  const calls = []
  page.on('request', (r) => {
    const url = new URL(r.url())
    if (url.pathname === '/api/orders') calls.push(url.searchParams)
  })
  await page.goto('/inbox/1')
  await expect(badge(page)).toBeVisible()
  expect(calls).toHaveLength(0)
  await page.getByRole('link', { name: '订单台账' }).click()
  const query = page.getByPlaceholder('搜索订单号或客户')
  await expect(page.locator('tbody tr')).toHaveCount(8)
  await query.fill('南桥')
  await expect(page.locator('tbody tr')).toHaveCount(1)
  await expect(page.locator('tbody')).toContainText('PO-2612-043')
  await page.getByRole('link', { name: 'PO-2612-043' }).click()
  await btn(page, '录入来信').click()
  await expect(page.getByLabel('关联订单')).toHaveValue('PO-2612-043')
  await page.getByLabel('查找订单').fill('栖木')
  await expect(page.getByLabel('关联订单')).toContainText('PO-2612-048')
  await expect(page.getByLabel('关联订单')).toHaveValue('')
  await expect(btn(page, '提交提取')).toBeDisabled()
  expect(calls.every((p) => p.get('page') === '1' && p.get('page_size') === '20')).toBeTruthy()
  expect(calls.at(-1).get('q')).toBe('栖木')
})

test('翻到订单末页后搜索回到第一页，录入翻页需明确选单', async ({ page }) => {
  await page.route('**/api/orders?*', async (route) => {
    const url = new URL(route.request().url())
    const response = await route.fetch()
    if (url.searchParams.get('q')) return route.fulfill({ response })
    const rows = await response.json()
    const data = url.searchParams.get('page') === '2'
      ? [{ code: 'PO-LAST', customer: '末页客户', version: 1, items: [] }]
      : rows
    await route.fulfill({ response, headers: { ...response.headers(), 'x-total-count': '21' }, json: data })
  })
  await page.goto('/orders')
  await btn(page, '下一页订单').click()
  await expect(page.locator('tbody')).toContainText('末页客户')
  await page.getByPlaceholder('搜索订单号或客户').fill('栖木')
  await expect(page.locator('tbody')).toContainText('PO-2612-048')
  await expect(btn(page, '下一页订单')).toHaveCount(0)
  await btn(page, '录入来信').click()
  await btn(dialog(page), '下一页订单').click()
  await expect(page.getByLabel('关联订单')).toContainText('PO-LAST')
  await expect(page.getByLabel('关联订单')).toHaveValue('')
  await expect(btn(page, '提交提取')).toBeDisabled()
})

test('首次查单失败后可重试，恢复时不擅自关联第一单', async ({ page }) => {
  await page.goto('/inbox')
  await page.route('**/api/orders?*', (route) => route.fulfill({
    status: 503, json: { detail: '订单查询暂不可用' },
  }), { times: 1 })
  await btn(page, '录入来信').click()
  await expect(dialog(page).getByRole('alert')).toContainText('订单查询暂不可用')
  await expect(btn(page, '提交提取')).toBeDisabled()
  await btn(dialog(page), '重试').click()
  const select = page.getByLabel('关联订单')
  await expect(select).toContainText('PO-2612-048')
  await expect(select).toHaveValue('')
  await expect(btn(page, '填入示例')).toBeDisabled()
  await select.selectOption('PO-2612-048')
  await expect(btn(page, '填入示例')).toBeEnabled()
})

test('重复录入先核对原申请，编辑后重新查重，也能明确新建', async ({ page }) => {
  await page.goto('/')
  const create = async () => {
    await btn(page, '录入来信').click()
    await page.getByLabel('关联订单').selectOption('PO-2612-041')
    await btn(page, '填入示例').click()
    await btn(page, '提交提取').click()
  }
  await create()
  await expect(badge(page)).toHaveText('待审核')
  await expect(page.locator('h1')).toContainText('PO-2612-041')
  const original = page.url()
  await create()
  await expect(dialog(page).getByRole('alert')).toContainText('是否重复录入')
  await btn(page, '打开原申请').click()
  await expect(dialog(page)).toHaveCount(0)
  await expect(page).toHaveURL(original)
  await create()
  await expect(btn(page, '仍作为新来信提交')).toBeVisible()
  const subject = page.getByLabel('邮件主题')
  const title = await subject.inputValue()
  await subject.fill('另一封')
  await expect(btn(page, '仍作为新来信提交')).toHaveCount(0)
  await subject.fill(title)
  await btn(page, '提交提取').click()
  await btn(page, '仍作为新来信提交').click()
  await expect(page).not.toHaveURL(original)
  await expect(badge(page)).toHaveText('待审核')
})

test('查重失败保留表单，不绕过预览直接写入', async ({ page }) => {
  let writes = 0
  page.on('request', (r) => {
    if (r.method() === 'POST' && new URL(r.url()).pathname === '/api/requests') writes++
  })
  await page.goto('/inbox')
  await page.route('**/api/requests/duplicates', (route) => route.fulfill({
    status: 503, json: { detail: '查重稍后重试' },
  }))
  await btn(page, '录入来信').click()
  await page.getByLabel('关联订单').selectOption('PO-2612-048')
  await btn(page, '填入示例').click()
  const body = page.locator('#mail-text')
  const draft = await body.inputValue()
  await btn(page, '提交提取').click()
  await expect(dialog(page).getByRole('alert')).toContainText('查重稍后重试')
  await expect(body).toHaveValue(draft)
  await expect(btn(page, '提交提取')).toBeEnabled()
  expect(writes).toBe(0)
})
