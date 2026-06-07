import { motion } from 'framer-motion'

// A sliding segmented control. `options` = [{ value, label }].
export function Segmented({ value, onChange, options, layoutId, size = 'md', label }) {
  const pad = size === 'sm' ? 'px-3 py-1.5 text-xs' : 'px-4 py-2 text-sm'
  return (
    <div role="group" aria-label={label} className="inline-flex rounded-xl border border-line-strong bg-surface-sunk p-1">
      {options.map((opt) => {
        const active = opt.value === value
        return (
          <button
            key={opt.value || 'default'}
            type="button"
            aria-pressed={active}
            onClick={() => onChange(opt.value)}
            className={`relative rounded-lg font-semibold transition-colors duration-150 ${pad} ${
              active ? 'text-surface' : 'text-ink-soft hover:text-ink'
            }`}
          >
            {active && (
              <motion.span
                layoutId={layoutId}
                className="absolute inset-0 rounded-lg bg-accent shadow-card"
                transition={{ type: 'spring', stiffness: 420, damping: 34 }}
              />
            )}
            <span className="relative z-10">{opt.label}</span>
          </button>
        )
      })}
    </div>
  )
}

// A small accessible toggle switch.
export function Toggle({ checked, onChange, label, hint }) {
  return (
    <label className="flex cursor-pointer items-center justify-between gap-4">
      <span>
        <span className="block text-sm font-semibold text-ink">{label}</span>
        {hint && <span className="mt-0.5 block text-xs text-ink-faint">{hint}</span>}
      </span>
      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        onClick={() => onChange(!checked)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition-colors duration-200 ${
          checked ? 'bg-accent' : 'bg-line-strong'
        }`}
      >
        <motion.span
          className="absolute top-0.5 h-5 w-5 rounded-full bg-surface shadow-card"
          animate={{ left: checked ? 22 : 2 }}
          transition={{ type: 'spring', stiffness: 500, damping: 34 }}
        />
      </button>
    </label>
  )
}
