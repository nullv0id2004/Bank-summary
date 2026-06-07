import { motion } from 'framer-motion'
import { IconLedger } from './icons.jsx'

function providerLabel(provider) {
  if (provider === 'gemini') return 'Gemini · free tier'
  if (provider === 'anthropic') return 'Claude'
  return null
}

export function Masthead({ health, onHome, interactive }) {
  const label = providerLabel(health?.provider)

  return (
    <header className="flex items-center justify-between gap-4 py-6">
      <motion.button
        type="button"
        onClick={interactive ? onHome : undefined}
        disabled={!interactive}
        tabIndex={interactive ? 0 : -1}
        className={`group flex items-center gap-3 ${interactive ? 'cursor-pointer' : 'cursor-default'}`}
        initial={{ opacity: 0, x: -8 }}
        animate={{ opacity: 1, x: 0 }}
        transition={{ duration: 0.5 }}
        aria-label={interactive ? 'Back to start' : 'AMSD Bank Statement Summarizer'}
      >
        <span className="flex h-9 w-9 items-center justify-center rounded-lg border border-line-strong bg-surface text-accent shadow-card transition-colors group-hover:border-accent">
          <IconLedger width={18} height={18} />
        </span>
        <span className="leading-none">
          <span className="block font-display text-base font-semibold tracking-tight text-ink">
            AMSD
          </span>
          <span className="mt-0.5 block text-[10px] font-medium uppercase tracking-[0.18em] text-ink-faint">
            Statement Summarizer
          </span>
        </span>
      </motion.button>

      {label && (
        <motion.span
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.3, duration: 0.5 }}
          className="chip gap-1.5"
          title={`LLM provider: ${health.provider}`}
        >
          <span className="h-1.5 w-1.5 rounded-full bg-credit" />
          {label}
        </motion.span>
      )}
    </header>
  )
}
