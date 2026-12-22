import { useEffect, useRef, useState } from "react"

export function useModel() {
  const worker = useRef<Worker | null>(null)
  const [skip, setSkip] = useState<(() => void) | null>(null)
  const [status, setStatus] = useState<"off" | "loading" | "ready" | "failed">("off")
  useEffect(() => () => worker.current?.terminate(), [])

  function stop(failed = false) {
    worker.current?.terminate()
    worker.current = null
    setStatus(failed ? "failed" : "off")
  }
  function toggle() {
    if (worker.current) return stop()
    setStatus("loading")
    try {
      const current = new Worker(new URL("./inference.worker.ts", import.meta.url), { type: "module" })
      worker.current = current
      current.onerror = () => stop(true)
      current.onmessage = ({ data }) => data === true ? setStatus("ready") : stop(true)
    } catch {
      stop(true)
    }
  }
  async function infer(message: string) {
    const current = worker.current
    if (!current || status !== "ready" || message.length > 300 ||
        /\b(add|remove|delete|clear|cancel|confirm|approve|review|checkout|order|swap|switch|allow|hatao|haan|nahi|yes|no|first|second|third|wala|more|aur|d\d+)\b/i.test(message) ||
        /^(menu|menu dikhao|hi|hello|help|cart|budget|show cart)$/i.test(message)) return undefined
    return new Promise<unknown>((resolve) => {
      const fail = () => {
        clearTimeout(timer)
        stop(true)
        resolve(false)
      }
      const timer = setTimeout(fail, 75000)
      setSkip(() => fail)
      current.onerror = fail
      current.onmessage = ({ data }) => {
        clearTimeout(timer)
        current.onerror = () => stop(true)
        resolve(data)
      }
      current.postMessage(message)
    }).finally(() => setSkip(null))
  }
  return { status, toggle, infer, skip }
}
