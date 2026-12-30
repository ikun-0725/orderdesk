<script setup>
defineProps({ count: Number, size: Number, busy: Boolean })
const page = defineModel({ type: Number, required: true })
</script>
<template>
  <div v-if="count > size" class="split order-pages">
    <button type="button" class="link" :disabled="busy || page <= 1" @click="page--">上一页订单</button>
    <small>第 {{ page }} / {{ Math.ceil(count / size) }} 页 · 共 {{ count }} 单</small>
    <button type="button" class="link" :disabled="busy || page * size >= count" @click="page++">下一页订单</button>
  </div>
</template>
<style scoped>
.order-pages { margin: 10px 0 }
</style>
