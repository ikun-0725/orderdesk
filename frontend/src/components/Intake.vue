<script setup>
import { ref, computed, watch } from 'vue'
import { useRoute } from 'vue-router'
import { X, ArrowRight, FileText } from 'lucide-vue-next'
import { api, useDesk, errorText } from '../store'
import Modal from './Modal.vue'
const desk = useDesk(),
  route = useRoute()
const emit = defineEmits(['close', 'created'])
const code = ref(
  desk.orders.find((o) => o.code === route.params.code)?.code || desk.orders[0]?.code,
)
const order = computed(() => desk.orders.find((x) => x.code === code.value))
const subject = ref(''),
  body = ref(''),
  sender = ref(''),
  source = ref(''),
  busy = ref(false),
  failure = ref('')
const uid = crypto.randomUUID()
watch(
  code,
  () => {
    const o = order.value
    if (o) sender.value = `${o.contact} <${o.email}>`
  },
  { immediate: true },
)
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
async function submit() {
  if (busy.value || !desk.leave()) return
  busy.value = true
  failure.value = ''
  try {
    const { data } = await api.post('/requests', {
      source_id: source.value.trim() || uid,
      order_code: code.value,
      sender: sender.value,
      subject: subject.value,
      body: body.value,
    })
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
      <div class="form-body">
        <label
          >关联订单<select required v-model="code">
            <option v-for="o in desk.orders" :key="o.code" :value="o.code">
              {{ o.code }}　{{ o.customer }}　v{{ o.version }}
            </option>
          </select></label
        >
        <label>发件人<input required maxlength="120" v-model.trim="sender" /></label>
        <label
          >邮件主题<input required maxlength="120" v-model="subject" placeholder="输入原始主题"
        /></label>
        <div>
          <div class="split">
            <label for="mail-text">邮件正文</label
            ><button type="button" class="link" @click="sample">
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
        <p v-if="failure" class="error" role="alert">{{ failure }}</p>
      </div>
      <div class="modal-foot">
        <small>{{
          desk.me.mode === 'offline' ? '本地规则提取 · 不外发' : '正文与商品标识将发送至模型服务'
        }}</small
        ><button type="button" @click="close">取消</button
        ><button class="primary" :disabled="busy">提交提取<ArrowRight /></button>
      </div>
    </form>
  </Modal>
</template>
