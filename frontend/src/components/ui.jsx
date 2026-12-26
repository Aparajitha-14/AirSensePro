import { useEffect, useRef } from 'react';

const PATHS = {
  arrow: 'M5 12h14M13 6l6 6-6 6',
  close: 'M6 6l12 12M18 6L6 18',
  report: 'M6 3.5h8l4 4v13H6zM14 3.5v4h4M9 12h6M9 15.5h6',
  pin: 'M12 21s-6.5-5.7-6.5-11a6.5 6.5 0 0 1 13 0c0 5.3-6.5 11-6.5 11zM12 12.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z',
  usb: 'M12 20V4M9.5 6.5L12 4l2.5 2.5M12 15l-4.5-2.8V10M12 12.5l4.5-2.8V7.5M7.5 10a1.3 1.3 0 1 0 0-2.6 1.3 1.3 0 0 0 0 2.6zM15.2 5h2.6v2.6h-2.6zM12 22a1.6 1.6 0 1 0 0-3.2 1.6 1.6 0 0 0 0 3.2z',
  menu: 'M4 8h16M4 16h16',
  search: 'M10.5 17a6.5 6.5 0 1 0 0-13 6.5 6.5 0 0 0 0 13zM15.3 15.3L20 20',
  clock: 'M12 20a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 7.5V12l3 2',
  // kinds of place, see KINDS in places.js
  capital: 'M4 20h16M5.5 17h13M7.5 17v-5.5M12 17v-5.5M16.5 17v-5.5M4.5 11.5h15M6.5 11.5a5.5 5.5 0 0 1 11 0M12 6V3.5',
  city: 'M3.5 20h17M5.5 20V8.5L12 5v15M12 10h6.5v10M8.7 10.5v.01M8.7 13.5v.01M8.7 16.5v.01M15.3 13.2v.01M15.3 16.5v.01',
  town: 'M3.5 20h17M5 20v-8l4-3.5 4 3.5v8M13 14h6v6M8 20v-3.5h2V20M16 17v.01',
  village: 'M4 11.5L12 5l8 6.5M6 10v9.5h12V10M10 19.5V14h4v5.5',
  area: 'M4 6.5l5.5-2 5 2 5.5-2v13l-5.5 2-5-2-5.5 2zM9.5 4.5v13M14.5 6.5v13',
  mountain: 'M3 19l6.5-11 4 6.5 2-3L21 19z',
  airport: 'M12 3c1 0 1.5 1.2 1.5 2.5V9l7 4.5v2l-7-2v4l2 1.5v2L12 20l-3.5 1v-2l2-1.5v-4l-7 2v-2l7-4.5V5.5C10.5 4.2 11 3 12 3z',
  station: 'M12 14v6M9 20h6M12 14a2 2 0 1 0 0-4 2 2 0 0 0 0 4zM7.8 16.2a6 6 0 0 1 0-8.4M16.2 16.2a6 6 0 0 0 0-8.4',
  download: 'M12 4v11M7.5 11L12 15.5 16.5 11M5 20h14',
};

export function Icon({ name, size = 24 }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" aria-hidden="true">
      {name === 'plus' ? <><path d="M5.5 12h13" /><path className="upright" d="M12 5.5v13" /></> : <path d={PATHS[name]} />}
    </svg>
  );
}

export function Pill({ level = 'none', children }) {
  return <span className={`pill is-${level}`}>{children}</span>;
}

/** White panel with a two-column heading: title left, explanation right. */
export function Panel({ id, title, intro, children, className = '' }) {
  return (
    <section id={id} className={`panel ${className}`} aria-labelledby={id && title ? `${id}-title` : undefined}>
      {title && (
        <header className="panel-head">
          <h2 id={id ? `${id}-title` : undefined}>{title}</h2>
          {intro && <p>{intro}</p>}
        </header>
      )}
      {children}
    </section>
  );
}

export function Accordion({ title, open, children }) {
  return (
    <details className="accordion" open={open}>
      <summary><h3>{title}</h3><span className="round"><Icon name="plus" size={18} /></span></summary>
      <div className="accordion-body">{children}</div>
    </details>
  );
}

export function Segmented({ label, options, value, onChange }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.key} type="button" aria-pressed={o.key === value} onClick={() => onChange(o.key)}>{o.label}</button>
      ))}
    </div>
  );
}

/** Native modal dialog. Closes on Escape, the close button, or a click outside. */
export function Dialog({ title, onClose, children, wide, top }) {
  const ref = useRef(null);
  useEffect(() => {
    const el = ref.current;
    if (!el.open) el.showModal();
    return () => el.close();
  }, []);

  return (
    <dialog
      ref={ref}
      className={['dialog', wide && 'dialog-wide', top && 'dialog-top'].filter(Boolean).join(' ')}
      aria-label={title}
      onCancel={(e) => { e.preventDefault(); onClose(); }}
      onMouseDown={(e) => e.target === ref.current && onClose()}
    >
      <div className="dialog-inner">
        <header>
          <h2>{title}</h2>
          <button type="button" className="round" onClick={onClose} aria-label="Close"><Icon name="close" size={18} /></button>
        </header>
        {children}
      </div>
    </dialog>
  );
}
