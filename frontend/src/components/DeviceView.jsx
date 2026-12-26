import { useEffect, useMemo, useState } from 'react';
import { deviceApi } from '../deviceApi';
import useDeviceWebSocket from '../hooks/useDeviceWebSocket';
import { formatAgo, formatDate, formatHour, formatTime, formatWhen, headline } from '../helpers';
import { Briefing, Figures, Forecast, Guidance, healthFigure, Hero, History, limitFigure, Readings } from './AirView';

const RANGES = [['live', 'Live'], ['1h', '1 hour'], ['24h', '24 hours'], ['7d', '7 days'], ['30d', '30 days']]
  .map(([key, label]) => ({ key, label, series: 'Indoor AQI' }));

// Raw channels, shown after the guideline readings
const RAW = [
  ['MQ-135', 'mq135_ppm', 'ppm', 'Raw air quality channel. It responds to ammonia, benzene and smoke, among others.'],
  ['MQ-2', 'mq2_smoke_ppm', 'ppm', 'Raw smoke and LPG channel.'],
  ['AQI-UBA', 'aqi_uba', 'of 5', 'The ENS160 sensor’s own air quality rating, from 1 (best) to 5.'],
];


const OFFLINE_AFTER = 30; // seconds without a reading, same rule as the backend
const STALE_AFTER = 3600; // after this, old readings are not advice for now
const REFRESH_MS = 60000;

/**
 * Seconds since the device last sent something. Counted here, because a device
 * that is unplugged sends nothing that could tell us it went away.
 */
function useSilence(data) {
  const [, tick] = useState(0);
  const base = useMemo(
    () => (data?.last_seen_seconds_ago == null ? null : Date.now() - data.last_seen_seconds_ago * 1000),
    [data],
  );
  useEffect(() => {
    const id = setInterval(() => tick((n) => n + 1), 1000);
    return () => clearInterval(id);
  }, []);
  return base == null ? null : Math.max(0, (Date.now() - base) / 1000);
}

export default function DeviceView({ device }) {
  const id = device.device_id;
  const { data, connected } = useDeviceWebSocket(id);
  const silence = useSilence(data);
  const [buffer, setBuffer] = useState([]);
  const [prediction, setPrediction] = useState(null);
  const [range, setRange] = useState('24h');
  const [stored, setStored] = useState(null);

  useEffect(() => {
    let stale = false;
    const load = () => deviceApi.predict(id).then((p) => { if (!stale) setPrediction(p); }).catch(() => {});
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => { stale = true; clearInterval(timer); };
  }, [id]);

  // Rolling 30-minute buffer of live readings
  useEffect(() => {
    if (data?.indoor_aqi == null) return;
    const ts = data.reading?.timestamp ? new Date(data.reading.timestamp).getTime() : Date.now();
    setBuffer((prev) => [...prev.filter((p) => p.ts > Date.now() - 30 * 60 * 1000 && p.ts !== ts), { ts, value: data.indoor_aqi }]);
  }, [data]);

  useEffect(() => {
    if (range === 'live') return undefined;
    let stale = false;
    setStored(null);
    const load = () => deviceApi.history(id, range)
      .then((d) => { if (!stale) setStored(d.readings.map((r) => ({ ts: new Date(r.timestamp).getTime(), value: r.computed_indoor_aqi }))); })
      .catch(() => { if (!stale) setStored((prev) => prev || []); });
    load();
    const timer = setInterval(load, REFRESH_MS);
    return () => { stale = true; clearInterval(timer); };
  }, [id, range]);

  const collecting = prediction?.model_status === 'collecting_data' ? { days: prediction.data_days || 0, message: prediction.message } : null;
  const forecast = useMemo(() => (prediction && prediction.model_status !== 'collecting_data'
    ? prediction.predictions?.map((p) => ({ ts: new Date(p.forecast_timestamp).getTime(), value: Math.round(p.predicted_indoor_aqi), category: p.category }))
    : null), [prediction]);

  const reading = data?.reading;
  if (!reading) return <Hero title={`Connecting to ${device.name}`} advice="Waiting for its first reading." />;

  const uncalibrated = reading.mq135_ppm == null && reading.mq7_co_ppm == null && reading.mq2_smoke_ppm == null;
  const raw = RAW.map(([parameter, field, unit, about]) => ({ parameter, value: reading[field], unit, about, note: 'Raw channel' }));
  const isOnline = silence != null && silence < OFFLINE_AFTER;
  const isStale = silence == null || silence > STALE_AFTER;
  const sensors = data.sensor_statuses;
  const online = sensors?.filter((s) => s.status === 'ONLINE').length;

  return (
    <>
      <Hero
        title={headline(data.category)}
        advice={isStale ? `This device stopped reporting ${formatAgo(silence ?? 0)}. These are its last readings.` : data.recommendations?.[0]}
        aqiLabel={isStale ? 'Last AQI' : 'AQI now'}
        aqi={data.indoor_aqi}
        category={data.category}
        spark={isOnline && buffer.length > 1 ? buffer : isStale ? null : forecast}
        sparkLabel={isOnline && buffer.length > 1 ? 'Live' : 'Next 24 hours'}
        meta={`${device.name}, mostly driven by ${data.indoor_aqi_dominant || 'an unknown reading'}. ${isOnline ? 'Updated' : 'Not reporting now, last reading'} ${formatWhen(reading.timestamp)}`}
      />
      {uncalibrated && (
        <p className="panel notice"><strong>MQ sensors are warming up or not calibrated.</strong> Run <code>python calibrate.py</code> after the 24–48 h burn-in.</p>
      )}
      <Figures items={[
        healthFigure(data.health_score, data.health_status),
        limitFigure(data.parameters),
        { label: 'Sensors online', value: online, of: sensors && `of ${sensors.length}`, note: sensors && online === sensors.length ? 'All reporting' : 'See guidance for the list' },
        {
          label: 'Connection',
          value: isOnline ? 'Live' : 'Offline',
          note: isOnline ? (connected ? 'Every reading, as it arrives' : 'Checking every 5 s') : `Last reading ${formatAgo(silence)}`,
        },
      ]} />
      <Readings
        parameters={data.parameters} extra={raw}
        missing="No PM2.5 or PM10 sensor is installed, so indoor AQI is worked out from CO, TVOC, eCO₂, VOC Index, HCHO and the ENS160 rating."
      />
      <Forecast points={isStale ? null : forecast} model={prediction?.model_version} collecting={collecting} />
      <Briefing alerts={data.alerts} insights={data.insights} />
      <History
        title="Indoor AQI over time" intro="Live shows readings from the last 30 minutes as they arrive. The other ranges come from stored history."
        label="Time range" options={RANGES} value={range} onChange={setRange}
        points={range === 'live' ? buffer : stored}
        formatX={range === 'live' || range === '1h' ? formatTime : range === '24h' ? formatHour : formatDate}
      />
      <Guidance category={data.category} recommendations={data.recommendations} tips={data.respiratory_tips} sensors={sensors} />
    </>
  );
}
