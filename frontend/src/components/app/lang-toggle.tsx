import { Press } from '@/components/app/instrument'
import { toggleLang, useI18n } from '@/i18n'
import { cn } from '@/lib/utils'

export function LangToggle({ className }: { className?: string }) {
  const { T } = useI18n()
  return (
    <Press
      type="button"
      data-lang-toggle
      onClick={toggleLang}
      className={cn('inline-flex h-11 sm:h-9 min-w-11 items-center justify-center rounded-md px-3 text-caption font-medium text-ink-muted ring-1 ring-inset ring-hairline transition-colors hover:text-ink hover:ring-ink-muted', className)}
    >
      {T('lang.toggle')}
    </Press>
  )
}
