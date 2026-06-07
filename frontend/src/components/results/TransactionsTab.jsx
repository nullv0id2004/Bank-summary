import { useMemo, useState } from 'react'
import { Segmented } from '../ui.jsx'
import { formatDateNumeric, formatMoney } from '../../lib/format.js'
import { IconSearch } from '../icons.jsx'

export function TransactionsTab({ transactions }) {
  const [query, setQuery] = useState('')
  const [dir, setDir] = useState('all') // all | Cr. | Dr.

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase()
    return transactions.filter((t) => {
      if (dir !== 'all' && t.cr_dr !== dir) return false
      if (!q) return true
      return (
        (t.description || '').toLowerCase().includes(q) ||
        (t.category || '').toLowerCase().includes(q)
      )
    })
  }, [transactions, query, dir])

  return (
    <div>
      <div className="mb-4 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div className="relative max-w-sm flex-1">
          <span className="pointer-events-none absolute left-3.5 top-1/2 -translate-y-1/2 text-ink-faint">
            <IconSearch width={17} height={17} />
          </span>
          <input
            type="search"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search description or category…"
            className="field-input pl-10"
            aria-label="Search transactions"
          />
        </div>
        <div className="flex items-center gap-3">
          <span role="status" aria-live="polite" className="text-xs text-ink-faint tnum">
            {filtered.length} of {transactions.length}
          </span>
          <Segmented
            value={dir}
            onChange={setDir}
            layoutId="txn-dir-filter"
            label="Filter by direction"
            size="sm"
            options={[
              { value: 'all', label: 'All' },
              { value: 'Cr.', label: 'Credits' },
              { value: 'Dr.', label: 'Debits' },
            ]}
          />
        </div>
      </div>

      <div className="card overflow-hidden">
        <div className="max-h-[60vh] overflow-auto">
          <table className="w-full border-collapse text-sm">
            <thead className="sticky top-0 z-10 bg-surface-sunk/95 backdrop-blur">
              <tr className="text-left text-[11px] font-semibold uppercase tracking-wider text-ink-faint">
                <th scope="col" className="hidden px-4 py-3 font-semibold sm:table-cell">#</th>
                <th scope="col" className="px-4 py-3 font-semibold">Date</th>
                <th scope="col" className="px-4 py-3 font-semibold">Description</th>
                <th scope="col" className="hidden px-4 py-3 font-semibold md:table-cell">Category</th>
                <th scope="col" className="px-4 py-3 text-right font-semibold">Amount</th>
                <th scope="col" className="hidden px-4 py-3 text-right font-semibold md:table-cell">Balance</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((t, i) => {
                const credit = t.cr_dr === 'Cr.'
                return (
                  <tr
                    key={t.srl ?? i}
                    className="border-t border-line/70 transition-colors hover:bg-surface-sunk/60"
                  >
                    <td className="hidden px-4 py-3 text-ink-faint tnum sm:table-cell">{t.srl}</td>
                    <td className="whitespace-nowrap px-4 py-3 text-ink-soft tnum">
                      {formatDateNumeric(t.txn_date)}
                    </td>
                    <td className="max-w-[24rem] px-4 py-3">
                      <span className="block truncate font-medium text-ink" title={t.description}>
                        {t.description}
                      </span>
                      {/* On phones the category column is hidden — show it inline. */}
                      {t.category && (
                        <span className="mt-1 block truncate text-xs text-ink-faint md:hidden" title={t.category}>
                          {t.category}
                        </span>
                      )}
                    </td>
                    <td className="hidden px-4 py-3 md:table-cell">
                      {t.category && (
                        <span className="chip max-w-[16rem] truncate" title={t.category}>
                          {t.category}
                        </span>
                      )}
                    </td>
                    <td className={`whitespace-nowrap px-4 py-3 text-right font-semibold tnum ${
                      credit ? 'text-credit' : 'text-debit'
                    }`}>
                      <span className="mr-1 text-[10px] font-bold uppercase opacity-60">{credit ? 'Cr' : 'Dr'}</span>
                      {formatMoney(t.amount_abs)}
                    </td>
                    <td className="hidden whitespace-nowrap px-4 py-3 text-right text-ink-soft tnum md:table-cell">
                      {t.balance === null ? '—' : formatMoney(t.balance)}
                    </td>
                  </tr>
                )
              })}
              {filtered.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-12 text-center text-sm text-ink-faint">
                    No transactions match your filter.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  )
}
