import { useCallback, useEffect, useMemo, useState } from 'react';
import { api, BACKEND_BASE_URL } from '../api';
import { extremes, formatHour, formatWhen, headline } from '../helpers';
import { Briefing, Figures, Forecast, Guidance, healthFigure, Hero, History, limitFigure, Readings } from './AirView';

const REFRESH_MS = 60000;
const PARAMETERS = [
  ['aqi', 'AQI'], ['pm25', 'PM2.5'], ['pm10', 'PM10'], ['co', 'CO'], ['tvoc', 'TVOC'],
  ['temperature', 'Temperature'], ['humidity', 'Humidity'],
].map(([key, label]) => ({ key, label, series: label }));

/** @param onLoaded called with the station name once it is known (used by reports) */
export default function StationView({ location, onLoaded }) {
  const [current, setCurrent] = useState(null);
  const [insights, setInsights] = useState(null);
  const [advice, setAdvice] = useState(null);
  const [prediction, setPrediction] = useState(null);
  const [alerts, setAlerts] = useState(null);
  const [sensors, setSensors] = useState(null);
  const [parameter, setParameter] = useState('aqi');
  const [trend, setTrend] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(async () => {
    try {
      const [c, i, r] = await Promise.all([api.currentAqi(location), api.insights(location), api.recommendations(location)]);
      setCurrent(c); setInsights(i.insights); setAdvice(r); setError(null);
      onLoaded(c.location);
    } catch (e) { setError(e.message); }
    api.predictions(location).then(setPrediction).catch(() => setPrediction(null));
    api.alerts(location).then((a) => setAlerts(a.alerts)).catch(() => setAlerts([]));
    api.sensors().then(setSensors).catch(() => setSensors(null));
  }, [location, onLoaded]);

  useEffect(() => {
    load();
    const id = setInterval(load, REFRESH_MS);
    return () => clearInterval(id);
  }, [load]);

  useEffect(() => {
    let stale = false;
    const loadTrend = () => api.trends(parameter, location, 30).then((t) => { if (!stale) setTrend(t); }).catch(() => {});
    loadTrend();
    const id = setInterval(loadTrend, REFRESH_MS);
    return () => { stale = true; clearInterval(id); };
  }, [parameter, location]);

  const forecast = useMemo(() => prediction?.predictions?.map((p) => ({
    ts: new Date(p.forecast_timestamp).getTime(), value: Math.round(p.predicted_aqi), category: p.risk_level,
  })), [prediction]);
  const history = useMemo(() => trend?.points.map((p) => ({ ts: new Date(p.timestamp).getTime(), value: p.value })), [trend]);

  if (error && !current) {
    return (
      <section id="now" className="hero" role="alert">
        <div className="air is-none" aria-hidden="true" />
        <div className="hero-copy">
          <h1>The station isn’t responding<span>Nothing came back from {BACKEND_BASE_URL}. Start the backend, or check VITE_API_BASE_URL in your .env file.</span></h1>
          <button type="button" className="button" onClick={load}>Try again</button>
        </div>
      </section>
    );
  }
  if (!current) return <Hero title="Checking the air" advice="Asking the station for its latest reading." />;

  const worst = extremes(forecast)?.worst;
  const online = sensors?.filter((s) => s.status === 'ONLINE').length;

  return (
    <>
      <Hero
        title={headline(current.category, current.location)}
        advice={current.quick_recommendations?.[0]}
        aqi={current.current_aqi}
        category={current.category}
        spark={forecast}
        sparkLabel="Next 24 hours"
        meta={error
          ? `Showing the reading from ${formatWhen(current.last_updated)}. The latest refresh failed: ${error}.`
          : `${current.data_source || 'Sensor data'}, updated ${formatWhen(current.last_updated)}`}
      />
      <Figures items={[
        healthFigure(current.health_score, current.health_status),
        limitFigure(current.parameters),
        { label: 'Worst hour ahead', value: worst?.value, of: 'AQI', note: worst ? `at ${formatHour(worst.ts)}` : 'No forecast yet' },
        { label: 'Sensors online', value: online, of: sensors && `of ${sensors.length}`, note: sensors && online === sensors.length ? 'All reporting' : 'See guidance for the list' },
      ]} />
      <Readings parameters={current.parameters} />
      <Forecast points={forecast} model={prediction?.model_version} alert={prediction?.alert} />
      <Briefing alerts={alerts} insights={insights} />
      <History
        title="Last 30 days" intro="Choose a reading to see how it has moved. The dashed line is the average for the period."
        label="Reading" options={PARAMETERS} value={parameter} onChange={setParameter} points={history} stats={trend}
      />
      <Guidance category={advice?.risk_level} recommendations={advice?.recommendations} tips={advice?.respiratory_tips} sensors={sensors} />
    </>
  );
}
