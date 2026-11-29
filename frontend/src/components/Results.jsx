import { ArrowRightIcon, RotateCcwIcon, Volume2Icon } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Card, CardAction, CardContent, CardDescription, CardHeader } from '@/components/ui/card'
import { Skeleton } from '@/components/ui/skeleton'

export function SectionLabel({ children, aside }) {
  return (
    <div className="flex items-baseline justify-between gap-4 border-b pb-2">
      <h2 className="font-mono text-[11px] font-medium tracking-[0.14em] text-muted-foreground uppercase">
        {children}
      </h2>
      {aside}
    </div>
  )
}

function RouteChip({ children, live = false }) {
  return (
    <span
      className={
        live
          ? 'inline-flex h-6 min-w-12 items-center justify-center rounded-md bg-live px-2 font-mono text-xs font-semibold text-white'
          : 'inline-flex h-6 min-w-12 items-center justify-center rounded-md bg-primary px-2 font-mono text-xs font-semibold text-primary-foreground'
      }
    >
      {children}
    </span>
  )
}

export function Utterance({ label, text, pending }) {
  return (
    <div className="rise flex flex-col gap-2">
      <span className="font-mono text-[11px] tracking-[0.14em] text-muted-foreground uppercase">{label}</span>
      <p
        className={
          pending
            ? 'font-serif text-3xl leading-tight text-muted-foreground sm:text-4xl'
            : 'font-serif text-3xl leading-tight sm:text-4xl'
        }
      >
        “{text}”
      </p>
    </div>
  )
}

export function ReplyCard({ result, t, onReplay }) {
  const route =
    result.origin_stop && result.dest_stop ? (
      <span className="flex min-w-0 items-center gap-1.5">
        <span className="truncate">{result.origin_stop.stop_name}</span>
        <ArrowRightIcon className="size-3.5 shrink-0" />
        <span className="truncate">{result.dest_stop.stop_name}</span>
      </span>
    ) : null

  return (
    <Card className="rise rise-1">
      <CardHeader>
        <CardDescription className="flex items-center gap-2 font-mono text-[11px] tracking-[0.14em] uppercase">
          <Volume2Icon className="size-3.5" />
          {t.reply}
          {result.feed && result.status === 'ok' && (
            <Badge variant="outline" className="font-mono tracking-normal normal-case">
              {result.feed === 'gsrtc' ? 'GSRTC · ' + t.intercity : 'AMTS / BRTS · ' + t.city}
            </Badge>
          )}
        </CardDescription>
        <CardAction>
          <Button variant="ghost" size="sm" className="press" onClick={onReplay}>
            <RotateCcwIcon data-icon="inline-start" />
            {t.replay}
          </Button>
        </CardAction>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <p className="text-lg leading-relaxed text-pretty sm:text-xl">{result.reply_text}</p>
        {route && <div className="text-sm text-muted-foreground">{route}</div>}
      </CardContent>
    </Card>
  )
}

export function LiveBuses({ vehicles, t }) {
  if (!vehicles?.length) return null
  return (
    <section className="rise rise-2 flex flex-col gap-1">
      <SectionLabel
        aside={
          <span className="flex items-center gap-1.5 font-mono text-[11px] text-live">
            <span className="live-dot size-1.5 rounded-full bg-live" />
            {vehicles.length} {t.liveShort}
          </span>
        }
      >
        {t.liveBuses}
      </SectionLabel>
      <ul className="flex flex-col divide-y">
        {vehicles.slice(0, 5).map((v) => (
          <li key={v.vehicle_id} className="flex items-center justify-between gap-4 py-3">
            <div className="flex min-w-0 items-center gap-3">
              <RouteChip live>{v.route_short_name || v.route_id}</RouteChip>
              <span className="truncate text-sm text-muted-foreground">{v.route_long_name || v.label}</span>
            </div>
            <div className="flex shrink-0 flex-col items-end">
              <span className="font-mono text-lg font-medium tabular-nums">
                {v.eta_min} <span className="text-xs text-muted-foreground">{t.min}</span>
              </span>
              <span className="text-xs text-muted-foreground">
                {t.stopsAway(v.stops_away ?? 0)} · {v.distance_km} km
              </span>
            </div>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function Departures({ result, t }) {
  if (!result?.trips?.length) return null
  return (
    <section className="rise rise-3 flex flex-col gap-1">
      <SectionLabel
        aside={
          result.showing_next_day ? (
            <Badge variant="secondary" className="font-mono">
              {t.tomorrow}
            </Badge>
          ) : null
        }
      >
        {result.feed === 'gsrtc' ? t.gsrtcDepartures : t.departures}
      </SectionLabel>
      <ul className="flex flex-col divide-y">
        {result.trips.slice(0, 8).map((trip) => (
          <li key={trip.trip_id} className="grid grid-cols-[4rem_1fr_auto] items-center gap-3 py-3">
            <span className="font-mono text-base font-medium tabular-nums">{trip.departure_time.slice(0, 5)}</span>
            <div className="flex min-w-0 items-center gap-2.5">
              <RouteChip>{trip.route_short_name || trip.agency_id}</RouteChip>
              <span className="truncate text-sm">{trip.route_long_name || trip.trip_headsign}</span>
            </div>
            <span className="font-mono text-xs text-muted-foreground tabular-nums">
              {t.arrives} {trip.arrival_time.slice(0, 5)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}

export function ResultsSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-hidden>
      <Skeleton className="h-32 w-full rounded-xl" />
      <Skeleton className="h-6 w-1/3" />
      <Skeleton className="h-12 w-full" />
      <Skeleton className="h-12 w-full" />
    </div>
  )
}
