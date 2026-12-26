import { useState } from 'react';
import { api } from '../api';
import { levelOf } from '../helpers';
import { describe, rememberPlace } from '../places';
import { CompareChart } from './charts';
import PlaceSearch from './PlaceSearch';
import { Dialog, Pill } from './ui';

const weekday = (date) => new Date(`${date}T00:00:00`).toLocaleDateString([], { weekday: 'short' });

function openRoute(place) {
  const go = (position) => {
    const params = new URLSearchParams({ api: '1', destination: `${place.latitude},${place.longitude}`, travelmode: 'driving' });
    if (position) params.set('origin', `${position.coords.latitude},${position.coords.longitude}`);
    window.open(`https://www.google.com/maps/dir/?${params}`, '_blank', 'noopener,noreferrer');
  };
  if (!navigator.geolocation) go();
  else navigator.geolocation.getCurrentPosition(go, () => go());
}

function Place({ place, pick }) {
  const facts = [
    ['PM2.5', place.pm25, 'µg/m³'], ['PM10', place.pm10, 'µg/m³'], ['Temperature', place.temperature, '°C'],
    ['Humidity', place.humidity, '%'], ['Pressure', place.pressure, 'hPa'], ['Wind', place.wind_speed, 'km/h'],
  ].filter(([, v]) => v != null);
  const week = place.weekly_comparison;
  const points = week?.points?.map((p) => ({ ...p, day: weekday(p.date) }));
  const advice = [...(place.recommendations || []), ...(place.respiratory_tips || [])];

  return (
    <div className="place">
      <div className={`place-head is-${levelOf(place.category)}`}>
        <strong>{place.computed_aqi != null ? Math.round(place.computed_aqi) : '—'}</strong>
        <div>
          <h3>{place.location}</h3>
          <p><Pill level={levelOf(place.category)}>{place.category || 'Unknown'}</Pill>{describe(pick) && <span>{describe(pick)}</span>}</p>
        </div>
        <button type="button" className="button" onClick={() => openRoute(place)}>Route from here</button>
      </div>
      <dl className="stats">
        {facts.map(([k, v, unit]) => <div key={k}><dt>{k}</dt><dd>{v}<small>{unit}</small></dd></div>)}
      </dl>
      {points?.length > 0 && (
        <>
          <p className="keys"><span>{week.destination}</span><span>{week.current_location}</span></p>
          <div className="chart chart-short"><CompareChart points={points} here={week.current_location} there={week.destination} /></div>
        </>
      )}
      {advice.length > 0 && <ul className="place-advice">{advice.map((t, i) => <li key={i}>{t}</li>)}</ul>}
      <p className="fine">From an external air quality service, not from your sensors. The comparison uses daily averages.</p>
    </div>
  );
}

/** @param onLocalStation called when the search matches one of your own stations */
export default function PlaceDialog({ onLocalStation, onClose }) {
  const [open, setOpen] = useState(true);
  const [state, setState] = useState({});

  async function check(pick) {
    setState({ searching: true });
    try {
      const place = await api.searchLocation(pick);
      if (place.source === 'local_sensor') return onLocalStation(place.location);
      if (pick.latitude != null) rememberPlace(pick);
      setState({ place, pick });
    } catch (err) {
      setState({ error: `“${pick.name}” couldn’t be checked. ${err.message}.` });
    }
  }

  return (
    <Dialog title="Check another place" onClose={onClose} wide top>
      <PlaceSearch searching={state.searching} open={open} onOpenChange={setOpen} canCollapse={Boolean(state.place)} onPick={check} />
      <div aria-live="polite">{state.error && !open && <p className="message">{state.error}</p>}</div>
      {state.place && !open && <Place place={state.place} pick={state.pick} />}
    </Dialog>
  );
}
