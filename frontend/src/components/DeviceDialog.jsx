import { useEffect, useState, useSyncExternalStore } from 'react';
import { addUsbDevice, getUsbState, lastName, removeUsbDevice, subscribeUsb, usbSupported } from '../usbDevice';
import { Dialog } from './ui';

export const useUsbDevice = () => useSyncExternalStore(subscribeUsb, getUsbState);

const PROGRESS = {
  opening: 'Opening the board…',
  waiting: 'Connected. Waiting for its first reading…',
  quiet: 'The board is connected, but no reading has come in yet. Press its reset button. If that doesn’t help, check that the right board was chosen.',
};

/** @param onAdded called with the device's id once its first reading has arrived */
export default function DeviceDialog({ reservedNames, onAdded, onClose }) {
  const usb = useUsbDevice();
  const [name, setName] = useState(lastName);
  const [started, setStarted] = useState(false);
  const reserved = reservedNames.has(name.trim());
  const busy = usb.status in PROGRESS;

  useEffect(() => { if (started && usb.status === 'live') onAdded(usb.id); }, [started, usb, onAdded]);

  function connect(options) {
    if (!name.trim() || reserved) return;
    setStarted(true);
    addUsbDevice(name.trim(), options);
  }

  if (!usbSupported) {
    return (
      <Dialog title="Add a device" onClose={onClose}>
        <p>{window.isSecureContext
          ? 'This browser can’t connect to USB boards. Open the page in Chrome, Edge or Firefox on the computer the board is plugged into.'
          : 'USB boards can only be connected on a secure page. Open the app over https, or at http://localhost:5173 on this computer.'}</p>
      </Dialog>
    );
  }

  if (usb.id && usb.status !== 'lost' && !(started && usb.status === 'live')) {
    return (
      <Dialog title={`${usb.name} is connected`} onClose={onClose}>
        <p>{usb.status === 'error' ? usb.message : 'Its readings are sent from this page, so keep the tab open. You can work in other tabs.'}</p>
        <div className="form-row form-row-end">
          <button type="button" className="button button-quiet" onClick={() => { removeUsbDevice(); onClose(); }}>Disconnect</button>
          <button type="button" className="button" onClick={() => onAdded(usb.id)}>Show readings</button>
        </div>
      </Dialog>
    );
  }

  return (
    <Dialog title="Add a device" onClose={onClose}>
      <p>Plug the board into this computer by USB. Your browser then asks which board to use, and starts it by itself next time.</p>
      <form onSubmit={(e) => { e.preventDefault(); connect(); }}>
        <label htmlFor="device-name">Name</label>
        <input id="device-name" required maxLength={60} autoComplete="off" value={name} disabled={busy} onChange={(e) => setName(e.target.value)} />
        <div className="form-row form-row-end">
          {busy
            ? <button type="button" className="button button-quiet" onClick={removeUsbDevice}>Cancel</button>
            : <button type="submit" className="button">Choose the board</button>}
        </div>
      </form>
      <div aria-live="polite">
        {reserved && <p className="message">“{name.trim()}” is hidden in this app. Choose another name.</p>}
        {busy && <p className="message">{PROGRESS[usb.status]}</p>}
        {usb.status === 'lost' && <p className="message">The board was unplugged. It reconnects by itself when you plug it in again.</p>}
        {usb.status === 'error' && <p className="message">{usb.message}</p>}
        {usb.cancelled && (
          <p className="message">
            No board was chosen. If yours wasn’t in the list, try another USB cable, since some only charge, or{' '}
            <button type="button" className="link" onClick={() => connect({ showAll: true })}>show every port</button>.
          </p>
        )}
      </div>
    </Dialog>
  );
}
