/** API hatasından kullanıcıya gösterilecek metin. */
export function errorText(err: unknown, fallback = 'Bir hata oluştu'): string {
  const e = err as { response?: { data?: { detail?: unknown } }; message?: string } | undefined
  const detail = e?.response?.data?.detail
  return typeof detail === 'string' && detail ? detail : e?.message || fallback
}
