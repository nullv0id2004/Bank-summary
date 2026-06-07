import { motion } from 'framer-motion'
import { formatMoney, formatPct } from '../../lib/format.js'

function CategoryColumn({ title, rows, total, tone }) {
  const barCls = tone === 'credit' ? 'bg-credit' : 'bg-debit'
  const amtCls = tone === 'credit' ? 'text-credit' : 'text-debit'
  // Scale bars to the largest row so the leading category fills the track.
  const max = rows.reduce((mx, r) => Math.max(mx, r.amount || 0), 0) || 1

  return (
    <div className="card p-6">
      <div className="flex items-baseline justify-between">
        <h3 className="font-display text-lg font-semibold text-ink">{title}</h3>
        <span className={`text-sm font-semibold tnum ${amtCls}`}>{formatMoney(total)}</span>
      </div>
      <div className="mt-5 space-y-4">
        {rows.length === 0 && (
          <p className="py-6 text-center text-sm text-ink-faint">No transactions.</p>
        )}
        {rows.map((r, i) => (
          <div key={r.category}>
            <div className="flex items-baseline justify-between gap-3">
              <span className="flex min-w-0 items-center gap-2 text-sm text-ink">
                <span className="truncate font-medium" title={r.category}>{r.category}</span>
                <span className="shrink-0 rounded-full bg-surface-sunk px-1.5 text-[11px] text-ink-faint tnum">
                  {r.count}
                </span>
              </span>
              <span className="shrink-0 text-sm font-semibold tnum text-ink">{formatMoney(r.amount)}</span>
            </div>
            <div className="mt-1.5 flex items-center gap-3">
              <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-sunk">
                <motion.div
                  className={`h-full rounded-full ${barCls}`}
                  initial={{ width: 0 }}
                  animate={{ width: `${((r.amount || 0) / max) * 100}%` }}
                  transition={{ duration: 0.7, delay: 0.05 * i, ease: [0.22, 1, 0.36, 1] }}
                />
              </div>
              <span className="w-12 shrink-0 text-right text-xs text-ink-faint tnum">{formatPct(r.pct)}</span>
            </div>
          </div>
        ))}
      </div>
    </div>
  )
}

export function CategoriesTab({ summary }) {
  return (
    <div className="grid gap-5 lg:grid-cols-2">
      <CategoryColumn
        title="Credits by category"
        rows={summary.credit_categories}
        total={summary.total_credits}
        tone="credit"
      />
      <CategoryColumn
        title="Debits by category"
        rows={summary.debit_categories}
        total={summary.total_debits}
        tone="debit"
      />
    </div>
  )
}
