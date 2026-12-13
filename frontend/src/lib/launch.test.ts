import { describe, expect, it } from 'vitest'
import type { LaunchStoryboard } from './api'
import {
  LAUNCH_STAGES,
  canSubmitLaunch,
  formatDuration,
  formatPercent,
  launchStepState,
  patchShotCopy,
  polarityClasses,
  shotSummaryLabel,
  stageIndex,
  transitionArrow,
} from './launch'

describe('launch studio helpers', () => {
  it('computes stage order and states cleanly', () => {
    expect(LAUNCH_STAGES).toEqual(['ingest', 'blueprint', 'storyboard', 'qc', 'render', 'sound', 'verify'])
    expect(stageIndex('blueprint')).toBe(1)
    expect(stageIndex('unknown')).toBe(-1)
    expect(launchStepState(0, 'storyboard', 'running')).toBe('complete')
    expect(launchStepState(2, 'storyboard', 'running')).toBe('current')
    expect(launchStepState(4, 'storyboard', 'running')).toBe('upcoming')
    expect(launchStepState(6, 'ingest', 'done')).toBe('complete')
  })

  it('validates submission inputs including optional hex color', () => {
    expect(canSubmitLaunch({ reference: null, prompt: '', url: '', brandColor: '' })).toBe(false)
    expect(canSubmitLaunch({ reference: null, prompt: 'SaaS workflow automation', url: '', brandColor: '#10b981' })).toBe(true)
    expect(canSubmitLaunch({ reference: null, prompt: 'SaaS', url: '', brandColor: 'not-hex' })).toBe(false)
  })

  it('formats metrics and polarity styles', () => {
    expect(formatDuration(12.34)).toBe('12.3s')
    expect(formatDuration(null)).toBe('—')
    expect(formatPercent(0.842)).toBe('84%')
    expect(polarityClasses('light')).toContain('bg-[#eceef2]')
    expect(polarityClasses('accent')).toContain('text-brand-soft')
    expect(transitionArrow('left')).toBe('←')
    expect(transitionArrow(null)).toBe('')
  })

  it('patches shot copy immutably and keeps cumulative timing consistent', () => {
    const board: LaunchStoryboard = {
      size: [1920, 1080],
      fps: 30,
      duration: 5,
      shots: [
        { id: 's1', template: 'title', start: 0, dur: 2, params: { text: 'Old hook', highlight: 'hook' } },
        { id: 's2', template: 'logo', start: 2, dur: 3, params: { name: 'Acme', cta: 'acme.dev' } },
      ],
    }
    const next = patchShotCopy(board, 's1', { text: 'New hook' }, 2.5)
    expect(board.shots[0].params.text).toBe('Old hook')
    expect(next.shots[0].params.text).toBe('New hook')
    expect(next.shots[0].dur).toBe(2.5)
    expect(next.shots[1].start).toBe(2.5)
    expect(next.duration).toBe(5.5)
    expect(shotSummaryLabel(next.shots[0])).toBe('New hook')
  })
})
