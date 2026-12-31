<script setup>
import { ref, computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { X, ArrowRight, FileText } from 'lucide-vue-next'
import { api, useDesk, errorText } from '../store'
import Modal from './Modal.vue'
import { useOrders } from '../useOrders'
import OrderPages from './OrderPages.vue'
const desk = useDesk(),
  route = useRoute()
const emit = defineEmits(['close', 'created'])
const { query, rows, page, count, size, error, pending, retry } = useOrders(
  () => true, route.params.code || '',
)
const code = ref('')
const order = computed(() => rows.value.find((o) => o.code === code.value))
const match = ref(null)
const subject = ref(''),
  body = ref(''),
  sender = ref(''),
  source = ref(''),
  busy = ref(false),
  failure = ref('')
const uid = crypto.randomUUID()
let initialCode = route.params.code || ''
watch([query, page], () => { initialCode = '' })
watch(rows, (list) => {
  code.value = list.find((o) => o.code === initialCode)?.code || ''
  if (list.length) initialCode = ''
})
watch(order, (o) => {
  sender.value = o ? `${o.contact} <${o.email}>` : ''
})
watch([code, subject, body, sender, source], () => { match.value = null })
function sample() {
  if ((subject.value || body.value) && !window.confirm('使用示例覆盖当前主题与正文？')) return
  const o = order.value,
    x = o.items.find((i) => i.qty > 0)
  subject.value = `${o.code} 数量调整申请`
  body.value = `林工，你好！\n\n请帮忙修改 ${o.code} 这张订单。\n${x.name}从 ${x.qty} 盏改为 ${x.qty > 99990 ? x.qty - 8 : x.qty + 8} 盏。\n交货时间不变。\n\n谢谢！\n${o.contact}`
}
function close() {
  if (!busy.value) emit('close')
}
function openOriginal() {
  if (!match.value || !desk.leave()) return
  desk.dirty = false
  emit('created', match.value, true)
}
async function submit(confirmCopy = false) {
  if (match.value && !confirmCopy) return
  if (busy.value || !order.value) return
  busy.value = true
  failure.value = ''
  try {
    const payload = {
      source_id: source.value.trim() || uid,
      order_code: code.value,
      sender: sender.value,
      subject: subject.value,
      body: body.value,
    }
    if (!match.value) {
      const preview = await api.post('/requests/duplicates', payload)
      if (preview.data.id) {
        match.value = preview.data.id
        return
      }
    }
    // 查重不会切换申请。只有真正提交或打开原申请时，才确认是否放弃审核草稿。
    if (!desk.leave()) return
    const { data } = await api.post('/requests', payload)
    desk.dirty = false
    emit('created', data.id, data.duplicate)
  } catch (e) {
    failure.value = errorText(e)
  } finally {
    busy.value = false
  }
}
</script>
<template>
  <Modal @close="close">
    <form @submit.prevent="submit">
      <div class="modal-head">
        <h2>录入来信</h2>
        <button type="button" class="icon" aria-label="关闭" @click="close"><X /></button>
      </div>
      <fieldset class="form-body" :disabled="busy">
        <label>查找订单<input type="search" v-model="query" maxlength="100" placeholder="订单号或客户" /></label>
        <div v-if="error" role="alert">{{ error }} <button type="button" @click="retry">重试</button></div>
        <label
          >关联订单<select required v-model="code" :disabled="pending || !rows.length">
            <option value="" disabled>{{ pending ? '查询中…' : rows.length ? '请选择订单' : '没有符合条件的订单' }}</option>
            <option v-for="o in rows" :key="o.code" :value="o.code">
              {{ o.code }}　{{ o.customer }}　v{{ o.version }}
            </option>
          </select></label
        >
        <OrderPages v-if="!error" v-model="page" :count="count" :size="size" :busy="pending" />
        <label>发件人<input required maxlength="120" v-model.trim="sender" /></label>
        <label
          >邮件主题<input required maxlength="120" v-model="subject" placeholder="输入原始主题"
        /></label>
        <div>
          <div class="split">
            <label for="mail-text">邮件正文</label
            ><button type="button" class="link" :disabled="!order" @click="sample">
              <FileText :size="14" />填入示例
            </button>
          </div>
          <textarea
            id="mail-text"
            v-model="body"
            rows="7"
            maxlength="8000"
            required
            placeholder="粘贴客户来信，保留变更数量、交期等原文"
          ></textarea>
        </div>
        <label
          >来信编号<span class="muted">（选填，用于重复投递核对）</span
          ><input
            v-model="source"
            placeholder="留空自动生成，或填写原邮件 Message-ID"
            maxlength="180"
        /></label>
        <div v-if="match" role="alert" class="duplicate">
          申请 #{{ match }} 的订单、发件人、主题和正文相同。请核对是否重复录入。
          <button type="button" class="link" @click="openOriginal">打开原申请</button>
        </div>
        <p v-if="failure" class="error" role="alert">{{ failure }}</p>
      </fieldset>
      <div class="modal-foot">
        <small>{{
          desk.me.mode === 'offline' ? '本地规则提取 · 不外发' : '正文与商品标识将发送至模型服务'
        }}</small
        ><button type="button" @click="close">取消</button
        ><button v-if="match" type="button" class="primary" :disabled="busy" @click="submit(true)">仍作为新来信提交</button>
        <button v-else class="primary" :disabled="busy || !order">提交提取<ArrowRight /></button>
      </div>
    </form>
  </Modal>
</template>

<style scoped>
fieldset.form-body { border: 0; margin: 0; min-width: 0 }
.duplicate { background: #fff4d6; color: #65450e; padding: 10px; border-radius: 6px }
</style>
