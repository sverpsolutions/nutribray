# Sample Management, Purchase Requisition & QC — analysis and plan

Status: stages 1–6 built.

Changes in behaviour after deploying:
- A saved GRN goes straight into the Quarantine store. It is available only after PO QC releases it. GRNs saved earlier and still pending QC work as before.
- A PO is created as "pending approval" unless the user has PO approve permission.
- A GRN cannot be returned to the supplier until QC is recorded.

Not built: e-mail / WhatsApp reminders (overdue feedback shows in red on screen), a separate store-release step after QC (QC releases directly).
Your document stops in Phase 9 (Temperature Check) after "Required Temperature". This plan covers Phases 1–9 and the menu list; the rest is needed before stages 5 and 6 are final.

## 1. The existing software

The ERP is **not PHP**. It is FastAPI (Python) + PostgreSQL + React/TypeScript. The module is built inside it, on the same stack.

| Need | Already there | What we do |
|---|---|---|
| Item, supplier, customer masters | `products`, `suppliers`, `customers` | Reuse |
| Purchase Order | `po_headers`, `po_items`, approval, vendor e-mail | Reuse; add link to PR and spec snapshot |
| GRN | `unit_wise_purchases`, `unit_wise_purchase_items`; cannot receive more than PO pending qty | Reuse |
| Incoming QC | Built: accept / reject per GRN line, rejected store, debit note | Extend with parameters, temperature, photos |
| Quarantine / Rejected stores | Plant stores of kind `QC` and `REJECTED`, with a ledger that cannot be edited | Reuse |
| Approvals | `approval_policies` / `approval_requests`: approver roles, no self-approval, amount limit (one level) | Reuse; add levels for PR |
| Users, roles | Department roles and per-module permissions | Add modules `samples`, `requisition` |
| Audit log | `write_audit` | Reuse |
| Document numbers | `next_doc` gives `SMP-2026-00001` format | Reuse |
| Temperature | `temperature_category_master` has names only (Ambient, Chilled, Frozen) | Add min / max °C |
| Reminders | E-mail through Microsoft 365 exists; no WhatsApp | In-app alerts + e-mail |
| Purchase Requisition | None | New |
| Sample management | None | New |

## 2. Gaps found that affect the requirement

1. **GRN adds stock immediately.** Saving a GRN raises company and location stock. QC only stops it reaching the plant. Your Phase 8 says received stock must not be available first, so GRN has to post into the Quarantine store, and QC releases it from there.
2. **A PO can be created already approved.** The create-PO API accepts `status = approved` from the caller. "PO must be approved" needs this closed.

## 3. New database objects

| Table | Holds |
|---|---|
| `smp_requests` | Sample request header, status, feedback days, dispatch and due dates |
| `smp_items` | Each sample: name, optional item code, qty, UOM, QC status, feedback status, spec revision |
| `smp_status_history` | Every status change: who, when, remark |
| `smp_feedback` | One row per feedback round |
| `qc_parameters` | Parameter master: name, type, unit, dropdown options |
| `smp_item_parameters` | Expected value, min, max per sample item |
| `qc_inspections`, `qc_results` | One structure for both sample QC and PO QC |
| `pr_headers`, `pr_items`, `pr_approvals` | Requisition and its approval levels |
| `temperature_checks` | Reading, required range, pass / fail, linked to a GRN line |
| `attachments` | Files and photos for any of the above |

New columns: `po_headers.pr_id`; `po_items.pr_item_id`, `smp_item_id`, `spec_snapshot`, `spec_revision`; `temperature_category_master.min_c`, `max_c`.

All additions. No existing column is changed or removed, so old records keep working.

## 4. Menu

New section **Sample & Quality Management** with your 17 entries. The existing Incoming QC and Batch Approval screens move into it. Quarantine Stock, QC Approval and Rejected Material are filtered views of data that already exists, not separate modules.

## 5. Build order

Each stage is usable on its own and can be deployed before the next.

| Stage | Contents | Your phases |
|---|---|---|
| 1 | Menu, permissions, Sample Request, Sample Register, status history, attachments | 2, 3 |
| 2 | Customer feedback: due date (default 2 days), rounds, overdue in red, pending list. Never auto-approves | 4 |
| 3 | Parameter master, Sample QC with automatic pass / fail, reinspection needs authority | 5 |
| 4 | Purchase Requisition from an approved sample, multi-level approval, PO from PR, spec change needs re-approval | 6, 7 |
| 5 | GRN into Quarantine, PO QC with parameters and temperature, store release | 8, 9 |
| 6 | Dashboard, sample and QC reports, settings | rest (awaiting your text) |

## 6. Assumptions (change any)

- A sample needs both customer approval and QC pass before a PR; either can come first.
- PR approval: Department → Purchase Manager → Management only above an amount you set (off by default).
- No WhatsApp until you have a provider.
