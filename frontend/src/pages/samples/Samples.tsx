import { useEffect, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { toast } from 'react-hot-toast';
import api from '../../api/axios';
import Modal from '../../components/ui/Modal';
import { ItemPicker, Stat, Table, btn, btnPri, btnSec, err, inp, printDoc } from '../manufacturing/mfgShared';
import { PrForm } from './Requisitions';
import { Pill, printEvaluation } from './shared';

// Sample & Quality Management, stage 1: Sample Request (the form) and Sample Register (list, approval, dispatch, history).
const STATUS: Record<string, [string, string]> = {   // label, colour class
  DRAFT: ['Draft', 'st-none'], SUBMITTED: ['Submitted', 'st-info'], PENDING_APPROVAL: ['Pending approval', 'st-warn'], PREPARED: ['Sample prepared', 'st-info'],
  SENT: ['Sample sent', 'st-info'], FEEDBACK_PENDING: ['Feedback pending', 'st-warn'], FEEDBACK_RECEIVED: ['Feedback received', 'st-info'],
  QC_PENDING: ['QC pending', 'st-warn'], QC_APPROVED: ['QC approved', 'st-ok'], QC_REJECTED: ['QC rejected', 'st-bad'],
  MODIFICATION_REQUIRED: ['Modification required', 'st-warn'], APPROVED_FOR_PURCHASE: ['Approved for purchase', 'st-ok'],
  CONVERTED_TO_PR: ['Converted to PR', 'st-ok'], CLOSED: ['Closed', 'st-none'], CANCELLED: ['Cancelled', 'st-none'],
};
const Chip = ({ s }: { s: string }) => <span className={`st ${STATUS[s]?.[1] || 'st-none'}`}>{STATUS[s]?.[0] || s}</span>;
const today = () => new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
const day = (d?: string | null) => (d ? d.slice(0, 10).split('-').reverse().join('-') : '—');
const L = ({ label, children, className = '' }: { label: string; children: any; className?: string }) => (
  <label className={`block ${className}`}><span className="block text-xs font-semibold text-slate-600 mb-1">{label}</span>{children}</label>
);
type Lookups = { customers: any[]; suppliers: any[]; outlets: any[]; units: any[]; categories: string[]; departments: string[] };

export default function Samples({ create = false }: { create?: boolean }) {
  const [data, setData] = useState<{ rows: any[]; counts: Record<string, number> }>({ rows: [], counts: {} });
  const [f, setF] = useState({ status: '', search: '', date_from: '', date_to: '' });
  const [form, setForm] = useState<any>(create ? {} : null);   // {} = new, a request = edit
  const [open, setOpen] = useState<number | null>(null);
  const [params] = useSearchParams();   // global search opens a request directly
  useEffect(() => { if (params.get('open')) setOpen(Number(params.get('open'))); }, [params]);
  const load = () => api.get('/samples', { params: { ...f, date_from: f.date_from || undefined, date_to: f.date_to || undefined } })
    .then((r) => setData(r.data)).catch(err);
  useEffect(() => { load(); }, [f]); // eslint-disable-line react-hooks/exhaustive-deps
  const n = (s: string) => data.counts[s] || 0;
  const pick = (status: string) => () => setF({ ...f, status });
  return (
    <div className="p-4 w-full">
      <div className="flex flex-wrap items-start gap-3 mb-4">
        <div className="flex-1">
          <h1 className="text-xl font-bold text-slate-800 mb-1"><i className="fas fa-flask text-indigo-600 mr-2" />Sample Register</h1>
          <p className="text-xs text-slate-500">Request → approval → sample sent to customer → feedback due. Click a number to see items and full history.</p>
        </div>
        <button className={btnPri} onClick={() => setForm({})}><i className="fas fa-plus mr-1" />New Sample Request</button>
      </div>
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mb-4">
        <Stat label="Draft" value={n('DRAFT')} onClick={pick('DRAFT')} />
        <Stat label="Pending approval" value={n('PENDING_APPROVAL')} tone="amber" onClick={pick('PENDING_APPROVAL')} />
        <Stat label="Prepared, not sent" value={n('PREPARED')} tone="blue" onClick={pick('PREPARED')} />
        <Stat label="Feedback pending" value={n('FEEDBACK_PENDING')} tone="amber" onClick={pick('FEEDBACK_PENDING')} />
      </div>
      <div className="flex flex-wrap gap-2 mb-3">
        <select className={`${inp} !w-52`} value={f.status} onChange={(e) => setF({ ...f, status: e.target.value })}>
          <option value="">All statuses</option>{Object.entries(STATUS).map(([k, v]) => <option key={k} value={k}>{v[0]}</option>)}
        </select>
        <input className={`${inp} !w-72`} placeholder="Number / sample / customer / supplier" value={f.search} onChange={(e) => setF({ ...f, search: e.target.value })} />
        <input type="date" aria-label="From date" className={`${inp} !w-40`} value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" aria-label="To date" className={`${inp} !w-40`} value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
      </div>
      <Table rows={data.rows} empty="No sample requests yet." cols={[
        ['Request', (r) => <button className="font-mono text-indigo-700 hover:underline" onClick={() => setOpen(r.id)}>{r.request_no}</button>],
        ['Date', (r) => day(r.request_date)], ['Samples', (r) => r.samples], ['Customer', (r) => r.customer || '—'], ['Supplier', (r) => r.supplier || '—'],
        ['Department', (r) => r.department || '—'], ['Sent', (r) => day(r.dispatch_date)],
        ['Feedback due', (r) => r.overdue ? <span className="font-semibold text-[var(--st-bad)]">{day(r.feedback_due_date)} · overdue</span> : day(r.feedback_due_date)],
        ['Status', (r) => <Chip s={r.status} />],
      ]} />
      {form && <Form edit={form.id ? form : null} onClose={() => setForm(null)} onDone={(id) => { setForm(null); load(); setOpen(id); }} />}
      {open && !form && <Detail id={open} onClose={() => setOpen(null)} onChange={load} onEdit={(r) => { setOpen(null); setForm(r); }} />}
    </div>
  );
}

const blankItem = () => ({ sample_name: '', description: '', category: '', product_id: null as number | null, product: '', qty: '', uom: 'KG', cost: '', parameters: '', expected_spec: '', actual_spec: '' });

function Form({ edit, onClose, onDone }: { edit: any; onClose: () => void; onDone: (id: number) => void }) {
  const [look, setLook] = useState<Lookups>({ customers: [], suppliers: [], outlets: [], units: [], categories: [], departments: [] });
  const [h, setH] = useState<any>(() => ({
    request_date: edit?.request_date || today(), department: edit?.department || '', outlet_id: edit?.outlet_id || '', requested_by: edit?.requested_by || '',
    customer_id: edit?.customer_id || '', supplier_id: edit?.supplier_id || '', purpose: edit?.purpose || '', remarks: edit?.remarks || '', feedback_days: edit?.feedback_days || 2,
  }));
  const [items, setItems] = useState<any[]>(() => edit ? edit.items.map((i: any) => ({ ...blankItem(), ...Object.fromEntries(Object.entries(i).map(([k, v]) => [k, v ?? ''])), product_id: i.product_id })) : [blankItem()]);
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [custom, setCustom] = useState(![1, 2, 3, 5].includes(Number(h.feedback_days)));
  useEffect(() => {
    api.get('/samples/lookups').then((r) => { setLook(r.data); if (!edit) setH((o: any) => ({ ...o, feedback_days: r.data.default_feedback_days })); }).catch(err);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const set = (k: string, v: any) => setH((o: any) => ({ ...o, [k]: v }));
  const setItem = (n: number, patch: any) => setItems((a) => a.map((it, i) => (i === n ? { ...it, ...patch } : it)));
  const bad = h.purpose.trim().length < 3 || !(Number(h.feedback_days) >= 1) || items.some((i) => i.sample_name.trim().length < 2 || !(Number(i.qty) > 0) || !i.uom);

  const save = async (submit: boolean) => {
    setBusy(true);
    const body = {
      ...h, outlet_id: Number(h.outlet_id) || null, customer_id: Number(h.customer_id) || null, supplier_id: Number(h.supplier_id) || null,
      feedback_days: Number(h.feedback_days),
      items: items.map((i) => ({ sample_name: i.sample_name.trim(), description: i.description || null, category: i.category || null, product_id: i.product_id || null,
        qty: Number(i.qty), uom: i.uom, cost: i.cost === '' ? null : Number(i.cost), parameters: i.parameters || null, expected_spec: i.expected_spec || null, actual_spec: i.actual_spec || null })),
    };
    try {
      const { data } = edit ? await api.put(`/samples/${edit.id}`, body) : await api.post('/samples', body);
      // the request is saved from here on: a failed upload or submit is reported, never saved twice
      try {
        for (const file of files) {
          const fd = new FormData(); fd.append('file', file);
          await api.post(`/samples/${data.id}/files`, fd, { headers: { 'Content-Type': 'multipart/form-data' } });
        }
        if (submit) await api.post(`/samples/${data.id}/move`, { action: 'submit' });
        toast.success(`${data.request_no} ${submit ? 'submitted for approval' : 'saved'}`);
      } catch (e) { err(e); }
      onDone(data.id);
    } catch (e) { err(e); } finally { setBusy(false); }
  };

  const select = (label: string, k: string, rows: any[]) => (
    <L label={label}><select className={inp} value={h[k]} onChange={(e) => set(k, e.target.value)}><option value="">—</option>{rows.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}</select></L>
  );
  return (
    <Modal open onClose={onClose} title={edit ? `Edit ${edit.request_no}` : 'New Sample Request'} width="full">
      <datalist id="smp-departments">{look.departments.map((d) => <option key={d} value={d} />)}</datalist>
      <datalist id="smp-categories">{look.categories.map((d) => <option key={d} value={d} />)}</datalist>
      <datalist id="smp-units">{look.units.map((u) => <option key={u.code} value={u.code} />)}</datalist>
      <div className="grid md:grid-cols-4 gap-3">
        <L label="Request date"><input type="date" className={inp} value={h.request_date} onChange={(e) => set('request_date', e.target.value)} /></L>
        <L label="Department"><input list="smp-departments" className={inp} value={h.department} onChange={(e) => set('department', e.target.value)} /></L>
        {select('Requesting store', 'outlet_id', look.outlets)}
        <L label="Requested by"><input className={inp} value={h.requested_by} onChange={(e) => set('requested_by', e.target.value)} /></L>
        {select('Customer', 'customer_id', look.customers)}
        {select('Supplier', 'supplier_id', look.suppliers)}
        <L label="Feedback period">
          <div className="flex gap-2">
            <select className={inp} value={custom ? 'c' : h.feedback_days} onChange={(e) => { const c = e.target.value === 'c'; setCustom(c); if (!c) set('feedback_days', Number(e.target.value)); }}>
              {[1, 2, 3, 5].map((d) => <option key={d} value={d}>{d} day{d > 1 ? 's' : ''}</option>)}<option value="c">Custom</option>
            </select>
            {custom && <input type="number" min={1} max={365} aria-label="Custom days" className={`${inp} !w-24`} value={h.feedback_days} onChange={(e) => set('feedback_days', e.target.value)} />}
          </div>
        </L>
        <L label="Sample purpose *"><input className={inp} value={h.purpose} onChange={(e) => set('purpose', e.target.value)} placeholder="e.g. new flavour trial for customer" /></L>
      </div>

      <h4 className="font-semibold text-sm text-slate-800 mt-5 mb-2">Sample items</h4>
      {items.map((it, n) => (
        <div key={n} className="border border-slate-200 rounded-lg p-3 mb-3">
          <div className="grid md:grid-cols-6 gap-3">
            <L label="Sample name *" className="md:col-span-2"><input className={inp} value={it.sample_name} onChange={(e) => setItem(n, { sample_name: e.target.value })} /></L>
            <L label="Quantity *"><input type="number" min={0} step="any" className={inp} value={it.qty} onChange={(e) => setItem(n, { qty: e.target.value })} /></L>
            <L label="UOM *"><input list="smp-units" className={inp} value={it.uom} onChange={(e) => setItem(n, { uom: e.target.value.toUpperCase() })} /></L>
            <L label="Category"><input list="smp-categories" className={inp} value={it.category} onChange={(e) => setItem(n, { category: e.target.value })} /></L>
            <L label="Sample cost (optional)"><input type="number" min={0} step="any" className={inp} value={it.cost} onChange={(e) => setItem(n, { cost: e.target.value })} /></L>
            <div className="md:col-span-2">
              <span className="block text-xs font-semibold text-slate-600 mb-1">Item code (leave blank for a new product)</span>
              <ItemPicker value={it.product_id} label={it.product} onPick={(p: any) => setItem(n, { product_id: p?.id || null, product: p?.name || '', sample_name: it.sample_name || p?.name || '' })} />
            </div>
            <L label="Description" className="md:col-span-4"><input className={inp} value={it.description} onChange={(e) => setItem(n, { description: e.target.value })} /></L>
            <L label="Required quality parameters" className="md:col-span-2"><textarea rows={2} className={inp} value={it.parameters} onChange={(e) => setItem(n, { parameters: e.target.value })} placeholder="e.g. moisture, weight, colour" /></L>
            <L label="Expected specifications" className="md:col-span-2"><textarea rows={2} className={inp} value={it.expected_spec} onChange={(e) => setItem(n, { expected_spec: e.target.value })} /></L>
            <L label="Actual specifications" className="md:col-span-2"><textarea rows={2} className={inp} value={it.actual_spec} onChange={(e) => setItem(n, { actual_spec: e.target.value })} /></L>
          </div>
          {items.length > 1 && <button className="text-xs text-[var(--st-bad)] mt-2" onClick={() => setItems(items.filter((_, i) => i !== n))}>Remove item</button>}
        </div>
      ))}
      <button className={btnSec} onClick={() => setItems([...items, blankItem()])}><i className="fas fa-plus mr-1" />Add another sample</button>

      <div className="grid md:grid-cols-2 gap-3 mt-4">
        <L label="Remarks"><textarea rows={2} className={inp} value={h.remarks} onChange={(e) => set('remarks', e.target.value)} /></L>
        <L label="Sample images and attachments (image, PDF, Word, Excel · 10 MB each)">
          <input type="file" multiple accept=".png,.jpg,.jpeg,.webp,.pdf,.doc,.docx,.xls,.xlsx" className={inp} onChange={(e) => setFiles(Array.from(e.target.files || []))} />
        </L>
      </div>
      <div className="flex justify-end gap-2 mt-4">
        <button className={btnSec} onClick={onClose}>Cancel</button>
        <button className={btnSec} disabled={bad || busy} onClick={() => save(false)}>Save draft</button>
        <button className={btnPri} disabled={bad || busy} onClick={() => save(true)}>Submit for approval</button>
      </div>
    </Modal>
  );
}

function Detail({ id, onClose, onChange, onEdit }: { id: number; onClose: () => void; onChange: () => void; onEdit: (r: any) => void }) {
  const [r, setR] = useState<any>(null);
  const [note, setNote] = useState('');
  const [sent, setSent] = useState(today());
  const [pr, setPr] = useState<any>(null);
  const [busy, setBusy] = useState(false);
  const load = () => api.get(`/samples/${id}`).then((x) => setR(x.data)).catch((e) => { err(e); onClose(); });
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!r) return null;
  if (pr) return <PrForm initial={pr} onClose={() => setPr(null)} onDone={() => { setPr(null); load(); onChange(); }} />;
  const act = async (url: string, body: any) => {
    setBusy(true);
    try { await api.post(`/samples/${id}/${url}`, { remarks: note || null, ...body }); setNote(''); await load(); onChange(); toast.success('Saved'); }
    catch (e) { err(e); } finally { setBusy(false); }
  };
  const print = () => printDoc(`Sample Request ${r.request_no}`, [['Date', day(r.request_date)], ['Status', STATUS[r.status]?.[0]], ['Customer', r.customer || '—'],
    ['Supplier', r.supplier || '—'], ['Department', r.department || '—'], ['Purpose', r.purpose]],
    ['Sample', 'Qty', 'Parameters', 'Expected', 'Actual'], r.items.map((i: any) => [i.sample_name, `${i.qty} ${i.uom}`, i.parameters, i.expected_spec, i.actual_spec]),
    ['Requested by', 'Approved by', 'Received by']);
  const open = !['CLOSED', 'CANCELLED'].includes(r.status);
  const info: [string, any][] = [['Request date', day(r.request_date)], ['Department', r.department], ['Requesting store', r.outlet], ['Requested by', r.requested_by],
    ['Customer', r.customer], ['Supplier', r.supplier], ['Purpose', r.purpose], ['Remarks', r.remarks],
    ['Sent to customer', day(r.dispatch_date)], ['Feedback due', r.feedback_due_date ? day(r.feedback_due_date) : `${r.feedback_days} day(s) after dispatch`]];
  return (
    <Modal open onClose={onClose} title={`${r.request_no}`} width="full">
      <div className="flex items-center gap-2 mb-3"><Chip s={r.status} /><div className="flex-1" /><button className={btnSec} onClick={() => printEvaluation(id)}><i className="fas fa-file-pdf mr-1" />Evaluation form</button><button className={btnSec} onClick={print}><i className="fas fa-print mr-1" />Print</button></div>
      <dl className="grid md:grid-cols-4 gap-3 mb-4 text-sm">
        {info.map(([k, v]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium text-slate-800">{v || '—'}</dd></div>)}
      </dl>
      <Table rows={r.items} cols={[
        ['Sample', (i) => <>{i.sample_name}<div className="text-[11px] text-slate-500">{[i.item_code || i.product, i.category, i.description].filter(Boolean).join(' · ')}</div></>],
        ['Qty', (i) => `${i.qty} ${i.uom}`, 'text-right'], ['Cost', (i) => i.cost ?? '—', 'text-right'], ['Parameters', (i) => i.parameters || '—'],
        ['Expected', (i) => i.expected_spec || '—'], ['Actual', (i) => i.actual_spec || '—'],
        ['Customer', (i) => <Pill s={i.feedback_status} />], ['QC', (i) => <Pill s={i.qc_status} />],
      ]} />
      {r.files.length > 0 && <div className="flex flex-wrap gap-3 mt-3 text-sm">{r.files.map((x: any) => <a key={x.id} href={x.path} target="_blank" rel="noreferrer" className="text-indigo-700 hover:underline"><i className="fas fa-paperclip mr-1" />{x.filename}</a>)}</div>}

      {open && (
        <div className="border border-slate-200 rounded-lg p-3 mt-4">
          <div className="flex flex-wrap items-end gap-2">
            <L label="Remark (needed to send back, close or cancel)" className="flex-1 min-w-[240px]"><input className={inp} value={note} onChange={(e) => setNote(e.target.value)} /></L>
            {r.status === 'DRAFT' && <><button className={btnSec} onClick={() => onEdit(r)}>Edit</button><button className={btnPri} disabled={busy} onClick={() => act('move', { action: 'submit' })}>Submit for approval</button></>}
            {r.status === 'PENDING_APPROVAL' && <><button className={btnSec} disabled={busy || !note.trim()} onClick={() => act('approve', { send_back: true })}>Send back</button><button className={btnPri} disabled={busy} onClick={() => act('approve', {})}>Approve (sample prepared)</button></>}
            {r.status === 'PREPARED' && <><L label="Dispatch date"><input type="date" max={today()} className={inp} value={sent} onChange={(e) => setSent(e.target.value)} /></L><button className={btnPri} disabled={busy} onClick={() => act('move', { action: 'send', dispatch_date: sent })}>Mark sent to customer</button></>}
            {['MODIFICATION_REQUIRED', 'QC_REJECTED'].includes(r.status) && <><L label="Dispatch date"><input type="date" max={today()} className={inp} value={sent} onChange={(e) => setSent(e.target.value)} /></L><button className={btnPri} disabled={busy || note.trim().length < 3} onClick={() => act('resend', { dispatch_date: sent, changes: note })}>Send modified sample (write what changed)</button></>}
            {r.status === 'APPROVED_FOR_PURCHASE' && <button className={btnPri} onClick={() => api.get(`/requisitions/from-sample/${id}`).then((x) => setPr(x.data)).catch(err)}>Convert to Purchase Requisition</button>}
            {r.status === 'FEEDBACK_PENDING' && <button className={btnSec} disabled={busy || !note.trim()} onClick={() => act('move', { action: 'close' })}>Close request</button>}
            <button className={`${btn} text-[var(--st-bad)]`} disabled={busy || !note.trim()} onClick={() => act('cancel', {})}>Cancel request</button>
          </div>
        </div>
      )}

      <h4 className="font-semibold text-sm text-slate-800 mt-5 mb-2">Status history</h4>
      <Table rows={r.history} cols={[
        ['When', (x) => new Date(x.created_at + 'Z').toLocaleString('en-IN')], ['Status', (x) => <Chip s={x.status} />], ['By', (x) => x.username || '—'], ['Remark', (x) => x.remarks || ''],
      ]} />
    </Modal>
  );
}
