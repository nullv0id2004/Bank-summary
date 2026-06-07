import { useEffect, useRef, useState } from 'react'
import { useReducedMotion } from 'framer-motion'

// Animate a number from 0 → target with an easeOut curve. Falls back to the final
// value immediately when the user prefers reduced motion.
export function useCountUp(target, { duration = 900, delay = 0 } = {}) {
  const reduce = useReducedMotion()
  const [value, setValue] = useState(reduce ? target : 0)
  const frame = useRef(0)
  const startTs = useRef(0)

  useEffect(() => {
    if (reduce) {
      setValue(target)
      return
    }
    const to = Number(target) || 0
    let timeoutId
    const tick = (ts) => {
      if (!startTs.current) startTs.current = ts
      const elapsed = ts - startTs.current
      const t = Math.min(1, elapsed / duration)
      const eased = 1 - Math.pow(1 - t, 3) // easeOutCubic
      setValue(to * eased)
      if (t < 1) frame.current = requestAnimationFrame(tick)
    }
    timeoutId = setTimeout(() => {
      startTs.current = 0
      frame.current = requestAnimationFrame(tick)
    }, delay)
    return () => {
      clearTimeout(timeoutId)
      cancelAnimationFrame(frame.current)
    }
  }, [target, duration, delay, reduce])

  return value
}
