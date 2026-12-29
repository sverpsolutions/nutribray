# Store & Inventory Management: audit, gaps and plan

29 Dec 2026. The audit itself changed no code or database; the fix in section 5 came after it. Based on reading the code and the local database structure; the screens were not re-tested and the live server was not inspected.

## Summary

Much of the request already exists. The plant store ledger (department stores, batches, QC hold, rejected stock, transfers, stock take, production issue) is the base to extend. A new inventory system would be a duplicate.

The main gaps are department indents, inward controls (excess approval, QC hold quantity), rate and value in the stock ledger, expiry on plant stock, ageing and ABC analysis, and mobile scanning.

Status key: **Yes** = available, **Part** = needs work, **No** = to be built.

## 1. Existing module audit and gap analysis

### Module 1: Masters

| Requirement | Status | What exists / what is missing |
|---|---|---|
| Item code, name, category, HSN, GST, units, barcode, min / max / reorder, supplier, active, image | Yes | Item Master (`products`, `product_barcodes`) |
| Secondary unit and conversion | Yes | `mfg_item_uoms`, carton packing master |
| Batch, expiry, FEFO flags on the item | Part | Fields exist. The plant ledger does not enforce them. |
| Store and warehouse | Yes | 13 department stores (`mfg_stores`), delivery plants, user-to-store restriction |
| Rack / shelf / bin | Part | Racking screens and tables exist, with their own quantities. Not linked to plant stock. |
| Department master | No | Department is typed text |
| Reason master | No | Reasons are typed text |

### Module 2: Indent and purchase

| Requirement | Status | What exists / what is missing |
|---|---|---|
| Department indent | Part | Purchase Requisition: number, department, priority, required date, attachment, approval. Missing: requested-by, available / reserved / net quantity on each line. |
| Approval states and rules | Part | Draft, Pending, Approved, Rejected, Converted. Management level by amount. Missing: partial approval, cancel, rules by department or quantity. |
| PO from indent | Part | One approved requisition becomes one whole PO. Missing: partial PO, several indents in one PO, ordered / received / pending per line. |
| Duplicate PO prevention | Yes | A converted requisition cannot be converted again |
| PO approval, revision, cancel | Yes | Three levels, revision history, permissions |

### Module 3: GRN

| Requirement | Status | What exists / what is missing |
|---|---|---|
| GRN against approved PO, partial receipt, pending quantity | Yes | |
| Batch, mfg / expiry date, invoice, attachments | Yes | |
| Vehicle and challan number | Part | Not clearly on the plant GRN form; to be confirmed on screen |
| Excess receipt | Part | Always blocked against a PO. No approval or tolerance route. A GRN without a PO has no such limit. |
| Stock held until QC | Yes | Saved GRNs go to the Quarantine store |

### Module 4: QC and purchase return

| Requirement | Status | What exists / what is missing |
|---|---|---|
| Accept / reject with parameters, temperature, lot, COA | Yes | Incoming QC. Failed checks need a manager to accept. |
| **Hold quantity**, sample quantity, photos | No / Part | Accepted + rejected must equal received, and QC on a line happens once. An attachment field exists. |
| Accepted and rejected stock kept apart | Yes | Separate stores; only usable stores can issue |
| Purchase return and debit note | Part | Exists with GST. No approval step or return challan. |

### Module 5: Issue, return, transfer

| Requirement | Status | What exists / what is missing |
|---|---|---|
| Issue against production order / BOM | Yes | Batch, partial issue, limit by requirement and reservation |
| Issue against department requisition, maintenance, general | No | |
| Material return | Part | Recorded in the production report. No separate return slip against an issue number. |
| Store-to-store transfer with approval | Yes | |
| Dispatch, in transit, receipt confirmation | No | Approval moves the stock in one step |
| Rack-to-rack, bin-to-bin | No | Depends on rack / bin linking |

### Module 6: Stock control

| Requirement | Status | What exists / what is missing |
|---|---|---|
| Physical, available, reserved, QC, rejected quantities | Yes | Department stock reports |
| Hold, in-transit quantities | No | Follows Hold and two-step transfer |
| Stock verification with approval | Yes | Stock take: blind count, recount, manager approval, gain / loss posting. Missing: difference value. |
| Adjustment (damage, expiry, increase, decrease) | Part | Stock take, opening stock, damage approval, scrap disposal. No single adjustment document with approval. |
| Negative stock blocked | Yes (plant) | Row locks and a database constraint. The older outlet stock depends on a setting. |

### Module 7: Alerts and tracking

| Requirement | Status | What exists / what is missing |
|---|---|---|
| Low stock | Part | Dashboard count and material planning. No max alert, reorder suggestion list or department shortage. |
| Batch and movement history | Yes | Batch numbers in the ledger, traceability screen |
| FIFO / FEFO suggestion | Part | FIFO used internally for work-in-progress. No FEFO suggestion or override reason at issue. |
| Expiry alerts | Part | Expiry dashboard reads the older batch tables. Plant stock carries a batch number with no expiry date. |

### Module 8: Reports

| Report | Status |
|---|---|
| Current, item, store-wise stock; stock ledger; movement | Yes |
| Issue and return; consumption by production order; batch-wise; dispatch | Yes |
| PO vs GRN, purchase item register, transfer register | Yes (the transfer register covers the older outlet transfers) |
| Category, warehouse, rack / bin stock; valuation | Part |
| Pending indent, PO, GRN, QC; purchase return; expiry (plant); reorder; department consumption | No or Part |
| Excel and print | Yes (Report Center). PDF is through print. |
| Common filters, search, pagination | Part: each report has only some filters |

### Module 9: Analysis

| Requirement | Status |
|---|---|
| Slow / non-moving, stock ageing, ABC | No |
| Job work | Part: printing job work tracks vendor, issue, receipt, pending, overdue, reconciliation. No job-work charges; tins only. |

### Module 10: Rights and audit

| Requirement | Status |
|---|---|
| Module-wise and action-wise permissions | Yes. Post and Reverse are limited by role, not separate permissions. |
| Audit trail with old / new value, user, IP | Yes. Not every action records old and new values. |
| No physical deletion of posted entries | Yes for plant ledger (reversal entries) |

### Module 11: Barcode and mobile

| Requirement | Status |
|---|---|
| Barcode data, label libraries, camera scanning library | Part: a quick-scan screen exists but is not in the manufacturing menu |
| Mobile screen | Part: approvals, stock take counting, transfers |
| Mobile GRN, QC, issue, return, scan counting | No |

## 2. Database reuse plan

| Need | Reuse | Addition |
|---|---|---|
| Stock movement | `mfg_stock`, `mfg_stock_txns` | `rate`, `value` columns; expiry per batch |
| Stores | `mfg_stores`, `mfg_user_stores` | Plant on each store; bin table linked to it |
| Indent | `pr_headers`, `pr_items`, `pr_approvals` | Indent type, store, per-line ordered / issued quantities; line-to-PO link (`po_items.pr_item_id` exists) |
| GRN and QC | `unit_wise_purchases` and items, `qc_inspections`, `qc_results` | Hold quantity, sample quantity, excess approval |
| Return | `unit_wise_purchase_returns` | Approval status, challan number |
| Issue / return / adjustment | Ledger entries | Small header and line tables for issue slips, return slips and adjustments |
| Transfer | `mfg_transfers` | Dispatch and receipt states, in-transit store |
| Departments, reasons | None | Two small masters |
| Approvals | `approval_requests`, `approval_policies` | New request types only |
| Reports | Report Center engine | New report definitions |

## 3. Development plan and recommended sequence

This changes the order in the request in one way: fixes and the ledger foundation come first, because valuation, expiry, ageing and ABC all depend on them.

| Phase | Content |
|---|---|
| 0 | Purchase return defect (fixed); confirm the questions in section 6 |
| 1 | Foundation: rate and value, expiry per batch, plant per store, department and reason masters |
| 2 | Department indent: stock visibility, approval, partial PO, pending quantities, direct issue from stock |
| 3 | GRN and QC: excess approval and tolerance, Hold stock, sample quantity, purchase return approval and challan |
| 4 | Issue and return slips (department, maintenance, general), FIFO / FEFO suggestion |
| 5 | Adjustment document, two-step transfer, rack / bin |
| 6 | Alerts and reports, store dashboard |
| 7 | Ageing, slow-moving, ABC, job-work charges |
| 8 | Barcode and mobile screens |

Each phase is delivered with its test cases, using the 100 received / 80 accepted / 10 rejected / 10 hold scenario from the request. Database backup before every migration.

## 4. Potential conflicts with existing modules

1. **Two stock records.** Older outlet stock (`outlet_stock`, `stock_ledger`, `products.stock_qty`) and the plant ledger (`mfg_stock`). GRN posts to the first and QC moves quantity to the second. All new store work should use the plant ledger.
2. **Stock is not separated by plant.** Manesar and Basai are delivery addresses on the PO; the stores are not per plant.
3. **Two batch systems.** `product_batches` (expiry dashboard) and batch numbers in the plant ledger.
4. **Racking** keeps its own quantity (`rack_inventory`). Linking it must not create a third balance.
5. **Old stock take and transfer screens** (outlet based) still exist beside the plant ones. They should stay hidden, not be extended.
6. **Production issue** has its own rules (BOM limit, reservations). General issue must respect reservations so it cannot take stock promised to an order.

## 5. Defect found during the audit (fixed, not yet deployed)

**Returning accepted material to a supplier did not reduce plant store stock**, and the company stock total was reduced a second time. Reproduced in a rolled-back test and fixed in `purchase_returns_service.py`. A return is now refused when the material has already been used.

Debit notes for accepted material made before this fix are not corrected: check those items with a stock take. A supplier return entered without a GRN still does not touch plant stores.

## 6. Decisions from the store team (29 Dec 2026)

1. Manesar and Basai hold stock separately.
2. Rack / bin tracking is needed from the start.
3. Excess receipt: at most 5%, with the limit settable by the user within that.
4. Indent approval: to be settable by the user (read from the reply; to be confirmed).
5. Valuation: weighted average.
6. Mobile phone camera first; hardware scanners only if needed later.

Still needed: which stores exist at Basai, and the rack / shelf / bin codes of each store.

## 7. Progress (29 Dec 2026, built and tested locally, not deployed)

Built:

- Weighted average rate and value per item and plant; batch expiry on plant stock.
- Department indent: stock visibility, issue from stock (oldest expiry first), partial PO, pending quantities.
- Excess receipt limit up to 5% (manager or admin only), QC hold quantity, sample quantity.
- Store Desk: maintenance / general / sample issue slips, returns, adjustments with approval, rack / bin labels, camera barcode scan.
- Transfer between plants waits In Transit until receipt is confirmed.
- Reports (Report Center): pending indent, PO and QC, purchase returns, expiry, reorder, consumption, ageing and slow-moving, ABC.
- Basai: one store, with its own QC hold and rejected areas; its GRNs are inspected and stored at Basai.

Not built:

- Basai bin codes (typed by the team in Store Desk).
- Purchase return approval step and return challan.
- Several indents combined into one PO; partial approval of an indent.
- Department and reason masters: department stores and fixed reason lists are used instead.
- Alerts as notifications, and a separate store dashboard (the reports above cover the lists).
- Job-work charges; job work for items other than tins.
- Separate phone screens for GRN and QC (the normal screens are used). The camera scan has not been tried on a phone.

Indent approval uses the existing requisition levels: the management amount limit and self-approval rule are settings; the roles per level are fixed.
