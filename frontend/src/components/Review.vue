<script setup>
import { computed, nextTick, reactive, ref, watch } from 'vue'
import {
  Check,
  ChevronRight,
  CalendarDays,
  ArrowRight,
  RotateCcw,
  PencilLine,
  X,
  TriangleAlert,
  LoaderCircle,
  ExternalLink,
  RefreshCw,
  LockKeyhole,
} from 'lucide-vue-next'
import {
  api,
  useDesk,
  active,
  states,
  working,
  money,
  total,
  suggestions,
  time,
  day,
  errorText,
} from '../store'
import Source from './Source.vue'
import Lamp from './Lamp.vue'
import Modal from './Modal.vue'
const props = defineProps({ req: Object, hasNext: Boolean })
const emit = defineEmits(['reload', 'processed', 'next'])
const desk = useDesk(),
  r = props.req,
  base = r.base
// 切换申请会用最新详情重建组件，未提交的编辑只保留在当前申请中。
const proposed = suggestions({ ...r, decision: null })
const initial = suggestions(r),
  form = reactive(structuredClone(initial))
const edit = ref(false),
  focus = ref(''),
  timeline = ref(false),
  modal = ref(''),
  busy = ref(false)
const error = ref(''),
  note = ref(''),
  ack = ref(false),
  conflict = ref(false),
  onlyChanges = ref(false)
const pending = active(r.state),
  manual = r.state === 'manual',
  approved = r.state === 'approved'
const editable = desk.canEdit && pending && !r.stale
const changes = computed(() => base.items.filter((x) => x.qty !== form.quantities[x.sku]))
const dueChanged = computed(() => form.due !== base.due)
const count = computed(() => changes.value.length + Number(dueChanged.value))
const valid = computed(() =>
  Object.values(form.quantities).every((x) => Number.isInteger(x) && x >= 0 && x <= 99999),
)
const original = total(base.items)
const after = computed(() => base.items.reduce((n, x) => n + x.price * form.quantities[x.sku], 0))
const delta = computed(() => after.value - original)
const largeChanges = computed(() =>
  base.items.filter((x) => x.qty > 0 && form.quantities[x.sku] >= 2 * x.qty),
)
const reasonRequired = computed(() => manual || largeChanges.value.length > 0)
const diff = computed(() => JSON.stringify(initial) !== JSON.stringify(form))
const corrections = computed(() => {
  const rows = base.items
    .filter((x) => form.quantities[x.sku] !== proposed.quantities[x.sku])
    .map(
      (x) =>
        `${x.name} ${proposed.quantities[x.sku]} → ${form.quantities[x.sku] === '' ? '待填' : form.quantities[x.sku]}`,
    )
  if (form.due !== proposed.due) rows.push(`交期 ${day(proposed.due)} → ${day(form.due) || '待填'}`)
  return rows
})
const warnings = computed(() => r.proposal?.warnings || [])
const sign = (n) => (n > 0 ? '+' : n < 0 ? '−' : '')
const totalDiff = computed(() => sign(delta.value) + money(Math.abs(delta.value)))
const quoteFor = (key) =>
  key === 'date' ? r.proposal?.delivery : r.proposal?.lines?.find((l) => l.sku === key)
const validation = computed(() => {
  if (!valid.value) return '数量需为 0 到 99999 的整数'
  if (!Object.values(form.quantities).some((qty) => qty > 0)) return '不能取消整单，请保留至少一项商品'
  if (!form.due || form.due < desk.me.today) return '交期不能早于今天'
  if (!count.value) return '暂无变更，请编辑数量或交期'
  return ''
})
watch(diff, (x) => (desk.dirty = x))
function toggleEdit() {
  edit.value = !edit.value
  onlyChanges.value = false
}
function reset() {
  Object.assign(form, structuredClone(initial))
  edit.value = false
  desk.dirty = false
}
async function locate(key, row) {
  focus.value = key
  timeline.value = false
  if (row) onlyChanges.value = false
  await nextTick()
  const selector = row ? 'data-row' : 'data-quote~='
  document
    .querySelector(`[${selector}"${CSS.escape(key)}"]`)
    ?.scrollIntoView({ behavior: 'smooth', block: 'nearest' })
}
const titles = {
  approve: '确认订单变更',
  reject: '驳回此申请',
  rebase: '按最新订单重新核对',
  retry: '重新提取来信',
}
function show(action) {
  conflict.value = false
  modal.value = action
  error.value = ''
  note.value = ''
  ack.value = false
}
function hide() {
  if (!busy.value) modal.value = ''
}
async function submit() {
  if (busy.value) return
  const action = modal.value
  if (action === 'approve' && (!ack.value || (reasonRequired.value && !note.value.trim()))) return
  const decide = ['approve', 'reject'].includes(action)
  const body = { action, version: base.version, attempt: r.attempt, note: note.value.trim() }
  if (action === 'approve') Object.assign(body, form, { acknowledge: ack.value })
  busy.value = true
  error.value = ''
  try {
    await api.post(
      `/requests/${r.id}/${decide ? 'decision' : action}`,
      decide ? body : { version: base.version, current: r.order.version },
    )
    desk.dirty = false
    modal.value = ''
    desk.notify(
      {
        approve: '已通过，订单台账已更新',
        reject: '已驳回，订单未修改',
        rebase: '已更新基准，请再核对所有变更',
        retry: '已重新排队',
      }[action],
    )
    emit('processed')
  } catch (e) {
    error.value = errorText(e)
    if (e.response?.status === 409) conflict.value = true
  } finally {
    busy.value = false
  }
}
function refreshAfterConflict() {
  desk.dirty = false
  modal.value = ''
  emit('reload')
}
</script>
<template>
  <div class="reader-head">
    <div class="reader-title">
      <div class="title-line">
        <h1 :title="r.subject">{{ r.subject }}</h1>
        <span class="status badge" :class="r.stale ? 'manual' : r.state">{{
          r.stale ? '版本冲突' : states[r.state]
        }}</span>
      </div>
      <div class="crumbs">
        <span>{{ r.customer }}</span
        ><i>/</i
        ><RouterLink :to="'/orders/' + r.order_code" class="mono"
          >{{ r.order_code }} <ExternalLink :size="13" /></RouterLink
        ><small>v{{ base.version }}</small>
      </div>
    </div>
    <button v-if="hasNext" class="plain next" @click="emit('next')">
      下一封<ChevronRight :size="16" />
    </button>
  </div>
  <div class="panes">
    <Source
      :req="r"
      :timeline="timeline"
      :focus="focus"
      @toggle="timeline = $event"
      @focus="locate"
    />
    <section class="diff-pane">
      <div class="diff-header split">
        <h3>
          {{ approved ? '生效变更' : r.state === 'rejected' ? '原变更建议' : '变更核对'
          }}<span v-if="!working(r.state)">{{ count }} 项</span>
        </h3>
        <button class="link" v-if="editable" @click="toggleEdit">
          <component :is="edit ? Check : PencilLine" :size="15" />{{ edit ? '完成编辑' : '编辑' }}
        </button>
      </div>
      <div v-if="working(r.state)" class="empty">
        <LoaderCircle class="spin" />正在提取来信中的变更…<small>完成后会自动显示核对结果</small>
      </div>
      <div v-else class="diff-scroll">
        <div v-if="r.stale" class="alert">
          <TriangleAlert />
          <p>订单已从 v{{ base.version }} 更新到 v{{ r.order.version }}，请先对比最新订单。</p>
        </div>
        <div v-if="warnings.length" class="alert">
          <TriangleAlert />
          <div>
            <p v-for="w in warnings" :key="w">{{ w }}</p>
          </div>
        </div>
        <div class="split section-caption">
          <span>商品明细</span
          ><label v-if="!edit"><input type="checkbox" v-model="onlyChanges" />只看变更</label
          ><small v-else>填 0 取消该行</small>
        </div>
        <div class="rows">
          <div class="product-row columns">
            <span>商品 / 规格</span><span>原数量</span
            ><span>{{ edit ? '填写数量' : '变更后' }}</span
            ><span>差额</span>
          </div>
          <div
            v-for="x in onlyChanges ? changes : base.items"
            :key="x.sku"
            :data-row="x.sku"
            :class="['product-row', { focused: focus === x.sku }]"
          >
            <div class="product">
              <Lamp :shape="x.shape" />
              <div>
                <strong>{{ x.name }}</strong
                ><small>{{ x.spec }}</small
                ><span class="sku">{{ x.sku }}</span>
              </div>
            </div>
            <span>{{ x.qty }}</span>
            <div v-if="edit && x.qty">
              <input
                class="qty"
                type="number"
                :aria-label="x.name + '数量'"
                min="0"
                max="99999"
                step="1"
                v-model.number="form.quantities[x.sku]"
              />
            </div>
            <component
              v-else
              :is="quoteFor(x.sku) ? 'button' : 'span'"
              class="after"
              :class="{ changed: x.qty !== form.quantities[x.sku] }"
              @click="quoteFor(x.sku) && locate(x.sku, false)"
              >{{ form.quantities[x.sku] === 0 ? '取消' : form.quantities[x.sku] }}</component
            >
            <span
              :class="[
                'difference',
                x.qty === form.quantities[x.sku]
                  ? 'flat'
                  : x.qty < form.quantities[x.sku]
                    ? 'up'
                    : 'down',
              ]"
              >{{
                x.qty === form.quantities[x.sku]
                  ? '—'
                  : !valid
                    ? '…'
                    : sign(form.quantities[x.sku] - x.qty) +
                      money(Math.abs(x.price * (form.quantities[x.sku] - x.qty)))
              }}</span
            >
          </div>
          <p class="subtle nothing" v-if="onlyChanges && !changes.length">商品数量没有变化</p>
        </div>
        <div class="date-row" data-row="date" :class="{ focused: focus === 'date' }">
          <span><CalendarDays />交付日期</span>
          <div>
            <span :class="{ old: dueChanged }">{{ day(base.due) }}</span
            ><ArrowRight v-if="dueChanged || edit" :size="15" />
            <input
              v-if="edit"
              aria-label="交付日期"
              type="date"
              :min="desk.me.today"
              v-model="form.due"
            />
            <component
              v-else-if="dueChanged"
              :is="quoteFor('date') ? 'button' : 'span'"
              class="after changed"
              @click="quoteFor('date') && locate('date', false)"
              >{{ day(form.due) }}</component
            >
            <small v-else>不变</small>
          </div>
        </div>
        <div v-if="corrections.length" class="corrections">
          <strong>人工调整</strong><small>预填值 → {{ approved ? '生效值' : '当前值' }}</small>
          <p v-for="item in corrections" :key="item">{{ item }}</p>
        </div>
        <div class="summary" aria-live="polite">
          <div class="split">
            <span>原订单金额</span><span>{{ money(original) }}</span>
          </div>
          <div class="split">
            <span>本次差额</span
            ><b :class="delta > 0 ? 'up' : delta < 0 ? 'down' : ''">{{
              valid ? totalDiff : '—'
            }}</b>
          </div>
          <div class="split grand">
            <strong>{{ r.state === 'rejected' ? '建议金额' : '变更后金额' }}</strong
            ><strong>{{ valid ? money(after) : '—' }}</strong>
          </div>
        </div>
        <div v-if="r.decision" class="decision-note">
          <strong>{{ r.decision.actor }} · {{ time(r.decision.at, true) }}</strong>
          <p>{{ r.decision.command.note || '已核对原文并确认变更' }}</p>
        </div>
      </div>
    </section>
  </div>
  <footer class="review-foot">
    <template v-if="!desk.canEdit"
      ><span><LockKeyhole />只读视图</span></template
    >
    <template v-else-if="pending">
      <button v-if="diff" class="plain" @click="reset"><RotateCcw />还原建议</button>
      <button v-else-if="manual && !r.stale" class="plain" @click="show('retry')">
        <RefreshCw />重新提取
      </button>
      <span v-else class="foot-meta"
        >申请编号　<span class="mono">CR-{{ String(r.id).padStart(4, '0') }}</span></span
      >
      <div class="foot-buttons">
        <span class="error" v-if="validation && !r.stale">{{ validation }}</span>
        <button @click="show('reject')">驳回</button>
        <button v-if="r.stale" class="primary" @click="show('rebase')">重新核对</button>
        <button v-else class="primary" :disabled="!!validation" @click="show('approve')">
          <Check />审核通过
        </button>
      </div>
    </template>
    <template v-else
      ><span>{{ r.decision ? `${states[r.state]} · ${r.decision.actor}` : '任务处理中' }}</span
      ><RouterLink class="link" :to="'/orders/' + r.order_code"
        >查看订单台账<ArrowRight /></RouterLink
    ></template>
  </footer>
  <Modal v-if="modal" @close="hide">
    <form @submit.prevent="submit">
      <div class="modal-head">
        <h2>{{ titles[modal] }}</h2>
        <button type="button" class="icon" @click="hide" aria-label="关闭"><X /></button>
      </div>
      <div class="form-body">
        <p class="subtle">{{ r.customer }}　{{ r.order_code }} · v{{ base.version }}</p>
        <template v-if="modal === 'approve'">
          <p v-if="corrections.length" class="muted">
            有 {{ corrections.length }} 项人工调整，请核对最终值。
          </p>
          <p v-for="x in largeChanges" :key="x.sku" class="error" role="status">
            {{ x.name }}从 {{ x.qty }} 调至 {{ form.quantities[x.sku] }}，达到原数量的两倍或以上，请填写核实依据。
          </p>
          <div class="confirm-lines">
            <div class="split" v-for="x in changes" :key="x.sku">
              <span>{{ x.name }}</span
              ><strong>{{ x.qty }} → {{ form.quantities[x.sku] || '取消' }}</strong>
            </div>
            <div class="split" v-if="dueChanged">
              <span>交付日期</span><strong>{{ day(base.due) }} → {{ day(form.due) }}</strong>
            </div>
            <div class="split">
              <span>变更后金额</span><strong>{{ money(after) }}（{{ totalDiff }}）</strong>
            </div>
          </div>
          <label
            >{{ reasonRequired ? '核实依据（必填）' : '审核备注（选填）'
            }}<textarea
              rows="3"
              :required="reasonRequired"
              v-model="note"
              maxlength="500"
              placeholder="说明数量、交期的确认依据"
            ></textarea>
          </label>
          <label class="ack"
            ><input type="checkbox" required v-model="ack" />我已核对原文，确认更新这张订单</label
          >
        </template>
        <label v-if="modal === 'reject'"
          >驳回原因<textarea
            rows="4"
            required
            maxlength="500"
            v-model="note"
            placeholder="驳回将保留记录，原订单不变"
          ></textarea>
        </label>
        <p v-if="modal === 'retry'">重新提取将替换当前建议。之前的提取结果保存在处理记录里。</p>
        <template v-if="modal === 'rebase'"
          ><p>
            订单当前为 v{{ r.order.version }}。以下为原基准到最新订单的变化。更新后请重新核对来信。
          </p>
          <div class="confirm-lines">
            <div class="split" v-for="x in base.items" :key="x.sku">
              <span>{{ x.name }}</span
              ><strong>{{ x.qty }} → {{ r.order.items.find((y) => y.sku === x.sku).qty }}</strong>
            </div>
            <div class="split">
              <span>交期</span><strong>{{ day(base.due) }} → {{ day(r.order.due) }}</strong>
            </div>
          </div></template
        >
        <p class="error" role="alert" v-if="error">{{ error }}</p>
      </div>
      <div class="modal-foot">
        <button @click="hide" type="button">取消</button>
        <button v-if="conflict" type="button" class="primary" @click="refreshAfterConflict">
          重新加载
        </button>
        <button
          v-else
          :class="modal === 'reject' ? 'danger' : 'primary'"
          :disabled="
            busy ||
            (modal === 'approve' && (!ack || (reasonRequired && !note.trim()))) ||
            (modal === 'reject' && !note.trim())
          "
        >
          {{
            busy
              ? '提交中…'
              : {
                  approve: '确认更新订单',
                  reject: '确认驳回',
                  retry: '重新提取',
                  rebase: '更新基准',
                }[modal]
          }}
        </button>
      </div>
    </form>
  </Modal>
</template>
