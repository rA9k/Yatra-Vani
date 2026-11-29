import { useCallback, useEffect, useRef, useState } from 'react'

const getSR = () =>
  typeof window !== 'undefined' ? window.SpeechRecognition || window.webkitSpeechRecognition : null

export const browserSpeechSupported = () => Boolean(getSR())

/**
 * Speech-to-text. "browser" uses the Web Speech API (no key, streams interim text);
 * any other engine records audio and posts it to /api/voice/transcribe.
 * Calls onFinal(text) once with the final transcript.
 */
export function useVoiceInput({ speechLang, lang, engine, onFinal, onError }) {
  const [status, setStatus] = useState('idle') // idle | listening | transcribing
  const [interim, setInterim] = useState('')
  const recRef = useRef(null)
  const mediaRef = useRef(null)
  const chunksRef = useRef([])
  const cbRef = useRef({ onFinal, onError })
  cbRef.current = { onFinal, onError }

  const startBrowser = useCallback(() => {
    const SR = getSR()
    const rec = new SR()
    rec.lang = speechLang
    rec.interimResults = true
    rec.maxAlternatives = 1
    let finalText = ''
    rec.onresult = (e) => {
      let partial = ''
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const piece = e.results[i][0].transcript
        if (e.results[i].isFinal) finalText += piece + ' '
        else partial += piece
      }
      setInterim((finalText + partial).trim())
    }
    rec.onerror = (e) => {
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') cbRef.current.onError('micDenied')
      else if (e.error !== 'no-speech' && e.error !== 'aborted') cbRef.current.onError('noSpeech')
    }
    rec.onend = () => {
      setStatus('idle')
      const text = finalText.trim()
      if (text) cbRef.current.onFinal(text)
    }
    recRef.current = rec
    setInterim('')
    setStatus('listening')
    rec.start()
  }, [speechLang])

  const startServer = useCallback(async () => {
    let stream
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
    } catch {
      cbRef.current.onError('micDenied')
      return
    }
    const mr = new MediaRecorder(stream)
    chunksRef.current = []
    mr.ondataavailable = (e) => e.data.size > 0 && chunksRef.current.push(e.data)
    mr.onstop = async () => {
      stream.getTracks().forEach((t) => t.stop())
      const blob = new Blob(chunksRef.current, { type: mr.mimeType || 'audio/webm' })
      if (blob.size < 600) {
        setStatus('idle')
        cbRef.current.onError('noSpeech')
        return
      }
      setStatus('transcribing')
      try {
        const fd = new FormData()
        fd.append('file', blob, 'utterance.webm')
        fd.append('lang', lang)
        fd.append('engine', engine)
        const res = await fetch('/api/voice/transcribe', { method: 'POST', body: fd })
        const data = await res.json().catch(() => ({}))
        if (!res.ok) throw new Error(data.detail || `ASR ${res.status}`)
        setStatus('idle')
        if (data.transcript) cbRef.current.onFinal(data.transcript)
        else cbRef.current.onError('noSpeech')
      } catch (err) {
        setStatus('idle')
        cbRef.current.onError(err.message)
      }
    }
    mediaRef.current = mr
    setInterim('')
    setStatus('listening')
    mr.start()
  }, [lang, engine])

  const stop = useCallback(() => {
    if (engine === 'browser') recRef.current?.stop()
    else if (mediaRef.current?.state === 'recording') mediaRef.current.stop()
  }, [engine])

  const toggle = useCallback(() => {
    if (status === 'listening') return stop()
    if (status !== 'idle') return
    if (engine === 'browser') startBrowser()
    else startServer()
  }, [status, engine, stop, startBrowser, startServer])

  useEffect(() => () => recRef.current?.abort?.(), [])

  return { status, interim, toggle, stop }
}

/** Text-to-speech in the selected language, with a check that a matching voice exists. */
export function useSpeech(speechLang, muted) {
  const [hasVoice, setHasVoice] = useState(true)

  useEffect(() => {
    if (typeof window === 'undefined' || !('speechSynthesis' in window)) {
      setHasVoice(false)
      return
    }
    const check = () => {
      const voices = window.speechSynthesis.getVoices()
      if (!voices.length) return // list loads async; keep optimistic until it arrives
      const prefix = speechLang.split('-')[0]
      setHasVoice(voices.some((v) => v.lang?.toLowerCase().startsWith(prefix)))
    }
    check()
    window.speechSynthesis.addEventListener('voiceschanged', check)
    return () => window.speechSynthesis.removeEventListener('voiceschanged', check)
  }, [speechLang])

  const speak = useCallback(
    (text) => {
      if (muted || !text || !('speechSynthesis' in window)) return
      window.speechSynthesis.cancel()
      const u = new SpeechSynthesisUtterance(text)
      u.lang = speechLang
      const prefix = speechLang.split('-')[0]
      const voice =
        window.speechSynthesis.getVoices().find((v) => v.lang === speechLang) ||
        window.speechSynthesis.getVoices().find((v) => v.lang?.startsWith(prefix))
      if (voice) u.voice = voice
      window.speechSynthesis.speak(u)
    },
    [speechLang, muted]
  )

  return { speak, hasVoice }
}
