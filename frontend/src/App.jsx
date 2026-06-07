import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, MotionConfig, motion } from 'framer-motion'
import { createJob, createSampleJob, getHealth, getJob } from './lib/api.js'
import { Masthead } from './components/Masthead.jsx'
import { UploadView } from './components/UploadView.jsx'
import { ProcessingView } from './components/ProcessingView.jsx'
import { ResultsView } from './components/ResultsView.jsx'
import { ErrorView } from './components/ErrorView.jsx'

const POLL_MS = 1100

const viewTransition = {
  initial: { opacity: 0, y: 14 },
  animate: { opacity: 1, y: 0 },
  exit: { opacity: 0, y: -10 },
  transition: { duration: 0.4, ease: [0.22, 1, 0.36, 1] },
}

export default function App() {
  const [health, setHealth] = useState(null)
  const [view, setView] = useState('upload') // upload | processing | results | error
  const [job, setJob] = useState(null)
  const [error, setError] = useState(null)
  const pollRef = useRef(null)
  // Monotonic token: a stale in-flight request/poll whose token no longer matches
  // the active run is ignored, so it can't clobber state after reset/relaunch.
  const runRef = useRef(0)
  const mainRef = useRef(null)
  const firstView = useRef(true)

  useEffect(() => {
    getHealth().then(setHealth).catch(() => setHealth({ ok: false }))
    return () => clearInterval(pollRef.current)
  }, [])

  // Move focus into the main region on each view change (after the first paint),
  // so keyboard/screen-reader users land in the freshly-shown content.
  useEffect(() => {
    if (firstView.current) { firstView.current = false; return }
    mainRef.current?.focus()
  }, [view])

  const stopPolling = useCallback(() => {
    clearInterval(pollRef.current)
    pollRef.current = null
  }, [])

  const beginPolling = useCallback((id, runId) => {
    stopPolling()
    const poll = async () => {
      try {
        const snapshot = await getJob(id)
        if (runRef.current !== runId) return // superseded by reset/relaunch
        setJob(snapshot)
        if (snapshot.status === 'done') {
          stopPolling()
          setView('results')
        } else if (snapshot.status === 'error') {
          stopPolling()
          setError({ message: snapshot.error, kind: snapshot.error_kind })
          setView('error')
        }
      } catch (err) {
        if (runRef.current !== runId) return
        stopPolling()
        setError({ message: err.message, kind: 'NetworkError' })
        setView('error')
      }
    }
    pollRef.current = setInterval(poll, POLL_MS)
    poll()
  }, [stopPolling])

  const launch = useCallback(async (starter) => {
    const runId = ++runRef.current
    setError(null)
    try {
      const snapshot = await starter()
      if (runRef.current !== runId) return // user navigated away before it returned
      setJob(snapshot)
      setView('processing')
      beginPolling(snapshot.id, runId)
    } catch (err) {
      if (runRef.current !== runId) return
      setError({ message: err.message, kind: 'SubmitError' })
      setView('error')
    }
  }, [beginPolling])

  const handleUpload = useCallback(
    (file, options) => launch(() => createJob(file, options)), [launch],
  )
  const handleSample = useCallback(() => launch(() => createSampleJob()), [launch])

  const reset = useCallback(() => {
    runRef.current++ // invalidate any in-flight poll/submit
    stopPolling()
    setJob(null)
    setError(null)
    setView('upload')
  }, [stopPolling])

  const ANNOUNCE = {
    upload: 'Upload a bank statement.',
    processing: 'Summarizing your statement.',
    results: 'Summary ready.',
    error: 'Something went wrong.',
  }

  return (
    <MotionConfig reducedMotion="user">
    <div className="relative min-h-screen overflow-x-hidden">
      <div className="grain" aria-hidden="true" />
      {/* Politely announce view changes to screen readers. */}
      <p className="sr-only" role="status" aria-live="polite">{ANNOUNCE[view]}</p>
      <div className="relative z-10 mx-auto flex min-h-screen w-full max-w-6xl flex-col px-5 sm:px-8">
        <Masthead health={health} onHome={reset} interactive={view !== 'upload'} />

        <main ref={mainRef} className="flex-1 pb-20 focus:outline-none" tabIndex={-1}>
          <AnimatePresence mode="wait">
            {view === 'upload' && (
              <motion.div key="upload" {...viewTransition}>
                <UploadView health={health} onUpload={handleUpload} onSample={handleSample} />
              </motion.div>
            )}
            {view === 'processing' && (
              <motion.div key="processing" {...viewTransition}>
                <ProcessingView job={job} health={health} />
              </motion.div>
            )}
            {view === 'results' && job?.result && (
              <motion.div key="results" {...viewTransition}>
                <ResultsView job={job} onReset={reset} />
              </motion.div>
            )}
            {view === 'error' && (
              <motion.div key="error" {...viewTransition}>
                <ErrorView error={error} onReset={reset} />
              </motion.div>
            )}
          </AnimatePresence>
        </main>

        <footer className="border-t border-line/70 py-6 text-center text-xs text-ink-faint">
          AMSD · Indian bank statements → reconciled, categorized ledgers ·
          {' '}figures rendered as live Excel formulas
        </footer>
      </div>
    </div>
    </MotionConfig>
  )
}
