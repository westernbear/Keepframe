import { T, errorText } from '@/i18n'
import { IS_STATIC_DEMO } from '@/lib/static-demo'

const ADMIN_LOGIN_PATH = '/admin/login'

export class ApiError extends Error {
  status: number
  body: any
  constructor(message: string, status: number, body: any) {
    super(message)
    this.status = status
    this.body = body
  }
}

export function withQuery(url: string, params: Record<string, unknown>) {
  const q = new URLSearchParams()
  Object.entries(params).forEach(([key, value]) => {
    if (value == null || value === '') return
    q.set(key, String(value))
  })
  const encoded = q.toString()
  return encoded ? `${url}?${encoded}` : url
}

async function readJsonOrNull(res: Response) {
  const contentType = res.headers.get('content-type') || ''
  if (!contentType.includes('json')) return null
  return res.json().catch(() => ({}))
}

async function staticJson(path: string, signal?: AbortSignal): Promise<any> {
  const res = await fetch(path, { signal })
  if (!res.ok) throw new ApiError(res.statusText || 'Not found', res.status, null)
  return res.json()
}

export async function api(path: string, opts: RequestInit = {}): Promise<any> {
  if (IS_STATIC_DEMO) {
    throw new ApiError(T('demo.readOnly'), 403, { error: 'read_only_demo' })
  }
  const isForm = opts.body instanceof FormData
  const res = await fetch(path, {
    headers: isForm ? { ...(opts.headers || {}) } : { 'Content-Type': 'application/json', ...(opts.headers || {}) },
    ...opts,
  })
  const data = await readJsonOrNull(res)
  if (!res.ok) throw new ApiError(errorText(data && data.error) || res.statusText, res.status, data)
  return data
}

export async function fetchAdminOrRedirect(path: string, opts: RequestInit = {}) {
  try {
    return await api(path, opts)
  } catch (err) {
    if ((err as ApiError).status === 401) location.assign(ADMIN_LOGIN_PATH)
    throw err
  }
}

const post = (path: string, body: unknown) => api(path, { method: 'POST', body: JSON.stringify(body) })
const enc = encodeURIComponent

export const fetchProjects = () => api('/api/projects')
export const fetchProject = (projectId: string) => api(`/api/projects/${enc(projectId)}`)
export const fetchStatus = () => api('/api/status')
export const fetchJob = (jobId: string) => api(`/api/jobs/${enc(jobId)}`)
export const cancelJob = (jobId: string) => api(`/api/jobs/${enc(jobId)}/cancel`, { method: 'POST' })
export const deleteProject = (projectId: string) => api(`/api/projects/${enc(projectId)}`, { method: 'DELETE' })
export const postAnalyze = (body: unknown) => post('/api/analyze', body)
export const postAdminLogin = ({ email, password }: { email: string; password: string }) =>
  post('/admin/api/login', { email, password })

export function uploadProject({ title, video, mode, start, end }: { title: string; video: File; mode: string; start: number; end: number }) {
  const fd = new FormData()
  fd.append('title', title)
  fd.append('video', video)
  fd.append('mode', mode)
  fd.append('start', String(start))
  fd.append('end', String(end))
  return api('/api/projects', { method: 'POST', body: fd })
}

export const fetchEstimate = (body: unknown) => post('/api/estimate', body)
export const DEFAULT_FILMSTRIP_COUNT = 8
export const fetchFilmstrip = (projectId: string, n = DEFAULT_FILMSTRIP_COUNT) => api(`/api/projects/${projectId}/filmstrip?n=${n}`)
export const fetchFonts = (projectId: string) => api(`/api/projects/${enc(projectId)}/fonts`)
export function uploadFont(projectId: string, file: File) {
  const path = withQuery(`/api/projects/${enc(projectId)}/fonts`, { name: file.name })
  return api(path, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: file })
}

export const fetchReviewState = (project: string, scene: string, v?: string | null) =>
  IS_STATIC_DEMO ? staticJson('./demo-data/state.json') : api(withQuery('/api/state', { project, scene, v }))
export const fetchReviewJob = (project: string, scene: string) => api(withQuery('/api/job', { project, scene }))
export const fetchAnalysisOverlay = (project: string, scene: string, frame: number, v: string | null | undefined, signal?: AbortSignal) =>
  IS_STATIC_DEMO
    ? staticJson(`./demo-data/overlay-${frame}.json`, signal)
    : api(withQuery('/api/analysis-overlay', { project, scene, frame, v }), { signal })
export function postApprove(project: string, scene: string, v?: string | null) {
  const body: Record<string, unknown> = { project, scene }
  if (v) body.v = v
  return post('/api/approve', body)
}

export const postKeep = (project: string, scene: string, changes: unknown, note: unknown, preset: unknown) =>
  post('/api/keep', { project, scene, changes, note, preset })
export const postEdit = (body: unknown) => post('/api/edit', body)
export const postAgent = (body: unknown) => post('/api/agent', body)
/** The thinking trace of a running turn (by the turn_id its POST carried), one string per LLM step. */
export const fetchAgentThinking = (turn: string) => api(withQuery('/api/agent/thinking', { turn }))
export const fetchAgentHistory = (project: string, scene: string, before?: unknown, limit = 50) =>
  api(withQuery('/api/agent', { project, scene, before, limit }))
export const fetchRenderPlans = (project: string, scene: string, version?: string | null) =>
  api(withQuery('/api/render-plans', { project, scene, version }))
export const fetchRenderState = (project: string, plan: string) => api(withQuery('/api/render-state', { project, plan }))
export const postRenderPlan = (body: unknown) => post('/api/render-plans', body)
export const approveRenderPlan = (planId: string, body: unknown) => post(`/api/render-plans/${enc(planId)}/approve`, body)
export const nativeArtifactUrl = (planId: string, kind: string, project: string) =>
  withQuery(`/api/native/artifacts/${enc(planId)}/${enc(kind)}`, { project })
export const lottieArtifactUrl = (planId: string, project: string) => withQuery(`/api/lottie/artifacts/${enc(planId)}/animation`, { project })
export const postCorrect = (project: string, scene: string, op: string, args: unknown) =>
  post('/api/correct', { project, scene, op, args })
export const reviewFrameUrl = (kind: string, frame: number, project: string, scene: string, v?: string | null) =>
  IS_STATIC_DEMO ? `./demo-data/frame-${frame}.png` : withQuery(`/frame/${kind}/${frame}`, { project, scene, v })
export const reviewAssetUrl = (name: string, project: string, scene: string) =>
  `/assets/${enc(name)}?project=${enc(project)}&scene=${enc(scene)}`

export interface BlueprintShot {
  index: number
  start_s: number
  end_s: number
  dur_s: number
  rel_dur: number
  polarity: 'dark' | 'light' | 'accent' | string
  archetype: string
  transition_in: { type: string; dir?: string | null; td: number }
  motion: { energy_mean: number; camera_share: number; ease_profile: string }
  palette?: { bg?: string; fg?: string; accent?: string | null }
}

export interface BlueprintData {
  schema?: string
  video?: string
  duration?: number
  n_shots?: number
  asl?: number
  theme_mode?: string
  global_motion_share?: number
  polarity_arc?: string[]
  transition_mix?: Record<string, number>
  motion_grammar?: { dominant_ease?: string; bg_style?: string; drift_strength?: number; calm?: boolean }
  shots?: BlueprintShot[]
}

export interface LaunchShot {
  id: string
  template: string
  archetype?: string
  polarity?: string
  start: number
  dur: number
  in?: string
  dir?: string
  td?: number
  sequence?: { group: string; index: number; count: number }
  params: Record<string, any>
  evidence?: {
    reference?: { source: string; shot_index: number; interval_s: [number, number] }
    product?: { source: string; clip_id: string; duration_s: number; frame_count: number }
  }
}

export interface LaunchStoryboard {
  workflow?: { layout: string; alternatives: string[]; requested_duration_s: number; planned_duration_s: number;
    unused_duration_s: number; omitted_clip_ids: string[] }
  size: number[]
  fps: number
  duration: number
  bpm?: number
  shots: LaunchShot[]
}

export interface VerificationReport {
  passed: boolean
  craft?: {
    decodable?: boolean
    width?: number
    height?: number
    fps?: number
    duration?: number
    dead_air_frac?: number
    dead_air_ok?: boolean
    audio?: { has_audio?: boolean; lufs?: number | null }
    demo_read_failures?: { shot: string; phase: 'action' | 'outcome'; held: number; need: number }[]
  }
  style_fidelity?: {
    checked?: boolean
    style_fidelity_score?: number
    polarity_arc_match?: number
    cadence_gap?: number
    camera_share_gap?: number
  }
  originality?: { originality_score?: number; ok?: boolean }
  native_readability?: {
    checked: boolean
    ok: boolean
    labels: { shot_id: string; phase: 'action' | 'outcome'; text: string; state: string; display_width_px: number }[]
  }
  product_motion?: {
    checked: boolean
    required: boolean
    ok: boolean
    shots: { shot_id: string; visible_samples: number; distinct_frames: number; min_visible_fraction: number }[]
  }
  brand?: {
    brand_name?: string | null
    brand_name_present?: boolean
    logo_used?: boolean
    user_assets_used?: number
    user_assets_total?: number
    language?: string | null
    language_match?: boolean
    ok?: boolean
  }
}

export interface LaunchJob {
  id: string
  kind: string
  status: string
  project_id: string
  stage?: string | null
  detail?: string | null
  error?: string | null
  eta_s?: number | null
}

export interface LaunchProjectDetail {
  project: Record<string, any>
  job: LaunchJob | null
  blueprint: BlueprintData | null
  product: Record<string, any> | null
  storyboard: LaunchStoryboard | null
  verification: VerificationReport | null
  result: Record<string, any> | null
  artifacts: Record<string, string>
}

export const createLaunchProject = (form: FormData): Promise<{ project: Record<string, any>; job: LaunchJob }> =>
  api('/api/launch/projects', { method: 'POST', body: form })

export const getLaunchProject = (projectId: string): Promise<LaunchProjectDetail> =>
  api(`/api/launch/projects/${enc(projectId)}`)

export const rerenderLaunchProject = (projectId: string, body: Record<string, unknown>): Promise<{ project: Record<string, any>; job: LaunchJob }> =>
  post(`/api/launch/projects/${enc(projectId)}/rerender`, body)

export const launchArtifactUrl = (projectId: string, name: string) =>
  `/api/launch/projects/${enc(projectId)}/artifact/${enc(name)}`

