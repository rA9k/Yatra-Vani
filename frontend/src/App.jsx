import { useCallback, useEffect, useMemo, useState } from 'react'
import { ArrowUpIcon, ArrowUpRightIcon, MicIcon, SquareIcon, Volume2Icon, VolumeXIcon } from 'lucide-react'

import LiveMap from '@/components/LiveMap'
import { Departures, LiveBuses, ReplyCard, ResultsSkeleton, SectionLabel, Transfer, Utterance } from '@/components/Results'
import { Alert, AlertDescription } from '@/components/ui/alert'
import { Button } from '@/components/ui/button'
import { InputGroup, InputGroupAddon, InputGroupButton, InputGroupInput } from '@/components/ui/input-group'
import { Kbd } from '@/components/ui/kbd'
import { Select, SelectContent, SelectGroup, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'
import { Spinner } from '@/components/ui/spinner'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/components/ui/tooltip'
import { browserSpeechSupported, useSpeech, useVoiceInput } from '@/hooks/useVoice'
import { ASR_OPTIONS, EXAMPLES, LANGS, NLU_OPTIONS, STRINGS } from '@/lib/i18n'

const readLS = (k, fallback) => {
  try {
    return localStorage.getItem(k) || fallback
  } catch {
    return fallback
  }
}
const writeLS = (k, v) => {
  try {
    localStorage.setItem(k, v)
  } catch {
    /* private mode */
  }
}

export default function App() {
  const [lang, setLang] = useState(() => readLS('yv.lang', 'gu'))
  const [engine, setEngine] = useState(() => (browserSpeechSupported() ? 'browser' : 'local-base'))
  const [nluProvider, setNluProvider] = useState('deterministic')
  const [muted, setMuted] = useState(false)
  const [health, setHealth] = useState(null)
  const [query, setQuery] = useState('')
  const [typed, setTyped] = useState('')
  const [result, setResult] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  const t = STRINGS[lang]
  const speechLang = LANGS.find((l) => l.code === lang).speech
  const { speak, hasVoice } = useSpeech(speechLang, muted)

  useEffect(() => {
    document.documentElement.lang = lang
    writeLS('yv.lang', lang)
  }, [lang])

  // Follow the OS colour scheme
  useEffect(() => {
    const mq = window.matchMedia('(prefers-color-scheme: dark)')
    const apply = () => document.documentElement.classList.toggle('dark', mq.matches)
    apply()
    mq.addEventListener('change', apply)
    return () => mq.removeEventListener('change', apply)
  }, [])

  useEffect(() => {
    const load = () =>
      fetch('/api/health')
        .then((r) => (r.ok ? r.json() : null))
        .then((d) => {
          if (!d) return
          setHealth(d)
          if (d.data_ready) setError((e) => (e === t.dataLoading ? '' : e))
        })
        .catch(() => {})
    load()
    // Poll fast while the timetables are still loading on first start, then relax.
    const id = setInterval(load, health?.data_ready ? 30000 : 4000)
    return () => clearInterval(id)
  }, [health?.data_ready, t.dataLoading])

  const ask = useCallback(
    async (text) => {
      const clean = text.trim()
      if (!clean) return
      setQuery(clean)
      setError('')
      setLoading(true)
      try {
        const res = await fetch('/api/query', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            text: clean,
            lang,
            prev_origin: result?.parsed?.origin || null,
            prev_destination: result?.parsed?.destination || null,
            carry_over: result?.status === 'needs_info',
            nlu_provider: nluProvider,
          }),
        })
        if (res.status === 503) {
          setError(t.dataLoading)
          return
        }
        if (!res.ok) throw new Error(String(res.status))
        const data = await res.json()
        setResult(data)
        speak(data.reply_text)
      } catch {
        setError(t.serverDown)
      } finally {
        setLoading(false)
      }
    },
    [lang, result, speak, t, nluProvider]
  )

  const voice = useVoiceInput({
    speechLang,
    lang,
    engine,
    onFinal: ask,
    onError: (code) => setError(t[code] || code),
  })

  // Space bar toggles the mic (when not typing). No animation: it is a repeated keyboard action.
  useEffect(() => {
    const onKey = (e) => {
      if (e.code !== 'Space' || e.repeat) return
      const tag = document.activeElement?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || document.activeElement?.isContentEditable) return
      if (document.activeElement?.closest('[role="listbox"],[role="combobox"]')) return
      e.preventDefault()
      voice.toggle()
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [voice])

  const listening = voice.status === 'listening'
  const busy = loading || voice.status === 'transcribing'
  const status = listening ? t.listening : busy ? t.thinking : t.tapToSpeak
  const liveTotal = health?.live_amts?.vehicles_total
  const groqReady = Boolean(health?.asr?.groq_key_set)
  const shownText = listening ? voice.interim : query
  const hasConversation = Boolean(shownText || result || loading)
  const showMap = result && (result.origin_stop || result.live_vehicles?.length) && result.status === 'ok'
  const examples = useMemo(() => EXAMPLES[lang], [lang])

  return (
    <TooltipProvider delayDuration={400}>
      <div className="flex min-h-dvh flex-col">
        {/* ---------- Header ---------- */}
        <header className="sticky top-0 z-20 border-b bg-background/85 backdrop-blur supports-[backdrop-filter]:bg-background/70">
          <div className="mx-auto flex h-14 max-w-3xl items-center justify-between gap-3 px-5">
            <button
              className="press flex items-baseline gap-2"
              onClick={() => {
                setResult(null)
                setQuery('')
                setError('')
              }}
            >
              <span className="font-serif text-2xl leading-none">Yatra Vani</span>
              <span className="hidden font-mono text-[10px] tracking-[0.14em] text-muted-foreground uppercase sm:inline">
                यात्रा वाणी
              </span>
            </button>
            <div className="flex items-center gap-2">
              <ToggleGroup
                type="single"
                size="sm"
                variant="outline"
                value={lang}
                onValueChange={(v) => v && setLang(v)}
                aria-label="Language"
              >
                {LANGS.map((l) => (
                  <ToggleGroupItem key={l.code} value={l.code} className="px-2.5">
                    {l.label}
                  </ToggleGroupItem>
                ))}
              </ToggleGroup>
              <Tooltip>
                <TooltipTrigger asChild>
                  <Button
                    variant="ghost"
                    size="icon-sm"
                    className="press"
                    onClick={() => {
                      setMuted((m) => !m)
                      window.speechSynthesis?.cancel()
                    }}
                    aria-label={muted ? 'Unmute' : 'Mute'}
                  >
                    {muted ? <VolumeXIcon /> : <Volume2Icon />}
                  </Button>
                </TooltipTrigger>
                <TooltipContent>{muted ? 'Unmute voice replies' : 'Mute voice replies'}</TooltipContent>
              </Tooltip>
            </div>
          </div>
        </header>

        {/* ---------- Main ---------- */}
        <main className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-10 px-5 pt-10 pb-64 sm:pt-16">
          {!hasConversation ? (
            <section className="flex flex-col gap-10">
              <div className="rise flex flex-col gap-5">
                <span className="flex items-center gap-2 font-mono text-[11px] tracking-[0.14em] text-muted-foreground uppercase">
                  <span className="live-dot size-1.5 rounded-full bg-live" />
                  {liveTotal ? `${liveTotal} ${t.live} · ` : ''}
                  {t.eyebrow}
                </span>
                <h1 className="font-serif text-5xl leading-[1.02] tracking-tight text-balance sm:text-7xl">
                  {t.title} <em className="text-muted-foreground">{t.titleEm}</em>
                </h1>
                <p className="max-w-xl text-base leading-relaxed text-muted-foreground text-pretty sm:text-lg">
                  {t.lede}
                </p>
              </div>

              <div className="rise rise-2 flex flex-col gap-1">
                <SectionLabel>{t.tryThese}</SectionLabel>
                <ul className="flex flex-col divide-y">
                  {examples.map((ex) => (
                    <li key={ex.text}>
                      <button
                        onClick={() => ask(ex.text)}
                        className="group flex w-full items-center justify-between gap-4 py-4 text-left transition-colors hover:text-foreground"
                      >
                        <span className="text-lg sm:text-xl">{ex.text}</span>
                        <span className="flex shrink-0 items-center gap-3">
                          <span className="font-mono text-[11px] tracking-[0.1em] text-muted-foreground uppercase">
                            {ex.tag}
                          </span>
                          <ArrowUpRightIcon className="size-4 text-muted-foreground transition-transform duration-200 ease-[var(--ease-out)] group-hover:-translate-y-0.5 group-hover:translate-x-0.5" />
                        </span>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            </section>
          ) : (
            <section className="flex flex-col gap-8">
              {shownText && <Utterance label={t.youSaid} text={shownText} pending={listening} />}
              {loading && !result && <ResultsSkeleton />}
              {result && !listening && (
                <>
                  <ReplyCard key={result.reply_text} result={result} t={t} onReplay={() => speak(result.reply_text)} />
                  {!hasVoice && !muted && <p className="-mt-4 text-xs text-muted-foreground">{t.noTtsVoice}</p>}
                  <Transfer key={'tr' + result.reply_text} result={result} t={t} />
                  <LiveBuses key={'lb' + result.reply_text} vehicles={result.live_vehicles} t={t} />
                  {showMap && (
                    <section className="rise rise-2 flex flex-col gap-3">
                      <SectionLabel>{t.map}</SectionLabel>
                      <LiveMap
                        originStop={result.origin_stop}
                        destStop={result.dest_stop}
                        viaStop={result.transfer_stop}
                        liveVehicles={result.live_vehicles}
                      />
                    </section>
                  )}
                  <Departures key={'dp' + result.reply_text} result={result} t={t} />
                </>
              )}
            </section>
          )}

          {error && (
            <Alert variant="destructive" className="rise">
              <AlertDescription>{error}</AlertDescription>
            </Alert>
          )}

          <footer className="mt-auto flex flex-col gap-4 border-t pt-6 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
            <span>
              {t.data}{' '}
              <a href="https://github.com/reclaimchennai/India_GTFS" target="_blank" rel="noreferrer" className="underline underline-offset-4">
                India_GTFS
              </a>
            </span>
            <div className="flex flex-wrap items-center gap-4">
            <label className="flex items-center gap-2">
              <span className="font-mono tracking-[0.1em] uppercase">{t.understanding}</span>
              <Select value={nluProvider} onValueChange={setNluProvider}>
                <SelectTrigger size="sm" className="w-auto min-w-36">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    {NLU_OPTIONS.map((o) => {
                      const missing = o.keyFlag && !health?.nlu?.[o.keyFlag]
                      return (
                        <SelectItem key={o.id} value={o.id} disabled={Boolean(missing)}>
                          {o.label}
                          {missing ? ` (${t.keyNotSet})` : ''}
                        </SelectItem>
                      )
                    })}
                  </SelectGroup>
                </SelectContent>
              </Select>
            </label>
            <label className="flex items-center gap-2">
              <span className="font-mono tracking-[0.1em] uppercase">{t.voiceEngine}</span>
              <Select value={engine} onValueChange={setEngine}>
                <SelectTrigger size="sm" className="w-auto min-w-44">
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectGroup>
                    {ASR_OPTIONS.map((o) => (
                      <SelectItem
                        key={o.id}
                        value={o.id}
                        disabled={(o.id === 'browser' && !browserSpeechSupported()) || (o.needsKey && !groqReady)}
                      >
                        {o.label}
                        {o.needsKey && !groqReady ? ` (${t.keyNotSet})` : ''}
                      </SelectItem>
                    ))}
                  </SelectGroup>
                </SelectContent>
              </Select>
            </label>
            </div>
          </footer>
        </main>

        {/* ---------- Voice dock ---------- */}
        <div className="pointer-events-none fixed inset-x-0 bottom-0 z-30 bg-gradient-to-t from-background from-60% to-transparent pt-12 pb-[max(1rem,env(safe-area-inset-bottom))]">
          <div className="pointer-events-auto mx-auto flex max-w-3xl flex-col items-center gap-4 px-5">
            <div className="flex flex-col items-center gap-2.5">
              <button
                onClick={voice.toggle}
                disabled={busy}
                aria-label={status}
                aria-pressed={listening}
                className={
                  listening
                    ? 'press relative flex size-18 items-center justify-center rounded-full bg-rec text-white shadow-lg outline-none focus-visible:ring-4 focus-visible:ring-ring/40'
                    : 'press relative flex size-18 items-center justify-center rounded-full bg-primary text-primary-foreground shadow-lg outline-none focus-visible:ring-4 focus-visible:ring-ring/40 disabled:opacity-70'
                }
              >
                {listening && <span className="listening-ring absolute inset-0 rounded-full bg-rec" aria-hidden />}
                <span className="relative">
                  {busy ? <Spinner className="size-6" /> : listening ? <SquareIcon className="size-5 fill-current" /> : <MicIcon className="size-7" />}
                </span>
              </button>
              <span className="flex items-center gap-2 font-mono text-[11px] tracking-[0.1em] text-muted-foreground uppercase" aria-live="polite">
                {status}
                {!listening && !busy && (
                  <span className="hidden items-center gap-1.5 normal-case sm:inline-flex">
                    · <Kbd>Space</Kbd>
                  </span>
                )}
              </span>
            </div>
            <form
              className="w-full max-w-xl"
              onSubmit={(e) => {
                e.preventDefault()
                ask(typed)
                setTyped('')
              }}
            >
              <InputGroup className="h-11 bg-card shadow-xs">
                <InputGroupInput
                  value={typed}
                  onChange={(e) => setTyped(e.target.value)}
                  placeholder={t.typeInstead}
                  aria-label={t.typeInstead}
                />
                <InputGroupAddon align="inline-end">
                  <InputGroupButton type="submit" variant="default" size="icon-xs" disabled={!typed.trim() || busy} aria-label={t.ask}>
                    <ArrowUpIcon />
                  </InputGroupButton>
                </InputGroupAddon>
              </InputGroup>
            </form>
          </div>
        </div>
      </div>
    </TooltipProvider>
  )
}
