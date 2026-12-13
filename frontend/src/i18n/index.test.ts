import { afterEach, describe, expect, it, vi } from 'vitest'
import { T, currentLang, detectBrowserLang, setLang, toggleLang } from './index'

afterEach(() => {
  localStorage.clear()
  delete document.documentElement.dataset.defaultLang
  document.documentElement.lang = 'en'
  vi.unstubAllGlobals()
})

describe('i18n browser and server language detection', () => {
  it('prefers server-injected data-default-lang over navigator.languages', () => {
    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    document.documentElement.dataset.defaultLang = 'ko'
    expect(detectBrowserLang()).toBe('ko')
    expect(currentLang()).toBe('ko')

    document.documentElement.dataset.defaultLang = 'en'
    vi.stubGlobal('navigator', { language: 'ko-KR', languages: ['ko-KR'] })
    expect(detectBrowserLang()).toBe('en')
    expect(currentLang()).toBe('en')
  })

  it('falls back to navigator.languages and defaults to English for unsupported locales', () => {
    delete document.documentElement.dataset.defaultLang
    vi.stubGlobal('navigator', { language: 'ko-KR', languages: ['ko-KR', 'en-US'] })
    expect(detectBrowserLang()).toBe('ko')

    vi.stubGlobal('navigator', { language: 'en-US', languages: ['en-US'] })
    expect(detectBrowserLang()).toBe('en')

    vi.stubGlobal('navigator', { language: 'ja-JP', languages: ['ja-JP', 'fr-FR'] })
    expect(detectBrowserLang()).toBe('en')
  })

  it('lets explicit localStorage preference override server/browser detection', () => {
    document.documentElement.dataset.defaultLang = 'ko'
    localStorage.setItem('keepframe.lang', 'en')
    expect(currentLang()).toBe('en')
    expect(T('nav.home')).toBe('Home')

    setLang('ko')
    expect(currentLang()).toBe('ko')
    expect(document.documentElement.lang).toBe('ko')
    expect(T('nav.home')).toBe('처음')

    toggleLang()
    expect(currentLang()).toBe('en')
    expect(localStorage.getItem('keepframe.lang')).toBe('en')
  })
})
