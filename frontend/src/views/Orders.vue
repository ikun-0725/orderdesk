<script setup>
import { ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { Search, ArrowLeft, ChevronRight, History } from 'lucide-vue-next'
import { api, errorText, day, time, total, money, states } from '../store'
import Lamp from '../components/Lamp.vue'
import { useOrders } from '../useOrders'
import OrderPages from '../components/OrderPages.vue'

const route = useRoute()
const ledger = ref()
const failure = ref('')
const { query, rows, error, pending, count, page, size, retry } = useOrders(() => !route.params.code)
let seq = 0
async function load(code) {
  const n = ++seq
  failure.value = ''
  ledger.value = null
  try {
    if (code) {
      const { data } = await api.get('/orders/' + encodeURIComponent(code))
      if (seq === n) ledger.value = data
    }
  } catch (e) {
    if (seq === n) failure.value = errorText(e)
  }
}
watch(() => route.params.code, load, { immediate: true })
</script>
<template>
  <main class="ledger">
    <section>
      <RouterLink v-if="route.params.code" class="plain" to="/orders"
        ><ArrowLeft />全部订单</RouterLink
      >
      <div v-if="failure" class="empty">
        {{ failure }}<button @click="load(route.params.code)">重试</button>
      </div>
      <template v-else-if="!route.params.code">
        <div class="split ledger-title">
          <h1>订单台账</h1>
          <div class="search">
            <Search /><input type="search" v-model="query" maxlength="100" placeholder="搜索订单号或客户" />
          </div>
        </div>
        <div v-if="error" class="empty" role="alert">{{ error }}<button @click="retry">重试</button></div>
        <div v-else-if="pending" class="empty">查询中…</div>
        <div v-else class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>采购单号</th>
                <th>客户</th>
                <th>版本</th>
                <th>交期</th>
                <th>订单金额</th>
                <th></th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="o in rows" :key="o.code" @click="$router.push('/orders/' + o.code)">
                <td>
                  <RouterLink class="mono" :to="'/orders/' + o.code">{{ o.code }}</RouterLink>
                </td>
                <td>{{ o.customer }}</td>
                <td>v{{ o.version }}</td>
                <td>{{ day(o.due) }}</td>
                <td>{{ money(total(o.items)) }}</td>
                <td><ChevronRight /></td>
              </tr>
            </tbody>
          </table>
          <div v-if="!rows.length" class="empty">没有符合条件的订单</div>
        </div>
        <OrderPages v-if="!error" v-model="page" :count="count" :size="size" :busy="pending" />
      </template>
      <template v-else-if="ledger">
        <div class="ledger-title">
          <h1>
            {{ ledger.order.customer }}　<span class="mono">{{ ledger.order.code }}</span>
            <small>v{{ ledger.order.version }}</small>
          </h1>
          <p>联系人　{{ ledger.order.contact }}　·　交付日期　{{ day(ledger.order.due) }}</p>
        </div>
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>商品</th>
                <th>规格</th>
                <th>单价</th>
                <th>数量</th>
                <th>小计</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="x in ledger.order.items" :key="x.sku">
                <td>
                  <div class="product">
                    <Lamp :shape="x.shape" />{{ x.name }}<small>{{ x.sku }}</small>
                  </div>
                </td>
                <td>{{ x.spec }}</td>
                <td>{{ money(x.price) }}</td>
                <td>{{ x.qty || '已取消' }}</td>
                <td>{{ money(x.price * x.qty) }}</td>
              </tr>
            </tbody>
            <tfoot>
              <tr>
                <td colspan="4">订单金额</td>
                <td>{{ money(total(ledger.order.items)) }}</td>
              </tr>
            </tfoot>
          </table>
        </div>
        <h2><History />变更记录</h2>
        <RouterLink
          v-for="r in ledger.requests"
          :key="r.id"
          class="ledger-row"
          :to="'/inbox/' + r.id + '?group=all'"
          ><span>{{ time(r.created, true) }}</span
          ><strong>{{ r.subject }}</strong
          ><span v-if="r.decision?.after"
            >v{{ r.decision.before.version }} → v{{ r.decision.after.version }}</span
          ><span class="status" :class="r.state">{{ states[r.state] }}</span
          ><ChevronRight
        /></RouterLink>
      </template>
    </section>
  </main>
</template>
