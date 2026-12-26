import { useId } from 'react';
import { Area, AreaChart, CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { formatDateTime, formatHour, levelColor } from '../helpers';

const axis = (color) => ({ stroke: color, tick: { fill: color, fontSize: 13 }, tickLine: false, axisLine: false });

function Tip({ active, payload, title, rows }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  return (
    <div className="tip">
      <p>{title(p)}</p>
      {rows(p).map((r, i) => <strong key={i}>{r}</strong>)}
    </div>
  );
}

/** Forecast line, coloured along its length by the category of each hour. */
export function ForecastChart({ points }) {
  const id = useId();
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={points} margin={{ top: 16, right: 12, left: 0, bottom: 0 }}>
        <defs>
          <linearGradient id={id} x1="0" x2="1" y1="0" y2="0">
            {points.map((p, i) => (
              <stop key={p.ts} offset={i / Math.max(1, points.length - 1)} stopColor={levelColor(p.category)} />
            ))}
          </linearGradient>
          <linearGradient id={`${id}-fade`} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="#fff" stopOpacity="0.16" />
            <stop offset="1" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="rgb(255 255 255 / 0.12)" vertical={false} />
        <XAxis dataKey="ts" type="number" domain={['dataMin', 'dataMax']} tickFormatter={formatHour} tickCount={8} minTickGap={32} {...axis('#b4bccb')} />
        <YAxis width={40} allowDecimals={false} {...axis('#b4bccb')} />
        <Tooltip cursor={{ stroke: '#fff', strokeOpacity: 0.5 }} content={<Tip title={(p) => formatDateTime(p.ts)} rows={(p) => [`AQI ${p.value}, ${p.category}`]} />} />
        <Area type="monotone" dataKey="value" stroke={`url(#${id})`} strokeWidth={3} fill={`url(#${id}-fade)`} fillOpacity={1}
          activeDot={{ r: 6, fill: '#fff', stroke: 'none' }} isAnimationActive={false} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function HistoryChart({ points, average, label, formatX }) {
  const id = useId();
  return (
    <ResponsiveContainer width="100%" height="100%">
      <AreaChart data={points} margin={{ top: 12, right: 8, left: 0, bottom: 0 }}>
        <defs>
          <linearGradient id={id} x1="0" x2="0" y1="0" y2="1">
            <stop offset="0" stopColor="var(--violet)" stopOpacity="0.16" />
            <stop offset="1" stopColor="var(--violet)" stopOpacity="0" />
          </linearGradient>
        </defs>
        <CartesianGrid stroke="var(--rule)" vertical={false} />
        <XAxis dataKey="ts" type="number" domain={['dataMin', 'dataMax']} tickFormatter={formatX} minTickGap={48} {...axis('var(--ink-2)')} />
        <YAxis width={44} {...axis('var(--ink-2)')} />
        <Tooltip content={<Tip title={(p) => formatDateTime(p.ts)} rows={(p) => [`${label} ${p.value ?? '—'}`]} />} />
        {average != null && <ReferenceLine y={average} stroke="var(--ink-2)" strokeDasharray="3 5" />}
        <Area type="monotone" dataKey="value" stroke="var(--violet)" strokeWidth={2} fill={`url(#${id})`} fillOpacity={1} isAnimationActive={false} />
      </AreaChart>
    </ResponsiveContainer>
  );
}

export function CompareChart({ points, here, there }) {
  return (
    <ResponsiveContainer width="100%" height="100%">
      <LineChart data={points} margin={{ top: 12, right: 12, left: 0, bottom: 0 }}>
        <CartesianGrid stroke="var(--rule)" vertical={false} />
        <XAxis dataKey="day" {...axis('var(--ink-2)')} />
        <YAxis width={40} {...axis('var(--ink-2)')} />
        <Tooltip content={<Tip title={(p) => `${p.day}${p.estimated ? ', estimated' : ''}`} rows={(p) => [`${there} ${p.destination_aqi ?? '—'}`, `${here} ${p.current_aqi ?? '—'}`]} />} />
        <Line type="monotone" dataKey="current_aqi" stroke="var(--ink-3)" strokeWidth={2} dot={false} isAnimationActive={false} />
        <Line type="monotone" dataKey="destination_aqi" stroke="var(--violet)" strokeWidth={2.5} dot={false} isAnimationActive={false} />
      </LineChart>
    </ResponsiveContainer>
  );
}

/** Tiny unlabelled line for the hero tile. */
export function Spark({ points }) {
  if (!points || points.length < 2) return null;
  const values = points.map((p) => p.value);
  const min = Math.min(...values);
  const span = Math.max(8, Math.max(...values) - min);
  const xy = points.map((p, i) => [(i / (points.length - 1)) * 240, 54 - ((p.value - min) / span) * 46]);
  const d = xy.map(([x, y], i) => {
    if (!i) return `M${x} ${y}`;
    const mid = (xy[i - 1][0] + x) / 2;
    return `C${mid} ${xy[i - 1][1]} ${mid} ${y} ${x} ${y}`;
  }).join('');
  return <svg className="spark" viewBox="0 0 240 60" preserveAspectRatio="none" aria-hidden="true"><path d={d} /></svg>;
}
