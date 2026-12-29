import { useEffect, useRef, useState } from 'react';
import { toast } from 'react-hot-toast';
import { BrowserMultiFormatReader, type IScannerControls } from '@zxing/browser';
import api from '../../api/axios';
import { products_api } from '../../api/products';
import { Badge, Table, Tabs, btnPri, btnSec, err, fmt, inp, printDoc, useList } from '../manufacturing/mfgShared';

const BASE = '/manufacturing/store-desk';
const TABS = ['Department indents', 'Issue & return', 'Adjustments', 'Rack / bin', 'Settings'];
const PURPOSE: Record<string, string> = { MAINTENANCE: 'Maintenance', GENERAL: 'General use', SAMPLE: 'Sample', DAMAGE: 'Damage', EXPIRY: 'Expiry', COUNT_DIFFERENCE: 'Count difference', OTHER: 'Other', RETURN: 'Return' };
const key = (r: any) => `${r.product_id}|${r.batch_no}|${r.brand_id}`;

export default function StoreDesk() {
  const [tab, setTab] = useState(TABS[0]);
  const [stores] = useList<any>('/manufacturing/stores');
  return (
    <div className="p-4 w-full">
      <h2 className="text-lg font-semibold text-slate-900 mb-3">Store Desk</h2>
      <Tabs tabs={TABS} value={tab} onChange={setTab} />
      {tab === TABS[0] && <Indents />}
      {tab === TABS[1] && <Slips stores={stores} kind="ISSUE" />}
      {tab === TABS[2] && <Slips stores={stores} kind="ADJUST" />}
      {tab === TABS[3] && <Bins stores={stores} />}
      {tab === TABS[4] && <Settings />}
    </div>
  );
}

function StorePick({ stores, value, onChange }: { stores: any[]; value: string; onChange: (v: string) => void }) {
  return (
    <select className={`${inp} !w-64`} aria-label="Store" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">Choose store…</option>{stores.filter((s) => s.kind !== 'IN_TRANSIT').map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
    </select>
  );
}

/** Camera barcode scan (needs https or localhost). Gives the code once and closes. */
function Scan({ onCode }: { onCode: (c: string) => void }) {
  const [on, setOn] = useState(false);
  const video = useRef<HTMLVideoElement>(null);
  useEffect(() => {
    if (!on) return;
    let ctl: IScannerControls | undefined, done = false;
    new BrowserMultiFormatReader().decodeFromConstraints({ video: { facingMode: 'environment' } }, video.current!, (res) => {
      if (res && !done) { done = true; setOn(false); onCode(res.getText()); }
    }).then((c) => { if (done) c.stop(); else ctl = c; }).catch(() => { toast.error('Camera is not available'); setOn(false); });
    return () => { done = true; ctl?.stop(); };
  }, [on]); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <>
      <button type="button" className={btnSec} onClick={() => setOn(!on)}><i className="fas fa-barcode mr-1" />{on ? 'Stop' : 'Scan'}</button>
      {on && <video ref={video} className="w-full max-w-sm rounded-lg border border-slate-200 bg-black" />}
    </>
  );
}

function Indents() {
  const [rows, load] = useList<any>(`${BASE}/indents`);
  const [f, setF] = useState<Record<number, { from: string; qty: string }>>({});
  const [busy, setBusy] = useState(false);
  const val = (r: any) => f[r.pr_item_id] || { from: String(r.stores[0]?.store_id || ''), qty: '' };
  const issue = async (r: any) => {
    setBusy(true);
    try {
      const x = await api.post(`${BASE}/indents/${r.pr_id}/issue`, { lines: [{ pr_item_id: r.pr_item_id, from_store_id: Number(val(r).from), qty: Number(val(r).qty) }] });
      toast.success(`${x.data.doc_no} issued`); setF({ ...f, [r.pr_item_id]: { ...val(r), qty: '' } }); load();
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  return (
    <>
      <p className="text-sm text-slate-600 mb-3">Approved indents. Issue what is in stock here; order the rest from the requisition. The oldest expiry goes out first.</p>
      <Table rows={rows} empty="No indent is waiting." cols={[
        ['Indent', (r) => <><span className="font-mono">{r.pr_no}</span><div className="text-xs text-slate-500">{r.department}</div></>],
        ['Item', (r) => r.name], ['Asked', (r) => `${fmt(r.qty)} ${r.uom}`, 'text-right'], ['Issued', (r) => fmt(r.issued_qty), 'text-right'],
        ['On PO', (r) => fmt(r.ordered_qty), 'text-right'], ['Pending', (r) => fmt(r.pending), 'text-right'],
        ['Issue from', (r) => r.stores.length ? <select className={`${inp} !w-56`} value={val(r).from} onChange={(e) => setF({ ...f, [r.pr_item_id]: { ...val(r), from: e.target.value } })}>
          {r.stores.map((s: any) => <option key={s.store_id} value={s.store_id}>{s.store} ({fmt(s.available)})</option>)}</select> : <span className="text-[var(--st-bad)]">No stock</span>],
        ['Qty', (r) => <div className="flex gap-2"><input type="number" min={0} step="any" className={`${inp} !w-24`} value={val(r).qty} onChange={(e) => setF({ ...f, [r.pr_item_id]: { ...val(r), qty: e.target.value } })} />
          <button className={btnPri} disabled={busy || !r.stores.length || !(Number(val(r).qty) > 0)} onClick={() => issue(r)}>Issue</button></div>],
      ]} />
    </>
  );
}

/** kind ISSUE: issue slips and returns against them. kind ADJUST: adjustments waiting for a manager. */
function Slips({ stores, kind }: { stores: any[]; kind: 'ISSUE' | 'ADJUST' }) {
  const adjust = kind === 'ADJUST';
  const [all, load] = useList<any>(`${BASE}/slips`);
  const rows = all.filter((s) => (adjust ? s.kind === 'ADJUST' : s.kind !== 'ADJUST'));
  const [store, setStore] = useState('');
  const [purpose, setPurpose] = useState(adjust ? 'DAMAGE' : 'MAINTENANCE');
  const [remarks, setRemarks] = useState('');
  const [q, setQ] = useState('');
  const [only, setOnly] = useState<number[] | null>(null);       // products matching a scanned code
  const [qty, setQty] = useState<Record<string, string>>({});
  const [ret, setRet] = useState<any>(null);                     // issue slip being returned
  const [busy, setBusy] = useState(false);
  const [stock] = useList<any>(store ? '/manufacturing/stock' : '', { store_id: store || undefined });
  const shown = stock.filter((r) => (only ? only.includes(r.product_id) : `${r.item} ${r.item_code} ${r.batch_no}`.toLowerCase().includes(q.toLowerCase())));
  const picked = stock.filter((r) => Number(qty[key(r)]));
  const scanned = async (code: string) => {
    try {
      const ids = (await products_api.search(code, 5)).data.map((p: any) => p.id);
      if (!stock.some((r) => ids.includes(r.product_id))) return toast.error(`No stock in this store for ${code}`);
      setQ(code); setOnly(ids);
    } catch (e) { err(e); }
  };
  const send = async (body: any) => {
    setBusy(true);
    try {
      const r = await api.post(`${BASE}/slips`, body);
      toast.success(`${r.data.slip_no} ${r.data.status === 'PENDING' ? 'sent for approval' : 'posted'}`);
      setQty({}); setRemarks(''); setRet(null); load();
    } catch (e) { err(e); } finally { setBusy(false); }
  };
  const save = () => send({ kind, store_id: Number(store), purpose, remarks,
    lines: picked.map((r) => ({ product_id: r.product_id, batch_no: r.batch_no || '', brand_id: r.brand_id || 0, qty: Number(qty[key(r)]) })) });
  const giveBack = () => send({ kind: 'RETURN', store_id: ret.store_id, purpose: 'RETURN', remarks, ref_slip_id: ret.id,
    lines: ret.lines.filter((l: any) => Number(qty[key(l)]) > 0).map((l: any) => ({ product_id: l.product_id, batch_no: l.batch_no, brand_id: l.brand_id, qty: Number(qty[key(l)]) })) });
  const decide = (s: any, what: string) => api.post(`${BASE}/slips/${s.id}/${what}`).then(() => { toast.success(`${s.slip_no} ${what === 'approve' ? 'posted' : 'rejected'}`); load(); }).catch(err);
  const print = (s: any) => printDoc(`${s.kind === 'ISSUE' ? 'Material Issue Slip' : s.kind === 'RETURN' ? 'Material Return Slip' : 'Stock Adjustment'} ${s.slip_no}`,
    [['Store', s.store], ['Purpose', PURPOSE[s.purpose]], ['Remarks', s.remarks], ['By', s.created_by_name], ['Against', s.ref_slip_no || '—']],
    ['Item', 'Batch', 'Qty', 'Unit'], s.lines.map((l: any) => [l.item, l.batch_no, fmt(l.qty), l.unit]));
  return (
    <>
      {ret ? (
        <div className="border border-slate-200 rounded-lg bg-white p-3 mb-4 space-y-2">
          <div className="text-sm font-semibold">Return against {ret.slip_no}</div>
          {ret.lines.map((l: any) => <label key={l.id} className="flex flex-wrap items-center gap-2 text-sm">
            <span className="flex-1 min-w-[180px]">{l.item}{l.batch_no && ` [${l.batch_no}]`} · {fmt(l.qty - l.returned)} {l.unit} can come back</span>
            <input type="number" min={0} step="any" className={`${inp} !w-28`} value={qty[key(l)] || ''} onChange={(e) => setQty({ ...qty, [key(l)]: e.target.value })} /></label>)}
          <div className="flex flex-wrap gap-2"><input className={`${inp} !w-80`} placeholder="Why is it coming back?" value={remarks} onChange={(e) => setRemarks(e.target.value)} />
            <button className={btnPri} disabled={busy || remarks.trim().length < 3} onClick={giveBack}>Post return</button>
            <button className={btnSec} onClick={() => { setRet(null); setQty({}); }}>Cancel</button></div>
        </div>
      ) : (
        <div className="border border-slate-200 rounded-lg bg-white p-3 mb-4 space-y-2">
          <div className="flex flex-wrap gap-2 items-center">
            <StorePick stores={stores} value={store} onChange={(v) => { setStore(v); setQty({}); setOnly(null); }} />
            <select className={`${inp} !w-44`} aria-label="Purpose" value={purpose} onChange={(e) => setPurpose(e.target.value)}>
              {(adjust ? ['DAMAGE', 'EXPIRY', 'COUNT_DIFFERENCE', 'OTHER'] : ['MAINTENANCE', 'GENERAL', 'SAMPLE']).map((p) => <option key={p} value={p}>{PURPOSE[p]}</option>)}
            </select>
            <input className={`${inp} !w-56`} placeholder="Search item / batch" value={q} onChange={(e) => { setQ(e.target.value); setOnly(null); }} />
            {store && <Scan onCode={scanned} />}
          </div>
          {adjust && <p className="text-xs text-slate-500">Enter a minus quantity to reduce stock, plus to add. Nothing moves until a manager approves.</p>}
          {store && <div className="max-h-72 overflow-auto divide-y divide-slate-100">
            {shown.slice(0, 200).map((r) => <label key={key(r)} className="flex items-center gap-2 py-1.5 text-sm">
              <span className="flex-1">{r.item}{r.batch_no && <span className="text-slate-500"> [{r.batch_no}]</span>} · {fmt(r.qty)} {r.unit}</span>
              <input type="number" inputMode="decimal" step="any" className={`${inp} !w-28`} value={qty[key(r)] || ''} onChange={(e) => setQty({ ...qty, [key(r)]: e.target.value })} /></label>)}
            {!shown.length && <div className="py-3 text-sm text-slate-400">No stock to show.</div>}
          </div>}
          <div className="flex flex-wrap gap-2"><input className={`${inp} !w-80`} placeholder="Remarks (required)" value={remarks} onChange={(e) => setRemarks(e.target.value)} />
            <button className={btnPri} disabled={busy || !store || !picked.length || remarks.trim().length < 3} onClick={save}>{adjust ? 'Send for approval' : 'Issue'}</button></div>
        </div>
      )}
      <Table rows={rows} empty="Nothing recorded yet." cols={[
        ['No.', (r) => <span className="font-mono">{r.slip_no}</span>], ['Store', (r) => r.store],
        ['Purpose', (r) => <>{PURPOSE[r.purpose]}<div className="text-xs text-slate-500">{r.remarks}</div></>],
        ['Items', (r) => r.lines.map((l: any) => <div key={l.id} className="text-xs">{l.item}{l.batch_no && ` [${l.batch_no}]`}: <b>{fmt(l.qty)} {l.unit}</b>{l.returned > 0 && ` (returned ${fmt(l.returned)})`}</div>)],
        ['By', (r) => r.created_by_name], ['Status', (r) => <Badge s={r.status} />],
        ['', (r) => <div className="flex gap-1 justify-end"><button className={btnSec} onClick={() => print(r)}>Print</button>
          {r.kind === 'ISSUE' && r.lines.some((l: any) => l.qty > l.returned) && <button className={btnSec} onClick={() => { setRet(r); setQty({}); setRemarks(''); }}>Return</button>}
          {r.status === 'PENDING' && <><button className={btnPri} onClick={() => decide(r, 'approve')}>Approve</button><button className={btnSec} onClick={() => decide(r, 'reject')}>Reject</button></>}</div>, 'text-right'],
      ]} />
    </>
  );
}

function Bins({ stores }: { stores: any[] }) {
  const [store, setStore] = useState('');
  const [rows, load] = useList<any>(store ? `${BASE}/bins` : '', { store_id: store || undefined });
  const save = (product_id: number, bin_code: string) => api.put(`${BASE}/bins`, { store_id: Number(store), product_id, bin_code }).then(() => { toast.success('Saved'); load(); }).catch(err);
  return (
    <>
      <div className="mb-3"><StorePick stores={stores} value={store} onChange={setStore} /></div>
      <Table rows={rows} empty={store ? 'No items in this store yet.' : 'Choose a store.'} cols={[
        ['Code', (r) => r.item_code], ['Item', (r) => r.item], ['In stock', (r) => `${fmt(r.qty)} ${r.unit}`, 'text-right'],
        ['Rack / shelf / bin', (r) => <input key={`${store}-${r.product_id}-${r.bin_code}`} className={`${inp} !w-40`} maxLength={30} defaultValue={r.bin_code || ''} placeholder="e.g. R1-S2-B3"
          onBlur={(e) => { if (e.target.value.trim().toUpperCase() !== (r.bin_code || '')) save(r.product_id, e.target.value); }} />],
      ]} />
    </>
  );
}

function Settings() {
  const [pct, setPct] = useState('');
  useEffect(() => { api.get(`${BASE}/settings`).then((r) => setPct(String(r.data.grn_excess_pct))).catch(err); }, []);
  return (
    <div className="max-w-md space-y-2 text-sm">
      <label className="block font-semibold text-slate-700">Excess receipt allowed against a PO (%, at most 5)
        <input type="number" min={0} max={5} step="0.5" className={`${inp} mt-1`} value={pct} onChange={(e) => setPct(e.target.value)} /></label>
      <p className="text-slate-500">Within this limit a manager or administrator can receive more than the PO quantity. 0 blocks any excess.</p>
      <button className={btnPri} onClick={() => api.put(`${BASE}/settings`, { grn_excess_pct: Number(pct || 0) }).then(() => toast.success('Saved')).catch(err)}>Save</button>
    </div>
  );
}
