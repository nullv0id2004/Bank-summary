import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { IconCheck } from './icons.jsx'

// Friendly display steps, each mapped from one or more backend stage names.
const STEPS = [
  { key: 'ingest', label: 'Reading the file', stages: ['queued', 'ingest'] },
  { key: 'extract', label: 'Extracting transactions', stages: ['extract', 're-extract'] },
  { key: 'normalize', label: 'Ordering & dating', stages: ['normalize'] },
  { key: 'validate', label: 'Reconciling balances', stages: ['validate'] },
  { key: 'categorize', label: 'Assigning categories', stages: ['categorize'] },
  { key: 'aggregate', label: 'Rolling up totals', stages: ['aggregate'] },
  { key: 'review', label: 'Flagging for review', stages: ['review'] },
  { key: 'render', label: 'Writing the workbook', stages: ['render', 'done'] },
]

function currentStep(stage) {
  if (stage === 'done') return STEPS.length // all complete
  const idx = STEPS.findIndex((s) => s.stages.includes(stage))
  return idx === -1 ? 0 : idx
}

function providerNote(provider) {
  if (provider === 'gemini') return 'Gemini 2.5 Flash'
  if (provider === 'anthropic') return 'Claude'
  return 'the model'
}

export function ProcessingView({ job, health }) {
  const stage = job?.stage || 'queued'
  const active = currentStep(stage)
  const [elapsed, setElapsed] = useState(0)

  useEffect(() => {
    const start = Date.now()
    const id = setInterval(() => setElapsed((Date.now() - start) / 1000), 100)
    return () => clearInterval(id)
  }, [])

  const pct = Math.round((active / STEPS.length) * 100)

  return (
    <div className="mx-auto flex max-w-2xl flex-col items-center pt-16 text-center sm:pt-24">
      <motion.p
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        className="eyebrow"
      >
        Processing
      </motion.p>
      <motion.h1
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.05 }}
        className="mt-3 text-3xl font-semibold tracking-tight text-ink sm:text-4xl"
      >
        Summarizing your statement
      </motion.h1>
      <motion.p
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.15 }}
        className="mt-3 text-sm text-ink-soft"
      >
        <span className="font-mono text-ink">{job?.filename}</span> · the fuzzy work
        runs on {providerNote(health?.provider)}
      </motion.p>

      {/* Progress meter */}
      <div className="mt-10 w-full">
        <div className="mb-2 flex items-center justify-between text-xs font-semibold text-ink-faint">
          <span className="tnum">{pct}%</span>
          <span className="tnum">{elapsed.toFixed(1)}s</span>
        </div>
        <div
          className="h-1.5 w-full overflow-hidden rounded-full bg-surface-sunk"
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
          aria-label="Summarization progress"
        >
          <motion.div
            className="h-full rounded-full bg-accent"
            animate={{ width: `${pct}%` }}
            transition={{ type: 'spring', stiffness: 120, damping: 22 }}
          />
        </div>
      </div>

      {/* Announce the active step to screen readers. */}
      <p className="sr-only" role="status" aria-live="polite">
        Step {Math.min(active + 1, STEPS.length)} of {STEPS.length}:{' '}
        {STEPS[Math.min(active, STEPS.length - 1)].label}
      </p>

      {/* Stepper */}
      <ol className="mt-10 w-full space-y-1 text-left">
        {STEPS.map((step, i) => {
          const done = i < active
          const isActive = i === active
          return (
            <li key={step.key} className="relative flex items-center gap-4 py-2.5">
              {/* connector */}
              {i < STEPS.length - 1 && (
                <span className="absolute left-[15px] top-9 h-[calc(100%-12px)] w-px bg-line" aria-hidden="true">
                  <motion.span
                    className="absolute inset-0 bg-accent"
                    initial={{ scaleY: 0 }}
                    animate={{ scaleY: done ? 1 : 0 }}
                    style={{ transformOrigin: 'top' }}
                    transition={{ duration: 0.4 }}
                  />
                </span>
              )}
              <span
                className={`relative z-10 flex h-8 w-8 shrink-0 items-center justify-center rounded-full border text-xs font-semibold transition-colors duration-300 ${
                  done
                    ? 'border-accent bg-accent text-surface'
                    : isActive
                      ? 'border-accent bg-surface text-accent'
                      : 'border-line-strong bg-surface text-ink-faint'
                }`}
              >
                {isActive && (
                  <motion.span
                    className="absolute inset-0 rounded-full bg-accent/20"
                    animate={{ scale: [1, 1.6], opacity: [0.6, 0] }}
                    transition={{ duration: 1.4, repeat: Infinity, ease: 'easeOut' }}
                  />
                )}
                <AnimatePresence mode="wait">
                  {done ? (
                    <motion.span key="check" initial={{ scale: 0 }} animate={{ scale: 1 }} exit={{ scale: 0 }}>
                      <IconCheck width={16} height={16} />
                    </motion.span>
                  ) : (
                    <motion.span key="num" className="relative z-10">{i + 1}</motion.span>
                  )}
                </AnimatePresence>
              </span>
              <span
                className={`text-sm font-medium transition-colors duration-300 ${
                  done ? 'text-ink-soft' : isActive ? 'text-ink' : 'text-ink-faint'
                }`}
              >
                {step.label}
                {isActive && (
                  <motion.span
                    className="ml-2 inline-block h-1.5 w-1.5 rounded-full bg-accent align-middle"
                    animate={{ opacity: [0.3, 1, 0.3] }}
                    transition={{ duration: 1.2, repeat: Infinity }}
                  />
                )}
              </span>
            </li>
          )
        })}
      </ol>
    </div>
  )
}
