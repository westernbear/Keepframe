import { useEffect, useState } from 'react'
import { Button } from '@/components/app/button'
import { useI18n } from '@/i18n'
import { api, postAgent, withQuery } from '@/lib/api'
import { AgentPanel, ChatLog, Composer, type Entry } from './chat'

type Props = {
  project: string
  scene: string
  phase: 'analyze' | 'review'
  version?: string | null
  frame?: number
  element?: string | null
  progress?: string
  onBusy?: (busy: boolean) => void
  onDraft?: (draft: boolean) => void
}

export function Guidance({ project, scene, phase, version, frame, element, progress, onBusy, onDraft }: Props) {
  const { T } = useI18n()
  const [entries, setEntries] = useState<Entry[]>([])
  const [loading, setLoading] = useState(true)
  const [sending, setSending] = useState(false)
  const [failed, setFailed] = useState<{ text: string; message: string } | null>(null)

  useEffect(() => {
    let active = true
    api(withQuery('/api/agent', { project, scene, phase })).then(({ turns }) => {
      if (!active) return
      const history: Entry[] = []
      for (const { user, turn } of turns || []) {
        if (user) history.push({ id: -history.length - 1, kind: 'user', text: user })
        if (turn.reply) history.push({ id: -history.length - 1, kind: 'agent', text: turn.reply })
      }
      setEntries(history)
    }).catch(() => { if (active) setFailed({ text: '', message: T('agent.failed') }) })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [project, scene, phase, T])

  async function ask(text: string, retry = false) {
    if (sending) return
    if (!retry) setEntries((list) => [...list, { id: list.length, kind: 'user', text, fresh: true }])
    setFailed(null)
    setSending(true)
    onBusy?.(true)
    try {
      const turn = await postAgent({ project, scene, phase, v: version, frame, element, message: text })
      setEntries((list) => [...list, { id: list.length, kind: 'agent', text: turn.reply, fresh: true }])
    } catch (err: any) {
      setFailed({ text, message: err.body?.error === 'agent_not_configured' ? T('guide.unavailable') : err.message || T('agent.failed') })
    } finally {
      setSending(false)
      onBusy?.(false)
    }
  }

  const label = phase === 'review'
    ? [T('workflow.review'), `${frame}f`, element].filter(Boolean).join(' · ')
    : progress || T('workflow.analyze')
  return (
    <AgentPanel label={label} className={phase === 'review'
      ? 'row-start-2 h-[400px] lg:col-span-2 xl:sticky xl:top-32 xl:col-span-1 xl:col-start-1 xl:row-start-1 xl:h-[max(400px,calc(100dvh-10rem))]'
      : 'h-[400px]'}>
      <ChatLog entries={entries} empty={entries.length ? null : T(`guide.prompt.${phase}`)} choices={{}} onChoose={() => {}} thinking={sending ? T('agent.thinking') : null} />
      <Composer phase={phase} onSend={ask} sending={loading || sending} onDraft={onDraft} />
      {failed && (
        <div role="alert" className="flex items-center gap-2 border-t border-hairline px-4 py-2 text-caption text-danger">
          <span className="min-w-0 break-words">{failed.message}</span>
          {failed.text && <Button size="sm" onClick={() => ask(failed.text, true)}>{T('common.retry')}</Button>}
        </div>
      )}
    </AgentPanel>
  )
}
