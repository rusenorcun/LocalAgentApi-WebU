import type { PromptTemplate } from '../api/prompts'

// Slash komutları / prompt şablonları. Composer'da "/" ile tetiklenir.
export interface SlashCommand {
  cmd: string
  label: string
  desc: string
  template: string // {input} = komuttan sonraki metin
  custom?: boolean
  id?: string
}

export const SLASH_COMMANDS: SlashCommand[] = [
  { cmd: 'özetle', label: '/özetle', desc: 'Metni madde madde özetle',
    template: 'Aşağıdaki metni Türkçe, madde madde ve öz biçimde özetle:\n\n{input}' },
  { cmd: 'çevir', label: '/çevir', desc: 'İngilizceye çevir',
    template: 'Aşağıdaki metni İngilizceye çevir (yalnızca çeviriyi ver):\n\n{input}' },
  { cmd: 'açıkla', label: '/açıkla', desc: 'Basit ve adım adım açıkla',
    template: 'Şunu basit, adım adım ve örneklerle açıkla:\n\n{input}' },
  { cmd: 'refactor', label: '/refactor', desc: 'Kodu iyileştir',
    template: 'Aşağıdaki kodu daha okunabilir ve verimli olacak şekilde refactor et; önemli değişiklikleri kısaca açıkla:\n\n{input}' },
  { cmd: 'düzelt', label: '/düzelt', desc: 'Koddaki hatayı bul ve düzelt',
    template: 'Aşağıdaki koddaki hatayı bul ve düzeltilmiş halini ver; nedenini kısaca açıkla:\n\n{input}' },
  { cmd: 'test', label: '/test', desc: 'Birim testleri yaz',
    template: 'Aşağıdaki kod için kapsamlı birim testleri yaz:\n\n{input}' },
]

export function mergeSlashCommands(customPrompts?: PromptTemplate[]): SlashCommand[] {
  if (!customPrompts?.length) return SLASH_COMMANDS
  const customCmds: SlashCommand[] = []
  const seen = new Set<string>()
  for (const p of customPrompts) {
    if (p.is_system || !p.shortcut) continue
    const cmd = p.shortcut.trim().replace(/^\/+/, '')
    if (!cmd) continue
    const key = cmd.toLowerCase()
    if (seen.has(key)) continue
    seen.add(key)
    customCmds.push({
      cmd,
      label: `/${cmd}`,
      desc: p.title,
      template: p.content,
      custom: true,
      id: p.id,
    })
  }
  // Özel kısayollar aynı addaki yerleşik komutu geçersiz kılar
  const builtIns = SLASH_COMMANDS.filter((c) => !seen.has(c.cmd.toLowerCase()))
  return [...customCmds, ...builtIns]
}

// "/cmd kalan metin" → şablon + eşleşen özel istem ID'si (varsa).
export function expandSlashWithMeta(
  text: string,
  customPrompts?: PromptTemplate[],
): { text: string; customId?: string } {
  const m = /^\/([\wçğıöşüÇĞİÖŞÜ-]+)\s*([\s\S]*)$/.exec(text.trim())
  if (!m) return { text }
  const all = mergeSlashCommands(customPrompts)
  const cmd = all.find((c) => c.cmd.toLowerCase() === m[1].toLowerCase())
  if (!cmd) return { text }
  const input = (m[2] || '').trim()
  let expanded: string
  if (cmd.template.includes('{input}')) {
    expanded = cmd.template.split('{input}').join(input)
  } else {
    expanded = input ? `${cmd.template}\n\n${input}` : cmd.template
  }
  return { text: expanded, customId: cmd.custom ? cmd.id : undefined }
}

// "/cmd kalan metin" → şablon. Bilinmeyen/komut değilse metni aynen döner.
export function expandSlash(text: string, customPrompts?: PromptTemplate[]): string {
  return expandSlashWithMeta(text, customPrompts).text
}

// "/" yazılınca eşleşen komutları döndür (boşluk yoksa).
export function matchSlash(text: string, customPrompts?: PromptTemplate[]): SlashCommand[] {
  const t = text.trim()
  if (!t.startsWith('/') || /\s/.test(t)) return []
  const prefix = t.slice(1).toLowerCase()
  return mergeSlashCommands(customPrompts).filter((c) => c.cmd.toLowerCase().startsWith(prefix))
}
