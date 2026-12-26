import { useEffect, useState } from 'react';
import { useUsbDevice } from './DeviceDialog';
import { Icon } from './ui';

const SECTIONS = [
  { id: 'now', label: 'Right now' },
  { id: 'readings', label: 'Readings' },
  { id: 'forecast', label: 'Forecast' },
  { id: 'history', label: 'History' },
  { id: 'guidance', label: 'Guidance' },
];

function useActiveSection(source) {
  const [active, setActive] = useState('now');
  useEffect(() => {
    function update() {
      const line = window.innerHeight * 0.4;
      const passed = SECTIONS.filter(({ id }) => {
        const el = document.getElementById(id);
        return el && el.getBoundingClientRect().top <= line;
      });
      setActive(passed.at(-1)?.id || 'now');
    }
    update();
    window.addEventListener('scroll', update, { passive: true });
    return () => window.removeEventListener('scroll', update);
  }, [source]);
  return active;
}

function Logo() {
  return (
    <span className="logo">
      <svg width="34" height="30" viewBox="0 0 34 30" aria-hidden="true">
        <rect x="1" y="1" width="9" height="28" rx="4.5" opacity="0.35" />
        <rect x="9" y="1" width="9" height="28" rx="4.5" opacity="0.6" transform="rotate(12 13.5 15)" />
        <rect x="18" y="1" width="9" height="28" rx="4.5" transform="rotate(24 22.5 15)" />
      </svg>
      AirSensePro
    </span>
  );
}

/**
 * Left column. Each source (the station, then every registered device) is an
 * expandable item; the open one lists the sections of its page.
 */
export default function Rail({ sources, source, onSelect, onDevice, onReport, onPlace }) {
  const active = useActiveSection(source);
  const usb = useUsbDevice();
  const [menuOpen, setMenuOpen] = useState(false);
  const close = () => setMenuOpen(false);

  return (
    <header className={menuOpen ? 'rail is-open' : 'rail'}>
      <div className="rail-top">
        <Logo />
        <button type="button" className="round menu" aria-expanded={menuOpen} aria-label="Menu" onClick={() => setMenuOpen((o) => !o)}>
          <Icon name={menuOpen ? 'close' : 'menu'} size={20} />
        </button>
      </div>

      <nav aria-label="Main">
        <ul>
          {sources.map((s) => {
            const open = s.id === source;
            return (
              <li key={s.id}>
                <button type="button" aria-expanded={open} aria-current={open ? 'page' : undefined}
                  onClick={() => { onSelect(s.id); if (!open) close(); }}>
                  <Icon name="plus" size={14} />{s.name}
                  {s.live != null && <span className={s.live ? 'live is-on' : 'live'}>{s.live ? 'Live' : 'Offline'}</span>}
                </button>
                {open && (
                  <ul>
                    {SECTIONS.map((sec) => (
                      <li key={sec.id}>
                        <a href={`#${sec.id}`} aria-current={active === sec.id ? 'true' : undefined} onClick={close}>{sec.label}</a>
                      </li>
                    ))}
                  </ul>
                )}
              </li>
            );
          })}
        </ul>
      </nav>

      <div className="blocks">
        <button type="button" className="block block-navy" onClick={() => { close(); onDevice(); }}>
          {usb.status === 'live' ? 'Board connected' : 'Add a device'}<Icon name="usb" size={28} />
        </button>
        <button type="button" className="block block-violet" onClick={() => { close(); onReport(); }}>
          Get a report<Icon name="report" size={28} />
        </button>
        <button type="button" className="block block-mint" onClick={() => { close(); onPlace(); }}>
          Check another place<Icon name="pin" size={28} />
        </button>
      </div>
    </header>
  );
}
