import { useEffect, useState } from 'react';
import { toast } from 'react-hot-toast';
import { useNavigate } from 'react-router-dom';
import api from '../../api/axios';
import { Stat, Table, Tabs, btnPri, btnSec, err, fmt, inp, printDoc } from '../manufacturing/mfgShared';
import { Head, L, PARAM_TYPES, day, today } from './shared';

export function SampleDashboard() {
  const [d, setD] = useState<any>(null);
  const navigate = useNavigate();
  useEffect(() => { api.get('/samples/dashboard').then((r) => setD(r.data)).catch(err); }, []);
  if (!d) return <div className="p-4 text-sm text-slate-500">Loading…</div>;
  const c = d.counts;
  const cards: [string, number, string, string][] = [
    ['Samples awaiting approval', c.sample_approval, 'amber', '/samples'], ['Feedback pending', c.feedback_pending, 'amber', '/samples/feedback'],
    ['Feedback overdue', c.feedback_overdue, 'red', '/samples/feedback'], ['Sample QC pending', c.sample_qc_pending, 'amber', '/samples/qc'],
    ['Approved, ready for PR', c.ready_for_pr, 'green', '/requisitions'], ['PR awaiting approval', c.pr_approval, 'amber', '/requisitions/approval'],
    ['PR ready for PO', c.pr_to_po, 'blue', '/requisitions'], ['Purchased material waiting QC', c.grn_qc_pending, 'amber', '/manufacturing/qc/incoming'],
    ['Items in Rejected store', c.rejected_lines, 'red', '/manufacturing/qc/rejected'], ['Temperature failures (30 days)', c.temperature_fails, 'red', '/manufacturing/qc/temperature'],
  ];
  return (
    <div className="p-4 w-full">
      <Head icon="fa-tachometer-alt" title="Sample Dashboard" sub="What is waiting, from sample request to purchased material QC. Click a box to open it." />
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3 mb-5">{cards.map(([label, v, tone, to]) => <Stat key={label} label={label} value={v} tone={tone} onClick={() => navigate(to)} />)}</div>
      <h4 className="font-semibold text-sm text-slate-800 mb-2">Overdue customer feedback</h4>
      <Table rows={d.overdue} empty="No feedback is overdue." cols={[
        ['Request', (r) => r.request_no], ['Samples', (r) => r.samples], ['Customer', (r) => r.customer || '—'], ['Due', (r) => day(r.feedback_due_date)],
        ['Days late', (r) => <span className="font-semibold text-[var(--st-bad)]">{r.days_late}</span>, 'text-right'],
      ]} />
      <h4 className="font-semibold text-sm text-slate-800 mt-5 mb-2">All sample requests by status</h4>
      <Table rows={d.by_status} empty="No sample requests yet." cols={[['Status', (r) => r.status.replace(/_/g, ' ')], ['Requests', (r) => r.n, 'text-right']]} />
    </div>
  );
}

const SAMPLE_REPORTS: [string, string][] = [['samples', 'Sample register'], ['pending_feedback', 'Pending feedback'], ['requisitions', 'Requisitions']];
const QC_REPORTS: [string, string][] = [['sample_qc', 'Sample QC'], ['purchase_qc', 'Purchase (GRN) QC'], ['temperature', 'Temperature']];

function downloadCsv(name: string, rows: any[]) {
  const cols = Object.keys(rows[0]);
  // a cell starting with = + - @ would run as a formula in Excel
  const cell = (v: any) => { let s = String(v ?? ''); if (/^[=+\-@]/.test(s) && Number.isNaN(Number(s))) s = `'${s}`; return `"${s.replace(/"/g, '""')}"`; };
  const csv = [cols.map(cell).join(','), ...rows.map((r) => cols.map((c) => cell(r[c])).join(','))].join('\r\n');
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob(['﻿' + csv], { type: 'text/csv;charset=utf-8' }));
  a.download = `${name}_${today()}.csv`;
  a.click();
  URL.revokeObjectURL(a.href);
}

/** Sample reports, QC reports, or the Temperature Inspection register (only="temperature"). */
export function Reports({ qc = false, only }: { qc?: boolean; only?: string }) {
  const list = qc ? QC_REPORTS : SAMPLE_REPORTS;
  const [key, setKey] = useState(only || list[0][0]);
  const [f, setF] = useState({ date_from: '', date_to: '' });
  const [data, setData] = useState<{ title: string; rows: any[] }>({ title: '', rows: [] });
  useEffect(() => {
    api.get(`/samples/${qc ? 'qc/' : ''}reports/${key}`, { params: { date_from: f.date_from || undefined, date_to: f.date_to || undefined } })
      .then((r) => setData(r.data)).catch(err);
  }, [key, f, qc]);
  const cols = data.rows.length ? Object.keys(data.rows[0]) : [];
  const show = (c: string, v: any) => v === null || v === '' ? '—' : /^\d{4}-\d{2}-\d{2}$/.test(String(v)) ? day(v) : typeof v === 'number' ? fmt(v) : String(v).replace(/_/g, ' ');
  return (
    <div className="p-4 w-full">
      <Head icon={only ? 'fa-thermometer-half' : 'fa-chart-bar'} title={only ? 'Temperature Inspection' : qc ? 'QC Reports' : 'Sample Reports'}
        sub={only ? 'Every temperature reading taken at goods receiving. Readings are entered on PO QC Inspection.' : 'Filter by date, then export to Excel (CSV) or print.'} />
      {!only && <Tabs tabs={list.map((x) => x[1])} value={list.find((x) => x[0] === key)![1]} onChange={(t) => setKey(list.find((x) => x[1] === t)![0])} />}
      <div className="flex flex-wrap items-center gap-2 mb-3">
        <input type="date" aria-label="From date" className={`${inp} !w-40`} value={f.date_from} onChange={(e) => setF({ ...f, date_from: e.target.value })} />
        <input type="date" aria-label="To date" className={`${inp} !w-40`} value={f.date_to} onChange={(e) => setF({ ...f, date_to: e.target.value })} />
        <div className="flex-1" />
        <button className={btnSec} disabled={!cols.length} onClick={() => downloadCsv(key, data.rows)}><i className="fas fa-file-excel mr-1" />Export CSV</button>
        <button className={btnSec} disabled={!cols.length} onClick={() => printDoc(data.title, [['Rows', data.rows.length]], cols, data.rows.map((r) => cols.map((c) => show(c, r[c]))), [])}><i className="fas fa-print mr-1" />Print</button>
      </div>
      {cols.length ? <Table rows={data.rows} cols={cols.map((c) => [c, (r: any) => show(c, r[c])])} /> : <p className="text-sm text-slate-500">No records for this period.</p>}
    </div>
  );
}

export function QcStock({ kind }: { kind: 'QC' | 'REJECTED' }) {
  const [rows, setRows] = useState<any[]>([]);
  useEffect(() => { api.get('/samples/qc/stock', { params: { kind } }).then((r) => setRows(r.data)).catch(err); }, [kind]);
  return (
    <div className="p-4 w-full">
      <Head icon={kind === 'QC' ? 'fa-lock' : 'fa-times-circle'} title={kind === 'QC' ? 'Quarantine Stock' : 'Rejected Material'}
        sub={kind === 'QC' ? 'Received but not yet released. It cannot be issued to production until QC records a result on PO QC Inspection.' : 'Failed QC. Send it back with a Purchase Return against the GRN: that takes the stock from here and reduces the supplier bill.'} />
      <Table rows={rows} empty={kind === 'QC' ? 'Nothing is in quarantine.' : 'No rejected material.'} cols={[
        ['Item', (r) => <>{r.item}<div className="text-[11px] text-slate-500">{r.item_code}</div></>], ['Batch', (r) => r.batch_no || '—'],
        ['Quantity', (r) => `${fmt(r.qty)} ${r.unit || ''}`, 'text-right'], ['Store', (r) => r.store], ['Last reference', (r) => r.last_ref || '—'],
      ]} />
    </div>
  );
}

const blankParam = { name: '', ptype: 'TEXT', unit: '', options: '', expected: '', min_val: '', max_val: '' };

export function SampleSettings() {
  const [data, setData] = useState<any>(null);
  const [s, setS] = useState({ default_feedback_days: '2', pr_management_above: '', pr_segregation: true });
  const [p, setP] = useState<any>(blankParam);
  const load = () => api.get('/samples/settings').then((r) => {
    setData(r.data);
    const x = r.data.settings;
    setS({ default_feedback_days: x.default_feedback_days, pr_management_above: x.pr_management_above, pr_segregation: x.pr_segregation === '1' });
  }).catch(err);
  useEffect(() => { load(); }, []);
  if (!data) return <div className="p-4 text-sm text-slate-500">Loading…</div>;
  const run = (req: Promise<any>) => req.then(() => { toast.success('Saved'); load(); }).catch(err);
  const saveParam = (row: any, active = true) => run(api.put('/samples/settings/parameters', {
    name: row.name.trim(), ptype: row.ptype, unit: row.unit || null, options: row.options || null, expected: row.expected || null,
    min_val: row.min_val === '' || row.min_val === null ? null : Number(row.min_val), max_val: row.max_val === '' || row.max_val === null ? null : Number(row.max_val), is_active: active,
  }));
  const temp = (id: number, k: string, v: string) => setData({ ...data, temperatures: data.temperatures.map((t: any) => (t.id === id ? { ...t, [k]: v } : t)) });
  const num = (v: any) => (v === '' || v === null ? null : Number(v));
  return (
    <div className="p-4 w-full max-w-5xl">
      <Head icon="fa-cog" title="Settings & Masters" sub="Only a manager or administrator can save changes." />
      <h4 className="font-semibold text-sm text-slate-800 mb-2">Workflow</h4>
      <div className="grid md:grid-cols-4 gap-3 items-end mb-6">
        <L label="Default feedback period (days)"><input type="number" min={1} max={365} className={inp} value={s.default_feedback_days} onChange={(e) => setS({ ...s, default_feedback_days: e.target.value })} /></L>
        <L label="PR needs Management approval above (blank = never)"><input type="number" min={0} className={inp} value={s.pr_management_above} onChange={(e) => setS({ ...s, pr_management_above: e.target.value })} /></L>
        <label className="flex items-center gap-2 text-sm pb-2"><input type="checkbox" checked={s.pr_segregation} onChange={(e) => setS({ ...s, pr_segregation: e.target.checked })} />Nobody approves their own PR</label>
        <button className={btnPri} onClick={() => run(api.put('/samples/settings', { default_feedback_days: Number(s.default_feedback_days), pr_management_above: num(s.pr_management_above), pr_segregation: s.pr_segregation }))}>Save</button>
      </div>

      <h4 className="font-semibold text-sm text-slate-800 mb-2">Quality parameter master</h4>
      <div className="grid md:grid-cols-8 gap-2 items-end mb-3">
        <L label="Name" className="md:col-span-2"><input className={inp} value={p.name} onChange={(e) => setP({ ...p, name: e.target.value })} /></L>
        <L label="Type"><select className={inp} value={p.ptype} onChange={(e) => setP({ ...p, ptype: e.target.value })}>{PARAM_TYPES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></L>
        <L label="Unit"><input className={inp} value={p.unit} onChange={(e) => setP({ ...p, unit: e.target.value })} /></L>
        <L label="Min"><input type="number" step="any" className={inp} value={p.min_val} onChange={(e) => setP({ ...p, min_val: e.target.value })} /></L>
        <L label="Max"><input type="number" step="any" className={inp} value={p.max_val} onChange={(e) => setP({ ...p, max_val: e.target.value })} /></L>
        <L label={p.ptype === 'DROPDOWN' ? 'Options (comma separated)' : 'Expected'}><input className={inp} value={p.ptype === 'DROPDOWN' ? p.options : p.expected} onChange={(e) => setP({ ...p, [p.ptype === 'DROPDOWN' ? 'options' : 'expected']: e.target.value })} /></L>
        <button className={btnPri} disabled={p.name.trim().length < 2} onClick={() => saveParam(p).then(() => setP(blankParam))}>Add / update</button>
      </div>
      <Table rows={data.parameters} empty="No parameters yet. Add moisture, weight, colour and so on." cols={[
        ['Name', (r) => r.name], ['Type', (r) => PARAM_TYPES.find((t) => t[0] === r.ptype)?.[1]], ['Unit', (r) => r.unit || '—'], ['Min', (r) => r.min_val ?? '—'], ['Max', (r) => r.max_val ?? '—'],
        ['Expected / options', (r) => r.expected || r.options || '—'],
        ['', (r) => <div className="flex gap-2 justify-end">
          <button className={btnSec} onClick={() => setP({ ...blankParam, ...Object.fromEntries(Object.entries(r).map(([k, v]) => [k, v ?? ''])) })}>Edit</button>
          <button className={btnSec} onClick={() => saveParam(r, false)}>Remove</button></div>],
      ]} />

      <h4 className="font-semibold text-sm text-slate-800 mt-6 mb-1">Required temperature by category</h4>
      <p className="text-xs text-slate-500 mb-2">An item uses the range of the temperature category set in its packaging details. With a range here, PO QC must record a reading.</p>
      <Table rows={data.temperatures} empty="No temperature categories in the masters." cols={[
        ['Category', (r) => r.name],
        ['Minimum °C', (r) => <input type="number" step="any" aria-label={`${r.name} minimum`} className={`${inp} !w-32`} value={r.min_c ?? ''} onChange={(e) => temp(r.id, 'min_c', e.target.value)} />],
        ['Maximum °C', (r) => <input type="number" step="any" aria-label={`${r.name} maximum`} className={`${inp} !w-32`} value={r.max_c ?? ''} onChange={(e) => temp(r.id, 'max_c', e.target.value)} />],
        ['', (r) => <button className={btnSec} onClick={() => run(api.put(`/samples/settings/temperatures/${r.id}`, { min_c: num(r.min_c), max_c: num(r.max_c) }))}>Save</button>],
      ]} />
    </div>
  );
}
