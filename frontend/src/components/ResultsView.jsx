import { useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { formatDateLong, formatMoney, maskAccount } from '../lib/format.js'
import { useCountUp } from '../lib/useCountUp.js'
import {
  IconAlert, IconCheckCircle, IconDownload, IconEye, IconEyeOff, IconRefresh, IconX,
} from './icons.jsx'
import { TransactionsTab } from './results/TransactionsTab.jsx'
import { CategoriesTab } from './results/CategoriesTab.jsx'
import { ReviewTab } from './results/ReviewTab.jsx'

function ReconBadge({ reconciled }) {
  const map = {
    true: { label: 'Reconciled', cls: 'bg-credit-bg text-credit', Icon: IconCheckCircle },
    false: { label: 'Not reconciled', cls: 'bg-debit-bg text-debit', Icon: IconX },
    null: { label: 'Unverified — no balances', cls: 'bg-warn-bg text-warn', Icon: IconAlert },
  }
  const { label, cls, Icon } = map[String(reconciled)]
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${cls}`}>
      <Icon width={15} height={15} />
      {label}
    </span>
  )
}

const STAT_VALUE_CLS =
  'mt-3 font-semibold leading-tight tracking-tight tnum text-[clamp(1.1rem,4.6vw,1.75rem)]'

function MoneyStat({ label, value, tone = 'ink', sign = false, delay = 0 }) {
  const target = Number(value) || 0
  const animated = useCountUp(Math.abs(target), { delay })
  // Settle detection: only the magnitude animates; the sign is fixed from the
  // target, and paise appear only once it lands (so the last digits don't flicker).
  const atRest = Math.abs(animated - Math.abs(target)) < 0.5
  const body = formatMoney(animated, { decimals: atRest })
  const prefix = sign && animated > 0 ? (target < 0 ? '−' : '+') : ''
  const toneCls = { ink: 'text-ink', credit: 'text-credit', debit: 'text-debit', accent: 'text-accent' }[tone]
  return (
    <div className="card ticks relative p-5">
      <p className="eyebrow">{label}</p>
      <p className={`${STAT_VALUE_CLS} ${toneCls}`}>{prefix}{body}</p>
    </div>
  )
}

function CountStat({ label, value, delay = 0 }) {
  const animated = useCountUp(Number(value) || 0, { delay })
  return (
    <div className="card ticks relative p-5">
      <p className="eyebrow">{label}</p>
      <p className={`${STAT_VALUE_CLS} text-ink`}>{Math.round(animated)}</p>
    </div>
  )
}

const TABS = [
  { key: 'transactions', label: 'Transactions' },
  { key: 'categories', label: 'Categories' },
  { key: 'review', label: 'Review' },
]

export function ResultsView({ job, onReset }) {
  const result = job.result
  const { metadata: m, summary: s, transactions, review_items: review, warnings } = result
  const [tab, setTab] = useState('transactions')
  const [revealAcct, setRevealAcct] = useState(false)
  const tabRefs = useRef({})

  const onTabKey = (e) => {
    if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return
    e.preventDefault()
    const i = TABS.findIndex((t) => t.key === tab)
    const dir = e.key === 'ArrowRight' ? 1 : -1
    const next = TABS[(i + dir + TABS.length) % TABS.length]
    setTab(next.key)
    tabRefs.current[next.key]?.focus()
  }

  return (
    <div className="pt-4">
      {/* Identity header */}
      <motion.section
        initial={{ opacity: 0, y: 12 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.5 }}
        className="card relative overflow-hidden p-6 sm:p-8"
      >
        <div className="flex flex-col gap-6 lg:flex-row lg:items-start lg:justify-between">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-3">
              <ReconBadge reconciled={result.reconciled} />
              {m.bank_name && <span className="chip">{m.bank_name}</span>}
              <span className="chip">{m.currency || 'INR'}</span>
            </div>
            <h1 className="mt-4 truncate font-display text-3xl font-semibold tracking-tight text-ink sm:text-4xl">
              {m.account_holder || 'Bank statement'}
            </h1>
            <div className="mt-3 flex flex-wrap items-center gap-x-6 gap-y-1.5 text-sm text-ink-soft">
              {m.account_no && (
                <span className="inline-flex items-center gap-2 font-mono tnum">
                  {revealAcct ? m.account_no : (maskAccount(m.account_no) || m.account_no)}
                  <button
                    type="button"
                    onClick={() => setRevealAcct((v) => !v)}
                    className="text-ink-faint transition-colors hover:text-ink"
                    aria-label={revealAcct ? 'Hide account number' : 'Reveal account number'}
                  >
                    {revealAcct ? <IconEyeOff width={15} height={15} /> : <IconEye width={15} height={15} />}
                  </button>
                </span>
              )}
              {m.period_start && (
                <span>
                  {formatDateLong(m.period_start)} <span className="text-ink-faint">→</span>{' '}
                  {formatDateLong(m.period_end)}
                </span>
              )}
            </div>
          </div>

          <div className="flex shrink-0 flex-col items-stretch gap-2.5 sm:flex-row lg:flex-col">
            <a href={job.downloads.xlsx} className="btn-primary" download>
              <IconDownload width={18} height={18} />
              Excel workbook
            </a>
            {job.downloads.json && (
              <a href={job.downloads.json} className="btn-ghost" download>
                <IconDownload width={17} height={17} />
                JSON
              </a>
            )}
            <button type="button" onClick={onReset} className="btn-quiet justify-center">
              <IconRefresh width={16} height={16} />
              New statement
            </button>
            {job.recalc_status === 'skipped' && (
              <p className="max-w-[15rem] text-[11px] leading-snug text-warn">
                Formulas aren’t pre-evaluated (LibreOffice not found) — they’ll calculate
                when you open the file.
              </p>
            )}
          </div>
        </div>

        {/* Opening / closing balance ribbon */}
        {(s.opening_balance !== null || s.closing_balance !== null) && (
          <div className="mt-7 flex flex-wrap items-center gap-x-10 gap-y-3 border-t border-line pt-5">
            <div>
              <p className="eyebrow">Opening balance</p>
              <p className="mt-1 text-lg font-semibold tnum text-ink">{formatMoney(s.opening_balance)}</p>
            </div>
            <div className="hidden h-8 w-px bg-line sm:block" />
            <div>
              <p className="eyebrow">Closing balance</p>
              <p className="mt-1 text-lg font-semibold tnum text-ink">{formatMoney(s.closing_balance)}</p>
            </div>
          </div>
        )}

        {/* Warnings (present at mount and static thereafter) */}
        {warnings?.length > 0 && (
          <motion.div
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: 0.2 }}
            className="mt-6 rounded-xl bg-warn-bg px-4 py-3"
          >
            <p className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-warn">
              <IconAlert width={15} height={15} /> Notes
            </p>
            <ul className="mt-2 space-y-1 text-sm text-warn">
              {warnings.map((w, i) => <li key={i}>· {w}</li>)}
            </ul>
          </motion.div>
        )}
      </motion.section>

      {/* KPI strip */}
      <div className="mt-5 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <MoneyStat label="Total credits" value={s.total_credits} tone="credit" delay={120} />
        <MoneyStat label="Total debits" value={s.total_debits} tone="debit" delay={200} />
        <MoneyStat label="Net movement" value={s.net_movement} tone={s.net_movement >= 0 ? 'credit' : 'debit'} sign delay={280} />
        <CountStat label="Transactions" value={s.transaction_count} delay={360} />
      </div>

      {/* Tabs */}
      <div className="mt-10">
        <div role="tablist" aria-label="Statement views" onKeyDown={onTabKey} className="flex items-center gap-1 border-b border-line">
          {TABS.map((t) => {
            const active = tab === t.key
            const count = t.key === 'review' ? review.length : null
            return (
              <button
                key={t.key}
                ref={(el) => { tabRefs.current[t.key] = el }}
                type="button"
                role="tab"
                id={`tab-${t.key}`}
                aria-selected={active}
                aria-controls={`panel-${t.key}`}
                tabIndex={active ? 0 : -1}
                onClick={() => setTab(t.key)}
                className={`relative px-4 py-3 text-sm font-semibold transition-colors ${
                  active ? 'text-ink' : 'text-ink-faint hover:text-ink-soft'
                }`}
              >
                <span className="inline-flex items-center gap-2">
                  {t.label}
                  {count !== null && (
                    <span className={`rounded-full px-1.5 py-0.5 text-[11px] tnum ${
                      active ? 'bg-accent text-surface' : 'bg-surface-sunk text-ink-faint'
                    }`}>
                      {count}
                    </span>
                  )}
                </span>
                {active && (
                  <motion.span
                    layoutId="tab-underline"
                    className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-accent"
                    transition={{ type: 'spring', stiffness: 420, damping: 34 }}
                  />
                )}
              </button>
            )
          })}
        </div>

        <div className="mt-6">
          <AnimatePresence mode="wait">
            <motion.div
              key={tab}
              role="tabpanel"
              id={`panel-${tab}`}
              aria-labelledby={`tab-${tab}`}
              tabIndex={0}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -6 }}
              transition={{ duration: 0.28 }}
            >
              {tab === 'transactions' && <TransactionsTab transactions={transactions} />}
              {tab === 'categories' && <CategoriesTab summary={s} />}
              {tab === 'review' && <ReviewTab items={review} />}
            </motion.div>
          </AnimatePresence>
        </div>
      </div>
    </div>
  )
}
