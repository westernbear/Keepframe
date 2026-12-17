import { act } from 'react'
import { createRoot } from 'react-dom/client'
import { MemoryRouter, Route, Routes } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { setLang } from '@/i18n'
import Launch from './index'

;(globalThis as any).IS_REACT_ACT_ENVIRONMENT = true

let host: HTMLDivElement

async function mountAt(entry: string) {
  host = document.body.appendChild(document.createElement('div'))
  const root = createRoot(host)
  await act(async () => {
    root.render(
      <MemoryRouter initialEntries={[entry]}>
        <Routes>
          <Route path="/launch" element={<Launch />} />
        </Routes>
      </MemoryRouter>,
    )
  })
  return root
}

function setField(el: HTMLInputElement | HTMLTextAreaElement, value: string) {
  const proto = el instanceof HTMLTextAreaElement ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype
  const setter = Object.getOwnPropertyDescriptor(proto, 'value')?.set
  setter?.call(el, value)
  el.dispatchEvent(new Event('input', { bubbles: true }))
  el.dispatchEvent(new Event('change', { bubbles: true }))
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  localStorage.clear()
  setLang('ko')
  document.body.innerHTML = ''
})

describe('Launch studio page', () => {
  it('renders Korean default UI, toggles to English, and validates prompt input', async () => {
    localStorage.setItem('keepframe.lang', 'ko')
    await mountAt('/launch')

    const title = host.querySelector('[data-launch-title]')!
    expect(title.textContent).toBe('SaaS 런치 영상 스튜디오')

    const submit = host.querySelector('[data-launch-submit]') as HTMLButtonElement
    expect(submit.disabled).toBe(true)

    const promptEl = host.querySelector('[data-launch-prompt]') as HTMLTextAreaElement
    await act(async () => setField(promptEl, '클라우드펄스 — 배포 자동화 SaaS'))
    expect(submit.disabled).toBe(false)

    const toggle = host.querySelector('[data-lang-toggle]') as HTMLButtonElement
    await act(async () => toggle.click())
    expect(title.textContent).toBe('SaaS Launch Video Studio')

    await act(async () => toggle.click())
    expect(title.textContent).toBe('SaaS 런치 영상 스튜디오')
  })

  it('loads project blueprint, video player, scorecard, and posts edited shot on rerender', async () => {
    const pid = 'pui1'
    const detail = {
      project: { id: pid, title: '클라우드펄스', kind: 'launch', status: 'done', sound: false, demo_layout: 'proof' },
      job: null,
      blueprint: {
        schema: 'keepframe.blueprint/1',
        n_shots: 2,
        asl: 3.0,
        theme_mode: 'dark',
        global_motion_share: 0.25,
        motion_grammar: { dominant_ease: 'snappy' },
        shots: [
          { index: 0, start_s: 0, end_s: 3, dur_s: 3, rel_dur: 0.5, polarity: 'dark', archetype: 'kinetic_hook', transition_in: { type: 'cut', dir: null, td: 0 }, motion: { energy_mean: 0.01, camera_share: 0.2, ease_profile: 'snappy' } },
          { index: 1, start_s: 3, end_s: 6, dur_s: 3, rel_dur: 0.5, polarity: 'light', archetype: 'logo_lockup', transition_in: { type: 'whip', dir: 'left', td: 0.25 }, motion: { energy_mean: 0.012, camera_share: 0.2, ease_profile: 'snappy' } },
        ],
      },
      product: { name: '클라우드펄스' },
      storyboard: {
        size: [1280, 720],
        fps: 30,
        duration: 6.0,
        workflow: { layout: 'proof', alternatives: ['proof', 'context'], requested_duration_s: 8,
          planned_duration_s: 6, unused_duration_s: 2, omitted_clip_ids: [] },
        shots: [
          { id: 's1', template: 'title', start: 0, dur: 3.0, params: { text: '병목 없는 배포 자동화' } },
          {
            id: 's2', template: 'ui_clip', start: 3.0, dur: 3.0,
            params: { demo: { in_s: 0, out_s: 4, action: '', outcome: '' } },
            evidence: {
              reference: { source: 'measured_blueprint', shot_index: 1, interval_s: [3, 6] },
              product: { source: 'user_asset', clip_id: 'clip_1', duration_s: 4, frame_count: 20 },
            },
          },
        ],
      },
      verification: {
        passed: false,
        native_readability: { checked: true, ok: false, labels: [
          { shot_id: 's2', phase: 'outcome', text: 'Dispatch confirmed', state: 'unreadable', display_width_px: 320 },
        ] },
        craft: { decodable: true, dead_air_frac: 0, audio: { has_audio: false } },
        style_fidelity: { checked: true, style_fidelity_score: 0.91, polarity_arc_match: 1.0, cadence_gap: 0.01 },
        originality: { originality_score: 1.0, ok: true },
        product_motion: { checked: true, required: true, ok: true, shots: [
          { shot_id: 's2', visible_samples: 3, distinct_frames: 3, min_visible_fraction: 0.55 },
        ] },
        brand: { brand_name: '클라우드펄스', ok: true, language: 'ko', user_assets_used: 1, user_assets_total: 1 },
      },
      result: null,
      artifacts: {
        'out.mp4': `/api/launch/projects/${pid}/artifact/out.mp4`,
        'contact_sheet.jpg': `/api/launch/projects/${pid}/artifact/contact_sheet.jpg`,
      },
    }

    const calls: { url: string; method: string; body?: any }[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
        const url = String(input)
        const method = init?.method || 'GET'
        calls.push({ url, method, body: init?.body ? JSON.parse(String(init.body)) : undefined })
        if (url.endsWith(`/api/launch/projects/${pid}`) && method === 'GET') {
          return new Response(JSON.stringify(detail), { status: 200, headers: { 'Content-Type': 'application/json' } })
        }
        if (url.endsWith(`/api/launch/projects/${pid}/rerender`) && method === 'POST') {
          return new Response(
            JSON.stringify({
              project: { ...detail.project, status: 'done' },
              job: { id: 'j2', kind: 'launch', status: 'done', project_id: pid, stage: 'verify' },
            }),
            { status: 202, headers: { 'Content-Type': 'application/json' } },
          )
        }
        return new Response('{}', { status: 404, headers: { 'Content-Type': 'application/json' } })
      }),
    )

    await mountAt(`/launch?project=${pid}`)
    // Flush microtasks for fetch + state updates
    await act(async () => { await Promise.resolve() })

    expect((host.querySelector('[data-launch-demo-layout]') as HTMLSelectElement).value).toBe('proof')
    expect(host.querySelector('[data-launch-duration-note]')?.textContent).toContain('6.0s / 8.0s')

    const video = host.querySelector('[data-launch-player] video') as HTMLVideoElement
    expect(video).toBeTruthy()
    expect(video.getAttribute('src')).toContain(`/api/launch/projects/${pid}/artifact/out.mp4`)

    const scorecard = host.querySelector('[data-launch-scorecard]')!
    expect(scorecard.textContent).toContain('91%')
    expect(scorecard.textContent).toContain('1 / 1')
    expect(host.querySelector('[data-launch-native-readability]')?.textContent).toContain('Dispatch confirmed')
    expect(host.querySelector('[data-launch-native-readability]')?.textContent).toContain('320px')

    const blueprint = host.querySelector('[data-launch-blueprint]')!
    expect(blueprint.textContent).toContain('snappy')
    expect(blueprint.textContent).toContain('whip')

    await act(async () => (host.querySelector('[data-shot-tab="s1"]') as HTMLButtonElement).click())
    const textInput = host.querySelector('[data-shot-field="text"]') as HTMLInputElement
    await act(async () => setField(textInput, '수정된 런치 카피'))

    await act(async () => (host.querySelector('[data-shot-tab="s2"]') as HTMLButtonElement).click())
    expect(host.querySelector('[data-launch-reference-evidence]')?.textContent).toContain('3.00 → 6.00')
    expect(host.querySelector('[data-launch-product-motion]')?.textContent).toContain('1 / 1')
    const action = host.querySelector('[data-launch-demo="action"]') as HTMLInputElement
    const outcome = host.querySelector('[data-launch-demo="outcome"]') as HTMLInputElement
    const marker = host.querySelector('[data-launch-demo="outcome_at_s"]') as HTMLInputElement
    const takeaway = host.querySelector('[data-launch-demo="takeaway"]') as HTMLInputElement
    const hold = host.querySelector('[data-launch-demo="end_hold_s"]') as HTMLInputElement
    await act(async () => setField(action, 'Review release'))
    await act(async () => setField(outcome, 'Approved'))
    await act(async () => setField(takeaway, 'A clear approval trail'))
    await act(async () => setField(marker, '2.7'))
    await act(async () => setField(hold, '1.4'))
    await act(async () => (host.querySelector('[data-launch-focus-enable]') as HTMLInputElement).click())
    await act(async () => setField(host.querySelector('[data-launch-focus-time]') as HTMLInputElement, '2.1'))
    for (const [key, value] of [['x', '62.5'], ['y', '63.9'], ['width', '25.1'], ['height', '12.4']]) {
      await act(async () => setField(host.querySelector(`[data-launch-focus-coordinate="${key}"]`) as HTMLInputElement, value))
    }
    const anchor = host.querySelector('[data-launch-result-enable]') as HTMLInputElement
    expect(anchor).toBeTruthy()
    await act(async () => anchor.click())
    for (const [key, value] of [['x', '13'], ['y', '65'], ['width', '18'], ['height', '12']]) {
      await act(async () => setField(host.querySelector(`[data-launch-result-coordinate="${key}"]`) as HTMLInputElement, value))
    }
    await act(async () => (host.querySelector('[data-launch-control-enable]') as HTMLInputElement).click())
    for (const [key, value] of [['x','60'],['y','60'],['width','30'],['height','20']]) {
      await act(async () => setField(host.querySelector(`[data-launch-control-coordinate="${key}"]`) as HTMLInputElement, value))
    }
    await act(async () => (host.querySelector('[data-launch-navigation]') as HTMLInputElement).click())
    await act(async () => (host.querySelector('[data-launch-opening-enable]') as HTMLInputElement).click())
    await act(async () => setField(host.querySelector('[data-launch-opening-text]') as HTMLInputElement, 'Find the pending release'))
    await act(async () => setField(host.querySelector('[data-launch-opening-time]') as HTMLInputElement, '.1'))
    const addRegion = host.querySelector('[data-launch-result-related-add]') as HTMLButtonElement
    expect(addRegion).toBeTruthy()
    await act(async () => addRegion.click())
    for (const [key,value] of [['x','64'],['y','63'],['width','23'],['height','13']]) {
      await act(async () => setField(host.querySelector(`[data-launch-result-related-coordinate="0:${key}"]`) as HTMLInputElement,value))
    }
    expect(calls.some((c) => c.method === 'POST')).toBe(false)

    const rerenderBtn = host.querySelector('[data-launch-rerender]') as HTMLButtonElement
    await act(async () => rerenderBtn.click())

    const postCall = calls.find((c) => c.method === 'POST' && c.url.endsWith('/rerender'))
    expect(postCall).toBeTruthy()
    expect(postCall!.body.sound).toBe(false)
    expect(postCall!.body.board.shots[0].params.text).toBe('수정된 런치 카피')
    expect(postCall!.body.board.shots[1].params.demo).toMatchObject({ action: 'Review release', outcome: 'Approved', takeaway: 'A clear approval trail', outcome_at_s: 2.7, end_hold_s: 1.4,
      opening: { text: 'Find the pending release', at_s: .1 },
      focus: { at_s: 2.1, rect: [0.625, 0.639, 0.251, 0.124], result_rect: [.13, .65, .18, .12], control_group_rect: [.60,.60,.30,.20], navigation: true, related_result_rects: [[.64,.63,.23,.13]] },
    })
  })
})
