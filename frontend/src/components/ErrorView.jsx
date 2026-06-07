import { motion } from 'framer-motion'
import { IconAlert, IconRefresh } from './icons.jsx'

const GUIDANCE = {
  ScannedPDFError: {
    title: 'This looks like a scanned PDF',
    hint: 'The file has no text layer, so transactions can’t be read (OCR is out of scope). Use a digital PDF or an Excel export from your bank instead.',
  },
  EncryptedPDFError: {
    title: 'This PDF is password-protected',
    hint: 'Add the document password under Advanced options, then try again.',
  },
  IngestError: {
    title: 'Couldn’t read this statement',
    hint: 'The file couldn’t be parsed. Check it’s a real statement export (Excel or a digital PDF) and not a screenshot or report.',
  },
  NetworkError: {
    title: 'Lost contact with the server',
    hint: 'The backend stopped responding. Make sure it’s running, then try again.',
  },
}

export function ErrorView({ error, onReset }) {
  const kind = error?.kind
  const g = GUIDANCE[kind] || {
    title: 'Something went wrong',
    hint: 'The statement couldn’t be processed.',
  }

  return (
    <div role="alert" className="mx-auto flex max-w-xl flex-col items-center pt-20 text-center sm:pt-28">
      <motion.span
        initial={{ scale: 0.7, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ type: 'spring', stiffness: 260, damping: 18 }}
        className="flex h-16 w-16 items-center justify-center rounded-2xl bg-debit-bg text-debit"
      >
        <IconAlert width={30} height={30} />
      </motion.span>
      <motion.h1
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.1 }}
        className="mt-6 text-3xl font-semibold tracking-tight text-ink"
      >
        {g.title}
      </motion.h1>
      <motion.p
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        transition={{ delay: 0.18 }}
        className="mt-3 text-base leading-relaxed text-ink-soft"
      >
        {g.hint}
      </motion.p>
      {error?.message && (
        <p className="mt-4 max-w-md rounded-xl border border-line bg-surface px-4 py-3 font-mono text-xs text-ink-faint">
          {error.message}
        </p>
      )}
      <motion.button
        initial={{ opacity: 0, y: 8 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ delay: 0.26 }}
        type="button"
        onClick={onReset}
        className="btn-primary mt-8"
      >
        <IconRefresh width={18} height={18} />
        Try another statement
      </motion.button>
    </div>
  )
}
