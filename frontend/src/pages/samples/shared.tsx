import { useEffect, useState } from 'react';
import api from '../../api/axios';
import { btnSec, err, inp } from '../manufacturing/mfgShared';

export const today = () => new Date(Date.now() + 330 * 60000).toISOString().slice(0, 10);
export const day = (d?: string | null) => (d ? d.slice(0, 10).split('-').reverse().join('-') : '—');
export const when = (d: string) => new Date(d + 'Z').toLocaleString('en-IN');
export const L = ({ label, children, className = '' }: { label: string; children: any; className?: string }) => (
  <label className={`block ${className}`}><span className="block text-xs font-semibold text-slate-600 mb-1">{label}</span>{children}</label>
);
export const Head = ({ icon, title, sub, children }: { icon: string; title: string; sub: string; children?: any }) => (
  <div className="flex flex-wrap items-start gap-3 mb-4">
    <div className="flex-1 min-w-[260px]">
      <h1 className="text-xl font-bold text-slate-800 mb-1"><i className={`fas ${icon} text-indigo-600 mr-2`} />{title}</h1>
      <p className="text-xs text-slate-500">{sub}</p>
    </div>
    {children}
  </div>
);

const WORDS: Record<string, [string, string]> = {
  PENDING: ['Pending', 'st-warn'], APPROVED: ['Approved', 'st-ok'], REJECTED: ['Rejected', 'st-bad'], MODIFICATION_REQUIRED: ['Modification required', 'st-warn'],
  PASSED: ['Passed', 'st-ok'], FAILED: ['Failed', 'st-bad'], PASS: ['Pass', 'st-ok'], FAIL: ['Fail', 'st-bad'], DRAFT: ['Draft', 'st-none'], CONVERTED: ['PO created', 'st-info'],
};
export const Pill = ({ s }: { s: string }) => <span className={`st ${WORDS[s]?.[1] || 'st-none'}`}>{WORDS[s]?.[0] || s}</span>;

export async function upload(url: string, file: File): Promise<string> {
  const fd = new FormData(); fd.append('file', file);
  const r = await api.post(url, fd, { headers: { 'Content-Type': 'multipart/form-data' } });
  return r.data.path;
}

// ── quality parameter rows, used by sample QC and incoming (GRN) QC ───────────
export const PARAM_TYPES: [string, string][] = [['TEXT', 'Text'], ['NUMERIC', 'Number'], ['PERCENTAGE', 'Percentage'], ['TEMPERATURE', 'Temperature'],
  ['WEIGHT', 'Weight'], ['DIMENSION', 'Dimension'], ['DROPDOWN', 'Dropdown'], ['PASSFAIL', 'Pass / Fail'], ['YESNO', 'Yes / No']];
const NUMERIC = ['NUMERIC', 'PERCENTAGE', 'TEMPERATURE', 'WEIGHT', 'DIMENSION'];
export type Row = { parameter: string; ptype: string; unit: string; expected: string; min_val: string; max_val: string; actual: string; result: string; options?: string };
export const blankRow = (): Row => ({ parameter: '', ptype: 'TEXT', unit: '', expected: '', min_val: '', max_val: '', actual: '', result: '' });

/** What the server will decide; '' when the inspector has to choose. */
export function autoResult(r: Row): string {
  if (!r.actual.trim()) return '';
  if (NUMERIC.includes(r.ptype) && (r.min_val !== '' || r.max_val !== '')) {
    const v = Number(r.actual);
    if (Number.isNaN(v)) return '';
    return (r.min_val === '' || v >= Number(r.min_val)) && (r.max_val === '' || v <= Number(r.max_val)) ? 'PASS' : 'FAIL';
  }
  if (r.ptype === 'PASSFAIL') return r.actual;
  if (['YESNO', 'DROPDOWN'].includes(r.ptype) && r.expected.trim()) return r.actual.trim().toLowerCase() === r.expected.trim().toLowerCase() ? 'PASS' : 'FAIL';
  return '';
}
export const rowsReady = (rows: Row[]) => rows.every((r) => r.parameter.trim() && r.actual.trim() && (autoResult(r) || r.result));
export const rowsBody = (rows: Row[]) => rows.map((r) => ({
  parameter: r.parameter.trim(), ptype: r.ptype, unit: r.unit || null, expected: r.expected || null,
  min_val: r.min_val === '' ? null : Number(r.min_val), max_val: r.max_val === '' ? null : Number(r.max_val), actual: r.actual.trim(), result: r.result || null,
}));

export function ParamRows({ rows, setRows }: { rows: Row[]; setRows: (r: Row[]) => void }) {
  const [master, setMaster] = useState<any[]>([]);
  useEffect(() => { api.get('/samples/qc/parameters').then((r) => setMaster(r.data)).catch(err); }, []);
  const set = (n: number, patch: Partial<Row>) => setRows(rows.map((r, i) => (i === n ? { ...r, ...patch } : r)));
  const addFromMaster = (name: string) => {
    const p = master.find((m) => m.name === name);
    if (p) setRows([...rows, { ...blankRow(), parameter: p.name, ptype: p.ptype, unit: p.unit || '', expected: p.expected || '', min_val: p.min_val ?? '', max_val: p.max_val ?? '', options: p.options || '' }]);
  };
  return (
    <div>
      {rows.map((r, n) => {
        const auto = autoResult(r);
        const choices = r.ptype === 'YESNO' ? ['Yes', 'No'] : r.ptype === 'PASSFAIL' ? ['PASS', 'FAIL'] : r.ptype === 'DROPDOWN' && r.options ? r.options.split(',').map((s) => s.trim()) : null;
        const numeric = NUMERIC.includes(r.ptype);
        return (
          <div key={n} className="grid grid-cols-2 md:grid-cols-8 gap-2 items-end border-b border-slate-100 pb-2 mb-2">
            <L label="Parameter" className="md:col-span-2"><input className={inp} value={r.parameter} onChange={(e) => set(n, { parameter: e.target.value })} /></L>
            <L label="Type"><select className={inp} value={r.ptype} onChange={(e) => set(n, { ptype: e.target.value, actual: '', result: '' })}>{PARAM_TYPES.map(([k, v]) => <option key={k} value={k}>{v}</option>)}</select></L>
            {numeric ? <>
              <L label={`Min ${r.unit}`}><input type="number" step="any" className={inp} value={r.min_val} onChange={(e) => set(n, { min_val: e.target.value })} /></L>
              <L label={`Max ${r.unit}`}><input type="number" step="any" className={inp} value={r.max_val} onChange={(e) => set(n, { max_val: e.target.value })} /></L>
            </> : <L label="Expected" className="md:col-span-2"><input className={inp} value={r.expected} onChange={(e) => set(n, { expected: e.target.value })} /></L>}
            <L label="Actual">{choices
              ? <select className={inp} value={r.actual} onChange={(e) => set(n, { actual: e.target.value })}><option value="">—</option>{choices.map((c) => <option key={c}>{c}</option>)}</select>
              : <input className={inp} type={numeric ? 'number' : 'text'} step="any" value={r.actual} onChange={(e) => set(n, { actual: e.target.value })} />}</L>
            <L label="Result">{auto
              ? <div className="py-1.5"><Pill s={auto} /></div>
              : <select className={inp} value={r.result} onChange={(e) => set(n, { result: e.target.value })}><option value="">Choose</option><option value="PASS">Pass</option><option value="FAIL">Fail</option></select>}</L>
            <button className="text-xs text-[var(--st-bad)] pb-2 text-left" onClick={() => setRows(rows.filter((_, i) => i !== n))}>Remove</button>
          </div>
        );
      })}
      <div className="flex flex-wrap gap-2">
        <button className={btnSec} onClick={() => setRows([...rows, blankRow()])}><i className="fas fa-plus mr-1" />Add parameter</button>
        {master.length > 0 && <select className={`${inp} !w-64`} value="" onChange={(e) => addFromMaster(e.target.value)} aria-label="Add from parameter master">
          <option value="">Add from parameter master…</option>{master.map((m) => <option key={m.id} value={m.name}>{m.name}</option>)}
        </select>}
      </div>
    </div>
  );
}
