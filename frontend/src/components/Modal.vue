<script setup>
import { onMounted, ref, onBeforeUnmount } from 'vue'
const emit = defineEmits(['close'])
const el = ref()
onMounted(() => el.value.showModal())
onBeforeUnmount(() => el.value?.close())
</script>
<template>
  <dialog ref="el" @cancel.prevent="emit('close')" @click.self="emit('close')">
    <div class="dialog-body"><slot /></div>
  </dialog>
</template>
