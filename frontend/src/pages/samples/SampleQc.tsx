import { useEffect, useState } from 'react';
import { toast } from 'react-hot-toast';
import api from '../../api/axios';
import Modal from '../../components/ui/Modal';
import { Table, Tabs, btnPri, btnSec, err, inp } from '../manufacturing/mfgShared';
import { Head, L, ParamRows, Pill, blankRow, day, rowsBody, rowsReady, today, upload, type Row } from './shared';

const TABS = ['Waiting for QC', 'Inspections'];

export default function SampleQc() {
  const [tab, setTab] = useState(TABS[0]);
  const [data, setData] = useState<{ pending: any[]; done: any[] }>({ pending: [], done: [] });
  const [open, setOpen] = useState<any>(null);
  const load = () => api.get('/samples/qc/queue').then((r) => setData(r.data)).catch(err);
  useEffect(() => { load(); }, []);
  return (
    <div className="p-4 w-full">
      <Head icon="fa-vial" title="Sample QC Inspection" sub="Where a parameter has limits, pass or fail is decided automatically. A failed sample can be reinspected only by a manager or administrator." />
      <Tabs tabs={TABS} value={tab} onChange={setTab} />
      {tab === TABS[0] ? (
        <Table rows={data.pending.map((p) => ({ ...p, id: p.item_id }))} empty="No sample is waiting for QC." cols={[
          ['Request', (r) => r.request_no], ['Sample', (r) => <>{r.sample_name}<div className="text-[11px] text-slate-500">revision {r.spec_revision}</div></>],
          ['Qty', (r) => `${r.qty} ${r.uom}`], ['Customer', (r) => r.customer || '—'], ['Required parameters', (r) => r.parameters || '—'], ['Expected', (r) => r.expected_spec || '—'],
          ['Customer feedback', (r) => <Pill s={r.feedback_status} />], ['QC', (r) => <Pill s={r.qc_status} />],
          ['', (r) => <button className={btnPri} onClick={() => setOpen(r)}>{r.qc_status === 'FAILED' ? 'Reinspect' : 'Inspect'}</button>],
        ]} />
      ) : (
        <Table rows={data.done} empty="No inspections yet." cols={[
          ['Inspection', (r) => r.inspection_no], ['Date', (r) => day(r.inspection_date)], ['Request', (r) => r.request_no], ['Sample', (r) => r.sample_name],
          ['Attempt', (r) => r.attempt], ['Result', (r) => <Pill s={r.result} />], ['Readings', (r) => r.details], ['Remarks', (r) => r.remarks], ['Inspector', (r) => r.username],
          ['Photo', (r) => r.attachment ? <a className="text-indigo-700 underline" href={r.attachment} target="_blank" rel="noreferrer">Open</a> : '—'],
        ]} />
      )}
      {open && <Inspect line={open} onClose={() => setOpen(null)} onDone={() => { setOpen(null); load(); }} />}
    </div>
  );
}

function Inspect({ line, onClose, onDone }: { line: any; onClose: () => void; onDone: () => void }) {
  const [rows, setRows] = useState<Row[]>([blankRow()]);
  const [f, setF] = useState({ inspection_date: today(), inspection_type: 'Sample approval', remarks: '' });
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true);
    try {
      const attachment = file ? await upload('/samples/qc/files', file) : null;
      const r = await api.post(`/samples/qc/items/${line.item_id}`, { ...f, attachment, results: rowsBody(rows) });
      toast[r.data.result === 'PASS' ? 'success' : 'error'](`${r.data.inspection_no}: ${r.data.result === 'PASS' ? 'passed' : 'failed'}`);
      onDone();
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title={`QC · ${line.request_no} · ${line.sample_name}`} width="full">
      <p className="text-sm text-slate-600 mb-3">Required: {line.parameters || '—'} · Expected: {line.expected_spec || '—'}</p>
      <ParamRows rows={rows} setRows={setRows} />
      <div className="grid md:grid-cols-4 gap-3 mt-4">
        <L label="Inspection date"><input type="date" max={today()} className={inp} value={f.inspection_date} onChange={(e) => setF({ ...f, inspection_date: e.target.value })} /></L>
        <L label="Inspection type"><input className={inp} value={f.inspection_type} onChange={(e) => setF({ ...f, inspection_type: e.target.value })} /></L>
        <L label="QC photo / report"><input type="file" className={inp} onChange={(e) => setFile(e.target.files?.[0] || null)} /></L>
        <L label="QC remarks *"><input className={inp} value={f.remarks} onChange={(e) => setF({ ...f, remarks: e.target.value })} /></L>
      </div>
      <div className="flex justify-end gap-2 mt-4">
        <button className={btnSec} onClick={onClose}>Cancel</button>
        <button className={btnPri} disabled={busy || !rows.length || !rowsReady(rows) || f.remarks.trim().length < 3} onClick={save}>Save inspection</button>
      </div>
    </Modal>
  );
}
