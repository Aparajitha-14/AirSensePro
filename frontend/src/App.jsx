import { useCallback, useEffect, useState } from 'react';
import { api } from './api';
import { deviceApi } from './deviceApi';
import { Hero } from './components/AirView';
import DeviceDialog from './components/DeviceDialog';
import DeviceView from './components/DeviceView';
import PlaceDialog from './components/PlaceDialog';
import Rail from './components/Rail';
import ReportDialog from './components/ReportDialog';
import StationView from './components/StationView';
import { resumeUsbDevice } from './usbDevice';

const DEVICE_CHECK_MS = 10000;
const HIDDEN_DEVICE_IDS = new Set(['test-mock-01', 'test-01']);
const HIDDEN_DEVICE_NAMES = new Set(['Mock Test Device', 'Test Device']);

export default function App() {
  // What the user picked: 'station' or a device_id. Until then, see `source`.
  const [picked, setPicked] = useState(null);
  const [devices, setDevices] = useState(null); // null while loading
  const [location, setLocation] = useState(undefined); // undefined = default station
  const [stationName, setStationName] = useState(null);
  const [dialog, setDialog] = useState(null);

  // Keep looking, so hardware that is plugged in later shows up without a reload
  const loadDevices = useCallback(() => deviceApi.listDevices()
    .then((list) => setDevices([...list].sort((a, b) => b.is_online - a.is_online || (b.last_seen_at || '').localeCompare(a.last_seen_at || ''))))
    .catch(() => setDevices((prev) => prev || [])), []);
  useEffect(() => {
    loadDevices();
    resumeUsbDevice();
    const id = setInterval(loadDevices, DEVICE_CHECK_MS);
    return () => clearInterval(id);
  }, [loadDevices]);

  // Open on the hardware when it is reporting, otherwise on the station
  const [start, setStart] = useState(null);
  const visibleDevices = (devices || []).filter((d) =>
    !HIDDEN_DEVICE_IDS.has(d.device_id) && !HIDDEN_DEVICE_NAMES.has(d.name)
  );
  if (devices && !start) setStart(visibleDevices.find((d) => d.is_online)?.device_id || 'station');
  const source = picked || start;

  const select = useCallback((id) => { setPicked(id); window.scrollTo(0, 0); }, []);
  const showDevice = useCallback((id) => { setDialog(null); loadDevices().then(() => select(id)); }, [loadDevices, select]);
  const device = visibleDevices.find((d) => d.device_id === source);

  const sources = [
    ...visibleDevices.map((d) => ({ id: d.device_id, name: d.name, live: d.is_online })),
    { id: 'station', name: 'Station' },
  ];

  async function requestReport({ email, format }) {
    if (device) {
      const res = await deviceApi.requestReport(device.device_id, { email, format });
      return { message: res.message, downloadUrl: deviceApi.downloadReportUrl(device.device_id, res.id) };
    }
    const res = await api.requestReport({ email, location_name: stationName, format });
    return { message: res.message, downloadUrl: api.downloadReportUrl(res.id) };
  }

  return (
    <div className="layout">
      <a className="skip" href="#main">Skip to content</a>
      <Rail sources={sources} source={source} onSelect={select} onDevice={() => setDialog('device')} onReport={() => setDialog('report')} onPlace={() => setDialog('place')} />
      <main id="main">
        {!source && <Hero title="Checking the air" advice="Looking for your sensors." />}
        {source === 'station' && <StationView key={location || 'default'} location={location} onLoaded={setStationName} />}
        {device && <DeviceView key={device.device_id} device={device} />}
      </main>

      {dialog === 'device' && <DeviceDialog reservedNames={HIDDEN_DEVICE_NAMES} onAdded={showDevice} onClose={() => setDialog(null)} />}
      {dialog === 'report' && (
        <ReportDialog subject={device?.name || stationName || 'your station'} onRequest={requestReport} onClose={() => setDialog(null)} />
      )}
      {dialog === 'place' && (
        <PlaceDialog
          onClose={() => setDialog(null)}
          onLocalStation={(name) => { setLocation(name); select('station'); setDialog(null); }}
        />
      )}
    </div>
  );
}
