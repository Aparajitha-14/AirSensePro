import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from '../api';
import { describe, fold, KINDS, MIN_QUERY, POPULAR, recentPlaces, samePlace, suggestPlaces } from '../places';
import { Icon } from './ui';

/** Only stations that reported in the last day; older ones have nothing to show. */
const toStations = (locations) => locations
  .filter((l) => l.is_live)
  .map((l) => ({ name: l.location_name, kind: 'station' }));

function Name({ text, query }) {
  const n = fold(text).startsWith(fold(query)) ? query.length : 0;
  return <span className="option-name">{n > 0 ? <><b>{text.slice(0, n)}</b>{text.slice(n)}</> : text}</span>;
}

/**
 * Search field with suggestions, following the ARIA combobox pattern:
 * arrow keys move, Enter picks, Escape closes the list.
 */
export default function PlaceSearch({ searching, open, onOpenChange, canCollapse, onPick }) {
  const [text, setText] = useState('');
  const [active, setActive] = useState(-1);
  const [stations, setStations] = useState([]);
  const [remote, setRemote] = useState({ query: '', places: [] });
  const inputRef = useRef(null);
  const query = text.trim();
  const remoteReady = query.length >= MIN_QUERY;

  useEffect(() => { api.listLocations().then((d) => setStations(toStations(d))).catch(() => {}); }, []);

  useEffect(() => {
    if (!remoteReady) return undefined;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      suggestPlaces(query, controller.signal)
        .then((places) => setRemote({ query, places }))
        .catch((e) => { if (e.name !== 'AbortError') setRemote({ query, places: [], failed: true }); });
    }, 180);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [query, remoteReady]);

  const pending = remoteReady && remote.query !== query;

  const groups = useMemo(() => {
    const match = (p) => fold(p.name).startsWith(fold(query));
    const recent = recentPlaces().filter(match);
    const list = remoteReady
      ? [['Your stations', stations.filter(match)], ['Places', remote.places]]
      : [['Your stations', stations.filter(match)], ['Recent', recent.map((p) => ({ ...p, recent: true }))],
        ['Popular', POPULAR.filter((p) => match(p) && !recent.some((r) => samePlace(r, p)))]];
    return list.filter(([, items]) => items.length > 0);
    // `open` is a dependency so the recent list is re-read each time it opens
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [query, remoteReady, remote.places, stations, open]);

  const options = groups.flatMap(([, items]) => items);

  useEffect(() => {
    if (active >= 0) document.getElementById(`place-${active}`)?.scrollIntoView({ block: 'nearest' });
  }, [active]);

  function edit(value) {
    setText(value);
    setActive(-1);
    onOpenChange(true);
  }

  function pick(place) {
    setText(place.name);
    setActive(-1);
    onOpenChange(false);
    onPick(place);
  }

  function onKeyDown(e) {
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && options.length) {
      e.preventDefault();
      if (!open) return onOpenChange(true);
      const step = e.key === 'ArrowDown' ? 1 : -1;
      setActive((i) => (i < 0 ? (step > 0 ? 0 : options.length - 1) : (i + step + options.length) % options.length));
    } else if (e.key === 'Escape' && open && canCollapse) {
      e.preventDefault(); // close the list, keep the dialog
      onOpenChange(false);
    }
  }

  function onSubmit(e) {
    e.preventDefault();
    if (open && active >= 0) pick(options[active]);
    else if (query) pick({ name: query });
  }

  let index = -1;
  return (
    <>
      <form className="search" role="search" onSubmit={onSubmit}>
        <div className="search-field">
          {pending && open ? <span className="spinner" /> : <Icon name="search" size={20} />}
          <input
            ref={inputRef}
            id="place-query"
            type="text"
            role="combobox"
            aria-label="City, town or area"
            aria-expanded={open && options.length > 0}
            aria-controls="place-options"
            aria-autocomplete="list"
            aria-activedescendant={open && active >= 0 ? `place-${active}` : undefined}
            placeholder="City, town or area"
            autoComplete="off"
            autoFocus
            value={text}
            onChange={(e) => edit(e.target.value)}
            onClick={() => onOpenChange(true)}
            onKeyDown={onKeyDown}
          />
          {text && (
            <button type="button" className="clear" aria-label="Clear" onClick={() => { edit(''); inputRef.current.focus(); }}>
              <Icon name="close" size={16} />
            </button>
          )}
        </div>
        <button type="submit" className="button" disabled={searching}>{searching ? 'Checking…' : 'Check air'}</button>
      </form>

      {open && (
        <div className="suggest">
          <div id="place-options" role="listbox" aria-label="Suggestions">
            {groups.map(([title, items]) => (
              <div key={title} role="group" aria-label={title}>
                <p aria-hidden="true">{title}</p>
                {items.map((p) => {
                  index += 1;
                  const i = index;
                  return (
                    <div
                      key={`${p.id || p.name}-${describe(p)}`}
                      id={`place-${i}`}
                      role="option"
                      aria-selected={i === active}
                      className="option"
                      onPointerMove={() => setActive(i)}
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => pick(p)}
                    >
                      <span className={`option-icon kind-${p.kind}`}><Icon name={p.recent ? 'clock' : p.kind} size={20} /></span>
                      <span className="option-text"><Name text={p.name} query={query} />{describe(p) && <small>{describe(p)}</small>}</span>
                      <span className="option-kind">{KINDS[p.kind]}</span>
                    </div>
                  );
                })}
              </div>
            ))}
          </div>
          {remoteReady && !pending && options.length === 0 && (
            <p className="suggest-empty">
              {remote.failed
                ? 'Suggestions aren’t available right now. Type the full name and press Check air.'
                : `No place starts with “${query}”. Check the spelling, or press Check air to try it anyway.`}
            </p>
          )}
          <p className="fine">Place names from Open-Meteo and GeoNames</p>
        </div>
      )}
      <p className="sr-only" role="status">{open && !pending && query ? `${options.length} suggestions` : ''}</p>
    </>
  );
}
