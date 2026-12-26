import { extremes, formatDate, formatDateTime, formatHour, healthLevel, LEVELS, levelOf, readable, statusOf, withinLimit } from '../helpers';
import { ForecastChart, HistoryChart, Spark } from './charts';
import { Accordion, Icon, Panel, Pill, Segmented } from './ui';

const RATIONALES = {
  'PM2.5': 'Fine particles can reach deep into the lungs and bloodstream.',
  'PM10': 'Larger particles irritate the airways and worsen respiratory symptoms.',
  'CO': "Carbon monoxide reduces the blood's oxygen-carrying capacity.",
  'TVOC': 'Volatile compounds indicate potential indoor chemical exposure.',
  'eCO₂': 'CO₂ is a practical indicator of ventilation and indoor air freshness.',
  'VOC Index': 'The index tracks changing levels of volatile organic compounds.',
  'HCHO': 'Formaldehyde can irritate the eyes, skin, and respiratory system.',
  'Temperature': 'Temperature affects thermal comfort and heat or cold stress.',
  'Humidity': 'Humidity affects comfort and can support mold growth when elevated.',
  'Pressure': 'Pressure provides weather context for interpreting environmental changes.',
};

export function Hero({ title, advice, meta, aqi, aqiLabel = 'AQI now', category, spark, sparkLabel }) {
  return (
    <section id="now" className="hero" aria-label="Right now">
      <div className={`air is-${levelOf(category)}`} aria-hidden="true" />
      <div className="hero-copy">
        <h1>{title}<span>{advice}</span></h1>
      </div>
      <div className="hero-foot">
        <a className={`now is-${levelOf(category)}`} href="#forecast">
          <span className="now-value">
            <strong>{aqi != null ? Math.round(aqi) : '—'}</strong>
            <span>{aqiLabel}{category && <small>{category}</small>}</span>
          </span>
          <span className="now-trend"><Spark points={spark} />{spark?.length > 1 && <small>{sparkLabel}</small>}</span>
          <span className="round round-ring"><Icon name="arrow" size={20} /><span className="sr-only">See the forecast</span></span>
        </a>
        {meta && <p className="hero-meta">{meta}</p>}
      </div>
    </section>
  );
}

export function Figures({ items }) {
  return (
    <section className="panel figures" aria-label="Summary">
      {items.map((f) => (
        <div key={f.label} className="tile">
          <p>{f.label}</p>
          <strong>{f.value ?? '—'}{f.of && <small>{f.of}</small>}</strong>
          <span>{f.level ? <Pill level={f.level}>{f.note}</Pill> : f.note}</span>
        </div>
      ))}
    </section>
  );
}

function ReadingRow({ reading }) {
  const { parameter, value, guideline_value: limit, status } = reading;
  const unit = reading.unit === 'index' ? '' : reading.unit;
  const { level, label } = statusOf(status);
  const note = value == null ? 'No data' : reading.note;
  const share = limit && value != null ? Math.min(100, (value / limit) * 62.5) : null;
  return (
    <details className={`reading is-${level}`}>
      <summary>
        <h3>{parameter}</h3>
        <span className="reading-value">{readable(value)}<small>{unit}</small></span>
        <span className="meter">{share != null && <><i style={{ width: `${Math.max(1.5, share)}%` }} /><b /></>}</span>
        <span className="reading-limit">{limit != null ? `Limit ${limit} ${unit || ''}` : ''}</span>
        <Pill level={level}>{note || label}</Pill>
        <span className="round"><Icon name="plus" size={18} /></span>
      </summary>
      <p>{reading.about || RATIONALES[parameter] || 'No description is available for this reading.'}</p>
    </details>
  );
}

/** One row per reading, those closest to (or over) their limit first. */
export function Readings({ parameters, extra = [], missing }) {
  const ratio = (p) => (p.value == null ? -2 : p.guideline_value ? p.value / p.guideline_value : -1);
  const rows = [...(parameters || [])].sort((a, b) => ratio(b) - ratio(a));
  const { within, total } = withinLimit(rows);
  const over = total - within;
  return (
    <Panel
      id="readings"
      title={over === 0 ? 'Every reading is within its limit' : `${over} of ${total} readings ${over === 1 ? 'is above its' : 'are above their'} limit`}
      intro={`Each value is compared with its WHO or project reference limit, and the ones closest to it come first. ${missing || ''}`}
    >
      <div className="readings">
        {rows.map((p) => <ReadingRow key={p.parameter} reading={p} />)}
        {extra.map((p) => <ReadingRow key={p.parameter} reading={p} />)}
      </div>
    </Panel>
  );
}

export function Forecast({ points, model, alert, collecting }) {
  const ends = extremes(points);
  return (
    <section id="forecast" className="panel panel-dark" aria-labelledby="forecast-title">
      <div className="dark">
        <header>
          <h2 id="forecast-title">Next 24 hours</h2>
          {ends && (
            <p className="tags">
              <span>Worst at {formatHour(ends.worst.ts)}, AQI {ends.worst.value}</span>
              <span>Cleanest at {formatHour(ends.best.ts)}, AQI {ends.best.value}</span>
              {model && <span>Model {model}</span>}
            </p>
          )}
        </header>
        {alert && <p className="dark-alert">{alert.message}</p>}
        {ends ? (
          <div className="chart chart-tall"><ForecastChart points={points} /></div>
        ) : (
          <div className="dark-empty">
            {collecting ? (
              <>
                <p>{collecting.days.toFixed(1)} of 3 days of history collected</p>
                <span className="progress"><i style={{ width: `${Math.min(100, (collecting.days / 3) * 100)}%` }} /></span>
                <small>{collecting.message || 'Keep the device running. The forecast appears here on its own.'}</small>
              </>
            ) : <p>No forecast is available right now.</p>}
          </div>
        )}
      </div>
    </section>
  );
}

export function Briefing({ alerts, insights }) {
  return (
    <Panel id="briefing" title="What needs attention" intro="Alerts are raised when a reading crosses its threshold. Observations are drawn from the latest data.">
      <div className="cards">
        <div className="stack">
          {alerts?.length ? alerts.map((a) => (
            <article key={a.id} className="card">
              <p><Pill level={a.severity === 'CRITICAL' ? 'unhealthy' : 'moderate'}>{a.severity === 'CRITICAL' ? 'Critical' : 'Warning'}</Pill><Pill>{a.parameter}</Pill></p>
              <h3>{a.message}</h3>
              <time>{formatDateTime(a.created_at)}</time>
            </article>
          )) : (
            <article className="card">
              <p><Pill level="good">All clear</Pill></p>
              <h3>No alerts. Every reading is under its threshold.</h3>
            </article>
          )}
        </div>
        {insights?.length > 0 && (
          <article className="card">
            <p><Pill>Observations</Pill></p>
            <ul>{insights.map((text, i) => <li key={i}>{text}</li>)}</ul>
          </article>
        )}
      </div>
    </Panel>
  );
}

export function History({ title, intro, label, options, value, onChange, points, stats, formatX = formatDate }) {
  return (
    <Panel id="history" title={title} intro={intro}>
      <Segmented label={label} options={options} value={value} onChange={onChange} />
      {points?.length ? (
        <>
          <div className="chart"><HistoryChart points={points} average={stats?.average} label={options.find((o) => o.key === value)?.series || 'AQI'} formatX={formatX} /></div>
          {stats && (
            <dl className="stats">
              <div><dt>Lowest</dt><dd>{stats.minimum ?? '—'}</dd></div>
              <div><dt>Average</dt><dd>{stats.average ?? '—'}</dd></div>
              <div><dt>Highest</dt><dd>{stats.maximum ?? '—'}</dd></div>
              {stats.trend_direction && <div><dt>Direction</dt><dd className="word">{String(stats.trend_direction).toLowerCase()}</dd></div>}
            </dl>
          )}
        </>
      ) : <p className="quiet">{points ? 'Nothing was recorded in this period.' : 'Loading history…'}</p>}
    </Panel>
  );
}

export function Guidance({ category, recommendations, tips, sensors }) {
  const online = sensors?.filter((s) => s.status === 'ONLINE').length;
  const list = (items) => <ul>{items.map((t, i) => <li key={i}>{t}</li>)}</ul>;
  return (
    <section id="guidance" className="panel panel-quiet" aria-labelledby="guidance-title">
      <header>
        <h2 id="guidance-title">Guidance</h2>
        <p>For information only. It does not replace medical advice.</p>
      </header>
      <div>
        {recommendations?.length > 0 && <Accordion title="What should I do today?" open>{list(recommendations)}</Accordion>}
        {tips?.length > 0 && <Accordion title="What if I am sensitive to pollution?">{list(tips)}</Accordion>}
        <Accordion title="What does the AQI number mean?">
          <ul className="levels">
            {LEVELS.map((l) => (
              <li key={l.key} aria-current={l.category === category ? 'true' : undefined}>
                <Pill level={l.key}>{l.category}</Pill><span>{l.range}{l.category === category && ', now'}</span>
              </li>
            ))}
          </ul>
        </Accordion>
        {sensors?.length > 0 && (
          <Accordion title={online === sensors.length ? `Which sensors are reporting? All ${online}` : `Which sensors are reporting? ${online} of ${sensors.length}`}>
            <p className="sensors">
              {sensors.map((s) => <Pill key={s.sensor_id} level={s.status === 'ONLINE' ? 'good' : 'unhealthy'}>{s.sensor_id}{s.status !== 'ONLINE' && ' offline'}</Pill>)}
            </p>
          </Accordion>
        )}
      </div>
    </section>
  );
}

export function healthFigure(score, status) {
  return { label: 'Health score', value: score, of: 'out of 100', note: status || 'Unknown', level: healthLevel(score) };
}

export function limitFigure(parameters) {
  const { within, total } = withinLimit(parameters);
  return { label: 'Within limit', value: within, of: `of ${total}`, note: 'readings with a reference limit' };
}
