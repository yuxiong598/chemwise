/** 摄像头照片和请求编号辅助函数，不读取麦克风。 */
export function stopStream(stream) {
  stream?.getTracks().forEach((track) => track.stop())
}

export function cameraErrorMessage(error, fallback = '上传图片') {
  const messages = {
    NotAllowedError: `摄像头权限未获允许，请在浏览器地址栏允许摄像头，或改用${fallback}。`,
    NotFoundError: `没有检测到摄像头，请连接设备，或改用${fallback}。`,
    NotReadableError: '摄像头被其他程序占用或无法读取，请关闭其他程序后重试。',
    OverconstrainedError: `所选摄像头不可用，请重新选择设备，或改用${fallback}。`,
    SecurityError: '当前页面不允许使用摄像头，请通过 localhost 或 HTTPS 访问。'
  }
  return messages[error?.name] || `摄像头启动失败，请重试或改用${fallback}。`
}

export async function captureFrame(video) {
  if (!video || video.readyState < 2 || !video.videoWidth || !video.videoHeight) throw new Error('摄像头画面尚未就绪，请稍候再拍照')
  const scale = Math.min(1, 1920 / Math.max(video.videoWidth, video.videoHeight))
  const canvas = document.createElement('canvas')
  canvas.width = Math.max(1, Math.round(video.videoWidth * scale))
  canvas.height = Math.max(1, Math.round(video.videoHeight * scale))
  const context = canvas.getContext('2d')
  if (!context) throw new Error('当前浏览器无法生成照片，请上传图片')
  context.drawImage(video, 0, 0, canvas.width, canvas.height)
  const photo = await new Promise((resolve) => canvas.toBlob(resolve, 'image/jpeg', 0.9))
  if (!photo || photo.size > 4 * 1024 * 1024) throw new Error('照片生成失败或超过 4 MB，请重拍或上传图片')
  return photo
}

export function newRequestId() {
  // 普通 HTTP 局域网也能上传图片；randomUUID 仅在安全上下文可用。
  if (globalThis.crypto.randomUUID) return globalThis.crypto.randomUUID()
  const bytes = globalThis.crypto.getRandomValues(new Uint8Array(16))
  bytes[6] = (bytes[6] & 15) | 64
  bytes[8] = (bytes[8] & 63) | 128
  const hex = Array.from(bytes, (byte) => byte.toString(16).padStart(2, '0')).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}
