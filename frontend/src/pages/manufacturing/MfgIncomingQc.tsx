import { useEffect, useState } from 'react';
import { toast } from 'react-hot-toast';
import api from '../../api/axios';
import Modal from '../../components/ui/Modal';
import { Badge, Table, Tabs, btnPri, btnSec, err, fmt, inp } from './mfgShared';
import { ParamRows, autoResult, rowsBody, rowsReady, upload, type Row } from '../samples/shared';

// QA/QC department: every purchased line (GRN) waits here until QC accepts or rejects it.
// Accepted qty moves into the plant store, rejected qty into the Rejected store (returned to the supplier from there).
const TABS = ['Waiting for QC', 'QC done'];
const L = ({ label, children }: { label: string; children: any }) => (
  <label className="block"><span className="block text-xs font-semibold text-slate-600 mb-1">{label}</span>{children}</label>
);

/** PO QC Inspection; released=true opens on the lines already released to stores. */
export default function MfgIncomingQc({ released = false }: { released?: boolean }) {
  const [tab, setTab] = useState(TABS[released ? 1 : 0]);
  const [data, setData] = useState<{ rows: any[]; stores: any[] }>({ rows: [], stores: [] });
  const [q, setQ] = useState('');
  const [open, setOpen] = useState<any>(null);
  const load = () => api.get('/manufacturing/qc/incoming', { params: { status: tab === TABS[0] ? 'PENDING' : 'DONE' } }).then((r) => setData(r.data)).catch(err);
  useEffect(() => { load(); }, [tab]); // eslint-disable-line react-hooks/exhaustive-deps
  const s = q.trim().toLowerCase();
  const rows = s ? data.rows.filter((r) => [r.purchase_no, r.invoice_no, r.supplier, r.item, r.batch_no].some((v) => String(v || '').toLowerCase().includes(s))) : data.rows;
  const pending = tab === TABS[0];
  return (
    <div className="p-4 w-full">
      <h1 className="text-xl font-bold text-slate-800 mb-1"><i className="fas fa-vial text-indigo-600 mr-2" />{released ? 'Store Release' : 'PO QC Inspection — Purchased Material'}</h1>
      <p className="text-xs text-slate-500 mb-4">Goods received on a GRN sit in Quarantine until QC records the result: accepted quantity is released to the store, rejected quantity goes to the Rejected store for return to the supplier.</p>
      <Tabs tabs={TABS} value={tab} onChange={setTab} />
      <div className="flex gap-2 mb-3">
        <input className={`${inp} w-80`} placeholder="GRN / invoice / supplier / item / batch" value={q} onChange={(e) => setQ(e.target.value)} />
      </div>
      <Table rows={rows} empty={pending ? 'No purchased material is waiting for QC.' : 'No QC results yet.'} cols={[
        ['GRN', (r) => <>{r.purchase_no}<div className="text-[11px] text-slate-500">Inv {r.invoice_no} · {r.invoice_date}</div></>],
        ['Supplier', (r) => r.supplier || '—'],
        ['Item', (r) => <>{r.item}<div className="text-[11px] text-slate-500">{r.item_type}{r.po_type && r.po_type !== 'REGULAR' ? ` · ${r.po_type === 'PILOT' ? 'Pilot lot' : 'Sample'} ${r.po_no}` : ''}</div></>],
        ['Batch / expiry', (r) => <>{r.batch_no || '—'}<div className="text-[11px] text-slate-500">{r.expiry_date || ''}</div></>],
        ['Received', (r) => `${fmt(r.received)} ${r.unit}`, 'text-right'],
        ...(pending ? [] : [
          ['Accepted', (r: any) => fmt(r.accepted_qty), 'text-right'], ['Rejected', (r: any) => fmt(r.rejected_qty), 'text-right'],
          ['Inspection / COA', (r: any) => <>{r.inspection_reference}<div className="text-[11px] text-slate-500">{r.coa_attachment || ''}</div></>],
        ] as [string, (r: any) => any, string?][]),
        ['QC', (r) => pending ? <button className={btnPri} onClick={() => setOpen(r)}>Record QC</button> : <Badge s={r.qc_status} />],
      ]} />
      {open && <Decide line={open} stores={data.stores.filter((x) => (open.po_type === 'SAMPLE' || open.po_type === 'PILOT' ? x.kind === 'TRIAL' : x.kind !== 'TRIAL' && (!open.plant_id || x.plant_id === open.plant_id)))} onClose={() => setOpen(null)} onDone={() => { setOpen(null); load(); }} />}
    </div>
  );
}

function Decide({ line, stores, onClose, onDone }: { line: any; stores: any[]; onClose: () => void; onDone: () => void }) {
  // what is still waiting: part of a line can be decided now and the rest held
  const received = +(Number(line.received) - Number(line.accepted_qty || 0) - Number(line.rejected_qty || 0) - Number(line.sample_qty || 0)).toFixed(3);
  const guess = stores.find((s) => s.kind === (line.item_type === 'PM' ? 'PACKAGING' : 'RAW')) || stores[0];
  const [f, setF] = useState({ accepted_qty: String(received), rejected_qty: '0', to_store_id: guess ? String(guess.id) : '',
    sample_qty: '', inspection_no: '', supplier_lot_no: line.batch_no || '', coa_ref: '', remarks: '' });
  const [busy, setBusy] = useState(false);
  const [rows, setRows] = useState<Row[]>([]);
  const [t, setT] = useState({ actual: '', min: line.min_c ?? '', max: line.max_c ?? '' });
  const [photo, setPhoto] = useState<File | null>(null);
  const configured = line.min_c !== null || line.max_c !== null;
  const tempFail = t.actual !== '' && ((t.min !== '' && Number(t.actual) < Number(t.min)) || (t.max !== '' && Number(t.actual) > Number(t.max)));
  const failed = tempFail || rows.some((r) => (autoResult(r) || r.result) === 'FAIL');
  const set = (k: string, v: string) => setF((o) => {
    const n = { ...o, [k]: v };
    if (k === 'rejected_qty') n.accepted_qty = String(+(received - Number(v || 0) - Number(o.sample_qty || 0)).toFixed(3));
    return n;
  });
  const acc = Number(f.accepted_qty || 0), rej = Number(f.rejected_qty || 0), smp = Number(f.sample_qty || 0);
  const hold = +(received - acc - rej - smp).toFixed(3);
  const bad = acc < 0 || rej < 0 || smp < 0 || hold < 0 || acc + rej + smp <= 0 || f.remarks.trim().length < 3 || (acc > 0 && !f.to_store_id) || (configured && t.actual === '') || !rowsReady(rows);
  const save = async () => {
    setBusy(true);
    try {
      const attachment = photo ? await upload('/samples/qc/files', photo) : null;
      const r = await api.post(`/manufacturing/qc/incoming/${line.id}`, { ...f, accepted_qty: acc, rejected_qty: rej, sample_qty: smp, to_store_id: f.to_store_id ? Number(f.to_store_id) : null,
        temperature_c: t.actual === '' ? null : Number(t.actual), min_c: t.min === '' ? null : Number(t.min), max_c: t.max === '' ? null : Number(t.max),
        results: rowsBody(rows), attachment });
      toast.success(`${r.data.doc_no}: ${r.data.qc_status.toLowerCase()}`);
      onDone();
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title={`QC · ${line.purchase_no} · ${line.item}`} width="full">
      <div className="text-sm text-slate-600 mb-3">
        {line.supplier} · invoice {line.invoice_no} · batch {line.batch_no || '—'} · waiting for QC <b>{fmt(received)} {line.unit}</b>
      </div>
      <div className="grid grid-cols-2 gap-3">
        <L label={`Accepted (${line.unit})`}><input type="number" min={0} step="any" className={inp} value={f.accepted_qty} onChange={(e) => set('accepted_qty', e.target.value)} /></L>
        <L label={`Rejected (${line.unit})`}><input type="number" min={0} step="any" className={inp} value={f.rejected_qty} onChange={(e) => set('rejected_qty', e.target.value)} /></L>
        <L label={`Sample used in testing (${line.unit})`}><input type="number" min={0} step="any" className={inp} value={f.sample_qty} onChange={(e) => set('sample_qty', e.target.value)} /></L>
        <L label={`Stays on hold (${line.unit})`}><div className={`py-1.5 text-sm font-semibold ${hold < 0 ? 'text-[var(--st-bad)]' : ''}`}>{fmt(hold)}</div></L>
        <L label="Accepted material goes to">
          <select className={inp} value={f.to_store_id} onChange={(e) => set('to_store_id', e.target.value)} disabled={acc <= 0}>
            {stores.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </L>
        <L label="Inspection / sample no."><input className={inp} value={f.inspection_no} onChange={(e) => set('inspection_no', e.target.value)} placeholder="auto if blank" /></L>
        <L label="Supplier lot no."><input className={inp} value={f.supplier_lot_no} onChange={(e) => set('supplier_lot_no', e.target.value)} /></L>
        <L label="COA no. / reference"><input className={inp} value={f.coa_ref} onChange={(e) => set('coa_ref', e.target.value)} placeholder="supplier certificate of analysis" /></L>
        <div className="col-span-2">
          <L label="Test results / remarks (required)">
            <textarea rows={3} className={inp} value={f.remarks} onChange={(e) => set('remarks', e.target.value)} placeholder="e.g. moisture 11.2%, colour & odour OK, no foreign matter" />
          </L>
        </div>
      </div>
      <h4 className="font-semibold text-sm text-slate-800 mt-4 mb-2">Temperature check{line.temperature_category ? ` · ${line.temperature_category}` : ''}</h4>
      <div className="grid grid-cols-3 gap-3">
        <L label={`Actual °C${configured ? ' *' : ''}`}><input type="number" step="any" className={inp} value={t.actual} onChange={(e) => setT({ ...t, actual: e.target.value })} /></L>
        <L label="Required minimum °C"><input type="number" step="any" className={inp} value={t.min} disabled={configured} onChange={(e) => setT({ ...t, min: e.target.value })} /></L>
        <L label="Required maximum °C"><input type="number" step="any" className={inp} value={t.max} disabled={configured} onChange={(e) => setT({ ...t, max: e.target.value })} /></L>
      </div>
      <h4 className="font-semibold text-sm text-slate-800 mt-4 mb-2">Quality parameters (optional)</h4>
      <ParamRows rows={rows} setRows={setRows} />
      <div className="mt-3"><L label="Photograph / report"><input type="file" className={inp} onChange={(e) => setPhoto(e.target.files?.[0] || null)} /></L></div>
      {failed && acc > 0 && <p className="text-sm font-semibold text-[var(--st-bad)] mt-2">{tempFail ? 'Temperature is outside the required range.' : 'A quality check failed.'} Only a manager or administrator can still accept this material.</p>}
      {rej > 0 && <p className="text-xs text-[var(--st-bad)] mt-2">{fmt(rej)} {line.unit} goes to the Rejected Material store. Return it from Store → Rejected (Return to vendor).</p>}
      <div className="flex justify-end gap-2 mt-4">
        <button className={btnSec} onClick={onClose}>Cancel</button>
        <button className={btnPri} disabled={bad || busy} onClick={save}>{hold > 0 ? 'Save, hold the rest' : rej === 0 ? 'Accept' : acc === 0 ? 'Reject all' : 'Save partial'}</button>
      </div>
    </Modal>
  );
}
