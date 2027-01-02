import { Fragment, useState } from 'react';
import { useNavigate } from 'react-router-dom';

type Step = [who: string, what: string, to: string];
// the plant flow, top to bottom, as the screens work today; edit here when a screen changes
const FLOW: [title: string, steps: Step[], note?: string][] = [
  ['Order and plan', [
    ['1. Orders', 'Customer order entered and approved', '/manufacturing/customer-orders'],
    ['2. PPC', 'Material planning: what is short', '/manufacturing/material-planning'],
    ['2. PPC', 'Production planning', '/manufacturing/planning'],
  ]],
  ['Buy', [
    ['Any department', 'Indent / requisition, then approval', '/requisitions'],
    ['3. Purchase', 'Purchase order, then PO approval', '/purchases/po'],
    ['4. Store', 'GRN: material received', '/purchases/grn/new'],
  ], 'Received material is held. It cannot be used until QC.'],
  ['Check', [
    ['5. QA/QC', 'Incoming QC', '/manufacturing/qc/incoming'],
    ['Accepted', 'Goes into the store', '/manufacturing/stores'],
    ['Rejected', 'Returned to the supplier', '/purchase-returns/create'],
  ], 'Quantity neither accepted nor rejected stays on hold.'],
  ['Make', [
    ['6. Production', 'Manufacturing order, reserve material', '/manufacturing/production'],
    ['4. Store', 'Issue material to production', '/manufacturing/production'],
    ['6. Production', 'Report used, damaged, returned and output', '/manufacturing/production'],
    ['5. QA/QC', 'Batch approval', '/manufacturing/qc'],
  ]],
  ['Pack and send', [
    ['7. Packing', 'Tin printing job work and artwork', '/manufacturing/printing'],
    ['8. FG Store', 'Finished goods stock', '/manufacturing/stores?kind=FINISHED'],
    ['1. Orders', 'Reserve, send to billing, dispatch', '/manufacturing/customer-orders'],
  ]],
];

type Task = [task: string, how: string, to: string];
const DEPTS: [name: string, tasks: Task[]][] = [
  ['Orders', [
    ['Take a customer order', 'Enter the order and press Approve order.', '/manufacturing/customer-orders'],
    ['Dispatch', 'Reserve finished goods, issue to billing / dispatch, then Dispatch & print note. Only dispatch takes goods out of stock.', '/manufacturing/customer-orders'],
  ]],
  ['PPC', [
    ['Find shortages', 'Material planning compares the BOM requirement with usable stock. Create draft purchase orders from it, one per supplier.', '/manufacturing/material-planning'],
    ['Plan production', 'Plan what is to be made and reserve materials.', '/manufacturing/planning'],
  ]],
  ['Purchase', [
    ['Create a PO', 'Choose supplier, delivery plant (Manesar or Basai) and items, then submit for approval.', '/purchases/po/create'],
    ['Approve a PO', 'Approvers open PO Approvals and approve or reject.', '/purchases/po-approvals'],
    ['Order from an indent', 'Open the approved requisition, choose supplier and plant, enter the quantity to order now and create the PO. The rest stays pending.', '/requisitions'],
    ['Return to supplier', 'Pick the GRN and the quantity. Rejected quantity goes back first. A debit note is made.', '/purchase-returns/create'],
  ]],
  ['Store', [
    ['Receive material (GRN)', 'Pick the supplier and the PO, enter invoice number, plant received at, quantity, batch and expiry, then save. Material waits for QC.', '/purchases/grn/new'],
    ['Department indent', 'Raise a requisition and choose “Indent for department store”. After approval, issue from Store Desk → Department indents.', '/requisitions'],
    ['Issue, return, adjustment', 'Store Desk: issue for maintenance / general / sample, return against an issue slip, or send an adjustment for manager approval.', '/manufacturing/store-desk'],
    ['Transfer between stores', 'Department Stores → New Transfer. It moves after approval. Between Manesar and Basai it stays In Transit until the receiver presses Confirm receipt.', '/manufacturing/stores'],
    ['Rack / bin', 'Store Desk → Rack / bin: type the location against each item.', '/manufacturing/store-desk'],
    ['Count stock', 'Stock Take: count, recount if needed, then manager approval.', '/manufacturing/stock-take'],
  ]],
  ['QA / QC', [
    ['Incoming QC', 'Waiting for QC → Record QC. Enter accepted, rejected and sample quantity, test remarks and temperature. The balance stays on hold.', '/manufacturing/qc/incoming'],
    ['Finished batch QC', 'Approve, reject or send for rework each output.', '/manufacturing/qc'],
    ['Trace a batch', 'Batch Traceability shows where a batch came from and where it went.', '/manufacturing/traceability'],
    ['Samples', 'Sample request, customer feedback and sample QC. An approved sample can become a requisition.', '/samples'],
  ]],
  ['Production', [
    ['BOM', 'Each product needs an approved Bill of Materials before an order can be made.', '/manufacturing/boms'],
    ['Run an order', 'Create order → Approve → Reserve materials → Release for production → Issue material → Post production report → Complete order.', '/manufacturing/production'],
  ]],
  ['Packing', [
    ['Tin printing', 'Send plain tins on a printing job, Approve & issue, then post each receipt. Only accepted printed tins become usable.', '/manufacturing/printing'],
    ['Artwork and specs', 'Keep brands, artwork and packing specifications.', '/manufacturing/masters'],
  ]],
  ['FG Store', [
    ['Finished stock and expiry', 'See finished goods and what is near expiry.', '/manufacturing/stores?kind=FINISHED'],
  ]],
  ['Management', [
    ['Daily view', 'Plant Dashboard: shortages, overdue orders and pending approvals.', '/manufacturing/plant'],
    ['Reports', 'Reports: pending indent, PO and QC, reorder, expiry, consumption, ageing, ABC and printing job work.', '/reports'],
  ]],
];

export default function PlantGuide() {
  const [dept, setDept] = useState(0);
  const go = useNavigate();
  const box = 'text-left rounded-lg border border-slate-200 bg-white px-3 py-2 hover:border-primary w-full sm:w-52';
  return (
    <div className="p-4 sm:p-6 max-w-5xl mx-auto space-y-8">
      <section>
        <h2 className="text-lg font-semibold text-slate-900 mb-1">Work flow</h2>
        <p className="text-sm text-slate-500 mb-3">From customer order to dispatch. Tap a box to open that screen.</p>
        {FLOW.map(([title, steps, note], n) => (
          <Fragment key={title}>
            {n > 0 && <div className="text-center text-slate-400" aria-hidden>↓</div>}
            <div className="rounded-xl bg-slate-100 p-3">
              <div className="text-sm font-semibold text-slate-700 mb-2">{title}</div>
              <div className="flex flex-wrap items-stretch gap-2">
                {steps.map(([who, what, to], i) => (
                  <Fragment key={what}>
                    {i > 0 && <span className="hidden sm:flex items-center text-slate-400" aria-hidden>{who === 'Rejected' ? 'or' : '→'}</span>}
                    <button className={box} onClick={() => go(to)}><span className="block text-xs text-slate-500">{who}</span><span className="text-sm font-medium text-slate-800">{what}</span></button>
                  </Fragment>
                ))}
              </div>
              {note && <div className="text-xs text-slate-500 mt-2">{note}</div>}
            </div>
          </Fragment>
        ))}
      </section>
      <section>
        <h2 className="text-lg font-semibold text-slate-900 mb-3">Department guide</h2>
        <div className="flex flex-wrap gap-2 mb-3">
          {DEPTS.map(([name], i) => <button key={name} onClick={() => setDept(i)}
            className={`px-3 py-1.5 rounded-md text-sm font-semibold border ${i === dept ? 'bg-primary text-white border-primary' : 'bg-white text-slate-700 border-slate-300'}`}>{name}</button>)}
        </div>
        <ol className="bg-white border border-slate-200 rounded-lg divide-y divide-slate-100">
          {DEPTS[dept][1].map(([task, how, to], i) => (
            <li key={task} className="flex flex-wrap items-center gap-3 px-3 py-3">
              <span className="text-sm text-slate-400 w-5">{i + 1}</span>
              <div className="flex-1 min-w-[220px]"><div className="text-sm font-semibold text-slate-800">{task}</div><div className="text-sm text-slate-600">{how}</div></div>
              <button className="text-sm text-indigo-700 hover:underline" onClick={() => go(to)}>Open screen</button>
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
