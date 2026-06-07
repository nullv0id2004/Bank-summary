import { useState } from 'react'
import { motion } from 'framer-motion'
import { formatDateNumeric, formatMoney } from '../../lib/format.js'
import { IconCheckCircle } from '../icons.jsx'

function ReviewCard({ item, index }) {
  const [response, setResponse] = useState('')
  const credit = item.cr_dr === 'Cr.'
  return (
    <motion.div
      initial={{ opacity: 0, y: 14 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.4, delay: Math.min(index * 0.05, 0.4) }}
      className="card p-5 sm:p-6"
    >
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-3">
          <span className="text-xs text-ink-faint tnum">#{item.srl}</span>
          <span className="text-sm text-ink-soft tnum">{formatDateNumeric(item.txn_date)}</span>
          {item.category && <span className="chip">{item.category}</span>}
        </div>
        <span className={`text-base font-semibold tnum ${credit ? 'text-credit' : 'text-debit'}`}>
          <span className="mr-1 text-[10px] font-bold uppercase opacity-60">{credit ? 'Cr' : 'Dr'}</span>
          {formatMoney(item.amount_abs)}
        </span>
      </div>

      <p className="mt-3 text-sm font-medium leading-relaxed text-ink">{item.description}</p>

      <div className="mt-4 rounded-xl border border-accent/15 bg-accent-ghost px-4 py-3">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-accent">Clarification</p>
        <p className="mt-1 text-sm leading-relaxed text-ink">{item.question}</p>
      </div>

      <div className="mt-4">
        <label className="field-label" htmlFor={`resp-${item.srl}`}>Client response</label>
        <textarea
          id={`resp-${item.srl}`}
          value={response}
          onChange={(e) => setResponse(e.target.value)}
          rows={2}
          placeholder="Record the client's answer here…"
          className="field-input resize-y"
        />
      </div>
    </motion.div>
  )
}

export function ReviewTab({ items }) {
  if (!items || items.length === 0) {
    return (
      <div className="card flex flex-col items-center justify-center px-6 py-16 text-center">
        <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-credit-bg text-credit">
          <IconCheckCircle width={28} height={28} />
        </span>
        <h3 className="mt-5 font-display text-xl font-semibold text-ink">Nothing flagged for review</h3>
        <p className="mt-2 max-w-sm text-sm text-ink-soft">
          No high-value or ambiguous transactions crossed the review threshold — the
          statement is clean to hand over.
        </p>
      </div>
    )
  }

  return (
    <div>
      <p className="mb-4 text-sm text-ink-soft">
        High-value or ambiguous transactions to raise with the client. Responses you note
        here are for your reference — the empty “Client Response” column also lives in the
        workbook’s <span className="font-medium text-ink">Review with Client</span> sheet.
      </p>
      <div className="grid gap-4 lg:grid-cols-2">
        {items.map((item, i) => <ReviewCard key={item.srl} item={item} index={i} />)}
      </div>
    </div>
  )
}
