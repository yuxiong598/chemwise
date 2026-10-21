/**
 * 下载工具：把 axios 的 blob 响应保存为文件
 * 优先使用后端 Content-Disposition 里的中文文件名
 */
export function downloadBlob(response, fallbackName) {
  const blob = response.data
  const disposition = response.headers?.['content-disposition'] || ''

  let filename = fallbackName
  const match = /filename\*=UTF-8''([^;]+)/i.exec(disposition)
  if (match) {
    try {
      filename = decodeURIComponent(match[1])
    } catch {
      // 解码失败就用兜底文件名
    }
  }

  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  document.body.removeChild(link)
  URL.revokeObjectURL(url)
}
