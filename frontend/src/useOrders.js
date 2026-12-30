import { ref, watch } from 'vue'
import { api, errorText } from './store'

export function useOrders(enabled, initial = '') {
  const query = ref(initial)
  const page = ref(1)
  const rows = ref([])
  const pending = ref(false)
  const error = ref('')
  const count = ref(0)
  const size = 20
  const revision = ref(0)
  const retry = () => revision.value++
  watch(query, () => { page.value = 1 })
  watch([enabled, query, page, revision], ([active, q, index], previous, onCleanup) => {
    if (!active) return
    const controller = new AbortController()
    const { signal } = controller
    pending.value = true
    error.value = ''
    count.value = 0
    rows.value = []
    const timer = setTimeout(async () => {
      try {
        const result = await api.get('/orders', { params: { q, page: index, page_size: size }, signal })
        if (signal.aborted) return
        rows.value = result.data
        count.value = Number(result.headers['x-total-count'])
      } catch (e) {
        if (!signal.aborted) error.value = errorText(e)
      } finally {
        if (!signal.aborted) pending.value = false
      }
    }, previous.length && previous[1] !== q ? 250 : 0)
    onCleanup(() => {
      clearTimeout(timer)
      controller.abort()
    })
  }, { immediate: true })
  return { query, page, rows, pending, error, count, size, retry }
}
