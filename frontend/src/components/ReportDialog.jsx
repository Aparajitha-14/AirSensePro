import { useState } from 'react';
import { Dialog, Icon, Segmented } from './ui';

const FORMATS = [{ key: 'pdf', label: 'PDF' }, { key: 'excel', label: 'Excel' }];

/** @param onRequest async ({ email, format }) => ({ message, downloadUrl }) */
export default function ReportDialog({ subject, onRequest, onClose }) {
  const [email, setEmail] = useState('');
  const [format, setFormat] = useState('pdf');
  const [state, setState] = useState({});

  async function submit(e) {
    e.preventDefault();
    setState({ sending: true });
    try {
      setState({ result: await onRequest({ email, format }) });
    } catch (err) {
      setState({ error: err.message });
    }
  }

  return (
    <Dialog title={`Report for ${subject}`} onClose={onClose}>
      <p>Current conditions, health score, 30-day trend and 24-hour forecast in one file. It is emailed to you and ready to download here.</p>
      <form onSubmit={submit}>
        <label htmlFor="report-email">Email address</label>
        <input id="report-email" type="email" required autoComplete="email" placeholder="you@example.com" value={email} onChange={(e) => setEmail(e.target.value)} />
        <div className="form-row">
          <Segmented label="File format" options={FORMATS} value={format} onChange={setFormat} />
          <button type="submit" className="button" disabled={state.sending}>{state.sending ? 'Generating…' : 'Generate report'}</button>
        </div>
      </form>
      <div aria-live="polite">
        {state.error && <p className="message">The report wasn’t generated: {state.error}. Check the backend and try again.</p>}
        {state.result && (
          <p className="message">{state.result.message} <a href={state.result.downloadUrl} target="_blank" rel="noreferrer"><Icon name="download" size={18} />Download report</a></p>
        )}
      </div>
    </Dialog>
  );
}
