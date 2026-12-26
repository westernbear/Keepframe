import { motion, useReducedMotion, type HTMLMotionProps } from 'motion/react'
import { cn } from '@/lib/utils'

const timing = { duration: 0.2, ease: 'easeOut' } as const

/** Animate the workspace, leaving sticky navigation and media coordinates intact. */
export function Workspace(props: HTMLMotionProps<'main'>) {
  const reduce = useReducedMotion()
  return <motion.main initial={{ opacity: 0, y: reduce ? 0 : 5 }} animate={{ opacity: 1, y: 0 }} transition={timing} {...props} />
}

/** Compact controls with custom contents (transport, swatches, disclosure headers). */
export function Press({ disabled, ...props }: HTMLMotionProps<'button'>) {
  return <motion.button type="button" disabled={disabled} whileTap={disabled ? undefined : { opacity: 0.68 }} transition={{ duration: 0.15, ease: 'easeOut' }} {...props} />
}

export function Select({ className, ...props }: HTMLMotionProps<'select'>) {
  return <motion.select className={cn('state-transition', className, 'rounded-md border-hairline bg-surface-1 focus-visible:border-brand')} {...props} />
}

type Step = 'complete' | 'current' | 'upcoming' | 'error'
const colors: Record<Step, string> = {
  complete: 'var(--ink)', current: 'var(--brand)', upcoming: 'var(--hairline)', error: 'var(--danger)',
}

export function Keyframe({ state }: { state: Step }) {
  return (
    <motion.span aria-hidden className="block size-2.5 shrink-0 rotate-45 border"
      initial={false}
      animate={{ backgroundColor: state === 'upcoming' ? 'var(--surface-1)' : colors[state], borderColor: colors[state] }}
      transition={timing} />
  )
}
