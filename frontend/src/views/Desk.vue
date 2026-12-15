<script setup>
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter, onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { Search, RefreshCw, ChevronLeft, ChevronRight, Inbox, CircleAlert } from 'lucide-vue-next'
import { api, useDesk, states, time, working, errorText } from '../store'
import Review from '../components/Review.vue'
const route = useRoute(),
  router = useRouter(),
  desk = useDesk()
const snapshot = ref(0),
  req = ref(null),
  problem = ref(''),
  narrow = ref(matchMedia('(max-width: 860px)').matches)
const query = ref(desk.query),
  loading = ref(false)
const filters = computed(() => [
  ['pending', '待处理', desk.pending],
  ['working', '提取中', desk.processing],
  ['closed', '已处理', desk.done],
  ['all', '全部', desk.done + desk.pending + desk.processing],
])
const count = computed(() => filters.value.find((x) => x[0] === desk.filter)?.[2] || 0)
const currentIndex = computed(() => desk.list.findIndex((x) => x.id === req.value?.id))
let timer,
  searchTimer,
  serial = 0
async function open(id) {
  const seq = ++serial
  problem.value = ''
  if (!id) {
    req.value = null
    loading.value = false
    return
  }
  if (req.value?.id !== Number(id)) req.value = null
  loading.value = true
  try {
    const { data } = await api.get('/requests/' + id)
    // 只更新最近一次打开的申请，防止旧详情覆盖当前页面。
    if (seq === serial) {
      req.value = data
      snapshot.value++
    }
  } catch (e) {
    if (seq === serial) problem.value = errorText(e)
  } finally {
    if (seq === serial) loading.value = false
  }
}
function pick(id, replace = false) {
  return router[replace ? 'replace' : 'push']({
    name: 'inbox',
    params: { id: id || '' },
    query: { group: desk.filter },
  })
}
async function loadList(selectFirst = false) {
  if (!(await desk.refresh()) || route.name !== 'inbox') return
  if (selectFirst || !route.params.id) {
    const id = narrow.value ? null : desk.list[0]?.id
    const same = Number(route.params.id || 0) === Number(id || 0)
    if (!same || route.query.group !== desk.filter) await pick(id, true)
    if (same && selectFirst) await open(id)
  }
}
async function group(key) {
  if (!desk.leave()) return
  clearTimeout(searchTimer)
  desk.query = query.value.trim()
  desk.dirty = false
  desk.filter = key
  desk.page = 1
  await loadList(true)
}
function search() {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(async () => {
    if (!desk.leave()) {
      query.value = desk.query
      return
    }
    desk.dirty = false
    desk.query = query.value.trim()
    desk.page = 1
    await loadList(true)
  }, 300)
}
async function refresh() {
  if (!desk.leave()) return
  desk.dirty = false
  await Promise.all([loadList(), open(route.params.id), desk.reloadOrders().catch(() => {})])
}
async function processed() {
  await Promise.all([
    open(route.params.id),
    desk.refresh(),
    desk.reloadOrders().catch(() => desk.notify('订单列表暂时无法刷新')),
  ])
  if (!desk.list.length && desk.page > 1) {
    desk.page--
    await desk.refresh()
  }
}
async function poll() {
  if (
    document.hidden ||
    desk.loading ||
    desk.dirty ||
    desk.modal ||
    (!desk.processing && !working(req.value?.state))
  )
    return
  if (!(await desk.refresh(true))) return
  if (working(req.value?.state) && route.params.id) await open(route.params.id)
}
function paginate(n) {
  if (desk.leave()) {
    desk.dirty = false
    desk.page += n
    loadList(true)
  }
}
function resize() {
  const wasNarrow = narrow.value
  narrow.value = window.innerWidth <= 860
  if (wasNarrow && !narrow.value && !route.params.id) loadList()
}
function guard() {
  if (!desk.leave()) return false
  desk.dirty = false
}
onBeforeRouteLeave(guard)
onBeforeRouteUpdate((to, from) => {
  if (to.params.id !== from.params.id || to.query.group !== from.query.group) return guard()
})
watch(
  () => route.query.group,
  (key) => {
    if (route.name !== 'inbox' || !filters.value.some((x) => x[0] === key) || key === desk.filter)
      return
    desk.filter = key
    desk.page = 1
    desk.refresh()
  },
)
watch(
  () => route.params.id,
  (id) => {
    if (route.name === 'inbox') {
      open(id)
      if (!id && !narrow.value) loadList()
    }
  },
)
watch(
  () => desk.revision,
  () => {
    query.value = desk.query
    processed()
  },
)
onMounted(() => {
  if (filters.value.some((x) => x[0] === route.query.group)) {
    desk.filter = route.query.group
    desk.page = 1
    desk.query = ''
    query.value = ''
  }
  loadList()
  if (route.params.id) open(route.params.id)
  timer = setInterval(poll, 1800)
  window.addEventListener('resize', resize)
})
onUnmounted(() => {
  clearInterval(timer)
  clearTimeout(searchTimer)
  serial++
  window.removeEventListener('resize', resize)
})
</script>
<template>
  <main class="desk" :class="{ 'show-reader': route.params.id }">
    <aside class="inbox">
      <div class="inbox-tools">
        <div class="split">
          <h2>
            变更来信 <span class="count">{{ count }}</span>
          </h2>
          <button class="icon" title="刷新来信" aria-label="刷新来信" @click="refresh">
            <RefreshCw :size="16" :class="{ spin: desk.loading }" />
          </button>
        </div>
        <div class="search">
          <Search :size="16" /><input
            type="search"
            aria-label="搜索来信"
            placeholder="搜索订单号、客户或主题"
            v-model="query"
            @input="search"
            maxlength="100"
          />
        </div>
        <div class="filters">
          <button
            v-for="[key, name, n] in filters"
            :key="key"
            :class="{ chosen: desk.filter === key }"
            @click="group(key)"
          >
            {{ name }}<i v-if="key === 'working' && n" class="dot"></i>
          </button>
        </div>
      </div>
      <div class="mail-list" :key="desk.page + '-' + desk.filter">
        <button
          v-for="item in desk.list"
          :key="item.id"
          class="letter"
          :class="{ selected: item.id === req?.id }"
          @click="pick(item.id)"
        >
          <div class="split">
            <strong>{{ item.customer }}</strong
            ><time>{{ time(item.created) }}</time>
          </div>
          <p>{{ item.subject }}</p>
          <div class="split">
            <span class="mono">{{ item.order_code }}</span
            ><span class="status" :class="item.stale ? 'manual' : item.state">{{
              item.stale ? '版本冲突' : states[item.state]
            }}</span>
          </div>
        </button>
        <div v-if="desk.failed" class="empty">
          <CircleAlert />{{ desk.failed }}<button @click="refresh">重试</button>
        </div>
        <div v-else-if="!desk.list.length" class="empty">
          <Inbox />{{ desk.loading ? '正在加载' : '没有符合条件的来信'
          }}<button
            v-if="!desk.loading && desk.filter !== 'all'"
            class="link"
            @click="group('all')"
          >
            查看全部
          </button>
        </div>
      </div>
      <div v-if="count > 30 || desk.page > 1" class="pages">
        <button class="icon" @click="paginate(-1)" aria-label="上一页" :disabled="desk.page === 1">
          <ChevronLeft /></button
        >{{ desk.page }} / {{ Math.ceil(count / 30)
        }}<button
          class="icon"
          @click="paginate(1)"
          aria-label="下一页"
          :disabled="desk.page * 30 >= count"
        >
          <ChevronRight />
        </button>
      </div>
    </aside>
    <section class="workspace">
      <button class="plain back" @click="pick(null)"><ChevronLeft />返回来信</button>
      <div class="empty" v-if="problem">
        <CircleAlert />{{ problem }}<button @click="refresh">重新加载</button>
      </div>
      <Review
        v-else-if="req"
        :key="snapshot"
        :req="req"
        @processed="processed"
        @reload="refresh"
        @next="pick(desk.list[currentIndex + 1]?.id || desk.list[0]?.id)"
        :has-next="desk.list.some((r) => r.id !== req.id)"
      />
      <div class="empty" v-else><Inbox />{{ loading ? '载入申请中…' : '请选择一封变更来信' }}</div>
    </section>
  </main>
</template>
