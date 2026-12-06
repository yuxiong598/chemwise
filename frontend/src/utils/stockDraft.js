import { ref, watch } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useUserStore } from '@/store/user'
import { discardOcr, getOcrByRequest } from '@/api/ocr'

export function draftKey(mode) {
  const user = useUserStore()
  return `stock_draft_${user.userInfo?.id}_${user.activeLaboratory?.id ?? 'default'}_${mode}`
}

export function readDraft(key) {
  try { return JSON.parse(sessionStorage.getItem(key) || 'null') } catch { return null }
}

// Images use IndexedDB so a 4 MB upload does not exceed sessionStorage's quota.
async function imageStore(action, key, value) {
  const db = await new Promise((resolve, reject) => {
    const request = indexedDB.open('stock-draft-images', 1)
    request.onupgradeneeded = () => request.result.createObjectStore('images')
    request.onsuccess = () => resolve(request.result)
    request.onerror = () => reject(request.error)
  })
  try {
    return await new Promise((resolve, reject) => {
      const tx = db.transaction('images', action === 'get' ? 'readonly' : 'readwrite')
      const store = tx.objectStore('images')
      const request = action === 'put' ? store.put(value, key) : action === 'delete' ? store.delete(key) : store.get(key)
      tx.oncomplete = () => resolve(request.result)
      tx.onerror = () => reject(tx.error)
      tx.onabort = () => reject(tx.error)
    })
  } finally { db.close() }
}
export const saveDraftImage = (key, image) => imageStore('put', key, image)
export const loadDraftImage = (key) => imageStore('get', key)
export const deleteDraftImage = (key) => imageStore('delete', key)

export function useStockDraft({
  mode, snapshot, restore, reset, labelRef, submitting, finished, persist = true,
  hasWork = () => snapshot().form.chemical_id || snapshot().currentStep > 0
}) {
  const key = persist ? draftKey(mode) : null
  let leaving = false
  const canceling = ref(false)
  if (key) {
    const saved = readDraft(key)
    if (saved) restore(saved)
    watch(snapshot, (value) => {
      if (!leaving) sessionStorage.setItem(key, JSON.stringify(value))
    }, { deep: true, flush: 'sync' })
  }

  async function cancel() {
    if (canceling.value || submitting.value || labelRef?.value?.isConfirming()) {
      ElMessage.warning('正在提交，请等待操作结果后再取消或离开')
      return false
    }
    canceling.value = true
    try {
      if (labelRef?.value) await labelRef.value.cancel()
      else if (labelRef && key) {
        const savedRecognition = readDraft(`${key}_recognition`)
        if (savedRecognition) {
          const record = savedRecognition.job || (savedRecognition.requestId ? await getOcrByRequest(savedRecognition.requestId) : null)
          if (record && !['confirmed', 'discarded'].includes(record.status)) await discardOcr(record.id)
        }
      }
      reset()
      if (key) {
        sessionStorage.removeItem(key)
        sessionStorage.removeItem(`${key}_recognition`)
        await deleteDraftImage(`${key}_recognition`).catch(() => {})
      }
      return true
    } catch {
      ElMessage.error('取消识别任务失败，请重试，当前操作已保留')
      return false
    } finally { canceling.value = false }
  }

  onBeforeRouteLeave(async () => {
    if (!key && !useUserStore().isLoggedIn) {
      reset()
      return true
    }
    if (canceling.value || submitting.value || labelRef?.value?.isConfirming()) {
      ElMessage.warning('正在提交，请等待操作结果后再离开')
      return false
    }
    const savedRecognition = labelRef && key ? readDraft(`${key}_recognition`) : null
    const recognition = labelRef?.value ? labelRef.value.hasWork() : !!(savedRecognition?.job || savedRecognition?.hasImage || savedRecognition?.manualMode)
    if (!finished() && (recognition || hasWork())) {
      try {
        await ElMessageBox.confirm('切换页面会清空当前未完成的操作，是否继续？未提交内容不会写入库存。', '离开当前操作', {
          type: 'warning', confirmButtonText: '清空并切换', cancelButtonText: '继续当前操作'
        })
      } catch { return false }
    }
    if (!await cancel()) return false
    leaving = true
    return true
  })
  return { cancel, canceling }
}
