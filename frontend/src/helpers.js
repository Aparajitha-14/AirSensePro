/** AQI categories. `key` maps to the .is-* classes in index.css. */
export const LEVELS = [
  { key: 'good', category: 'Good', range: '0–50' },
  { key: 'moderate', category: 'Moderate', range: '51–100' },
  { key: 'sensitive', category: 'Unhealthy for Sensitive Groups', range: '101–150' },
  { key: 'unhealthy', category: 'Unhealthy', range: '151–200' },
  { key: 'very', category: 'Very Unhealthy', range: '201–300' },
  { key: 'hazardous', category: 'Hazardous', range: '301 and above' },
];

export const levelOf = (category) => LEVELS.find((l) => l.category === category)?.key || 'none';
export const levelColor = (category) => `var(--${levelOf(category)})`;

/** "Moderate air in Electronic City", or "Moderate indoor air" when no place is given. */
export function headline(category, place) {
  const air = place ? 'air' : 'indoor air';
  const where = place ? ` in ${place}` : '';
  if (category === 'Unhealthy for Sensitive Groups') return `${place ? 'Air' : 'Indoor air'} is unhealthy for sensitive groups${where}`;
  if (category === 'Very Unhealthy') return `Very unhealthy ${air}${where}`;
  return `${category} ${air}${where}`;
}

const STATUSES = {
  WITHIN_GUIDELINE: { level: 'good', label: 'Within limit' },
  NEAR_GUIDELINE: { level: 'moderate', label: 'Near limit' },
  ABOVE_GUIDELINE: { level: 'sensitive', label: 'Above limit' },
  CRITICAL: { level: 'unhealthy', label: 'Critical' },
};
export const statusOf = (status) => STATUSES[status] || { level: 'none', label: 'No limit set' };

/** 699.665 becomes 700, 26.759 becomes 26.8, 0.0186 becomes 0.019. */
export function readable(value) {
  if (typeof value !== 'number') return value ?? '—';
  const size = Math.abs(value);
  return Number(value.toFixed(size >= 100 ? 0 : size >= 10 ? 1 : 3));
}

export function healthLevel(score) {
  if (score == null) return 'none';
  if (score >= 80) return 'good';
  if (score >= 60) return 'moderate';
  if (score >= 40) return 'sensitive';
  return 'unhealthy';
}

/** "4 of 9" readings inside their guideline, ignoring those without one. */
export function withinLimit(parameters = []) {
  const limited = parameters.filter((p) => p.guideline_value != null && p.value != null);
  return { within: limited.filter((p) => p.status === 'WITHIN_GUIDELINE' || p.status === 'NEAR_GUIDELINE').length, total: limited.length };
}

export function extremes(points) {
  if (!points?.length) return null;
  return {
    worst: points.reduce((a, b) => (b.value > a.value ? b : a)),
    best: points.reduce((a, b) => (b.value < a.value ? b : a)),
  };
}

const time = (ts, options) => (ts ? new Date(ts).toLocaleTimeString([], options) : '—');
export const formatTime = (ts) => time(ts, { hour: 'numeric', minute: '2-digit' });
export const formatHour = (ts) => time(ts, { hour: 'numeric' });
export const formatDate = (ts) => (ts ? new Date(ts).toLocaleDateString([], { month: 'short', day: 'numeric' }) : '—');
export const formatDateTime = (ts) => (ts ? `${formatDate(ts)}, ${formatTime(ts)}` : '—');
/** Time alone for today, with the date when it is older. */
export const formatWhen = (ts) => (ts && new Date(ts).toDateString() === new Date().toDateString() ? formatTime(ts) : formatDateTime(ts));

export function formatAgo(seconds) {
  if (seconds < 60) return `${Math.round(seconds)} s ago`;
  if (seconds < 3600) return `${Math.round(seconds / 60)} min ago`;
  if (seconds < 172800) return `${Math.round(seconds / 3600)} h ago`;
  return `${Math.round(seconds / 86400)} days ago`;
}
