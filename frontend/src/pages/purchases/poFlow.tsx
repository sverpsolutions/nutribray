// Delivery plants, three-level PO approval, vendor sharing, sample / pilot lots (API: backend/app/routers/po_flow.py)
import { useCallback, useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { toast } from 'react-hot-toast';
import api from '../../api/axios';
import { useMyAccess } from '../../hooks/useMyAccess';
import { Badge, Table, Tabs, btnPri, btnSec, err, inp } from '../manufacturing/mfgShared';

export interface Plant { id: number; name: string; address: string; gstin: string; is_active: boolean }
export const usePlants = () => {
  const [plants, set] = useState<Plant[]>([]);
  const load = useCallback(() => { api.get('/plants').then((r) => set(r.data)).catch(() => {}); }, []);
  useEffect(load, [load]);
  return [plants, load] as const;
};

export const PO_TYPES: [string, string][] = [['REGULAR', 'Regular Purchase'], ['SAMPLE', 'Sample Purchase'], ['PILOT', 'Pilot Lot / Trial Purchase']];
export const TRIAL_RESULTS: [string, string][] = [['PENDING', 'Pending'], ['UNDER_TRIAL', 'Under Trial'], ['PASSED', 'Passed'], ['FAILED', 'Failed'], ['RETRIAL', 'Re-trial Required'], ['APPROVED_REGULAR', 'Approved for Regular Purchase']];
const label = (list: [string, string][], v: string) => list.find((x) => x[0] === v)?.[1] || v;
const dt = (s?: string) => (s ? new Date(s).toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '');
const day = (s?: string) => (s ? new Date(s).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—');
const card = 'bg-white border border-slate-200 rounded-xl p-4 space-y-3';
const h3 = 'font-bold text-sm text-slate-800';

/** PO screen panel: plant, approval steps and buttons, vendor sharing, sample / pilot details, history. */
export function PoFlowPanel({ poId, onChange }: { poId: number; onChange: () => void }) {
  const [f, setF] = useState<any>(null);
  const [remarks, setRemarks] = useState('');
  const [busy, setBusy] = useState(false);
  const [share, setShare] = useState<any>(null);
  const load = useCallback(() => { api.get(`/purchases/po/${poId}/flow`).then((r) => setF(r.data)).catch(() => {}); }, [poId]);
  useEffect(load, [load]);
  if (!f) return null;

  const run = (req: Promise<any>, ok: string) => {
    setBusy(true);
    req.then(() => { toast.success(ok); setRemarks(''); setShare(null); load(); onChange(); }).catch(err).finally(() => setBusy(false));
  };
  const decide = (status: string, ok: string) => run(api.post(`/purchases/po/${poId}/approve`, { status, remarks: remarks || null }), ok);
  const prepareShare = () => api.post(`/purchases/po/${poId}/share`).then((r) => { setShare(r.data); load(); }).catch(err);
  const link = share ? `${window.location.origin}/po/guest/${share.token}` : '';
  const levelName = f.levels.find((l: any) => l.level === f.level)?.name;

  return (
    <div className="space-y-3 print:hidden">
      <div className={card}>
        <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm">
          <span><b>Delivery plant:</b> {f.plant_name || 'not chosen'}</span>
          <span><b>Company GSTIN:</b> {f.company_gstin || '—'}</span>
          <span><b>Type:</b> {label(PO_TYPES, f.po_type)}</span>
          {f.revision_no > 0 && <span><b>Revision:</b> {f.revision_no}</span>}
        </div>
        {f.plant_address && <p className="text-sm text-slate-600">{f.plant_address}</p>}

        <ol className="flex flex-wrap items-center gap-2 text-xs font-semibold">
          {f.levels.map((l: any) => {
            const done = f.approval_status === 'approved' || (f.level !== null && l.level < f.level);
            return <li key={l.level} className={`st ${done ? 'st-ok' : l.level === f.level ? 'st-warn' : 'st-none'}`}>{l.name}{done ? ' ✓' : l.level === f.level ? ' · waiting' : ''}</li>;
          })}
          <li className={`st ${f.approval_status === 'approved' ? 'st-ok' : ['rejected', 'returned', 'cancelled'].includes(f.approval_status) ? 'st-bad' : 'st-none'}`}>
            {f.approval_status.replace('_', ' ').replace(/^./, (c: string) => c.toUpperCase())}
          </li>
        </ol>

        {(f.can_approve || f.can_revise) && (
          <input className={inp} value={remarks} onChange={(e) => setRemarks(e.target.value)}
            placeholder={f.can_approve ? 'Comments (required to return or reject)' : 'Reason for revising this approved PO'} />
        )}
        <div className="flex flex-wrap gap-2">
          {f.can_submit && <button className={btnPri} disabled={busy} onClick={() => run(api.post(`/purchases/po/${poId}/submit`), 'Submitted for approval')}>Submit for approval</button>}
          {f.can_approve && <>
            <button className={btnPri} disabled={busy} onClick={() => decide('approved', `Approved (${levelName})`)}>Approve as {levelName}</button>
            <button className={btnSec} disabled={busy || !remarks.trim()} onClick={() => decide('returned', 'Returned for correction')}>Return for correction</button>
            <button className={btnSec} disabled={busy || !remarks.trim()} onClick={() => decide('rejected', 'Rejected')}>Reject</button>
          </>}
          {f.can_revise && <button className={btnSec} disabled={busy || remarks.trim().length < 3}
            onClick={() => confirm('Revise this approved PO? It must pass all approvals again and the vendor link stops working.') && run(api.post(`/purchases/po/${poId}/revise`, { reason: remarks }), 'Reopened as a new revision. Edit and submit it again.')}>Revise PO</button>}
        </div>
      </div>

      {f.can_share && (
        <div className={card}>
          <h3 className={h3}>Share on WhatsApp</h3>
          <div className="flex flex-wrap gap-2">
            <button className={btnPri} onClick={prepareShare}><i className="fab fa-whatsapp mr-1" />Share on WhatsApp</button>
            {f.link_active && <button className={btnSec} onClick={() => run(api.post(`/purchases/po/${poId}/share/revoke`), 'Vendor link withdrawn')}>Withdraw vendor link</button>}
          </div>
          {share && <>
            <pre className="whitespace-pre-wrap text-xs bg-slate-50 border border-slate-200 rounded p-2 font-sans">{share.message}{'\n'}View PO: {link}</pre>
            <div className="flex flex-wrap gap-2 items-center">
              <a className={btnPri} target="_blank" rel="noreferrer" href={`https://wa.me/${share.number}?text=${encodeURIComponent(`${share.message}\nView PO: ${link}`)}`}>Open WhatsApp</a>
              <button className={btnSec} onClick={() => navigator.clipboard.writeText(link).then(() => toast.success('Link copied'))}>Copy link</button>
              <span className="text-xs text-slate-500">{share.number ? `To +${share.number}. ` : 'No vendor number saved; pick the contact in WhatsApp. '}Link works for {share.expires_days} days. Delivery is not confirmed by WhatsApp.</span>
            </div>
          </>}
        </div>
      )}

      {f.trial && <TrialCard poId={poId} f={f} reload={load} />}

      <div className={card}>
        <h3 className={h3}>Approval history</h3>
        <Table rows={f.history} empty="Not submitted yet." cols={[['When', (h) => dt(h.created_at)], ['Rev', (h) => h.revision_no], ['Level', (h) => h.level_name || '—'],
          ['Action', (h) => <Badge s={h.action} />], ['By', (h) => h.user_name || '—'], ['Comments', (h) => h.remarks || '']]} />
        {f.comms.length > 0 && <>
          <h3 className={h3}>Vendor communication</h3>
          <Table rows={f.comms} cols={[['When', (c) => dt(c.created_at)], ['Channel', (c) => c.channel], ['To', (c) => c.to_addr || '—'], ['What', (c) => c.action], ['By', (c) => c.user_name || '—']]} />
        </>}
      </div>
    </div>
  );
}

/** Sample / pilot lot: details, lot stock, consumption, QC release and result. */
function TrialCard({ poId, f, reload }: { poId: number; f: any; reload: () => void }) {
  const t = f.trial;
  const [result, setResult] = useState(t.result);
  const [feedback, setFeedback] = useState(t.feedback || '');
  const [qty, setQty] = useState('');
  const [note, setNote] = useState('');
  const [store, setStore] = useState('');
  const [stores, setStores] = useState<any[]>([]);
  const [row, setRow] = useState(0);
  useEffect(() => { if (f.can_evaluate) api.get('/manufacturing/qc/incoming').then((r) => setStores(r.data.stores.filter((s: any) => s.kind !== 'TRIAL' && !/pilot/i.test(s.name)))).catch(() => {}); }, [f.can_evaluate]);
  const s = f.trial_stock[Math.min(row, f.trial_stock.length - 1)];
  const move = (kind: 'consume' | 'release') => api.post(`/po-trials/${poId}/${kind}`, { product_id: s.product_id, batch_no: s.batch_no, brand_id: s.brand_id, qty: Number(qty), remarks: note, to_store_id: Number(store) || null })
    .then(() => { toast.success(kind === 'consume' ? 'Trial consumption recorded' : 'Released to regular stock'); setQty(''); setNote(''); reload(); }).catch(err);
  const facts: [string, any][] = [['Reference', t.ref_no], ['Sample request', t.request_no], ['Name', t.title], ['Purpose', t.purpose], ['Requested by', t.requested_by],
    ['Trial parameters', t.parameters], ['QC requirements', t.qc_requirements], ['Expected feedback', t.feedback_due_date && day(t.feedback_due_date)],
    ['Free / paid', t.ref_no && (t.is_paid ? 'Paid' : 'Free')], ['Sample cost', t.sample_cost], ['Remarks', t.remarks]];
  return (
    <div className={card}>
      <h3 className={h3}>{f.po_type === 'PILOT' ? 'Pilot lot / trial' : f.po_type === 'SAMPLE' ? 'Sample' : 'Approved sample referenced'}</h3>
      <dl className="grid sm:grid-cols-2 gap-x-6 gap-y-1 text-sm">
        {facts.filter((x) => x[1]).map(([k, v]) => <div key={k} className="flex gap-2"><dt className="text-slate-500 shrink-0">{k}:</dt><dd className="whitespace-pre-wrap">{v}</dd></div>)}
      </dl>
      {t.ref_no && <>
        <p className="text-sm"><b>Result:</b> {label(TRIAL_RESULTS, t.result)}{t.feedback ? ` — ${t.feedback}` : ''}{t.feedback_date ? ` (${day(t.feedback_date)})` : ''}</p>
        {f.can_evaluate && (
          <div className="flex flex-wrap gap-2 items-center">
            <select className={`${inp} !w-56`} value={result} onChange={(e) => setResult(e.target.value)}>{TRIAL_RESULTS.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select>
            <input className={`${inp} !w-80`} placeholder="Evaluation feedback" value={feedback} onChange={(e) => setFeedback(e.target.value)} />
            <button className={btnPri} onClick={() => api.post(`/po-trials/${poId}/result`, { result, feedback: feedback || null }).then(() => { toast.success('Result saved'); reload(); }).catch(err)}>Save result</button>
          </div>
        )}
        <h4 className="font-semibold text-xs text-slate-600">Lot stock (kept apart from regular stock)</h4>
        <Table rows={f.trial_stock} empty="Nothing in the sample / pilot store. Stock appears after GRN and incoming QC." cols={[['Item', (x) => x.item], ['Batch / lot', (x) => x.batch_no], ['Qty', (x) => `${Number(x.qty)} ${x.unit}`]]} />
        {f.can_evaluate && s && (
          <div className="flex flex-wrap gap-2 items-center">
            {f.trial_stock.length > 1 && <select className={`${inp} !w-64`} value={row} onChange={(e) => setRow(Number(e.target.value))}>{f.trial_stock.map((x: any, i: number) => <option key={i} value={i}>{x.item} · {x.batch_no}</option>)}</select>}
            <input type="number" min="0" className={`${inp} !w-28`} placeholder={`Qty ${s.unit}`} value={qty} onChange={(e) => setQty(e.target.value)} />
            <input className={`${inp} !w-64`} placeholder="Remarks (required)" value={note} onChange={(e) => setNote(e.target.value)} />
            <button className={btnSec} disabled={!Number(qty) || note.trim().length < 3} onClick={() => move('consume')}>Record trial use</button>
            <select className={`${inp} !w-48`} value={store} onChange={(e) => setStore(e.target.value)}><option value="">Release to store…</option>{stores.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select>
            <button className={btnSec} disabled={!Number(qty) || !store || note.trim().length < 3} onClick={() => move('release')}>Release to regular stock</button>
          </div>
        )}
        {f.consumed.length > 0 && <Table rows={f.consumed} cols={[['When', (c) => dt(c.created_at)], ['What', (c) => (c.txn_type === 'TRIAL_RELEASE' ? 'Released' : 'Used in trial')], ['Item', (c) => c.item], ['Batch', (c) => c.batch_no], ['Qty', (c) => Number(c.qty)], ['Remarks', (c) => c.remarks]]} />}
      </>}
    </div>
  );
}

/** Pending approvals per level, my decisions, and the sample / pilot-lot register with overdue feedback. */
export function PoApprovals() {
  const navigate = useNavigate();
  const [d, setD] = useState<any>(null);
  const [trials, setTrials] = useState<any[]>([]);
  const [tab, setTab] = useState('');
  useEffect(() => {
    api.get('/purchases/po-approvals').then((r) => { setD(r.data); setTab((t) => t || r.data.levels[r.data.my_levels[0] || 1]); }).catch(err);
    api.get('/po-trials').then((r) => setTrials(r.data)).catch(() => {});
  }, []);
  if (!d) return <div className="p-6 text-slate-400">Loading…</div>;
  const names: string[] = Object.values(d.levels);
  const open = (r: any) => <button className="text-primary font-semibold hover:underline" onClick={() => navigate(`/purchases/po/${r.po_id || r.id}`)}>{r.po_no}</button>;
  const overdue = trials.filter((t) => t.feedback_state === 'OVERDUE').length;
  const pending = trials.filter((t) => t.feedback_state === 'PENDING').length;
  const tabs = [...names, 'My decisions', 'Samples & pilot lots'];
  return (
    <div className="p-4 max-w-6xl mx-auto space-y-3">
      <h1 className="text-xl font-bold text-slate-800">PO approvals</h1>
      <p className="text-sm text-slate-600">{d.rows.filter((r: any) => r.mine).length} waiting for you · {d.rows.length} waiting in total · sample / pilot feedback: {pending} pending, <b className={overdue ? 'text-rose-700' : ''}>{overdue} overdue</b></p>
      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {names.includes(tab) && <Table rows={d.rows.filter((r: any) => r.level_name === tab)} empty={`Nothing waiting for ${tab} approval.`} cols={[
        ['PO', open], ['Date', (r) => day(r.po_date)], ['Type', (r) => label(PO_TYPES, r.po_type)], ['Vendor', (r) => r.vendor], ['Plant', (r) => r.plant_name || '—'],
        ['Value', (r) => `₹${Number(r.total_amount).toLocaleString('en-IN')}`, 'text-right'], ['Prepared by', (r) => r.created_by_name || '—'], ['', (r) => r.mine && <span className="st st-warn">Your turn</span>]]} />}
      {tab === 'My decisions' && <Table rows={d.done} cols={[['When', (r) => dt(r.created_at)], ['PO', open], ['Level', (r) => r.level_name], ['Action', (r) => <Badge s={r.action} />], ['Comments', (r) => r.remarks || '']]} />}
      {tab === 'Samples & pilot lots' && <Table rows={trials} empty="No sample or pilot-lot POs yet." cols={[
        ['Reference', (r) => r.ref_no], ['PO', open], ['Vendor', (r) => r.vendor], ['Plant', (r) => r.plant_name || '—'], ['Result', (r) => label(TRIAL_RESULTS, r.result)],
        ['Feedback due', (r) => day(r.feedback_due_date)], ['Feedback', (r) => <span className={`st ${r.feedback_state === 'DONE' ? 'st-ok' : r.feedback_state === 'OVERDUE' ? 'st-bad' : 'st-warn'}`}>{r.feedback_state.toLowerCase()}</span>]]} />}
    </div>
  );
}

export function PlantMaster() {
  const me = useMyAccess();
  const admin = me.admin;
  const [plants, load] = usePlants();
  const [f, setF] = useState<Partial<Plant> | null>(null);
  const save = () => (f!.id ? api.put(`/plants/${f!.id}`, f) : api.post('/plants', f)).then(() => { toast.success('Plant saved'); setF(null); load(); }).catch(err);
  return (
    <div className="p-4 max-w-4xl mx-auto space-y-3">
      <div className="flex items-center gap-2">
        <h1 className="text-xl font-bold text-slate-800 flex-1">Plant Master</h1>
        {admin && <button className={btnPri} onClick={() => setF({ name: '', address: '', gstin: '06AAICN0024C1Z5', is_active: true })}>Add plant</button>}
      </div>
      <p className="text-sm text-slate-600">POs already created keep the address they were created with.</p>
      {f && (
        <div className={card}>
          <label className="block text-xs font-semibold">Plant name<input className={inp} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></label>
          <label className="block text-xs font-semibold">Delivery address<textarea className={inp} rows={2} value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} /></label>
          <label className="block text-xs font-semibold">GSTIN<input className={inp} maxLength={15} value={f.gstin} onChange={(e) => setF({ ...f, gstin: e.target.value.toUpperCase() })} /></label>
          <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.is_active} onChange={(e) => setF({ ...f, is_active: e.target.checked })} />Active (can be chosen on new POs)</label>
          <div className="flex gap-2"><button className={btnPri} onClick={save}>Save</button><button className={btnSec} onClick={() => setF(null)}>Cancel</button></div>
        </div>
      )}
      <Table rows={plants} cols={[['Plant', (p) => p.name], ['Delivery address', (p) => p.address], ['GSTIN', (p) => p.gstin], ['Status', (p) => <span className={`st ${p.is_active ? 'st-ok' : 'st-bad'}`}>{p.is_active ? 'Active' : 'Inactive'}</span>],
        ['', (p) => admin && <button className={btnSec} onClick={() => setF(p)}>Edit</button>]]} />
    </div>
  );
}

/** Vendor contact and terms used on POs, e-mail and WhatsApp. */
export function VendorContact({ supplierId }: { supplierId: number }) {
  const me = useMyAccess();
  const [f, setF] = useState<any>(null);
  useEffect(() => { api.get(`/suppliers/${supplierId}/contact`).then((r) => setF(r.data)).catch(() => {}); }, [supplierId]);
  if (!f) return null;
  const field = (k: string, name: string, extra?: object) => (
    <label className="block text-xs font-semibold text-slate-600">{name}<input className={inp} value={f[k] || ''} onChange={(e) => setF({ ...f, [k]: e.target.value })} {...extra} /></label>
  );
  return (
    <div className={card}>
      <h3 className={h3}>PO contact and terms</h3>
      <div className="grid sm:grid-cols-2 gap-3">
        {field('name', 'Vendor name')}{field('contact_name', 'Contact person')}{field('email', 'Email address', { type: 'email' })}{field('phone', 'Mobile number')}
        {field('whatsapp_no', 'WhatsApp number with country code', { placeholder: '+919876543210' })}{field('gst_number', 'GST number')}
        {field('address', 'Billing address')}{field('payment_terms', 'Payment terms')}{field('delivery_terms', 'Delivery terms')}
      </div>
      {me.can('suppliers.edit') && <button className={btnPri} onClick={() => api.put(`/suppliers/${supplierId}/contact`, f).then(() => toast.success('Saved')).catch(err)}>Save contact</button>}
    </div>
  );
}
