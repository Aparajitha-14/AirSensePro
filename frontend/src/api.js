/**
 * Thin fetch wrapper for the AQI backend REST API (see backend/app/main.py).
 * Base URL configurable via VITE_API_BASE_URL (.env); defaults to the local
 * FastAPI dev server.
 */
const BASE_URL = import.meta.env.VITE_API_BASE_URL ??
  (import.meta.env.DEV ? 'http://localhost:8000' : '');

async function request(path, options = {}) {
  const res = await fetch(`${BASE_URL}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail || detail;
    } catch (_) {}
    throw new Error(detail);
  }
  return res.json();
}

const qs = (params = {}) => {
  const clean = Object.fromEntries(Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== ''));
  const s = new URLSearchParams(clean).toString();
  return s ? `?${s}` : '';
};

export const api = {
  currentAqi: (location) => request(`/api/current-aqi${qs({ location })}`),
  healthScore: (location) => request(`/api/health-score${qs({ location })}`),
  insights: (location) => request(`/api/insights${qs({ location })}`),
  recommendations: (location) => request(`/api/recommendations${qs({ location })}`),
  trends: (parameter, location, days = 30) => request(`/api/trends${qs({ parameter, location, days })}`),
  predictions: (location) => request(`/api/predictions${qs({ location })}`),
  sensors: () => request('/api/sensors'),
  alerts: (location) => request(`/api/alerts${qs({ location })}`),
  /** Coordinates are sent when a suggestion was picked, so the backend checks exactly that place */
  searchLocation: ({ name, latitude, longitude }) => request(`/api/location${qs({ q: name, latitude, longitude })}`),
  suggestPlaces: (q, signal) => request(`/api/places${qs({ q })}`, { signal }),
  listLocations: () => request('/api/locations'),
  requestReport: (payload) => request('/api/report', { method: 'POST', body: JSON.stringify(payload) }),
  downloadReportUrl: (id) => `${BASE_URL}/api/report/${id}/download`,
};

export const BACKEND_BASE_URL = BASE_URL;
