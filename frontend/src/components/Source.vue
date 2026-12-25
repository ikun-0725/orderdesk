<script setup>
import { computed } from 'vue'
import { Mail, History } from 'lucide-vue-next'
import { time } from '../store'
const props = defineProps({ req: Object, focus: String, timeline: Boolean })
const emit = defineEmits(['focus', 'toggle'])
const labels = {
  created: '录入来信',
  running: '开始提取',
  manual: '转人工核实',
  review: '生成建议',
  approved: '审核通过',
  rejected: '驳回申请',
  expired: '租约过期',
  retry: '重新提取',
  rebase: '更新基准',
}
const citations = computed(() => {
  const { body, proposal } = props.req
  const refs = [...(proposal?.lines || [])]
  if (proposal?.delivery) refs.push({ ...proposal.delivery, sku: 'date' })
  return refs.flatMap(({ sku, quote }) => {
    const start = quote ? body.indexOf(quote) : -1
    return start < 0 ? [] : [{ key: sku, start, end: start + quote.length }]
  })
})
const pieces = computed(() => {
  const { body } = props.req
  // 在引文起止位置切开，重叠的文字只渲染一次，保留对应的所有字段。
  const cuts = new Set([0, body.length])
  for (const { start, end } of citations.value) {
    cuts.add(start)
    cuts.add(end)
  }
  const points = [...cuts].sort((a, b) => a - b)
  return points.slice(1).map((end, i) => {
    const start = points[i]
    const keys = citations.value.filter((r) => r.start <= start && r.end >= end).map((r) => r.key)
    return { text: body.slice(start, end), keys }
  })
})
const quoteCount = computed(() => new Set(citations.value.map((r) => r.start + ':' + r.end)).size)
function nextKey(keys) {
  return keys[(keys.indexOf(props.focus) + 1) % keys.length]
}
function targetLabel(keys) {
  const key = nextKey(keys)
  return '定位到' + (key === 'date' ? '交付日期' : key) + (keys.length > 1 ? '，再次点击切换字段' : '')
}
</script>
<template>
  <section class="source">
    <div class="tabline">
      <button :class="{ chosen: !timeline }" @click="emit('toggle', false)"><Mail />来信原文</button
      ><button :class="{ chosen: timeline }" @click="emit('toggle', true)">
        <History />处理记录
      </button>
    </div>
    <div class="source-scroll" v-if="!timeline">
      <div class="sender">
        <span class="stamp">{{ req.sender.trim()[0] }}</span>
        <div>
          <strong>{{ req.sender.split('<')[0] }}</strong
          ><small>{{
            req.sender.includes('<') ? req.sender.split('<')[1].replace('>', '') : req.customer
          }}</small>
        </div>
      </div>
      <div class="source-time">{{ time(req.created, true) }}　发给　采购组</div>
      <article class="body-copy">
        <template v-for="(piece, i) in pieces" :key="i"
          ><button
            v-if="piece.keys.length"
            class="quote"
            :class="{ highlight: piece.keys.includes(focus) }"
            :data-quote="piece.keys.join(' ')"
            :title="targetLabel(piece.keys)"
            @click="emit('focus', nextKey(piece.keys), true)"
          >
            {{ piece.text }}</button
          ><template v-else>{{ piece.text }}</template></template
        >
      </article>
      <div class="origin">
        <span v-if="quoteCount"><i></i>原文引用 {{ quoteCount }} 处<template v-if="citations.length > quoteCount"> · 对应 {{ citations.length }} 项</template></span>
        <small>{{ req.proposal?.engine || (['queued', 'running'].includes(req.state) ? '等待提取结果' : '未采用自动建议') }}</small>
      </div>
    </div>
    <div class="source-scroll" v-else>
      <ol class="events">
        <li v-for="e in req.events.slice().reverse()" :key="e.id">
          <strong>{{ labels[e.action] || e.action }}</strong
          ><small>{{ time(e.at, true) }} · {{ e.actor }}</small>
          <p>{{ e.detail }}</p>
          <details v-if="e.payload">
            <summary>查看当时数据</summary>
            <pre>{{ JSON.stringify(e.payload, null, 2) }}</pre>
          </details>
        </li>
      </ol>
      <small class="muted">来信编号　{{ req.source_id }}</small>
    </div>
  </section>
</template>
