/** Dosya adında kullanılamayan karakterleri temizler. */
export const safeFileName = (name: string, fallback: string) =>
  (name || fallback).replace(/[\\/:*?"<>|]/g, '_')

/** Tarayıcıda üretilen bir içeriği dosya olarak indirir. */
export function downloadFile(filename: string, content: BlobPart, type = 'text/plain;charset=utf-8') {
  const url = URL.createObjectURL(new Blob([content], { type }))
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  URL.revokeObjectURL(url)
}
