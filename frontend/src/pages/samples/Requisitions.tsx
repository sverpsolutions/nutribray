import { useEffect, useState } from 'react';
import { usePlants } from '../purchases/poFlow';
import { toast } from 'react-hot-toast';
import { useNavigate } from 'react-router-dom';
import api from '../../api/axios';
import Modal from '../../components/ui/Modal';
import { ItemPicker, Table, btnPri, btnSec, err, fmt, inp, printDoc, useList } from '../manufacturing/mfgShared';
import { Head, L, Pill, day, today, upload, when } from './shared';

const blankLine = () => ({ smp_item_id: null as number | null, product_id: null as number | null, product: '', name: '', qty: '', uom: 'KG', rate: '', spec: '' });

/** Purchase Requisition list; with approval=true only the ones waiting for a decision. */
export default function Requisitions({ approval = false }: { approval?: boolean }) {
  const [data, setData] = useState<{ rows: any[]; ready_samples: any[] }>({ rows: [], ready_samples: [] });
  const [status, setStatus] = useState(approval ? 'PENDING' : '');
  const [form, setForm] = useState<any>(null);
  const [open, setOpen] = useState<number | null>(null);
  const load = () => api.get('/requisitions', { params: { status } }).then((r) => setData(r.data)).catch(err);
  useEffect(() => { load(); }, [status]); // eslint-disable-line react-hooks/exhaustive-deps
  const fromSample = (id: number) => api.get(`/requisitions/from-sample/${id}`).then((r) => setForm(r.data)).catch(err);
  return (
    <div className="p-4 w-full">
      <Head icon={approval ? 'fa-check-double' : 'fa-clipboard-list'} title={approval ? 'PR Approval' : 'Purchase Requisition'}
        sub={approval ? 'Department → Purchase Manager → Management (above the amount set in Settings). Open a requisition to approve or reject it.' : 'Raise from an approved sample or directly. After approval it becomes a purchase order.'}>
        {!approval && <button className={btnPri} onClick={() => setForm({ items: [blankLine()] })}><i className="fas fa-plus mr-1" />New Requisition</button>}
      </Head>
      {!approval && data.ready_samples.length > 0 && (
        <div className="mb-4">
          <h4 className="font-semibold text-sm text-slate-800 mb-2">Approved samples ready for requisition</h4>
          <Table rows={data.ready_samples} cols={[
            ['Sample request', (r) => r.request_no], ['Samples', (r) => r.samples], ['Customer', (r) => r.customer || '—'], ['Supplier', (r) => r.supplier || '—'],
            ['', (r) => <button className={btnPri} onClick={() => fromSample(r.id)}>Convert to Purchase Requisition</button>],
          ]} />
        </div>
      )}
      {!approval && <select className={`${inp} !w-52 mb-3`} aria-label="Status" value={status} onChange={(e) => setStatus(e.target.value)}>
        <option value="">All statuses</option>{['DRAFT', 'PENDING', 'APPROVED', 'REJECTED', 'CONVERTED'].map((s) => <option key={s} value={s}>{s}</option>)}
      </select>}
      <Table rows={data.rows} empty={approval ? 'Nothing is waiting for approval.' : 'No requisitions yet.'} cols={[
        ['PR', (r) => <button className="font-mono text-indigo-700 hover:underline" onClick={() => setOpen(r.id)}>{r.pr_no}</button>],
        ['Date', (r) => day(r.pr_date)], ['Items', (r) => r.items], ['Supplier', (r) => r.supplier || '—'], ['Sample', (r) => r.request_no || '—'],
        ['Amount', (r) => fmt(r.total), 'text-right'], ['Priority', (r) => r.priority], ['Required by', (r) => day(r.required_date)],
        ['Status', (r) => <><Pill s={r.status} />{r.waiting_for && <div className="text-[11px] text-slate-500">with {r.waiting_for}</div>}</>], ['PO', (r) => r.po_no || '—'],
      ]} />
      {form && <PrForm initial={form} onClose={() => setForm(null)} onDone={(id) => { setForm(null); load(); setOpen(id); }} />}
      {open && !form && <PrDetail id={open} onClose={() => setOpen(null)} onChange={load} onEdit={(r) => { setOpen(null); setForm(r); }} />}
    </div>
  );
}

export function PrForm({ initial, onClose, onDone }: { initial: any; onClose: () => void; onDone: (id: number) => void }) {
  const [look, setLook] = useState<any>({ suppliers: [], outlets: [], units: [], departments: [] });
  const [h, setH] = useState<any>({
    pr_date: initial.pr_date || today(), department: initial.department || '', outlet_id: initial.outlet_id || '', supplier_id: initial.supplier_id || '',
    priority: initial.priority || 'NORMAL', store_id: initial.store_id || '', required_date: initial.required_date || '', remarks: initial.remarks || '',
  });
  const [items, setItems] = useState<any[]>(initial.items.map((i: any) => ({ ...blankLine(), ...i, spec: i.spec || '', product: i.product || '', rate: i.rate || '' })));
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [deptStores] = useList<any>('/manufacturing/stores', { for_pick: true });
  useEffect(() => { api.get('/samples/lookups').then((r) => setLook(r.data)).catch(err); }, []);
  const set = (k: string, v: any) => setH({ ...h, [k]: v });
  const setItem = (n: number, patch: any) => setItems((a) => a.map((it, i) => (i === n ? { ...it, ...patch } : it)));
  const total = items.reduce((s, i) => s + Number(i.qty || 0) * Number(i.rate || 0), 0);
  const bad = items.some((i) => i.name.trim().length < 2 || !(Number(i.qty) > 0) || !i.uom);
  const save = async (submit: boolean) => {
    setBusy(true);
    try {
      const attachment = file ? await upload('/requisitions/files', file) : initial.attachment || null;
      const body = {
        ...h, outlet_id: Number(h.outlet_id) || null, supplier_id: Number(h.supplier_id) || null, store_id: Number(h.store_id) || null, required_date: h.required_date || null,
        customer_id: initial.customer_id || null, smp_request_id: initial.smp_request_id || null, attachment,
        items: items.map((i) => ({ smp_item_id: i.smp_item_id, product_id: i.product_id, name: i.name.trim(), qty: Number(i.qty), uom: i.uom, rate: Number(i.rate || 0), spec: i.spec || null })),
      };
      const { data } = initial.id ? await api.put(`/requisitions/${initial.id}`, body) : await api.post('/requisitions', body);
      try {
        if (submit) await api.post(`/requisitions/${data.id}/submit`);
        toast.success(`${data.pr_no} ${submit ? 'submitted for approval' : 'saved'}`);
      } catch (e) { err(e); }
      onDone(data.id);
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  return (
    <Modal open onClose={onClose} title={initial.id ? `Edit ${initial.pr_no}` : `New Purchase Requisition${initial.request_no ? ` · from ${initial.request_no}` : ''}`} width="full">
      <datalist id="pr-departments">{look.departments.map((d: string) => <option key={d} value={d} />)}</datalist>
      <datalist id="pr-units">{look.units.map((u: any) => <option key={u.code} value={u.code} />)}</datalist>
      {initial.id && initial.status !== 'DRAFT' && <p className="text-sm text-[var(--st-warn)] mb-2">Saving a change sends this requisition for approval again.</p>}
      <div className="grid md:grid-cols-4 gap-3">
        <L label="PR date"><input type="date" className={inp} value={h.pr_date} onChange={(e) => set('pr_date', e.target.value)} /></L>
        <L label="Required delivery date"><input type="date" className={inp} value={h.required_date} onChange={(e) => set('required_date', e.target.value)} /></L>
        <L label="Suggested supplier (needed to buy)"><select className={inp} value={h.supplier_id} onChange={(e) => set('supplier_id', e.target.value)}><option value="">—</option>{look.suppliers.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></L>
        <L label="Priority"><select className={inp} value={h.priority} onChange={(e) => set('priority', e.target.value)}>{['LOW', 'NORMAL', 'HIGH', 'URGENT'].map((p) => <option key={p}>{p}</option>)}</select></L>
        <L label="Department"><input list="pr-departments" className={inp} value={h.department} onChange={(e) => set('department', e.target.value)} /></L>
        <L label="Indent for department store"><select className={inp} value={h.store_id} onChange={(e) => set('store_id', e.target.value)}><option value="">— (purchase only)</option>{deptStores.filter((s) => s.kind !== 'IN_TRANSIT').map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></L>
        <L label="Requesting store"><select className={inp} value={h.outlet_id} onChange={(e) => set('outlet_id', e.target.value)}><option value="">—</option>{look.outlets.map((s: any) => <option key={s.id} value={s.id}>{s.name}</option>)}</select></L>
        <L label="Remarks"><input className={inp} value={h.remarks} onChange={(e) => set('remarks', e.target.value)} /></L>
        <L label="Supporting document"><input type="file" className={inp} onChange={(e) => setFile(e.target.files?.[0] || null)} /></L>
      </div>
      <h4 className="font-semibold text-sm text-slate-800 mt-5 mb-2">Items</h4>
      {items.map((it, n) => (
        <div key={n} className="border border-slate-200 rounded-lg p-3 mb-3 grid md:grid-cols-6 gap-3">
          <L label="Name *" className="md:col-span-2"><input className={inp} value={it.name} onChange={(e) => setItem(n, { name: e.target.value })} /></L>
          <div className="md:col-span-2"><span className="block text-xs font-semibold text-slate-600 mb-1">Item from Item Master (needed for the PO)</span>
            <ItemPicker value={it.product_id} label={it.product} onPick={(p: any) => setItem(n, { product_id: p?.id || null, product: p?.name || '', name: it.name || p?.name || '' })} /></div>
          <L label="Required qty *"><input type="number" min={0} step="any" className={inp} value={it.qty} onChange={(e) => setItem(n, { qty: e.target.value })} /></L>
          <L label="UOM *"><input list="pr-units" className={inp} value={it.uom} onChange={(e) => setItem(n, { uom: e.target.value.toUpperCase() })} /></L>
          <L label="Estimated rate"><input type="number" min={0} step="any" className={inp} value={it.rate} onChange={(e) => setItem(n, { rate: e.target.value })} /></L>
          <L label="Estimated amount"><div className="py-1.5 text-sm font-semibold">{fmt(Number(it.qty || 0) * Number(it.rate || 0))}</div></L>
          <L label="Specification" className="md:col-span-4"><textarea rows={3} className={inp} value={it.spec} onChange={(e) => setItem(n, { spec: e.target.value })} /></L>
          {items.length > 1 && <button className="text-xs text-[var(--st-bad)] text-left" onClick={() => setItems(items.filter((_, i) => i !== n))}>Remove item</button>}
        </div>
      ))}
      <div className="flex flex-wrap items-center gap-2">
        <button className={btnSec} onClick={() => setItems([...items, blankLine()])}><i className="fas fa-plus mr-1" />Add item</button>
        <div className="flex-1" /><span className="text-sm">Estimated total <b>{fmt(total)}</b></span>
        <button className={btnSec} onClick={onClose}>Cancel</button>
        <button className={btnSec} disabled={bad || busy} onClick={() => save(false)}>Save draft</button>
        <button className={btnPri} disabled={bad || busy || !(h.supplier_id || h.store_id)} onClick={() => save(true)}>Submit for approval</button>
      </div>
    </Modal>
  );
}

function PrDetail({ id, onClose, onChange, onEdit }: { id: number; onClose: () => void; onChange: () => void; onEdit: (r: any) => void }) {
  const [r, setR] = useState<any>(null);
  const [note, setNote] = useState('');
  const [plant, setPlant] = useState('');
  const [plants] = usePlants();
  const [busy, setBusy] = useState(false);
  const [supplier, setSupplier] = useState('');
  const [order, setOrder] = useState<Record<number, string>>({});      // blank = everything pending
  const [suppliers, setSuppliers] = useState<any[]>([]);
  useEffect(() => { api.get('/samples/lookups').then((x) => setSuppliers(x.data.suppliers)).catch(err); }, []);
  const navigate = useNavigate();
  const load = () => api.get(`/requisitions/${id}`).then((x) => setR(x.data)).catch((e) => { err(e); onClose(); });
  useEffect(() => { load(); }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (!r) return null;
  const run = async (p: Promise<any>, ok: (d: any) => string) => {
    setBusy(true);
    try { const x = await p; toast.success(ok(x.data)); setNote(''); await load(); onChange(); } catch (e) { err(e); } finally { setBusy(false); }
  };
  const print = () => printDoc(`Purchase Requisition ${r.pr_no}`, [['Date', day(r.pr_date)], ['Supplier', r.supplier || '—'], ['Priority', r.priority], ['Required by', day(r.required_date)],
    ['Sample request', r.request_no || '—'], ['Estimated total', fmt(r.total)]], ['Item', 'Qty', 'Rate', 'Amount', 'Specification'],
    r.items.map((i: any) => [i.name, `${i.qty} ${i.uom}`, fmt(i.rate), fmt(i.amount), i.spec]), ['Requested by', 'Purchase Manager', 'Management']);
  const info: [string, any][] = [['PR date', day(r.pr_date)], ['Supplier', r.supplier], ['Priority', r.priority], ['Required by', day(r.required_date)],
    ['Department', r.department], ['Sample request', r.request_no], ['Customer', r.customer], ['Estimated total', fmt(r.total)], ['Approval steps', r.levels.join(' → ')], ['Remarks', r.remarks]];
  return (
    <Modal open onClose={onClose} title={r.pr_no} width="full">
      <div className="flex items-center gap-2 mb-3"><Pill s={r.status} />{r.po_no && <span className="text-sm">PO <b>{r.po_no}</b></span>}<div className="flex-1" />
        {r.attachment && <a className="text-sm text-indigo-700 underline" href={r.attachment} target="_blank" rel="noreferrer">Supporting document</a>}
        <button className={btnSec} onClick={print}><i className="fas fa-print mr-1" />Print</button></div>
      <dl className="grid md:grid-cols-5 gap-3 mb-4 text-sm">{info.map(([k, v]) => <div key={k}><dt className="text-xs text-slate-500">{k}</dt><dd className="font-medium text-slate-800">{v || '—'}</dd></div>)}</dl>
      <Table rows={r.items} cols={[
        ['Item', (i) => <>{i.name}<div className="text-[11px] text-slate-500">{i.product || 'not linked to Item Master'}</div></>], ['Qty', (i) => `${i.qty} ${i.uom}`, 'text-right'],
        ['Rate', (i) => fmt(i.rate), 'text-right'], ['Amount', (i) => fmt(i.amount), 'text-right'],
        ['In stock', (i) => i.available == null ? '—' : fmt(i.available), 'text-right'], ['Issued', (i) => fmt(i.issued_qty), 'text-right'], ['On PO', (i) => fmt(i.ordered_qty), 'text-right'],
        ['Order now', (i) => ['APPROVED', 'CONVERTED'].includes(r.status) && i.pending > 0
          ? <input type="number" min={0} max={i.pending} step="any" className={`${inp} !w-24`} placeholder={String(i.pending)} value={order[i.id] ?? ''} onChange={(e) => setOrder({ ...order, [i.id]: e.target.value })} /> : '—', 'text-right'],
        ['Approved specification', (i) => <div className="whitespace-pre-line">{i.spec || '—'}{i.spec_revision ? <div className="text-[11px] text-slate-500">sample revision {i.spec_revision}</div> : null}</div>],
      ]} />
      <div className="border border-slate-200 rounded-lg p-3 mt-4 flex flex-wrap items-end gap-2">
        <L label="Remark (needed to reject)" className="flex-1 min-w-[240px]"><input className={inp} value={note} onChange={(e) => setNote(e.target.value)} /></L>
        {r.status !== 'CONVERTED' && <button className={btnSec} onClick={() => onEdit(r)}>Edit</button>}
        {r.status === 'DRAFT' && <button className={btnPri} disabled={busy} onClick={() => run(api.post(`/requisitions/${id}/submit`), () => 'Submitted')}>Submit for approval</button>}
        {r.can_approve && <>
          <button className={btnSec} disabled={busy || !note.trim()} onClick={() => run(api.post(`/requisitions/${id}/approve`, { approve: false, remarks: note }), () => 'Rejected')}>Reject</button>
          <button className={btnPri} disabled={busy} onClick={() => run(api.post(`/requisitions/${id}/approve`, { approve: true, remarks: note || null }), (d) => d.status === 'APPROVED' ? 'Fully approved' : 'Approved, moved to next level')}>Approve</button>
        </>}
        {['APPROVED', 'CONVERTED'].includes(r.status) && r.items.some((i: any) => i.pending > 0) && <>
          <select className={`${inp} !w-52`} aria-label="Supplier" value={supplier} onChange={(e) => setSupplier(e.target.value)}><option value="">{r.supplier || 'Supplier…'}</option>{suppliers.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</select>
          <select className={`${inp} !w-44`} value={plant} onChange={(e) => setPlant(e.target.value)}><option value="">Delivery plant…</option>{plants.filter((p) => p.is_active).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}</select>
          <button className={btnPri} disabled={busy || !plant} onClick={() => run(api.post(`/purchases/po/from-pr/${id}`, { plant_id: Number(plant), supplier_id: Number(supplier) || null,
              lines: r.items.filter((i: any) => i.pending > 0).map((i: any) => ({ pr_item_id: i.id, qty: order[i.id] === undefined || order[i.id] === '' ? i.pending : Number(order[i.id]) })).filter((l: any) => l.qty > 0) }), (d) => `${d.po_no} created, waiting for PO approval`)}>Create Purchase Order</button>
        </>}
        {r.po_id && <button className={btnSec} onClick={() => navigate(`/purchases/po/${r.po_id}`)}>Open PO</button>}
      </div>
      <h4 className="font-semibold text-sm text-slate-800 mt-5 mb-2">History</h4>
      <Table rows={r.approvals} cols={[['When', (a) => when(a.created_at)], ['Step', (a) => a.level_name], ['Action', (a) => a.decision], ['By', (a) => a.username || '—'], ['Remark', (a) => a.remarks || '']]} />
    </Modal>
  );
}

export function PoTracking() {
  const [rows, setRows] = useState<any[]>([]);
  const navigate = useNavigate();
  useEffect(() => { api.get('/requisitions/po-tracking').then((r) => setRows(r.data)).catch(err); }, []);
  return (
    <div className="p-4 w-full">
      <Head icon="fa-route" title="Purchase Order Tracking" sub="Sample request → requisition → purchase order → goods received and QC." />
      <Table rows={rows} empty="No requisitions yet." cols={[
        ['Sample', (r) => r.request_no || '—'], ['Requisition', (r) => r.pr_no], ['PR status', (r) => <Pill s={r.pr_status} />], ['Supplier', (r) => r.supplier || '—'],
        ['PO', (r) => r.po_id ? <button className="font-mono text-indigo-700 hover:underline" onClick={() => navigate(`/purchases/po/${r.po_id}`)}>{r.po_no}</button> : '—'],
        ['PO approval', (r) => r.po_approval?.replace(/_/g, ' ') || '—'], ['Ordered', (r) => r.po_id ? fmt(r.ordered) : '—', 'text-right'], ['Received', (r) => r.po_id ? fmt(r.received) : '—', 'text-right'],
        ['GRN', (r) => r.grns || '—'],
      ]} />
    </div>
  );
}
