import axios from 'axios'
import { defineStore } from 'pinia'

export const api = axios.create({ baseURL: '/api', timeout: 12000 })
api.interceptors.request.use((config) => {
  config.headers['X-Demo-Role'] = sessionStorage.getItem('role') || 'reviewer'
  return config
})
export const errorText = (e) => e.response?.data?.detail || '服务暂时不可用，请稍后重试'
export const states = {
  review: '待审核',
  manual: '待核实',
  approved: '已通过',
  rejected: '已驳回',
  running: '提取中',
  queued: '排队中',
}
export const active = (s) => ['review', 'manual'].includes(s)
export const working = (s) => ['queued', 'running'].includes(s)
export const money = (cents) =>
  '¥' +
  (cents / 100).toLocaleString('zh-CN', {
    minimumFractionDigits: cents % 100 ? 2 : 0,
    maximumFractionDigits: 2,
  })
export const total = (items) => items.reduce((n, x) => n + x.price * x.qty, 0)
export const time = (stamp, full = false) => {
  const t = new Date(stamp)
  const format = (date) => date.toLocaleString('sv-SE', { timeZone: 'Asia/Shanghai' })
  const str = format(t)
  return full
    ? str.slice(0, 16)
    : str.slice(0, 10) === format(new Date()).slice(0, 10)
      ? str.slice(11, 16)
      : str.slice(5, 10)
}
export const day = (iso) => iso?.replaceAll('-', '.')
export const qtyMap = (items) => Object.fromEntries(items.map((x) => [x.sku, x.qty]))
export function suggestions(req) {
  const quantities = qtyMap(req.base.items)
  const after = req.decision?.after
  if (after) return { quantities: qtyMap(after.items), due: after.due }
  for (const line of req.proposal?.lines || []) quantities[line.sku] = line.qty
  return { quantities, due: req.proposal?.delivery?.due || req.base.due }
}

let noticeTimer
export const useDesk = defineStore('desk', {
  state: () => ({
    me: null,
    orders: [],
    list: [],
    counts: {},
    filter: 'pending',
    query: '',
    page: 1,
    toast: '',
    loading: false,
    failed: '',
    revision: 0,
    serial: 0,
    modal: '',
    dirty: false,
  }),
  getters: {
    canEdit: (s) => s.me?.role === 'reviewer',
    pending: (s) => (s.counts.review || 0) + (s.counts.manual || 0),
    processing: (s) => (s.counts.running || 0) + (s.counts.queued || 0),
    done: (s) => (s.counts.approved || 0) + (s.counts.rejected || 0),
  },
  actions: {
    notify(text) {
      this.toast = text
      clearTimeout(noticeTimer)
      noticeTimer = setTimeout(() => (this.toast = ''), 3500)
    },
    async reloadOrders() {
      this.orders = (await api.get('/orders')).data
    },
    async refresh(quiet = false) {
      const seq = ++this.serial
      if (!quiet) this.loading = true
      try {
        const { data } = await api.get('/requests', {
          params: { q: this.query, group: this.filter, page: this.page },
        })
        // 搜索或筛选快速变化时，不采用较早请求的响应。
        if (seq !== this.serial) return false
        this.list = data.items
        this.counts = data.counts
        this.failed = ''
        return true
      } catch (e) {
        if (seq === this.serial) this.failed = errorText(e)
        return false
      } finally {
        if (seq === this.serial) this.loading = false
      }
    },
    async init() {
      try {
        const { data } = await api.get('/me')
        await this.reloadOrders()
        this.me = data
        this.failed = ''
      } catch (e) {
        this.failed = errorText(e)
      }
    },
    leave() {
      return !this.dirty || window.confirm('当前修改还没有提交，放弃本次编辑？')
    },
  },
})
