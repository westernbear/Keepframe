import { Link } from 'react-router'
import { useI18n } from '@/i18n'
import { IS_STATIC_DEMO } from '@/lib/static-demo'
import { cn } from '@/lib/utils'
import { LangToggle } from './lang-toggle'

export function Brand() {
  const { T } = useI18n()
  if (IS_STATIC_DEMO) {
    return (
      <a href="https://github.com/westernbear/Keepframe" target="_blank" rel="noreferrer" className="header__brand flex min-h-11 shrink-0 items-center gap-2.5 font-display text-[17px] font-semibold tracking-[-0.02em]" aria-label="Keepframe">
        <img className="header__logo size-7 rounded-md" src="./logo.png" width={28} height={28} alt="" />
        <span>{T('app.name')}</span>
      </a>
    )
  }
  return (
    <Link to="/" className="header__brand flex min-h-11 shrink-0 items-center gap-2.5 font-display text-[17px] font-semibold tracking-[-0.02em]" aria-label="Keepframe">
      <img className="header__logo size-7 rounded-md" src="/static/logo.png" width={28} height={28} alt="" />
      <span>{T('app.name')}</span>
    </Link>
  )
}

/** Sticky top bar: brand, project context and the current action. */
export function AppHeader({ context, actions, className, children }: {
  context?: React.ReactNode
  actions?: React.ReactNode
  className?: string
  children?: React.ReactNode
}) {
  return (
    <header className={cn('header sticky top-0 z-40 border-b border-hairline-soft bg-canvas', className)}>
      <div className="mx-auto flex min-h-14 max-w-[1600px] flex-wrap items-center gap-x-4 gap-y-2 px-4 py-2 md:px-6">
        <Brand />
        {context && <div className="flex min-w-0 flex-1 items-center gap-3 max-sm:order-[10000] max-sm:w-full max-sm:flex-none">{context}</div>}
        <div className="ml-auto flex min-w-0 flex-wrap items-center gap-2">
          {actions}
          <LangToggle />
        </div>
      </div>
      {children}
    </header>
  )
}
