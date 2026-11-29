import { useEffect, useRef, useState } from 'react'
import {
  Bus,
  MapPin,
  Mic,
  MicOff,
  Navigation,
  RefreshCw,
  Send,
  Volume2,
  VolumeX,
  Clock,
  ShieldCheck,
} from 'lucide-react'
import LiveMap from './components/LiveMap.jsx'

const LANGS = [
  { code: 'hi', label: 'हिन्दी', speech: 'hi-IN' },
  { code: 'gu', label: 'ગુજરાતી', speech: 'gu-IN' },
  { code: 'en', label: 'English', speech: 'en-IN' },
]

const SAMPLE_PROMPTS = [
  { text: 'Kalupur se Paldi jaane wali agli bus kab aayegi?', tag: 'AMTS Live' },
  { text: 'Ahmedabad se Rajkot ke liye shaam ki GSRTC bus kab hai?', tag: 'GSRTC' },
  { text: 'Maninagar se Lal Darwaja bus', tag: 'City Bus' },
  { text: 'Rajkot nahi, Surat', tag: 'Voice Fix' },
]

const ASR_OPTIONS = [
  { id: 'browser', label: 'Browser Voice (Zero Key)' },
  { id: 'local-base', label: 'Local Whisper Base (Offline)' },
  { id: 'whisper-large-v3', label: 'Groq Whisper Large v3' },
  { id: 'whisper-large-v3-turbo', label: 'Groq Whisper v3 Turbo' },
]

const NLU_OPTIONS = [
  { id: 'deterministic', label: 'NLU: Offline Rules (Zero Key)' },
  { id: 'ollama', label: 'NLU: Ollama glm-5.3-flash' },
  { id: 'groq', label: 'NLU: Groq GPT-OSS-20B' },
]

export default function App() {
  const [lang, setLang] = useState('hi')
  const [asrMode, setAsrMode] = useState(() =>
    typeof window !== 'undefined' && (window.SpeechRecognition || window.webkitSpeechRecognition)
      ? 'browser'
      : 'local-base'
  )
  const [nluProvider, setNluProvider] = useState('deterministic')
  const [muted, setMuted] = useState(false)
  const [recording, setRecording] = useState(false)
  const [processing, setProcessing] = useState(false)
  const [transcript, setTranscript] = useState('')
  const [inputText, setInputText] = useState('')
  const [health, setHealth] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [slots, setSlots] = useState({ origin: null, destination: null })

  const recognitionRef = useRef(null)
  const mediaRecorderRef = useRef(null)
  const audioChunksRef = useRef([])

  const fetchHealth = async () => {
    try {
      const res = await fetch('/api/health')
      if (res.ok) setHealth(await res.json())
    } catch {
      // Backend might still be booting
    }
  }

  useEffect(() => {
    fetchHealth()
    const id = setInterval(fetchHealth, 20000)
    return () => clearInterval(id)
  }, [])

  const speak = (text) => {
    if (muted || !text || typeof window === 'undefined' || !('speechSynthesis' in window)) return
    window.speechSynthesis.cancel()
    const utter = new SpeechSynthesisUtterance(text)
    const langObj = LANGS.find((l) => l.code === lang) || LANGS[0]
    utter.lang = langObj.speech
    utter.rate = 1.0
    window.speechSynthesis.speak(utter)
  }

  const runQuery = async (queryText) => {
    const clean = queryText.trim()
    if (!clean) return
    setProcessing(true)
    setError('')
    setTranscript(clean)

    try {
      const res = await fetch('/api/query', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text: clean,
          lang,
          prev_origin: slots.origin,
          prev_destination: slots.destination,
          carry_over: result?.status === 'needs_info',
          nlu_provider: nluProvider,
        }),
      })
      if (!res.ok) throw new Error(`Server returned ${res.status}`)
      const data = await res.json()
      setResult(data)
      setSlots({
        origin: data.parsed?.origin || null,
        destination: data.parsed?.destination || null,
      })
      speak(data.reply_text)
    } catch (err) {
      setError(err.message || 'Failed to query transit data.')
    } finally {
      setProcessing(false)
    }
  }

  const startBrowserSpeech = () => {
    const SR = window.SpeechRecognition || window.webkitSpeechRecognition
    if (!SR) {
      setError('Browser Speech API unavailable here. Switching to Local Whisper.')
      setAsrMode('local-base')
      return
    }
    const rec = new SR()
    const langObj = LANGS.find((l) => l.code === lang) || LANGS[0]
    rec.lang = langObj.speech
    rec.interimResults = true
    rec.maxAlternatives = 1

    let finalStr = ''
    rec.onresult = (event) => {
      let interim = ''
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const piece = event.results[i][0].transcript
        if (event.results[i].isFinal) finalStr += piece + ' '
        else interim += piece
      }
      setTranscript((finalStr + interim).trim())
    }
    rec.onerror = (e) => {
      setRecording(false)
      if (e.error !== 'no-speech') setError(`Mic error: ${e.error}`)
    }
    rec.onend = () => {
      setRecording(false)
      const spoken = finalStr.trim()
      if (spoken) runQuery(spoken)
    }

    recognitionRef.current = rec
    setError('')
    setRecording(true)
    rec.start()
  }

  const startServerRecording = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      })
      const mr = new MediaRecorder(stream)
      audioChunksRef.current = []
      mr.ondataavailable = (e) => {
        if (e.data.size > 0) audioChunksRef.current.push(e.data)
      }
      mr.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop())
        const blob = new Blob(audioChunksRef.current, { type: 'audio/webm' })
        if (blob.size < 600) {
          setError('Recording too short. Hold the mic button and speak clearly.')
          return
        }
        setProcessing(true)
        setError('')
        try {
          const fd = new FormData()
          fd.append('file', blob, 'utterance.webm')
          fd.append('lang', lang)
          fd.append('engine', asrMode)
          const res = await fetch('/api/voice/transcribe', { method: 'POST', body: fd })
          if (!res.ok) {
            const detail = await res.json().catch(() => ({}))
            throw new Error(detail.detail || `ASR failed (${res.status})`)
          }
          const data = await res.json()
          if (!data.transcript) {
            setError('Could not hear clear speech. Please try again.')
            setProcessing(false)
            return
          }
          await runQuery(data.transcript)
        } catch (err) {
          setError(err.message)
          setProcessing(false)
        }
      }
      mediaRecorderRef.current = mr
      setError('')
      setRecording(true)
      mr.start()
    } catch {
      setError('Microphone permission denied or unavailable. Use the text box below.')
    }
  }

  const toggleMic = () => {
    if (recording) {
      if (asrMode === 'browser') recognitionRef.current?.stop()
      else mediaRecorderRef.current?.stop()
      setRecording(false)
      return
    }
    if (asrMode === 'browser') startBrowserSpeech()
    else startServerRecording()
  }

  const liveCount = health?.live_amts?.vehicles_total ?? '—'

  return (
    <div className="min-h-screen bg-slate-50 flex flex-col items-center pb-36">
      {/* Top Header */}
      <header className="w-full max-w-2xl bg-white border-b border-slate-200 px-4 py-3 sticky top-0 z-20 shadow-xs">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <div className="w-10 h-10 rounded-xl bg-blue-600 text-white flex items-center justify-center shadow-sm">
              <Bus className="w-5 h-5" />
            </div>
            <div>
              <h1 className="text-lg font-bold tracking-tight text-slate-900 leading-none">
                Yatra Vani
              </h1>
              <p className="text-xs text-slate-500 mt-0.5">
                Ahmedabad Live + GSRTC Voice Transit
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => setMuted((m) => !m)}
              className="p-2 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100"
              title={muted ? 'Unmute voice replies' : 'Mute voice replies'}
            >
              {muted ? <VolumeX className="w-4 h-4" /> : <Volume2 className="w-4 h-4" />}
            </button>
            <button
              onClick={fetchHealth}
              className="p-2 rounded-lg border border-slate-200 text-slate-600 hover:bg-slate-100"
              title="Refresh live bus count"
            >
              <RefreshCw className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Status & Controls Row */}
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 bg-slate-100 p-1 rounded-xl">
            {LANGS.map((l) => (
              <button
                key={l.code}
                onClick={() => setLang(l.code)}
                className={`px-3 py-1 rounded-lg text-xs font-semibold transition ${
                  lang === l.code
                    ? 'bg-white text-blue-700 shadow-xs'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                {l.label}
              </button>
            ))}
          </div>

          <div className="flex items-center gap-2 text-xs">
            <span className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-emerald-50 text-emerald-700 font-medium border border-emerald-200">
              <span className="w-2 h-2 rounded-full bg-emerald-500 animate-pulse" />
              {liveCount} Live Buses
            </span>
            <div className="inline-flex items-center gap-1 px-2 py-1 rounded-full bg-slate-100 text-slate-700 font-medium border border-slate-200">
              <ShieldCheck className="w-3.5 h-3.5 text-blue-600 shrink-0" />
              <select
                value={asrMode}
                onChange={(e) => setAsrMode(e.target.value)}
                className="bg-transparent text-xs font-medium text-slate-700 focus:outline-none cursor-pointer"
                aria-label="Select voice model"
              >
                {ASR_OPTIONS.map((opt) => (
                  <option key={opt.id} value={opt.id}>
                    {opt.label}
                    {opt.id.startsWith('whisper-') && health?.asr?.groq_key_set === false
                      ? ' (key not set)'
                      : ''}
                  </option>
                ))}
              </select>
            </div>
            <div className="inline-flex items-center gap-1 px-2 py-1 rounded-full bg-slate-100 text-slate-700 font-medium border border-slate-200">
              <select
                value={nluProvider}
                onChange={(e) => setNluProvider(e.target.value)}
                className="bg-transparent text-xs font-medium text-slate-700 focus:outline-none cursor-pointer"
                aria-label="Select NLU model"
              >
                {NLU_OPTIONS.map((opt) => {
                  const keyMissing =
                    (opt.id === 'ollama' && health?.nlu?.ollama_key_set === false) ||
                    (opt.id === 'groq' && health?.nlu?.groq_key_set === false)
                  return (
                    <option key={opt.id} value={opt.id}>
                      {opt.label}
                      {keyMissing ? ' (key not set)' : ''}
                    </option>
                  )
                })}
              </select>
            </div>
          </div>
        </div>
      </header>

      {/* Main Content */}
      <main className="w-full max-w-2xl px-4 pt-4 space-y-4">
        {/* Sample Voice Prompts */}
        <div className="flex gap-2 overflow-x-auto pb-1">
          {SAMPLE_PROMPTS.map((s) => (
            <button
              key={s.text}
              onClick={() => runQuery(s.text)}
              className="shrink-0 text-left px-3 py-2 rounded-xl bg-white border border-slate-200 hover:border-blue-400 shadow-2xs transition"
            >
              <span className="text-[10px] font-bold uppercase tracking-wider text-blue-600 block">
                {s.tag}
              </span>
              <span className="text-xs text-slate-700 font-medium">{s.text}</span>
            </button>
          ))}
        </div>

        {/* Transcript & Spoken Reply Card */}
        {(transcript || result || error) && (
          <section className="bg-white rounded-2xl border border-slate-200 p-4 shadow-xs space-y-3">
            {transcript && (
              <div>
                <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
                  You said
                </span>
                <p className="text-base font-medium text-slate-900 mt-0.5">“{transcript}”</p>
              </div>
            )}

            {result?.reply_text && (
              <div className="bg-blue-50 border border-blue-100 rounded-xl p-3 flex items-start gap-2.5">
                <Volume2 className="w-5 h-5 text-blue-600 shrink-0 mt-0.5" />
                <div>
                  <p className="text-sm font-semibold text-blue-950">{result.reply_text}</p>
                  {result.origin_stop && result.dest_stop && (
                    <p className="text-xs text-blue-700 mt-1">
                      {result.feed === 'gsrtc' ? 'GSRTC Intercity' : 'Ahmedabad AMTS / BRTS'} •{' '}
                      {result.origin_stop.stop_name} → {result.dest_stop.stop_name}
                    </p>
                  )}
                </div>
              </div>
            )}

            {error && (
              <div className="bg-amber-50 border border-amber-200 rounded-xl p-3 text-xs font-medium text-amber-900">
                {error}
              </div>
            )}
          </section>
        )}

        {/* Live Map (for Ahmedabad or matched stops) */}
        {(result?.origin_stop || result?.live_vehicles?.length > 0) && (
          <section className="space-y-2">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-bold text-slate-800 flex items-center gap-1.5">
                <Navigation className="w-4 h-4 text-blue-600" />
                Live GPS Map
              </h2>
              {result?.live_vehicles?.length > 0 && (
                <span className="text-xs text-emerald-700 font-semibold">
                  {result.live_vehicles.length} active buses on route
                </span>
              )}
            </div>
            <LiveMap
              originStop={result?.origin_stop}
              destStop={result?.dest_stop}
              liveVehicles={result?.live_vehicles}
            />
          </section>
        )}

        {/* Live Vehicles List */}
        {result?.live_vehicles?.length > 0 && (
          <section className="space-y-2">
            <h2 className="text-sm font-bold text-slate-800">Nearest Live Buses</h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              {result.live_vehicles.slice(0, 6).map((v) => (
                <div
                  key={v.vehicle_id}
                  className="bg-white rounded-xl border border-slate-200 p-3 shadow-2xs flex items-center justify-between"
                >
                  <div>
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded-md bg-blue-600 text-white text-xs font-bold">
                        {v.route_short_name || v.route_id}
                      </span>
                      <span className="text-xs font-medium text-slate-500">#{v.label}</span>
                    </div>
                    <p className="text-xs text-slate-600 mt-1 truncate max-w-[190px]">
                      {v.route_long_name || 'Live GPS Tracked'}
                    </p>
                  </div>
                  <div className="text-right">
                    <span className="text-base font-bold text-emerald-700">
                      {v.eta_min ? `${v.eta_min} min` : 'Live'}
                    </span>
                    <p className="text-[11px] text-slate-500">
                      {v.distance_km ? `${v.distance_km} km` : `${v.speed_kmh} km/h`}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Scheduled Trips (AMTS / GSRTC) */}
        {result?.trips?.length > 0 && (
          <section className="space-y-2">
            <h2 className="text-sm font-bold text-slate-800 flex items-center gap-1.5">
              <Clock className="w-4 h-4 text-slate-600" />
              {result.feed === 'gsrtc' ? 'GSRTC Departures' : 'Scheduled Departures'}
              {result.showing_next_day && (
                <span className="text-xs font-normal text-amber-700">(Tomorrow earliest)</span>
              )}
            </h2>
            <div className="space-y-2">
              {result.trips.slice(0, 8).map((t) => (
                <div
                  key={t.trip_id}
                  className="bg-white rounded-xl border border-slate-200 p-3 shadow-2xs flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="px-2 py-0.5 rounded-md bg-slate-900 text-white text-xs font-bold">
                        {t.route_short_name || t.agency_id}
                      </span>
                      <span className="text-xs font-semibold text-slate-700 truncate">
                        {t.route_long_name || t.trip_headsign}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500 mt-1 flex items-center gap-1">
                      <MapPin className="w-3.5 h-3.5 text-slate-400 shrink-0" />
                      {t.origin_name} → {t.dest_name}
                    </p>
                  </div>
                  <div className="text-right shrink-0">
                    <span className="text-sm font-bold text-slate-900">
                      {t.departure_time.slice(0, 5)}
                    </span>
                    <p className="text-[11px] text-slate-500">
                      Arr {t.arrival_time.slice(0, 5)}
                    </p>
                  </div>
                </div>
              ))}
            </div>
          </section>
        )}

        {/* Text Fallback Input */}
        <form
          onSubmit={(e) => {
            e.preventDefault()
            runQuery(inputText)
            setInputText('')
          }}
          className="flex gap-2 pt-2"
        >
          <input
            type="text"
            value={inputText}
            onChange={(e) => setInputText(e.target.value)}
            placeholder="Type fallback (e.g. Kalupur se Paldi, Ahmedabad se Surat)"
            className="flex-1 bg-white border border-slate-300 rounded-xl px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
          />
          <button
            type="submit"
            disabled={processing || !inputText.trim()}
            className="px-4 py-2.5 rounded-xl bg-slate-900 text-white text-sm font-semibold disabled:opacity-40 flex items-center gap-1.5"
          >
            <Send className="w-4 h-4" />
            Ask
          </button>
        </form>

        <footer className="text-[11px] text-slate-400 text-center pt-2">
          Transit data: AMTS, Ahmedabad Janmarg &amp; GSRTC via{' '}
          <a
            href="https://reclaimchennai.city"
            target="_blank"
            rel="noreferrer"
            className="underline hover:text-slate-600"
          >
            reclaimchennai.city
          </a>{' '}
          (India_GTFS).
        </footer>
      </main>

      {/* Bottom Anchored Hold/Tap-to-Talk Mic Bar */}
      <div className="fixed bottom-0 inset-x-0 bg-gradient-to-t from-slate-50 via-slate-50/95 to-transparent pt-4 pb-5 px-4 flex flex-col items-center z-30 pointer-events-none">
        <button
          onClick={toggleMic}
          disabled={processing}
          className={`pointer-events-auto w-20 h-20 rounded-full flex items-center justify-center shadow-xl border-4 border-white transition transform active:scale-95 ${
            recording
              ? 'bg-red-600 text-white animate-pulse scale-105'
              : processing
              ? 'bg-amber-500 text-white'
              : 'bg-blue-600 hover:bg-blue-700 text-white'
          }`}
          aria-label="Tap to speak"
        >
          {recording ? <MicOff className="w-8 h-8" /> : <Mic className="w-8 h-8" />}
        </button>
        <span className="mt-2 text-xs font-semibold text-slate-600 bg-white/90 px-3 py-0.5 rounded-full border border-slate-200 shadow-2xs">
          {recording
            ? 'Listening... Tap to stop'
            : processing
            ? 'Finding live buses...'
            : 'Tap to speak (Hindi / Gujarati / English)'}
        </span>
      </div>
    </div>
  )
}
