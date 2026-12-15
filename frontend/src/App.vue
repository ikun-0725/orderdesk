<script setup>
import { onMounted, ref, onBeforeUnmount } from 'vue'
import { useRouter } from 'vue-router'
import {
  Inbox,
  BookOpen,
  Plus,
  ChevronDown,
  X,
  Check,
  Info,
  ArrowRight,
} from 'lucide-vue-next'
import { useDesk } from './store'
import Intake from './components/Intake.vue'
import Modal from './components/Modal.vue'
const desk = useDesk(),
  router = useRouter()
const menu = ref(false)
function switchRole(role) {
  if (!desk.leave()) return
  sessionStorage.setItem('role', role)
  desk.dirty = false
  location.reload()
}
function warn(e) {
  if (desk.dirty) {
    e.preventDefault()
    e.returnValue = true
  }
}
function showHelp() {
  menu.value = false
  desk.modal = 'help'
}
function dismiss() {
  menu.value = false
}
function esc(e) {
  if (e.key === 'Escape') dismiss()
}
onMounted(() => {
  desk.init()
  window.addEventListener('beforeunload', warn)
  document.addEventListener('click', dismiss)
  document.addEventListener('keydown', esc)
})
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', warn)
  document.removeEventListener('click', dismiss)
  document.removeEventListener('keydown', esc)
})
async function created(id, duplicate) {
  desk.modal = ''
  desk.query = ''
  desk.filter = 'all'
  desk.page = 1
  await router.push('/inbox/' + id + '?group=all')
  desk.revision++
  desk.notify(duplicate ? '这封来信已存在，已打开原申请' : '来信已录入，正在提取变更')
}
</script>
<template>
  <header class="topbar">
    <div class="brand"><img src="/mark.svg" alt="" />折页<span>采购协同</span></div>
    <nav>
      <RouterLink to="/inbox" :class="{ current: $route.name === 'inbox' }"
        ><Inbox />变更审核</RouterLink
      >
      <RouterLink to="/orders" :class="{ current: $route.name === 'orders' }"
        ><BookOpen />订单台账</RouterLink
      >
    </nav>
    <div class="actions" v-if="desk.me">
      <button
        class="primary add"
        v-if="desk.canEdit"
        :disabled="!desk.orders.length"
        @click="desk.modal = 'add'"
      >
        <Plus />录入来信
      </button>
      <div class="account" @click.stop>
        <button class="plain" aria-label="当前账号" @click="menu = !menu">
          <span class="avatar">{{ desk.me.name[0] }}</span
          ><span>{{ desk.me.name }}</span
          ><ChevronDown :size="14" />
        </button>
        <div v-if="menu" class="dropdown account-menu">
          <p>
            {{ desk.me.mode === 'offline' ? '本地规则提取' : '远程模型提取' }} ·
            {{ desk.me.demo ? '演示模式' : '账号模式' }}
          </p>
          <template v-if="desk.me.demo"
            ><button
              v-for="(title, role) in { reviewer: '林知夏 · 审核员', viewer: '周文 · 只读' }"
              :key="role"
              @click="switchRole(role)"
            >
              {{ title }}<Check v-if="role === desk.me.role" /></button
          ></template>
          <p v-else>{{ desk.canEdit ? '审核员' : '只读账号' }}</p>
          <button @click="showHelp">使用说明<ArrowRight /></button>
        </div>
      </div>
    </div>
  </header>
  <RouterView v-if="desk.me" />
  <div class="empty" v-else>
    {{ desk.failed || '正在载入工作台…'
    }}<button v-if="desk.failed" @click="desk.init">重试</button>
  </div>
  <Intake v-if="desk.modal === 'add'" @close="desk.modal = ''" @created="created" />
  <Modal v-if="desk.modal === 'help'" @close="desk.modal = ''">
    <div class="modal-head">
      <h2>使用说明</h2>
      <button class="icon" @click="desk.modal = ''" aria-label="关闭"><X /></button>
    </div>
    <div class="help-copy">
      <h3>核对一封变更来信</h3>
      <p>从左侧选择来信。点邮件中的标记，右侧会定位对应商品或交期。点变更后的数值可以回看原话。</p>
      <h3>修改与确认</h3>
      <p>
        选择「编辑」可修改数量和交期。数量填 0
        表示取消该行。橙色的待核实申请需要说明依据。批准会立即更新订单，驳回只记录原因。
      </p>
      <h3>尝试一封新邮件</h3>
      <p>
        点「录入来信」，选择订单后填入示例。{{
          desk.me.mode === 'offline'
            ? '当前使用本地规则，支持“商品名改为 30 盏”和完整年月日等固定表达。复杂表述请手动核对。'
            : '远程模式会将邮件正文和必要的商品标识交给已配置的模型。'
        }}
      </p>
      <p v-if="desk.me.demo" class="subtle">本机演示使用虚构订单。点击头像可切换为只读视角。</p>
    </div>
  </Modal>
  <div class="toast" v-if="desk.toast" role="status"><Info />{{ desk.toast }}</div>
</template>
