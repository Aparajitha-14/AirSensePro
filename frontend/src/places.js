import { api } from './api';

/**
 * Place suggestions for the "Check another place" dialog. The backend gets
 * them from Open-Meteo geocoding (GeoNames data).
 */
const RECENT_KEY = 'AirSensePro.recent-places';

export const MIN_QUERY = 3; // the geocoder only matches prefixes from three letters

export const POPULAR = [
  ['Delhi', 'Delhi', 28.652, 77.231], ['Mumbai', 'Maharashtra', 19.073, 72.883],
  ['Bengaluru', 'Karnataka', 12.972, 77.594], ['Chennai', 'Tamil Nadu', 13.088, 80.278],
  ['Kolkata', 'West Bengal', 22.563, 88.363], ['Hyderabad', 'Telangana', 17.384, 78.456],
].map(([name, region, latitude, longitude]) => ({ name, region, country: 'India', latitude, longitude, kind: 'city' }));

/** Icon and label for each kind of place. Keys are also icon names. */
export const KINDS = {
  capital: 'Capital', city: 'City', town: 'Town', village: 'Village',
  area: 'Region', mountain: 'Mountain', airport: 'Airport', pin: 'Place', station: '',
};

/** GeoNames feature code and population to one of KINDS. */
function kindOf(code = '', population = 0) {
  if (code === 'PPLC') return 'capital';
  if (code.startsWith('PPL')) {
    if (population >= 100000 || code === 'PPLA') return 'city';
    return population >= 5000 || /^PPLA\d/.test(code) ? 'town' : 'village';
  }
  if (/^(ADM|PCL|RGN)/.test(code)) return 'area';
  if (/^(MT|PK|HLL)/.test(code)) return 'mountain';
  if (/^AIR/.test(code)) return 'airport';
  return 'pin';
}

export async function suggestPlaces(query, signal) {
  const { places } = await api.suggestPlaces(query, signal);
  return places.map((r) => ({
    id: r.id,
    name: r.name,
    region: r.admin1,
    country: r.country,
    latitude: r.latitude,
    longitude: r.longitude,
    kind: kindOf(r.feature_code, r.population),
  }));
}

export const describe = (p) => [p.region !== p.name && p.region, p.country].filter(Boolean).join(', ');
export const samePlace = (a, b) => a.name === b.name && describe(a) === describe(b);

/** Lower case without accents, so "hyder" matches "Hyderābād". */
export const fold = (s) => s.normalize('NFD').replace(/\p{M}/gu, '').toLowerCase();

export function recentPlaces() {
  try { return JSON.parse(localStorage.getItem(RECENT_KEY)) || []; } catch { return []; }
}

export function rememberPlace(place) {
  try {
    const rest = recentPlaces().filter((p) => !samePlace(p, place));
    localStorage.setItem(RECENT_KEY, JSON.stringify([place, ...rest].slice(0, 4)));
  } catch { /* private mode: recents are only a convenience */ }
}
