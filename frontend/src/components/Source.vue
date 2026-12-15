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
const pieces = computed(() => {
  const { body, proposal: p } = props.req
  const refs = [...(p?.lines || []), ...(p?.delivery ? [{ ...p.delivery, sku: 'date' }] : [])]
  const points = refs
    .map((x) => ({ ...x, pos: body.indexOf(x.quote) }))
    .filter((x) => x.pos >= 0)
    .sort((a, b) => a.pos - b.pos)
  const out = []
  let cursor = 0
  for (const r of points) {
    if (r.pos < cursor) continue
    if (r.pos > cursor) out.push({ text: body.slice(cursor, r.pos) })
    out.push({ text: r.quote, key: r.sku })
    cursor = r.pos + r.quote.length
  }
  out.push({ text: body.slice(cursor) })
  return out
})
const quoteCount = computed(() => pieces.value.filter((piece) => piece.key).length)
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
            v-if="piece.key"
            class="quote"
            :class="{ highlight: focus === piece.key }"
            :data-quote="piece.key"
            @click="emit('focus', piece.key, true)"
          >
            {{ piece.text }}</button
          ><template v-else>{{ piece.text }}</template></template
        >
      </article>
      <div class="origin">
        <span v-if="quoteCount"><i></i>原文引用 {{ quoteCount }} 处</span>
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
