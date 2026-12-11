import { useEffect, useState } from 'react';
import { toast } from 'react-hot-toast';
import api from '../../api/axios';
import Modal from '../../components/ui/Modal';
import { Table, Tabs, btnPri, btnSec, err, inp } from '../manufacturing/mfgShared';
import { Head, L, Pill, day, today, upload } from './shared';

const TABS = ['Waiting for feedback', 'Feedback history'];

export default function Feedback() {
  const [tab, setTab] = useState(TABS[0]);
  const [data, setData] = useState<{ pending: any[]; done: any[] }>({ pending: [], done: [] });
  const [open, setOpen] = useState<any>(null);
  const load = () => api.get('/samples/feedback').then((r) => setData(r.data)).catch(err);
  useEffect(() => { load(); }, []);
  const late = data.pending.filter((p) => p.overdue).length;
  return (
    <div className="p-4 w-full">
      <Head icon="fa-comments" title="Customer Feedback" sub="Record what the customer said about each sample. Nothing is approved automatically; overdue lines show in red." />
      {late > 0 && <div className="mb-3 rounded-md px-3 py-2 text-sm font-semibold" style={{ background: 'var(--st-bad-bg)', color: 'var(--st-bad)' }}>{late} sample(s) have overdue feedback. Follow up with the customer.</div>}
      <Tabs tabs={TABS} value={tab} onChange={setTab} />
      {tab === TABS[0] ? (
        <Table rows={data.pending.map((p) => ({ ...p, id: p.item_id }))} empty="No sample is waiting for feedback." cols={[
          ['Request', (r) => r.request_no], ['Sample', (r) => r.sample_name], ['Qty', (r) => `${r.qty} ${r.uom}`], ['Customer', (r) => r.customer || '—'],
          ['Sent', (r) => day(r.dispatch_date)],
          ['Due', (r) => r.overdue ? <span className="font-semibold text-[var(--st-bad)]">{day(r.feedback_due_date)} · overdue</span> : day(r.feedback_due_date)],
          ['Round', (r) => r.rounds + 1], ['', (r) => <button className={btnPri} onClick={() => setOpen(r)}>Enter feedback</button>],
        ]} />
      ) : (
        <Table rows={data.done} empty="No feedback recorded yet." cols={[
          ['Date', (r) => day(r.feedback_date)], ['Request', (r) => r.request_no], ['Sample', (r) => r.sample_name], ['Customer', (r) => <>{r.customer || '—'}<div className="text-[11px] text-slate-500">{r.contact_person}</div></>],
          ['Round', (r) => r.round], ['Decision', (r) => <Pill s={r.decision} />],
          ['Feedback', (r) => <>{r.feedback}<div className="text-[11px] text-slate-500">{r.remarks}</div></>],
          ['Document', (r) => r.attachment ? <a className="text-indigo-700 underline" href={r.attachment} target="_blank" rel="noreferrer">Open</a> : '—'], ['Entered by', (r) => r.username],
        ]} />
      )}
      {open && <Enter line={open} onClose={() => setOpen(null)} onDone={() => { setOpen(null); load(); }} />}
    </div>
  );
}

function Enter({ line, onClose, onDone }: { line: any; onClose: () => void; onDone: () => void }) {
  const [f, setF] = useState({ decision: '', feedback_date: today(), contact_person: '', feedback: '', remarks: '' });
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: string, v: string) => setF((o) => ({ ...o, [k]: v }));
  const save = async () => {
    setBusy(true);
    try {
      const attachment = file ? await upload(`/samples/${line.request_id}/files`, file) : null;
      await api.post(`/samples/${line.request_id}/feedback`, { ...f, item_id: line.item_id, attachment });
      toast.success('Feedback saved');
      onDone();
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title={`Feedback · ${line.request_no} · ${line.sample_name}`} width="max-w-2xl">
      <p className="text-sm text-slate-600 mb-3">{line.customer || 'No customer'} · {line.qty} {line.uom} sent {day(line.dispatch_date)} · due {day(line.feedback_due_date)}</p>
      <div className="grid grid-cols-2 gap-3">
        <L label="Customer decision *"><select className={inp} value={f.decision} onChange={(e) => set('decision', e.target.value)}>
          <option value="">Choose…</option><option value="APPROVED">Approved</option><option value="REJECTED">Rejected</option><option value="MODIFICATION_REQUIRED">Modification required</option></select></L>
        <L label="Feedback date"><input type="date" max={today()} className={inp} value={f.feedback_date} onChange={(e) => set('feedback_date', e.target.value)} /></L>
        <L label="Customer contact person"><input className={inp} value={f.contact_person} onChange={(e) => set('contact_person', e.target.value)} /></L>
        <L label="Approval document / attachment"><input type="file" className={inp} onChange={(e) => setFile(e.target.files?.[0] || null)} /></L>
        <L label="Customer feedback *" className="col-span-2"><textarea rows={3} className={inp} value={f.feedback} onChange={(e) => set('feedback', e.target.value)} /></L>
        <L label="Remarks" className="col-span-2"><input className={inp} value={f.remarks} onChange={(e) => set('remarks', e.target.value)} /></L>
      </div>
      <div className="flex justify-end gap-2 mt-4">
        <button className={btnSec} onClick={onClose}>Cancel</button>
        <button className={btnPri} disabled={busy || !f.decision || f.feedback.trim().length < 3} onClick={save}>Save feedback</button>
      </div>
    </Modal>
  );
}
