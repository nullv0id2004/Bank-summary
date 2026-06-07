import { useRef, useState } from 'react'
import { AnimatePresence, motion } from 'framer-motion'
import { fileSize } from '../lib/format.js'
import { Segmented, Toggle } from './ui.jsx'
import {
  IconArrowRight, IconChevron, IconDoc, IconSparkle, IconUpload, IconX,
} from './icons.jsx'

const DEFAULT_EXTS = ['.pdf', '.xlsx', '.xlsm', '.xls']

const container = {
  hidden: {},
  show: { transition: { staggerChildren: 0.09, delayChildren: 0.05 } },
}
const item = {
  hidden: { opacity: 0, y: 16 },
  show: { opacity: 1, y: 0, transition: { duration: 0.55, ease: [0.22, 1, 0.36, 1] } },
}

export function UploadView({ health, onUpload, onSample }) {
  const exts = health?.accepted_extensions || DEFAULT_EXTS
  const models = health?.models || []
  const isGemini = health?.provider === 'gemini'

  const [file, setFile] = useState(null)
  const [dragging, setDragging] = useState(false)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const inputRef = useRef(null)

  const [model, setModel] = useState('')
  const [reviewThreshold, setReviewThreshold] = useState('')
  const [dateOrder, setDateOrder] = useState('')
  const [password, setPassword] = useState('')
  const [jsonOut, setJsonOut] = useState(true)

  const accept = exts.join(',')
  const extLabel = exts.map((e) => e.replace('.', '').toUpperCase()).join(' · ')

  const pickFile = (f) => {
    if (!f) return
    const ok = exts.some((e) => f.name.toLowerCase().endsWith(e))
    if (!ok) return
    setFile(f)
  }

  const onDrop = (e) => {
    e.preventDefault()
    setDragging(false)
    pickFile(e.dataTransfer.files?.[0])
  }

  const submit = () => {
    if (!file || submitting) return
    setSubmitting(true)
    onUpload(file, {
      model, reviewThreshold, dateOrder, password, jsonOut,
    })
  }

  const runSample = () => {
    if (submitting) return
    setSubmitting(true)
    onSample()
  }

  return (
    <motion.div variants={container} initial="hidden" animate="show" className="pt-6 sm:pt-12">
      {/* Hero */}
      <motion.p variants={item} className="eyebrow">
        India · INR · Excel &amp; digital PDF
      </motion.p>
      <motion.h1
        variants={item}
        className="mt-4 max-w-3xl text-4xl font-semibold leading-[1.05] tracking-tight text-ink sm:text-6xl"
      >
        AMSD Bank Statement{' '}
        <span className="italic text-accent">Summarizer</span>
      </motion.h1>
      <motion.p variants={item} className="mt-5 max-w-xl text-base leading-relaxed text-ink-soft">
        Drop one statement and get back a clean, reconciled, category-coded ledger —
        a three-sheet Excel workbook with live formulas, plus a follow-up sheet of
        questions to raise with the client.
      </motion.p>

      {/* Dropzone */}
      <motion.div variants={item} className="mt-10">
        <div
          onDragOver={(e) => { e.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
          onClick={() => inputRef.current?.click()}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); inputRef.current?.click() } }}
          aria-label="Upload a bank statement"
          aria-describedby="dropzone-formats"
          className={`ticks relative flex min-h-[220px] cursor-pointer flex-col items-center justify-center rounded-3xl border-2 border-dashed px-6 py-12 text-center transition-all duration-300 ${
            dragging
              ? 'border-accent bg-accent-ghost scale-[1.01]'
              : 'border-line-strong bg-surface/70 hover:border-ink-faint hover:bg-surface'
          }`}
        >
          <input
            ref={inputRef}
            type="file"
            accept={accept}
            className="hidden"
            onChange={(e) => pickFile(e.target.files?.[0])}
          />
          <motion.span
            animate={dragging ? { y: -6, scale: 1.08 } : { y: 0, scale: 1 }}
            transition={{ type: 'spring', stiffness: 300, damping: 20 }}
            className="flex h-14 w-14 items-center justify-center rounded-2xl border border-line-strong bg-surface text-accent shadow-card"
          >
            <IconUpload width={26} height={26} />
          </motion.span>
          <p className="mt-5 text-lg font-semibold text-ink">
            {dragging ? 'Release to add the statement' : 'Drop a statement, or click to browse'}
          </p>
          <p id="dropzone-formats" className="mt-1.5 text-sm text-ink-faint">{extLabel} · up to 25 MB</p>
        </div>

        {/* Selected file chip */}
        <AnimatePresence>
          {file && (
            <motion.div
              initial={{ opacity: 0, height: 0, marginTop: 0 }}
              animate={{ opacity: 1, height: 'auto', marginTop: 16 }}
              exit={{ opacity: 0, height: 0, marginTop: 0 }}
              transition={{ duration: 0.3 }}
              className="overflow-hidden"
            >
              <div className="flex items-center justify-between gap-3 rounded-2xl border border-line bg-surface px-4 py-3 shadow-card">
                <div className="flex min-w-0 items-center gap-3">
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-accent-ghost text-accent">
                    <IconDoc width={20} height={20} />
                  </span>
                  <div className="min-w-0">
                    <p className="truncate text-sm font-semibold text-ink">{file.name}</p>
                    <p className="text-xs text-ink-faint tnum">{fileSize(file.size)}</p>
                  </div>
                </div>
                <button
                  type="button"
                  onClick={(e) => { e.stopPropagation(); setFile(null) }}
                  className="flex h-8 w-8 items-center justify-center rounded-lg text-ink-faint transition-colors hover:bg-surface-sunk hover:text-debit"
                  aria-label="Remove file"
                >
                  <IconX width={18} height={18} />
                </button>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>

      {/* Actions */}
      <motion.div variants={item} className="mt-6 flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={submit}
          disabled={!file || submitting}
          className="btn-primary disabled:cursor-not-allowed disabled:opacity-40 disabled:shadow-none"
        >
          {submitting ? 'Starting…' : 'Summarize statement'}
          <IconArrowRight width={18} height={18} />
        </button>
        <button type="button" onClick={runSample} disabled={submitting} className="btn-ghost disabled:opacity-40">
          <IconSparkle width={17} height={17} />
          Try a sample
        </button>
        <button
          type="button"
          onClick={() => setShowAdvanced((v) => !v)}
          className="btn-quiet ml-auto"
          aria-expanded={showAdvanced}
        >
          Advanced options
          <motion.span animate={{ rotate: showAdvanced ? 180 : 0 }} transition={{ duration: 0.25 }}>
            <IconChevron width={16} height={16} />
          </motion.span>
        </button>
      </motion.div>

      {/* Advanced options */}
      <AnimatePresence initial={false}>
        {showAdvanced && (
          <motion.div
            initial={{ opacity: 0, height: 0, marginTop: 0 }}
            animate={{ opacity: 1, height: 'auto', marginTop: 16 }}
            exit={{ opacity: 0, height: 0, marginTop: 0 }}
            transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
            className="overflow-hidden"
          >
            <div className="card p-6">
              <div className="grid gap-6 sm:grid-cols-2">
                {models.length > 1 && (
                  <div>
                    <label className="field-label" htmlFor="opt-model">Model</label>
                    <select
                      id="opt-model"
                      value={model}
                      onChange={(e) => setModel(e.target.value)}
                      className="field-input"
                    >
                      {models.map((m) => (
                        <option key={m.id || 'auto'} value={m.id}>{m.label}</option>
                      ))}
                    </select>
                  </div>
                )}
                <div>
                  <label className="field-label" htmlFor="opt-threshold">Review threshold (₹)</label>
                  <input
                    id="opt-threshold"
                    type="number"
                    inputMode="numeric"
                    placeholder={health?.defaults?.review_threshold || '10000'}
                    value={reviewThreshold}
                    onChange={(e) => setReviewThreshold(e.target.value)}
                    className="field-input tnum"
                  />
                  <p className="mt-1.5 text-xs text-ink-faint">Flag transactions at or above this value.</p>
                </div>
                <div>
                  <span className="field-label">Date order</span>
                  <Segmented
                    value={dateOrder}
                    onChange={setDateOrder}
                    layoutId="dateorder-seg"
                    size="sm"
                    label="Date order"
                    options={[
                      { value: '', label: 'Day-first' },
                      { value: 'monthfirst', label: 'Month-first' },
                    ]}
                  />
                  <p className="mt-1.5 text-xs text-ink-faint">For Excel inputs (PDF dates are read directly).</p>
                </div>
                <div>
                  <label className="field-label" htmlFor="opt-pass">PDF password</label>
                  <input
                    id="opt-pass"
                    type="password"
                    placeholder="For protected PDFs"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="field-input"
                    autoComplete="off"
                  />
                </div>
              </div>
              <div className="mt-6 border-t border-line pt-5">
                <Toggle
                  checked={jsonOut}
                  onChange={setJsonOut}
                  label="Also export canonical JSON"
                  hint="A machine-readable copy alongside the Excel workbook."
                />
              </div>
              {isGemini && (
                <p className="mt-5 rounded-xl bg-warn-bg px-4 py-3 text-xs leading-relaxed text-warn">
                  Running on Gemini's free tier — use synthetic data only. The free tier may
                  train on inputs; never send a real client's statement here.
                </p>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </motion.div>
  )
}
