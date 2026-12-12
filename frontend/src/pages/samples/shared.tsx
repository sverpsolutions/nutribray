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

// ── Sample Evaluation / Feedback Form (one page per sample), laid out like the company's paper form ──
const h = (v: any) => String(v ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c] as string));
const DECISION: Record<string, string> = { APPROVED: 'Approved', REJECTED: 'Rejected', MODIFICATION_REQUIRED: 'Modification required' };

export async function printEvaluation(requestId: number) {
  const w = window.open('', '_blank', 'width=900,height=800');
  if (!w) return err({ message: 'Allow pop-ups to print' });
  w.document.write('<p style="font:14px sans-serif;margin:24px">Preparing form…</p>');
  try {
    const [{ data: d }, { data: c }] = await Promise.all([api.get(`/samples/${requestId}/evaluation`), api.get('/company/settings').catch(() => ({ data: {} }))]);
    const co = c.legal_name || 'NUTRIBRAY HEALTH CARE PVT. LTD.';
    const limits = (t: any) => (t.min_val !== null && t.max_val !== null ? `${t.min_val} – ${t.max_val}` : t.max_val !== null ? `≤ ${t.max_val}` : t.min_val !== null ? `≥ ${t.min_val}` : t.expected || '') + (t.unit && (t.min_val !== null || t.max_val !== null) ? ` ${t.unit}` : '');
    const cell = (k: string, v: any) => `<td class="k">${h(k)}</td><td>${h(v)}</td>`;
    const page = (f: any) => {
      const tests = f.tests.length ? f.tests : Array.from({ length: 6 }, () => null);
      const verdict = f.qc_result === 'PASS' ? 'Acceptable' : f.qc_result === 'FAIL' ? 'Unacceptable' : '';
      const remarks = [f.qc_remarks, f.feedback && `Customer: ${f.feedback}`].filter(Boolean).join(' | ');
      return `<section>
        <div class="co">${h(co)}</div><h1>Sample Evaluation / Feedback Form</h1>
        <p class="ref">Sample request ${h(d.request_no)} · ${h(f.sample_name)} (revision ${h(f.spec_revision)})${d.customer ? ` · Customer: ${h(d.customer)}` : ''}</p>
        <table class="g">
          <tr>${cell('Supplier Name & Address', [d.supplier, d.supplier_address].filter(Boolean).join(', '))}</tr>
          <tr>${cell('Product Name / Code', [f.sample_name, f.item_code].filter(Boolean).join(' / '))}${cell('Unit Cost (Rs/Kg)', f.cost)}</tr>
          <tr>${cell('Batch No.', '')}${cell('COA Available (Y/N)', '')}</tr>
          <tr>${cell('Quantity Receipt', `${f.qty} ${f.uom}`)}${cell('Best Before', '')}</tr>
          <tr>${cell('Date of Receipt', '')}${cell('Date of Request', day(d.request_date))}</tr>
          <tr>${cell('Name of Project Initiator', d.requested_by || d.created_by)}</tr>
          <tr>${cell('Intended Application of Product', d.purpose)}</tr>
          <tr>${cell('Evaluation Started on', day(d.request_date))}${cell('Evaluation Closed on', f.decision ? day(f.feedback_date) : '')}</tr>
        </table>
        <p class="sec">Application / Analytical Testing Details:</p>
        <table class="g"><tr><th>Testing Parameters</th><th>Controlled (Lab)</th><th>Testing Sample</th><th>Result</th></tr>
          ${tests.map((t: any) => `<tr class="r"><td>${h(t?.parameter)}</td><td>${h(t && limits(t))}</td><td>${h(t?.actual)}</td><td>${h(t?.result === 'PASS' ? 'OK' : t?.result === 'FAIL' ? 'Not OK' : '')}</td></tr>`).join('')}
        </table>
        <p class="line"><b>Acceptable / Unacceptable:</b> <span class="u">${h(verdict)}</span></p>
        <p class="line"><b>Additional Remarks (if any):</b></p><div class="box">${h(remarks)}</div>
        <p class="line"><b>Approved / Rejected (Management):</b> <span class="u">${h(DECISION[f.decision] || '')}</span></p>
        <table class="g"><tr><th>Date of Receiving</th><th>Batch No. Of Pilot</th><th>Batch No. Of FG</th><th>Observation</th><th>OK/Not OK</th><th>Remarks</th></tr>
          <tr class="r"><td></td><td></td><td></td><td></td><td></td><td></td></tr></table>
        <p class="sign">Checked: <span class="u"></span> Verified By: <span class="u"></span> Procurement: <span class="u"></span></p>
        <p class="sign">Project Initiator: <span class="u"></span> Management Approval: <span class="u"></span></p>
      </section>`;
    };
    w.document.open();
    w.document.write(`<!doctype html><html><head><title>Sample Evaluation ${h(d.request_no)}</title><style>
      body{font:13px 'Cambria',Georgia,serif;margin:0;color:#111}section{padding:34px 42px;page-break-after:always}section:last-child{page-break-after:auto}
      .co{font-weight:700;font-size:14px;text-transform:uppercase}h1{font:700 19px Calibri,Arial,sans-serif;color:#365f91;text-transform:uppercase;margin:0 0 4px}
      .ref{font:11px Arial,sans-serif;color:#555;margin:0 0 10px}table.g{width:100%;border-collapse:collapse;margin:8px 0}
      table.g td,table.g th{border:1px solid #333;padding:5px 7px;text-align:left;vertical-align:top}table.g th{font-weight:400;background:#f3f3f3}
      td.k{width:20%}tr.r td{height:22px}.sec{margin:14px 0 0}.line{margin:16px 0 4px}.box{border:1px solid #333;min-height:60px;padding:6px}
      .u{display:inline-block;min-width:150px;border-bottom:1px solid #333;padding:0 4px}.sign{margin:22px 0 0}.sign .u{min-width:90px;margin-right:10px}
      .bar{position:fixed;top:8px;right:12px}@media print{.bar{display:none}}</style></head><body>
      <button class="bar" onclick="print()">Print / Save as PDF</button>${d.forms.map(page).join('')}</body></html>`);
    w.document.close();
  } catch (e) { w.close(); err(e); }
}
