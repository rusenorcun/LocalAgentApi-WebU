/** `data: {...}` satırlarından oluşan SSE yanıtını olay olay okur; bozuk satırları atlar. */
export async function* readSse<T = any>(resp: Response): AsyncGenerator<T> {
  const reader = resp.body!.getReader()
  const decoder = new TextDecoder()
  let buf = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) return
    buf += decoder.decode(value, { stream: true })
    const lines = buf.split('\n')
    buf = lines.pop() || ''
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue
      let event: T
      try {
        event = JSON.parse(line.slice(6))
      } catch {
        continue
      }
      yield event
    }
  }
}
