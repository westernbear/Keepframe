import {
  AlertCircle,
  Check,
  Download,
  Film,
  Image as ImageIcon,
  LayoutGrid,
  Loader2,
  Music,
  Play,
  RotateCcw,
  Upload,
  X,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router'
import { AppHeader } from '@/components/app/app-header'
import { Button } from '@/components/app/button'
import Alert from '@/components/smoothui/alert'
import Checkbox from '@/components/smoothui/checkbox'
import Input from '@/components/smoothui/input'
import Textarea from '@/components/smoothui/textarea'
import { errorText, useI18n } from '@/i18n'
import {
  type ApiError,
  type LaunchJob,
  type LaunchProjectDetail,
  type LaunchStoryboard,
  cancelJob,
  createLaunchProject,
  fetchJob,
  getLaunchProject,
  rerenderLaunchProject,
} from '@/lib/api'
import {
  LAUNCH_STAGES,
  canSubmitLaunch,
  formatDuration,
  formatPercent,
  launchStepState,
  patchShotCopy,
  polarityClasses,
  shotSummaryLabel,
  transitionArrow,
} from '@/lib/launch'
import { cn } from '@/lib/utils'

const EDITABLE_TEXT_FIELDS = ['headline', 'title', 'text', 'sub', 'tagline', 'body', 'label', 'cta'] as const

function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes <= 0) return '0 B'
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}

function errMessage(err: unknown): string {
  const apiErr = err as ApiError | undefined
  const body = apiErr?.body as Record<string, unknown> | undefined
  if (body && typeof body.message === 'string' && body.message) return body.message
  if (body && typeof body.error === 'string' && body.error) return errorText(body.error)
  if (err instanceof Error && err.message) return err.message
  return errorText('job_failed')
}

export default function Launch() {
  const { T } = useI18n()
  const [searchParams, setSearchParams] = useSearchParams()
  const projectId = searchParams.get('project') || ''

  // Input form state
  const [referenceFile, setReferenceFile] = useState<File | null>(null)
  const [prompt, setPrompt] = useState('')
  const [url, setUrl] = useState('')
  const [title, setTitle] = useState('')
  const [brandColor, setBrandColor] = useState('')
  const [logoFile, setLogoFile] = useState<File | null>(null)
  const [assetFiles, setAssetFiles] = useState<File[]>([])
  const [musicFile, setMusicFile] = useState<File | null>(null)
  const [witnessJson, setWitnessJson] = useState('')
  const [sound, setSound] = useState(true)
  const [demoLayout, setDemoLayout] = useState('auto')
  const [size, setSize] = useState('1920x1080')
  const [durationStr, setDurationStr] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [formError, setFormError] = useState<string | null>(null)

  const refInput = useRef<HTMLInputElement>(null)
  const logoInput = useRef<HTMLInputElement>(null)
  const assetsInput = useRef<HTMLInputElement>(null)
  const musicInput = useRef<HTMLInputElement>(null)

  // Project inspection state
  const [detail, setDetail] = useState<LaunchProjectDetail | null>(null)
  const [liveJob, setLiveJob] = useState<LaunchJob | null>(null)
  const [loadingProject, setLoadingProject] = useState(false)
  const [showSheet, setShowSheet] = useState(false)
  const [draftBoard, setDraftBoard] = useState<LaunchStoryboard | null>(null)
  const [selectedShotId, setSelectedShotId] = useState<string | null>(null)
  const [dirtyBoard, setDirtyBoard] = useState(false)
  const [rerendering, setRerendering] = useState(false)

  const loadProject = useCallback(async (pid: string) => {
    if (!pid) {
      setDetail(null)
      setLiveJob(null)
      setDraftBoard(null)
      setSelectedShotId(null)
      setDirtyBoard(false)
      return
    }
    setLoadingProject(true)
    setFormError(null)
    try {
      const data = await getLaunchProject(pid)
      setDetail(data)
      setLiveJob(data.job)
      setDraftBoard(data.storyboard)
      if (typeof data.project.sound === 'boolean') setSound(data.project.sound)
      if (typeof data.project.demo_layout === 'string') setDemoLayout(data.project.demo_layout)
      setSelectedShotId((prev) => {
        const shots = data.storyboard?.shots || []
        if (prev && shots.some((s) => s.id === prev)) return prev
        return shots[0]?.id ?? null
      })
      setDirtyBoard(false)
      setShowSheet(false)
    } catch (err) {
      setFormError(errMessage(err))
    } finally {
      setLoadingProject(false)
    }
  }, [])

  useEffect(() => {
    void loadProject(projectId)
  }, [projectId, loadProject])

  const activeJobId = liveJob?.id || (detail?.project?.job_id as string | undefined) || null
  const jobStatus = liveJob?.status || (detail?.project?.status as string | undefined) || ''
  const isJobActive = jobStatus === 'queued' || jobStatus === 'running'

  useEffect(() => {
    if (!projectId || !activeJobId || !isJobActive) return
    let cancelled = false
    const tick = async () => {
      try {
        const j = (await fetchJob(activeJobId)) as LaunchJob
        if (cancelled) return
        setLiveJob(j)
        if (j.status === 'done' || j.status === 'error' || j.status === 'cancelled') {
          await loadProject(projectId)
        }
      } catch {
        // Ignore transient polling error; next interval retries
      }
    }
    const timer = window.setInterval(() => void tick(), 1200)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [projectId, activeJobId, isJobActive, loadProject])

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    if (!canSubmitLaunch({ reference: referenceFile, prompt, url, brandColor })) return
    setSubmitting(true)
    setFormError(null)
    try {
      const fd = new FormData()
      if (referenceFile) fd.append('reference', referenceFile)
      if (prompt.trim()) fd.append('prompt', prompt.trim())
      if (url.trim()) fd.append('url', url.trim())
      if (title.trim()) fd.append('title', title.trim())
      if (brandColor.trim()) fd.append('brand_color', brandColor.trim())
      if (logoFile) fd.append('logo', logoFile)
      for (const f of assetFiles) fd.append('assets', f)
      if (musicFile) fd.append('music', musicFile)
      if (witnessJson.trim()) fd.append('demo_witnesses', witnessJson.trim())
      fd.append('sound', sound ? '1' : '0')
      fd.append('size', size)
      fd.append('demo_layout', demoLayout)
      if (durationStr.trim()) fd.append('duration', durationStr.trim())

      const res = await createLaunchProject(fd)
      setLiveJob(res.job)
      setSearchParams({ project: String(res.project.id) })
    } catch (err) {
      setFormError(errMessage(err))
    } finally {
      setSubmitting(false)
    }
  }

  const handleCancel = async () => {
    if (!activeJobId) return
    try {
      const res = (await cancelJob(activeJobId)) as LaunchJob
      setLiveJob(res)
    } catch (err) {
      setFormError(errMessage(err))
    }
  }

  const handleRerender = async () => {
    if (!projectId || !draftBoard) return
    setRerendering(true)
    setFormError(null)
    try {
      const res = await rerenderLaunchProject(projectId, { board: draftBoard, sound })
      setLiveJob(res.job)
      setDetail((prev) => (prev ? { ...prev, project: res.project, job: res.job } : prev))
      setDirtyBoard(false)
    } catch (err) {
      setFormError(errMessage(err))
    } finally {
      setRerendering(false)
    }
  }

  const handleReset = () => {
    setFormError(null)
    setSearchParams({})
  }

  const selectedShot = useMemo(() => {
    if (!draftBoard?.shots?.length) return null
    return draftBoard.shots.find((s) => s.id === selectedShotId) || draftBoard.shots[0]
  }, [draftBoard, selectedShotId])
  const relatedResultRects: Array<Array<number | null>> = selectedShot?.params.demo?.focus?.related_result_rects ?? []
  function setRelatedResultRects(related_result_rects: Array<Array<number | null>>) {
    if (!selectedShot?.params.demo?.focus) return
    const demo = { ...selectedShot.params.demo, focus: { ...selectedShot.params.demo.focus, related_result_rects } }
    setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
    setDirtyBoard(true)
  }


  const bp = detail?.blueprint
  const ver = detail?.verification
  const artifacts = detail?.artifacts || {}
  const videoSrc = artifacts['out.mp4'] || ''
  const sheetSrc = artifacts['contact_sheet.jpg'] || ''

  const canSubmit = canSubmitLaunch({ reference: referenceFile, prompt, url, brandColor }) && !submitting && !isJobActive
  const activeStage = liveJob?.stage || (detail?.project?.status === 'done' ? 'verify' : null)
  const displayStatus = liveJob?.status || (detail?.project?.status as string | undefined) || ''
  const displayError = formError || (displayStatus === 'error' && (liveJob?.error || detail?.project?.error) ? errorText(String(liveJob?.error || detail?.project?.error)) : null)

  return (
    <div className="min-h-dvh bg-canvas text-ink">
      <AppHeader
        context={
          projectId ? (
            <div className="flex min-w-0 items-center gap-2 text-caption">
              <span className="truncate font-medium text-ink">{detail?.project?.title || projectId}</span>
              <span className="rounded-md bg-surface-2 px-1.5 py-0.5 font-mono text-micro text-ink-muted ring-1 ring-inset ring-hairline">
                {projectId}
              </span>
            </div>
          ) : undefined
        }
        actions={
          projectId ? (
            <Button tone="ghost" size="sm" onClick={handleReset} data-launch-reset>
              <RotateCcw className="size-3.5" aria-hidden />
              <span>{T('launch.newRun')}</span>
            </Button>
          ) : undefined
        }
      />

      <main className="mx-auto max-w-[1600px] px-4 py-6 md:px-6">
        <div className="mb-6 flex flex-wrap items-end justify-between gap-4 border-b border-hairline-soft pb-4">
          <div className="space-y-1">
            <h1 className="m-0 font-display text-headline font-semibold tracking-[-0.015em]" data-launch-title>
              {T('launch.title')}
            </h1>
            <p className="m-0 max-w-2xl text-body-sm text-ink-muted">{T('launch.subtitle')}</p>
          </div>
          {displayStatus && (
            <div className="flex items-center gap-2 font-mono text-caption" data-launch-status>
              <span className="text-ink-muted">{projectId}</span>
              <span
                className={cn(
                  'rounded-md px-2 py-0.5 text-micro font-medium ring-1 ring-inset',
                  displayStatus === 'done' && 'bg-success/10 text-success ring-success/30',
                  (displayStatus === 'queued' || displayStatus === 'running') && 'bg-brand/10 text-brand-soft ring-brand/40',
                  displayStatus === 'error' && 'bg-danger/10 text-danger ring-danger/30',
                  displayStatus === 'cancelled' && 'bg-surface-2 text-ink-muted ring-hairline',
                )}
              >
                {T(`status.${displayStatus}`) !== `status.${displayStatus}` ? T(`status.${displayStatus}`) : displayStatus}
              </span>
            </div>
          )}
        </div>

        <div className="grid gap-6 lg:grid-cols-[minmax(360px,440px)_minmax(0,1fr)] lg:items-start">
          {/* Left column: Inputs & brand assets */}
          <form onSubmit={handleSubmit} className="space-y-4 rounded-lg border border-hairline bg-surface-1 p-5" data-launch-form>
            <div className="flex items-center justify-between border-b border-hairline-soft pb-3">
              <h2 className="m-0 text-body-sm font-semibold text-ink">{T('launch.inputs')}</h2>
              <span className="font-mono text-micro text-ink-muted">MP4 · IMG · SVG · URL</span>
            </div>

            {displayError && (
              <Alert variant="destructive" icon={<AlertCircle className="size-4" />} data-launch-error>
                {displayError}
              </Alert>
            )}

            {/* Reference video picker */}
            <div className="space-y-1.5">
              <label className="block text-caption font-medium text-ink" htmlFor="launch-ref-input">
                {T('launch.referenceLabel')}
              </label>
              <input
                ref={refInput}
                id="launch-ref-input"
                data-launch-ref
                type="file"
                accept="video/mp4,video/quicktime,video/webm,video/x-matroska,.mp4,.mov,.webm,.mkv"
                className="sr-only"
                onChange={(e) => setReferenceFile(e.target.files?.[0] || null)}
              />
              <div className="flex items-center justify-between gap-2 rounded-md border border-dashed border-hairline bg-surface-2/70 px-3 py-2.5">
                <div className="flex min-w-0 items-center gap-2.5">
                  <Film className="size-4 shrink-0 text-brand" aria-hidden />
                  {referenceFile ? (
                    <div className="min-w-0">
                      <div className="truncate text-caption font-medium text-ink">{referenceFile.name}</div>
                      <div className="font-mono text-micro text-ink-muted">{formatBytes(referenceFile.size)}</div>
                    </div>
                  ) : (
                    <span className="truncate text-caption text-ink-muted">{T('launch.referenceHint')}</span>
                  )}
                </div>
                <div className="flex shrink-0 items-center gap-1.5">
                  {referenceFile && (
                    <Button
                      type="button"
                      tone="ghost"
                      size="icon-sm"
                      aria-label={T('launch.referenceClear')}
                      onClick={() => {
                        setReferenceFile(null)
                        if (refInput.current) refInput.current.value = ''
                      }}
                    >
                      <X className="size-3.5" aria-hidden />
                    </Button>
                  )}
                  <Button type="button" tone="secondary" size="sm" onClick={() => refInput.current?.click()}>
                    <Upload className="size-3.5" aria-hidden />
                    <span>{T('launch.referencePick')}</span>
                  </Button>
                </div>
              </div>
            </div>

            {/* Free-form prompt */}
            <div className="space-y-1.5">
              <label className="block text-caption font-medium text-ink" htmlFor="launch-prompt-input">
                {T('launch.promptLabel')}
              </label>
              <Textarea
                id="launch-prompt-input"
                data-launch-prompt
                rows={5}
                value={prompt}
                onChange={(e) => setPrompt(e.target.value)}
                placeholder={T('launch.promptPlaceholder')}
                className="border-hairline bg-surface-2 text-ink placeholder:text-ink-muted/70"
              />
            </div>

            {/* URL + Optional Title */}
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <label className="block text-caption font-medium text-ink" htmlFor="launch-url-input">
                  {T('launch.urlLabel')}
                </label>
                <Input
                  id="launch-url-input"
                  data-launch-url
                  type="url"
                  value={url}
                  onChange={(e) => setUrl(e.target.value)}
                  placeholder="https://your-saas.com"
                  className="border-hairline bg-surface-2 text-ink"
                />
              </div>
              <div className="space-y-1.5">
                <label className="block text-caption font-medium text-ink" htmlFor="launch-title-input">
                  {T('launch.titleLabel')}
                </label>
                <Input
                  id="launch-title-input"
                  data-launch-title-input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="CloudPulse"
                  className="border-hairline bg-surface-2 text-ink"
                />
              </div>
            </div>

            {/* Brand Color + Aspect + Duration */}
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1.5">
                <label className="block text-caption font-medium text-ink" htmlFor="launch-color-input">
                  {T('launch.colorLabel')}
                </label>
                <div className="flex items-center gap-1.5">
                  <input
                    type="color"
                    aria-label={T('launch.colorLabel')}
                    value={/^#[0-9a-fA-F]{6}$/.test(brandColor) ? brandColor : '#5b6cff'}
                    onChange={(e) => setBrandColor(e.target.value)}
                    className="h-9 w-9 shrink-0 cursor-pointer rounded-md border border-hairline bg-surface-2 p-0.5"
                  />
                  <Input
                    id="launch-color-input"
                    data-launch-color
                    value={brandColor}
                    onChange={(e) => setBrandColor(e.target.value)}
                    placeholder="#10b981"
                    className="border-hairline bg-surface-2 font-mono text-micro text-ink"
                  />
                </div>
              </div>
              <div className="space-y-1.5">
                <label className="block text-caption font-medium text-ink" htmlFor="launch-size-select">
                  {T('launch.aspectLabel')}
                </label>
                <select
                  id="launch-size-select"
                  data-launch-size
                  value={size}
                  onChange={(e) => setSize(e.target.value)}
                  className="h-9 w-full rounded-md border border-hairline bg-surface-2 px-2.5 font-mono text-micro text-ink outline-none focus-visible:border-brand"
                >
                  <option value="1920x1080">16:9 · 1920×1080</option>
                  <option value="1080x1080">1:1 · 1080×1080</option>
                  <option value="1080x1920">9:16 · 1080×1920</option>
                </select>
              </div>
              <div className="space-y-1.5">
                <label className="block text-caption font-medium text-ink" htmlFor="launch-dur-input">
                  {T('launch.durationLabel')}
                </label>
                <Input
                  id="launch-dur-input"
                  data-launch-duration
                  type="number"
                  min={5}
                  max={60}
                  step="0.5"
                  value={durationStr}
                  onChange={(e) => setDurationStr(e.target.value)}
                  placeholder="auto"
                  className="border-hairline bg-surface-2 font-mono text-micro text-ink"
                />
              </div>
            </div>

            <label className="grid gap-1.5 text-caption font-medium text-ink">
              {T('launch.selection.label')}
              <select data-launch-demo-layout value={demoLayout} onChange={(e) => setDemoLayout(e.target.value)}
                className="h-9 w-full rounded-md border border-hairline bg-surface-2 px-2.5 text-caption text-ink focus-visible:border-brand">
                {(['auto', 'proof', 'context', 'reference'] as const).map((mode) => (
                  <option key={mode} value={mode}>{T(`launch.selection.${mode}`)}</option>
                ))}
              </select>
            </label>

            {/* Logo + Assets */}
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="space-y-1.5">
                <span className="block text-caption font-medium text-ink">{T('launch.logoLabel')}</span>
                <input
                  ref={logoInput}
                  data-launch-logo
                  type="file"
                  accept="image/png,image/jpeg,image/webp,image/svg+xml,.png,.jpg,.jpeg,.webp,.svg"
                  className="sr-only"
                  onChange={(e) => setLogoFile(e.target.files?.[0] || null)}
                />
                <div className="flex items-center justify-between gap-2 rounded-md border border-hairline bg-surface-2 px-2.5 py-1.5">
                  <button
                    type="button"
                    onClick={() => logoInput.current?.click()}
                    className="flex min-w-0 flex-1 items-center gap-2 text-left text-micro text-ink-muted hover:text-ink"
                  >
                    <ImageIcon className="size-3.5 shrink-0" aria-hidden />
                    <span className="truncate">{logoFile ? logoFile.name : 'SVG / PNG'}</span>
                  </button>
                  {logoFile && (
                    <button
                      type="button"
                      aria-label={T('launch.referenceClear')}
                      onClick={() => {
                        setLogoFile(null)
                        if (logoInput.current) logoInput.current.value = ''
                      }}
                      className="text-ink-muted hover:text-ink"
                    >
                      <X className="size-3.5" aria-hidden />
                    </button>
                  )}
                </div>
              </div>

              <div className="space-y-1.5">
                <span className="block text-caption font-medium text-ink">{T('launch.musicLabel')}</span>
                <input
                  ref={musicInput}
                  data-launch-music
                  type="file"
                  accept="audio/*,.mp3,.wav,.ogg,.m4a,.aac"
                  className="sr-only"
                  onChange={(e) => setMusicFile(e.target.files?.[0] || null)}
                />
                <div className="flex items-center justify-between gap-2 rounded-md border border-hairline bg-surface-2 px-2.5 py-1.5">
                  <button
                    type="button"
                    onClick={() => musicInput.current?.click()}
                    className="flex min-w-0 flex-1 items-center gap-2 text-left text-micro text-ink-muted hover:text-ink"
                  >
                    <Music className="size-3.5 shrink-0" aria-hidden />
                    <span className="truncate">{musicFile ? musicFile.name : 'MP3 / WAV'}</span>
                  </button>
                  {musicFile && (
                    <button
                      type="button"
                      aria-label={T('launch.referenceClear')}
                      onClick={() => {
                        setMusicFile(null)
                        if (musicInput.current) musicInput.current.value = ''
                      }}
                      className="text-ink-muted hover:text-ink"
                    >
                      <X className="size-3.5" aria-hidden />
                    </button>
                  )}
                </div>
              </div>
            </div>

            <details className="rounded-md border border-hairline-soft p-2">
              <summary className="cursor-pointer text-micro font-medium text-ink">{T('launch.demo.importPlan')}</summary>
              <label className="mt-2 grid gap-1 text-micro text-ink-muted">
                {T('launch.demo.importPlanHelp')}
                <textarea data-launch-witness-json className="min-h-20 rounded border border-hairline-soft bg-surface-1 p-2 font-mono"
                  maxLength={60000} spellCheck={false} value={witnessJson} onChange={e=>setWitnessJson(e.target.value)} />
              </label>
            </details>

            {/* Multi-asset UI images & demo clips */}
            <div className="space-y-1.5">
              <div className="flex items-center justify-between">
                <span className="text-caption font-medium text-ink">{T('launch.assetsLabel')}</span>
                <Button type="button" tone="ghost" size="sm" onClick={() => assetsInput.current?.click()}>
                  <Upload className="size-3.5" aria-hidden />
                  <span>+</span>
                </Button>
              </div>
              <input
                ref={assetsInput}
                data-launch-assets
                type="file"
                multiple
                accept="image/*,.svg,video/*"
                className="sr-only"
                onChange={(e) => {
                  const files = e.target.files ? [...e.target.files] : []
                  if (files.length) setAssetFiles((prev) => [...prev, ...files])
                }}
              />
              {assetFiles.length === 0 ? (
                <button
                  type="button"
                  onClick={() => assetsInput.current?.click()}
                  className="w-full rounded-md border border-dashed border-hairline bg-surface-2/50 px-3 py-2 text-left text-micro text-ink-muted hover:border-ink-muted hover:text-ink"
                >
                  {T('launch.assetsHint')}
                </button>
              ) : (
                <ul className="m-0 flex flex-wrap gap-1.5 p-0 list-none">
                  {assetFiles.map((f, idx) => (
                    <li
                      key={`${f.name}-${idx}`}
                      className="flex items-center gap-1.5 rounded-md border border-hairline bg-surface-2 px-2 py-1 text-micro"
                    >
                      <span className="font-mono text-brand">{f.type.startsWith('video/') ? 'CLIP' : 'IMG'}</span>
                      <span className="max-w-[160px] truncate text-ink">{f.name}</span>
                      <button
                        type="button"
                        onClick={() => setAssetFiles((prev) => prev.filter((_, i) => i !== idx))}
                        className="text-ink-muted hover:text-ink"
                        aria-label={T('launch.referenceClear')}
                      >
                        <X className="size-3" aria-hidden />
                      </button>
                    </li>
                  ))}
                </ul>
              )}
            </div>

            {/* Sound checkbox */}
            <label className="flex cursor-pointer items-center gap-2.5 text-caption text-ink">
              <Checkbox checked={sound} onCheckedChange={setSound} id="launch-sound-check" />
              <span>{T('launch.soundLabel')}</span>
            </label>

            <div className="flex items-center gap-2 pt-1">
              <Button type="submit" tone="primary" className="flex-1" disabled={!canSubmit} data-launch-submit>
                {submitting ? (
                  <>
                    <Loader2 className="size-4 animate-spin" aria-hidden />
                    <span>{T('launch.submitting')}</span>
                  </>
                ) : (
                  <>
                    <Play className="size-4" aria-hidden />
                    <span>{T('launch.submit')}</span>
                  </>
                )}
              </Button>
              {isJobActive && (
                <Button type="button" tone="danger" onClick={handleCancel} data-launch-cancel>
                  {T('launch.cancel')}
                </Button>
              )}
            </div>
          </form>

          {/* Right column: Pipeline Progress + Measured Blueprint + Player + Verification + Shot Editor */}
          <div className="min-w-0 space-y-5">
            {/* 7-stage ruled progress track */}
            <section className="rounded-lg border border-hairline bg-surface-1 p-4" data-launch-stages>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h2 className="m-0 text-caption font-semibold text-ink">{T('launch.stagesTitle')}</h2>
                {liveJob?.detail && (
                  <span className="font-mono text-micro text-brand tabular-nums">{liveJob.detail}</span>
                )}
              </div>
              <ol className="m-0 grid grid-cols-2 gap-2 p-0 list-none sm:grid-cols-4 xl:grid-cols-7">
                {LAUNCH_STAGES.map((st, idx) => {
                  const state = projectId ? launchStepState(idx, activeStage, displayStatus) : 'upcoming'
                  return (
                    <li
                      key={st}
                      data-stage={st}
                      data-state={state}
                      className={cn(
                        'flex items-center gap-2 rounded-md border px-2.5 py-2 text-micro transition-colors',
                        state === 'complete' && 'border-success/40 bg-success/10 text-ink',
                        state === 'current' && 'border-brand/70 bg-brand/10 text-brand-soft',
                        state === 'upcoming' && 'border-hairline bg-surface-2/60 text-ink-muted',
                      )}
                    >
                      <span
                        className={cn(
                          'grid size-5 shrink-0 place-items-center rounded-full font-mono text-[11px] font-semibold',
                          state === 'complete' && 'bg-success text-black',
                          state === 'current' && 'bg-brand text-black',
                          state === 'upcoming' && 'bg-surface-3 text-ink-muted',
                        )}
                      >
                        {state === 'complete' ? <Check className="size-3" strokeWidth={3} aria-hidden /> : idx + 1}
                      </span>
                      <span className="truncate font-medium">{T(`launch.stage.${st}`)}</span>
                    </li>
                  )
                })}
              </ol>
            </section>

            {/* Empty / waiting state */}
            {!projectId && (
              <section className="rounded-lg border border-dashed border-hairline bg-surface-1/60 p-8 text-center" data-launch-empty>
                <h3 className="m-0 mb-2 text-body font-semibold text-ink">{T('launch.emptyTitle')}</h3>
                <p className="m-0 mx-auto max-w-xl text-body-sm text-ink-muted">{T('launch.emptyBody')}</p>
              </section>
            )}

            {loadingProject && !detail && (
              <div className="flex items-center gap-2 rounded-lg border border-hairline bg-surface-1 p-6 text-caption text-ink-muted">
                <Loader2 className="size-4 animate-spin text-brand" aria-hidden />
                <span>{T('launch.loading')}</span>
              </div>
            )}

            {/* Output Player */}
            {videoSrc && (
              <section className="rounded-lg border border-hairline bg-surface-1 p-4 space-y-3" data-launch-player>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="m-0 text-body-sm font-semibold text-ink">{T('launch.playerTitle')}</h2>
                  <div className="flex flex-wrap items-center gap-2">
                    {sheetSrc && (
                      <Button type="button" tone="secondary" size="sm" onClick={() => setShowSheet((v) => !v)}>
                        <LayoutGrid className="size-3.5" aria-hidden />
                        <span>{T('launch.toggleSheet')}</span>
                      </Button>
                    )}
                    <Button tone="secondary" size="sm" asChild>
                      <a href={videoSrc} download={`${projectId || 'launch'}.mp4`}>
                        <Download className="size-3.5" aria-hidden />
                        <span>{T('launch.downloadMp4')}</span>
                      </a>
                    </Button>
                  </div>
                </div>
                <div className="overflow-hidden rounded-md border border-hairline bg-black">
                  <video
                    key={videoSrc}
                    controls
                    preload="metadata"
                    poster={sheetSrc || undefined}
                    src={videoSrc}
                    className="block max-h-[540px] w-full object-contain"
                  />
                </div>
                {showSheet && sheetSrc && (
                  <div className="overflow-hidden rounded-md border border-hairline bg-black p-2">
                    <img src={sheetSrc} alt={T('launch.toggleSheet')} className="w-full rounded-sm object-contain" />
                  </div>
                )}
              </section>
            )}

            {detail?.storyboard?.workflow && detail.storyboard.duration + 0.1 < detail.storyboard.workflow.requested_duration_s && (
              <p className="m-0 rounded-md bg-surface-2 p-3 text-caption text-ink" data-launch-duration-note>
                {T('launch.selection.shorter')}{' '}
                {detail.storyboard.duration.toFixed(1)}s / {detail.storyboard.workflow.requested_duration_s.toFixed(1)}s
              </p>
            )}

            {/* Verification Scorecard */}
            {ver && (
              <section className="rounded-lg border border-hairline bg-surface-1 p-4 space-y-3" data-launch-scorecard>
                <div className="flex items-center justify-between border-b border-hairline-soft pb-2.5">
                  <h2 className="m-0 text-body-sm font-semibold text-ink">{T('launch.verifyTitle')}</h2>
                  <span
                    className={cn(
                      'rounded-md px-2 py-0.5 font-mono text-micro font-semibold ring-1 ring-inset',
                      ver.passed ? 'bg-success/10 text-success ring-success/30' : 'bg-danger/10 text-danger ring-danger/30',
                    )}
                  >
                    {ver.passed ? T('launch.verify.technicalPass') : T('launch.verify.fail')}
                  </span>
                </div>
                <p className="m-0 text-micro text-ink-muted">{T('launch.verify.previewNote')}</p>
                {ver.craft?.demo_read_failures?.map(({ shot, phase, held, need }) => (
                  <p key={`${shot}:${phase}`} className="m-0 text-caption text-danger" data-launch-demo-read>
                    {shot} · {T(`launch.demo.${phase}`)}: {held.toFixed(2)}s / {need.toFixed(2)}s
                  </p>
                ))}
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5">
                    <div className="text-micro text-ink-muted">{T('launch.verify.style')}</div>
                    <div className="mt-1 font-mono text-body font-semibold text-brand tabular-nums">
                      {ver.style_fidelity?.checked ? formatPercent(ver.style_fidelity.style_fidelity_score) : '—'}
                    </div>
                  </div>
                  <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5">
                    <div className="text-micro text-ink-muted">{T('launch.verify.polarity')}</div>
                    <div className="mt-1 font-mono text-body font-semibold text-brand tabular-nums">
                      {ver.style_fidelity?.checked ? formatPercent(ver.style_fidelity.polarity_arc_match) : '—'}
                    </div>
                  </div>
                  <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5">
                    <div className="text-micro text-ink-muted">{T('launch.verify.originality')}</div>
                    <div className="mt-1 font-mono text-body font-semibold text-brand tabular-nums">
                      {formatPercent(ver.originality?.originality_score)}
                    </div>
                  </div>
                  <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5">
                    <div className="text-micro text-ink-muted">{T('launch.verify.assets')}</div>
                    <div className="mt-1 font-mono text-body font-semibold text-brand tabular-nums">
                      {`${ver.brand?.user_assets_used ?? 0} / ${ver.brand?.user_assets_total ?? 0}`}
                    </div>
                  </div>
                  {ver.product_motion?.checked && ver.product_motion.required && (
                    <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5" data-launch-product-motion>
                      <div className="text-micro text-ink-muted">{T('launch.verify.productMotion')}</div>
                      <div className="mt-1 font-mono text-body-sm text-ink tabular-nums">
                        {ver.product_motion.ok ? T('launch.verify.pass') : T('launch.verify.fail')}
                        {' · '}{ver.product_motion.shots.filter((shot) => shot.visible_samples >= 2 && shot.distinct_frames >= 2).length} / {ver.product_motion.shots.length}
                      </div>
                    </div>
                  )}
                  {ver.native_readability?.checked && (
                    <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5 sm:col-span-2" data-launch-native-readability>
                      <div className="text-micro text-ink-muted">{T('launch.nativeRead.title')}</div>
                      <ul className="mt-1 space-y-1 text-body-sm text-ink">
                        {ver.native_readability.labels.map((label,i) => (
                          <li key={`${label.shot_id}:${i}`}>
                            <span className="font-medium">{label.text}</span>
                            {' · '}{T(`launch.nativeRead.${label.state}`)}
                            {' · '}{label.display_width_px}px
                          </li>
                        ))}
                      </ul>
                    </div>
                  )}
                  <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5">
                    <div className="text-micro text-ink-muted">{T('launch.verify.cadence')}</div>
                    <div className="mt-1 font-mono text-body-sm text-ink tabular-nums">
                      {ver.style_fidelity?.cadence_gap != null ? ver.style_fidelity.cadence_gap.toFixed(3) : '—'}
                    </div>
                  </div>
                  <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5">
                    <div className="text-micro text-ink-muted">{T('launch.verify.brand')}</div>
                    <div className="mt-1 font-mono text-body-sm text-ink tabular-nums">
                      {ver.brand?.ok ? 'OK' : 'CHECK'} · {String(ver.brand?.language || '—').toUpperCase()}
                    </div>
                  </div>
                  <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5">
                    <div className="text-micro text-ink-muted">{T('launch.verify.deadAir')}</div>
                    <div className="mt-1 font-mono text-body-sm text-ink tabular-nums">
                      {formatPercent(ver.craft?.dead_air_frac)}
                    </div>
                  </div>
                  <div className="rounded-md border border-hairline bg-surface-2/70 p-2.5">
                    <div className="text-micro text-ink-muted">{T('launch.verify.audio')}</div>
                    <div className="mt-1 font-mono text-body-sm text-ink tabular-nums">
                      {ver.craft?.audio?.lufs != null ? `${ver.craft.audio.lufs.toFixed(1)} LUFS` : (ver.craft?.audio?.has_audio ? 'AAC' : '—')}
                    </div>
                  </div>
                </div>
              </section>
            )}

            {/* Measured Reference Blueprint */}
            {bp && (
              <section className="rounded-lg border border-hairline bg-surface-1 p-4 space-y-3" data-launch-blueprint>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline-soft pb-2.5">
                  <h2 className="m-0 text-body-sm font-semibold text-ink">{T('launch.blueprintTitle')}</h2>
                  <div className="flex flex-wrap gap-4 font-mono text-micro tabular-nums">
                    <span>
                      <span className="text-ink-muted">{T('launch.metric.shots')} </span>
                      <span className="text-brand">{bp.n_shots ?? bp.shots?.length ?? 0}</span>
                    </span>
                    <span>
                      <span className="text-ink-muted">{T('launch.metric.asl')} </span>
                      <span className="text-brand">{formatDuration(bp.asl)}</span>
                    </span>
                    <span>
                      <span className="text-ink-muted">{T('launch.metric.theme')} </span>
                      <span className="text-brand">{bp.theme_mode || '—'}</span>
                    </span>
                    <span>
                      <span className="text-ink-muted">{T('launch.metric.ease')} </span>
                      <span className="text-brand">{bp.motion_grammar?.dominant_ease || '—'}</span>
                    </span>
                    <span>
                      <span className="text-ink-muted">{T('launch.metric.camera')} </span>
                      <span className="text-brand">{formatPercent(bp.global_motion_share)}</span>
                    </span>
                  </div>
                </div>
                {bp.shots && bp.shots.length > 0 && (
                  <div className="flex w-full gap-1 overflow-x-auto pb-1">
                    {bp.shots.map((s) => (
                      <div
                        key={s.index}
                        style={{ flexGrow: Math.max(0.5, s.rel_dur || 1), minWidth: '64px' }}
                        className={cn(
                          'rounded-md border px-2 py-1.5 text-micro',
                          polarityClasses(s.polarity),
                        )}
                      >
                        <div className="flex items-center justify-between gap-1 font-mono text-[11px]">
                          <span>#{s.index + 1}</span>
                          <span>{formatDuration(s.dur_s)}</span>
                        </div>
                        <div className="truncate font-medium">{s.archetype}</div>
                        <div className="truncate font-mono text-[11px] opacity-80">
                          {s.transition_in?.type || 'cut'} {transitionArrow(s.transition_in?.dir)}
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </section>
            )}

            {/* Interactive Storyboard Copy Editor & Re-render */}
            {draftBoard && draftBoard.shots.length > 0 && (
              <section className="rounded-lg border border-hairline bg-surface-1 p-4 space-y-3" data-launch-storyboard>
                <div className="flex flex-wrap items-center justify-between gap-2 border-b border-hairline-soft pb-2.5">
                  <h2 className="m-0 text-body-sm font-semibold text-ink">{T('launch.storyboardTitle')}</h2>
                  <Button
                    type="button"
                    tone={dirtyBoard ? 'primary' : 'secondary'}
                    size="sm"
                    disabled={rerendering || isJobActive}
                    onClick={handleRerender}
                    data-launch-rerender
                  >
                    {rerendering ? <Loader2 className="size-3.5 animate-spin" aria-hidden /> : <RotateCcw className="size-3.5" aria-hidden />}
                    <span>{rerendering ? T('launch.rerendering') : T('launch.rerender')}</span>
                  </Button>
                </div>

                <div className="flex flex-wrap gap-1.5">
                  {draftBoard.shots.map((shot) => {
                    const selected = selectedShot?.id === shot.id
                    return (
                      <button
                        key={shot.id}
                        type="button"
                        onClick={() => setSelectedShotId(shot.id)}
                        data-shot-tab={shot.id}
                        className={cn(
                          'rounded-md border px-2.5 py-1.5 text-left transition-colors',
                          selected
                            ? 'border-brand bg-brand/10 text-ink'
                            : 'border-hairline bg-surface-2 text-ink-muted hover:text-ink',
                        )}
                      >
                        <div className="flex items-center gap-1.5 font-mono text-[11px]">
                          <span className={selected ? 'text-brand font-semibold' : ''}>{shot.id}</span>
                          <span>{shot.sequence ? shot.sequence.index + "/" + shot.sequence.count : shot.template}</span>
                          <span>· {shot.dur.toFixed(1)}s</span>
                        </div>
                        <div className="max-w-[160px] truncate text-micro text-ink">{shotSummaryLabel(shot)}</div>
                      </button>
                    )
                  })}
                </div>

                {selectedShot && (
                  <div className="grid gap-3 rounded-md border border-hairline-soft bg-surface-2/60 p-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <label className="block font-mono text-micro text-ink-muted" htmlFor="shot-dur-edit">
                        {T('launch.field.dur')}
                      </label>
                      <Input
                        id="shot-dur-edit"
                        type="number"
                        min={0.6}
                        max={20}
                        step="0.1"
                        value={selectedShot.dur}
                        onChange={(e) => {
                          const v = Number.parseFloat(e.target.value)
                          if (!Number.isFinite(v)) return
                          setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, {}, v) : prev))
                          setDirtyBoard(true)
                        }}
                        className="border-hairline bg-surface-1 font-mono text-micro text-ink"
                      />
                    </div>

                    {selectedShot.evidence?.reference && (
                      <p className="m-0 rounded-md bg-surface-1 px-2.5 py-2 text-micro text-ink-muted sm:col-span-2"
                         data-launch-reference-evidence>
                        {T('launch.demo.reference')} · {selectedShot.evidence.reference.interval_s.map((x) => x.toFixed(2)).join(' → ')}s
                      </p>
                    )}

                    {selectedShot.template === 'ui_clip' && selectedShot.evidence?.product && (
                      <fieldset className="grid gap-2 rounded-md border border-hairline bg-surface-1 p-2.5 sm:col-span-2 sm:grid-cols-2">
                        <legend className="px-1 text-micro font-medium text-ink">{T('launch.demo.recording')}</legend>
                        <p className="m-0 text-micro text-ink-muted sm:col-span-2">
                          {selectedShot.evidence.product.duration_s.toFixed(2)}s · {selectedShot.evidence.product.frame_count} {T('launch.demo.sampled')}
                        </p>
                        {(['in_s', 'out_s', 'outcome_at_s', 'end_hold_s', 'action', 'outcome', 'takeaway'] as const).map((key) => (
                          <label key={key} className="grid gap-1 text-micro text-ink-muted">
                            {T(`launch.demo.${key}`)}
                            <Input
                              data-launch-demo={key}
                              type={key.endsWith('_s') ? 'number' : 'text'}
                              min={key.endsWith('_s') ? 0 : undefined}
                              max={key === 'end_hold_s' ? 2 : key.endsWith('_s') ? selectedShot.evidence?.product?.duration_s : undefined}
                              step={key.endsWith('_s') ? '0.01' : undefined}
                              maxLength={key.endsWith('_s') ? undefined : 72}
                              value={selectedShot.params.demo?.[key] ?? ''}
                              onChange={(e) => {
                                const raw = e.target.value
                                if (key.endsWith('_s') && !raw && key !== 'outcome_at_s') return
                                const val = key.endsWith('_s') ? (raw ? Number(raw) : null) : raw
                                const demo = { ...selectedShot.params.demo, [key]: val }
                                setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                setDirtyBoard(true)
                              }}
                            />
                          </label>
                        ))}
                        <div className="grid gap-2 rounded-md border border-hairline-soft p-2.5 sm:col-span-2">
                          <label className="flex items-center gap-2 text-micro text-ink">
                            <input
                              type="checkbox" data-launch-focus-enable
                              checked={Boolean(selectedShot.params.demo?.focus)}
                              onChange={(e) => {
                                const focus = e.target.checked ? { at_s: null, rect: [null, null, null, null] } : null
                                const demo = { ...selectedShot.params.demo, focus,
                                  tighten_setup: focus ? selectedShot.params.demo?.tighten_setup : false,
                                  opening: focus ? selectedShot.params.demo?.opening : null }
                                setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                setDirtyBoard(true)
                              }}
                            />
                            {T('launch.demo.focus')}
                          </label>
                          {selectedShot.params.demo?.focus && (
                            <div className="grid gap-2 sm:grid-cols-2">
                              <p className="m-0 text-micro text-ink-muted sm:col-span-2">{T('launch.demo.focusHelp')}</p>
                              <label className="grid gap-1 text-micro text-ink-muted sm:col-span-2">
                                {T('launch.demo.focusTime')}
                                <Input data-launch-focus-time type="number" min={0} step="0.01"
                                  max={selectedShot.evidence?.product?.duration_s}
                                  value={selectedShot.params.demo.focus.at_s ?? ''}
                                  onChange={(e) => {
                                    const at_s = e.target.value === '' ? null : Number(e.target.value)
                                    const demo = { ...selectedShot.params.demo, focus: { ...selectedShot.params.demo.focus, at_s } }
                                    setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                    setDirtyBoard(true)
                                  }}
                                />
                              </label>
                              {(['x', 'y', 'width', 'height'] as const).map((key, i) => {
                                const value = selectedShot.params.demo.focus.rect[i]
                                return (
                                  <label key={key} className="grid gap-1 text-micro text-ink-muted">
                                    {T(`launch.demo.focus_${key}`)}
                                    <Input data-launch-focus-coordinate={key} type="number" min={0} max={100} step="0.1"
                                      value={value == null ? '' : Number((100 * value).toFixed(3))}
                                      onChange={(e) => {
                                        const rect = [...selectedShot.params.demo.focus.rect]
                                        rect[i] = e.target.value === '' ? null : Number(e.target.value) / 100
                                        const demo = { ...selectedShot.params.demo, focus: { ...selectedShot.params.demo.focus, rect } }
                                        setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                        setDirtyBoard(true)
                                      }}
                                    />
                                  </label>
                                )
                              })}
                              <label className="flex items-center gap-2 text-micro text-ink sm:col-span-2">
                                <input type="checkbox" data-launch-result-enable
                                  checked={Boolean(selectedShot.params.demo.focus.result_rect)}
                                  onChange={(e) => {
                                    const result_rect = e.target.checked ? [null, null, null, null] : null
                                    const demo = { ...selectedShot.params.demo, focus: { ...selectedShot.params.demo.focus,
                                      result_rect, related_result_rects: e.target.checked ? relatedResultRects : [],
                                      navigation: e.target.checked ? selectedShot.params.demo.focus.navigation : false } }
                                    setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                    setDirtyBoard(true)
                                  }}
                                />
                                {T('launch.demo.resultRegion')}
                              </label>
                              {selectedShot.params.demo.focus.result_rect && <>
                                <p className="m-0 text-micro text-ink-muted sm:col-span-2">{T('launch.demo.resultRegionHelp')}</p>
                                {(['x', 'y', 'width', 'height'] as const).map((key, i) => {
                                  const value = selectedShot.params.demo.focus.result_rect[i]
                                  return <label key={key} className="grid gap-1 text-micro text-ink-muted">
                                    {T(`launch.demo.focus_${key}`)}
                                    <Input data-launch-result-coordinate={key} type="number" min={0} max={100} step="0.1"
                                      value={value == null ? '' : Number((100 * value).toFixed(3))}
                                      onChange={(e) => {
                                        const result_rect = [...selectedShot.params.demo.focus.result_rect]
                                        result_rect[i] = e.target.value === '' ? null : Number(e.target.value) / 100
                                        const demo = { ...selectedShot.params.demo, focus: { ...selectedShot.params.demo.focus, result_rect } }
                                        setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                        setDirtyBoard(true)
                                      }}
                                    />
                                  </label>
                                })}
                                <label className="flex items-center gap-2 text-micro text-ink sm:col-span-2">
                                  <input type="checkbox" data-launch-control-enable
                                    checked={Boolean(selectedShot.params.demo.focus.control_group_rect)}
                                    onChange={e => {
                                      const control_group_rect = e.target.checked ? [null,null,null,null] : null
                                      const demo = { ...selectedShot.params.demo, focus: { ...selectedShot.params.demo.focus,
                                        control_group_rect, navigation: e.target.checked ? selectedShot.params.demo.focus.navigation : false } }
                                      setDraftBoard(prev => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                      setDirtyBoard(true)
                                    }}
                                  />
                                  {T('launch.demo.completeControlGroup')}
                                </label>
                                {selectedShot.params.demo.focus.control_group_rect && <>
                                  {(['x','y','width','height'] as const).map((key,i) => {
                                    const value = selectedShot.params.demo.focus.control_group_rect[i]
                                    return <label key={key} className="grid gap-1 text-micro text-ink-muted">
                                      {T(`launch.demo.focus_${key}`)}
                                      <Input data-launch-control-coordinate={key} type="number" min={0} max={100} step="0.1"
                                        value={value == null ? '' : Number((100*value).toFixed(3))}
                                        onChange={e => {
                                          const control_group_rect = [...selectedShot.params.demo.focus.control_group_rect]
                                          control_group_rect[i] = e.target.value === '' ? null : Number(e.target.value) / 100
                                          const demo = { ...selectedShot.params.demo, focus: { ...selectedShot.params.demo.focus, control_group_rect } }
                                          setDraftBoard(prev => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                          setDirtyBoard(true)
                                        }}
                                      />
                                    </label>
                                  })}
                                  <label className="flex items-center gap-2 text-micro text-ink sm:col-span-2">
                                    <input type="checkbox" data-launch-navigation
                                      checked={selectedShot.params.demo.focus.navigation === true}
                                      onChange={e => {
                                        const demo = { ...selectedShot.params.demo, focus: { ...selectedShot.params.demo.focus, navigation: e.target.checked } }
                                        setDraftBoard(prev => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                        setDirtyBoard(true)
                                      }}
                                    />
                                    {T('launch.demo.recordedNavigation')}
                                  </label>
                                  <p className="m-0 text-micro text-ink-muted sm:col-span-2">{T('launch.demo.recordedNavigationHelp')}</p>
                                </>}
                                {relatedResultRects.map((rect, j) => <fieldset key={j} className="grid grid-cols-2 gap-2 border border-hairline-soft p-2 sm:col-span-2">
                                  <legend className="text-micro text-ink-muted">{T('launch.demo.relatedResult')} {j+1}</legend>
                                  {(['x','y','width','height'] as const).map((key,i) =>
                                    <label key={key} className="grid gap-1 text-micro text-ink-muted">
                                      {T(`launch.demo.focus_${key}`)}
                                      <Input data-launch-result-related-coordinate={`${j}:${key}`} type="number" min={0} max={100} step="0.1"
                                        value={rect[i] == null ? '' : Number((100 * rect[i]!).toFixed(3))}
                                        onChange={e => {
                                          const value = e.target.value === '' ? null : Number(e.target.value) / 100
                                          setRelatedResultRects(relatedResultRects.map((r,k) => k === j ? r.map((v,l) => l === i ? value : v) : r))
                                        }}
                                      />
                                    </label>)}
                                  <button type="button" className="col-span-2 justify-self-start text-micro text-ink-muted underline"
                                    onClick={() => setRelatedResultRects(relatedResultRects.filter((_,i) => i !== j))}>
                                    {T('launch.demo.removeRelatedResult')}
                                  </button>
                                </fieldset>)}
                                {relatedResultRects.length < 3 && <button type="button" data-launch-result-related-add
                                  className="justify-self-start text-micro text-ink underline sm:col-span-2"
                                  onClick={() => setRelatedResultRects([...relatedResultRects,[null,null,null,null]])}>
                                  {T('launch.demo.addRelatedResult')}
                                </button>}
                              </>}
                              {(!selectedShot.sequence || selectedShot.sequence.index === 1) && <>
                                <label className="flex items-center gap-2 text-micro text-ink sm:col-span-2">
                                  <input type="checkbox" data-launch-opening-enable
                                    checked={Boolean(selectedShot.params.demo.opening)}
                                    onChange={(e) => {
                                      const opening = e.target.checked ? {text: '', at_s: selectedShot.params.demo.in_s} : null
                                      const demo = { ...selectedShot.params.demo, opening }
                                      setDraftBoard(prev => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                      setDirtyBoard(true)
                                    }}
                                  />
                                  {T('launch.demo.opening')}
                                </label>
                                {selectedShot.params.demo.opening && <>
                                  <label className="grid gap-1 text-micro text-ink-muted">
                                    {T('launch.demo.openingText')}
                                    <Input data-launch-opening-text maxLength={72} value={selectedShot.params.demo.opening.text}
                                      onChange={e => {
                                        const demo = { ...selectedShot.params.demo,
                                          opening: { ...selectedShot.params.demo.opening, text: e.target.value } }
                                        setDraftBoard(prev => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                        setDirtyBoard(true)
                                      }}
                                    />
                                  </label>
                                  <label className="grid gap-1 text-micro text-ink-muted">
                                    {T('launch.demo.openingTime')}
                                    <Input data-launch-opening-time type="number" min={0} step="0.01"
                                      value={selectedShot.params.demo.opening.at_s ?? ''}
                                      onChange={e => {
                                        const demo = { ...selectedShot.params.demo,
                                          opening: { ...selectedShot.params.demo.opening, at_s: e.target.value === '' ? null : Number(e.target.value) } }
                                        setDraftBoard(prev => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                        setDirtyBoard(true)
                                      }}
                                    />
                                  </label>
                                  <p className="m-0 text-micro text-ink-muted sm:col-span-2">{T('launch.demo.openingHelp')}</p>
                                  {!dirtyBoard && selectedShot.params.direction?.opening_reason === 'not_enough_action_read_time' && (
                                    <p className="m-0 text-micro text-ink-muted sm:col-span-2" data-launch-opening-omitted>{T('launch.demo.openingOmitted')}</p>
                                  )}
                                </>}
                              </>}
                              <label className="flex items-center gap-2 text-micro text-ink sm:col-span-2">
                                <input type="checkbox" data-launch-tighten-setup
                                  checked={selectedShot.params.demo.tighten_setup === true}
                                  onChange={(e) => {
                                    const demo = { ...selectedShot.params.demo, tighten_setup: e.target.checked }
                                    setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { demo }) : prev))
                                    setDirtyBoard(true)
                                  }}
                                />
                                {T('launch.demo.tightenSetup')}
                              </label>
                            </div>
                          )}
                        </div>
                      </fieldset>
                    )}

                    {EDITABLE_TEXT_FIELDS.filter((k) => typeof selectedShot.params?.[k] === 'string').map((fieldKey) => (
                      <div key={fieldKey} className="space-y-1">
                        <label className="block text-micro text-ink-muted" htmlFor={`shot-edit-${fieldKey}`}>
                          {T(`launch.field.${fieldKey}`) !== `launch.field.${fieldKey}` ? T(`launch.field.${fieldKey}`) : fieldKey}
                        </label>
                        <Input
                          id={`shot-edit-${fieldKey}`}
                          data-shot-field={fieldKey}
                          value={String(selectedShot.params[fieldKey] || '')}
                          onChange={(e) => {
                            const val = e.target.value
                            setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { [fieldKey]: val }) : prev))
                            setDirtyBoard(true)
                          }}
                          className="border-hairline bg-surface-1 text-caption text-ink"
                        />
                      </div>
                    ))}

                    {Array.isArray(selectedShot.params?.lines) && (
                      <div className="space-y-1 sm:col-span-2">
                        <label className="block text-micro text-ink-muted" htmlFor="shot-edit-lines">
                          {T('launch.field.lines')}
                        </label>
                        <Textarea
                          id="shot-edit-lines"
                          data-shot-field="lines"
                          rows={3}
                          value={(selectedShot.params.lines as unknown[]).map(String).join('\n')}
                          onChange={(e) => {
                            const lines = e.target.value.split('\n').map((x) => x.trim()).filter(Boolean)
                            setDraftBoard((prev) => (prev ? patchShotCopy(prev, selectedShot.id, { lines }) : prev))
                            setDirtyBoard(true)
                          }}
                          className="border-hairline bg-surface-1 text-caption text-ink"
                        />
                      </div>
                    )}
                  </div>
                )}
              </section>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
