import type { LaunchShot, LaunchStoryboard } from './api'

export const LAUNCH_STAGES = [
  'ingest',
  'blueprint',
  'storyboard',
  'qc',
  'render',
  'sound',
  'verify',
] as const

export type LaunchStage = (typeof LAUNCH_STAGES)[number]

export function stageIndex(stage?: string | null): number {
  if (!stage) return -1
  return LAUNCH_STAGES.indexOf(stage as LaunchStage)
}

export function launchStepState(
  idx: number,
  activeStage: string | null | undefined,
  status: string | null | undefined,
): 'complete' | 'current' | 'upcoming' {
  if (status === 'done') return 'complete'
  if (status === 'error' || status === 'cancelled') {
    const cur = stageIndex(activeStage)
    if (cur >= 0 && idx < cur) return 'complete'
    return idx === cur ? 'current' : 'upcoming'
  }
  const cur = stageIndex(activeStage)
  if (cur < 0) return idx === 0 && (status === 'queued' || status === 'running') ? 'current' : 'upcoming'
  if (idx < cur) return 'complete'
  if (idx === cur) return 'current'
  return 'upcoming'
}

export function formatDuration(sec?: number | null): string {
  if (sec == null || !Number.isFinite(sec)) return '—'
  return `${sec.toFixed(1)}s`
}

export function formatPercent(val?: number | null): string {
  if (val == null || !Number.isFinite(val)) return '—'
  return `${Math.round(val * 100)}%`
}

export function polarityClasses(polarity?: string | null): string {
  if (polarity === 'light') {
    return 'bg-[#eceef2] text-[#0b0b0c] border-[#cfd4de]'
  }
  if (polarity === 'accent') {
    return 'bg-brand/15 text-brand-soft border-brand/60'
  }
  return 'bg-[#16161a] text-ink border-hairline'
}

export function transitionArrow(dir?: string | null): string {
  if (dir === 'left') return '←'
  if (dir === 'right') return '→'
  if (dir === 'up') return '↑'
  if (dir === 'down') return '↓'
  if (dir === 'in') return '⊕'
  if (dir === 'out') return '⊖'
  return ''
}

export function canSubmitLaunch(input: {
  reference: File | null
  prompt: string
  url: string
  brandColor?: string
}): boolean {
  const hasInput = Boolean(input.reference || input.prompt.trim() || input.url.trim())
  if (!hasInput) return false
  const c = (input.brandColor || '').trim()
  if (c && !/^#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})$/.test(c)) return false
  return true
}

export function shotSummaryLabel(shot: LaunchShot): string {
  const p = shot.params || {}
  if (typeof p.headline === 'string' && p.headline) return p.headline
  if (typeof p.title === 'string' && p.title) return p.title
  if (typeof p.lead === 'string' && typeof p.tail === 'string' && (p.lead || p.tail)) {
    return `${p.lead} → ${p.tail}`.trim()
  }
  if (typeof p.text === 'string' && p.text) return p.text
  if (typeof p.trigger === 'string' && p.trigger) return p.trigger
  if (typeof p.query === 'string' && p.query) return p.query
  if (typeof p.name === 'string' && p.name) return p.name
  if (Array.isArray(p.lines) && p.lines.length) return String(p.lines[0])
  if (Array.isArray(p.words) && p.words.length) return String(p.words.join(' '))
  if (typeof p.label === 'string' && p.label) return p.label
  return shot.template
}

export function patchShotCopy(
  board: LaunchStoryboard,
  shotId: string,
  paramPatch: Record<string, unknown>,
  dur?: number,
): LaunchStoryboard {
  const shots = board.shots.map((s) => {
    if (s.id !== shotId) return s
    const nextParams = { ...(s.params || {}) }
    for (const [k, v] of Object.entries(paramPatch)) {
      if (v === undefined) continue
      nextParams[k] = v
    }
    return {
      ...s,
      ...(typeof dur === 'number' && Number.isFinite(dur) && dur >= 0.5 ? { dur } : {}),
      params: nextParams,
    }
  })

  // Keep sequential start times & total duration coherent when shot dur changes
  let cursor = 0
  const retimed = shots.map((s) => {
    const out = { ...s, start: Number(cursor.toFixed(4)) }
    cursor += Number(s.dur || 0)
    return out
  })
  return {
    ...board,
    duration: Number(cursor.toFixed(4)),
    shots: retimed,
  }
}
