import { Keyframe } from '@/components/app/instrument'
import { useI18n } from '@/i18n'
import { STEPS, type Stage, stepState } from '@/lib/workflow'
import { cn } from '@/lib/utils'

/** Upload → analyze → review → edit. Adapted from Smooth UI's animated-stepper; completion follows project status, not index. */
export function WorkflowStepper({ stage, projectName, projectStatus = '' }: { stage: Stage | null; projectName?: string; projectStatus?: string }) {
  const { T } = useI18n()
  return (
    <section className="workflow" aria-label={T('workflow.title')} data-workflow>
      <div className="mx-auto flex max-w-[1600px] flex-wrap items-center gap-x-6 gap-y-2 px-4 py-2.5 md:px-6">
        <div className="workflow__project min-w-0 max-w-full sm:max-w-48 truncate text-body-sm font-medium text-ink" data-workflow-project>
          {projectName || T('workflow.projectFallback')}
        </div>
        <ol className="workflow__steps m-0 flex w-full list-none items-center justify-between gap-1 p-0 sm:w-auto">
          {STEPS.map((step, i) => {
            const state = stepState(i, stage, projectStatus)
            return (
              <li
                key={step}
                className="workflow__step flex items-center gap-1.5 not-first:flex-1 sm:not-first:flex-none text-micro sm:gap-2 sm:text-caption"
                data-workflow-step={step}
                data-state={state}
                aria-current={state === 'current' ? 'step' : undefined}
                data-complete={state === 'complete' ? 'true' : undefined}
              >
                {i > 0 && <span aria-hidden className={cn('h-px min-w-1 flex-1 transition-colors duration-200 sm:w-8 sm:flex-none', state === 'upcoming' ? 'bg-hairline' : 'bg-ink/60')} />}
                <Keyframe state={state} />
                <span className={state === 'upcoming' ? 'text-ink-muted' : state === 'current' ? 'font-medium text-brand' : 'text-ink'} data-i18n={`workflow.${step}`}>{T(`workflow.${step}`)}</span>
              </li>
            )
          })}
        </ol>
        <span className="workflow__status sr-only ml-auto lg:not-sr-only text-caption text-ink-muted" data-workflow-status role="status">
          {stage ? T(`workflow.status.${stage}`) : ''}
        </span>
      </div>
    </section>
  )
}
