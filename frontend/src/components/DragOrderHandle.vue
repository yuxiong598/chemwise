<template>
  <button type="button" class="drag-handle" :data-row-id="rowId" :draggable="!disabled" :disabled="disabled"
    aria-label="拖动调整顺序，也可按上下方向键移动" title="拖动调整顺序，也可按上下方向键移动"
    @dragstart="emit('start', $event)" @dragend="emit('end')"
    @keydown.up.prevent="emit('move', -1)" @keydown.down.prevent="emit('move', 1)">
    <el-icon><Rank /></el-icon>
  </button>
</template>
<script setup>
import { Rank } from '@element-plus/icons-vue'
defineProps({ rowId: { type: Number, required: true }, disabled: Boolean })
const emit = defineEmits(['start', 'end', 'move'])
</script>
<style scoped>
.drag-handle { display: inline-flex; align-items: center; justify-content: center; width: 30px; height: 28px; border: 0; border-radius: 4px; background: transparent; color: #606266; cursor: grab; font-size: 18px; }
.drag-handle:hover, .drag-handle:focus-visible { background: #ecf5ff; color: #409eff; }
.drag-handle:active { cursor: grabbing; }
.drag-handle:disabled { cursor: not-allowed; opacity: 0.4; }
</style>
