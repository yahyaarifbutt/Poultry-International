# AI CODING AGENT PROMPT — Fiscal Year Management System
### Project: Poultry_DB (SQL Server — LAPTOPPC\SQLEXPRESS)

---

## ROLE

You are a senior full-stack developer AI agent working on an existing accounting/ERP application for a poultry business. Your job is to **add a Fiscal Year Management System** to the existing application.

## CRITICAL CONSTRAINT — READ FIRST

- **DO NOT modify, refactor, or break any existing business logic, calculations, workflows, or programming structure of the current application.**
- Only **add** the fiscal-year-related logic on top of the existing pages/tables listed below.
- Only touch the HTML pages explicitly listed in this document. Do not make changes to any other page unless it is a shared/common file (e.g., a shared JS validation file or a shared layout) that is required to implement this feature.
- All new logic must be additive, non-destructive, and backward compatible with existing data.

---

## DATABASE CONTEXT

- **Server:** `LAPTOPPC\SQLEXPRESS`
- **Database:** `Poultry_DB`

### Existing Tables (use only where actually needed — do not use tables that are not relevant to a task)

| Table | Purpose |
|---|---|
| Ledger | Central ledger of all transactions |
| Expense | Expense header |
| ExpenseDetail | Expense line items |
| Purchase | Purchase header |
| PurchaseDetail | Purchase line items |
| Sales | Sales header |
| SalesDetails | Sales line items |
| ReceiptVoucher | Receipt vouchers |
| PaymentVoucher | Payment vouchers |
| Inventory | Stock/inventory records |
| JournalVouchers | Journal voucher header |
| JournalVoucherDetail | Journal voucher line items |
| Payable | Supplier/payable ledger |
| Receivable | Customer/receivable ledger |
| Bank | Bank accounts master |
| BankTransaction | Bank transaction records only |

---

## PAGE → TABLE → DATE COLUMN MAPPING

All fiscal-year date validation must be applied to the following pages **only**, using the exact table and column shown:

| # | HTML Page | Table | Date Column | UI Label | Notes |
|---|---|---|---|---|---|
| 1 | add_sales.html | Sales | DeliveryChallanDate | Delivery Challan Date | |
| 2 | receipt.html | Receivable | VoucherDate | Voucher Date | |
| 3 | purchase_form.html | Purchase | InvoiceDate | Bill Date | |
| 4 | receipt_purchase.html | Payable | LineItemDate | Date | Validation required **inside line-item table rows** (each row's date individually) |
| 5 | expense_form.html | ExpenseDetail | InvoiceDate | Expense Date | |
| 6 | hatchery.html | Hatchery | HatchDate | Hatch Date | |
| 7 | journal_voucher.html | JournalVouchers | JVDate | Transaction Date | |
| 8 | vouchers_pay.html | JournalVouchers | JVDate | Transaction Date | |

Any **report/list page** that filters data by date range (e.g., Sale, Purchase, Expense, Journal Voucher, purchase_bill, receipt_purchase, receipt, etc.) must get a **Fiscal Year filter option**, not just raw date pickers (see Task 1B).

---

## TASK 1 — Real-Time Fiscal Year Validation on Date Fields

### 1A. Entry-form date fields (the 8 pages above)

- When a user selects/types a date in the mapped date field on any of the 8 pages above:
  - Check the date **in real time** (on `change`/`blur`, before submit) against the **currently active (open) Fiscal Year** in the database.
  - If the entered date falls **outside** the current active fiscal year range (before start date or after end date):
    - Block the entry.
    - Show a clear inline prompt/message, e.g.:
      > "❌ Selected date (dd-mm-yyyy) does not belong to the current active Fiscal Year (FY 2025–2026: 01-Jul-2025 to 30-Jun-2026). Please select a date within the current fiscal year."
  - Do **not** allow the date to be entered/saved outside the current fiscal year under any circumstance — **except** as governed by Task 3 (locking) and Task 4 (reopening).
  - For `receipt_purchase.html`, apply this check to **every date cell inside the dynamic line-item rows**, not just once per page — validate each row independently as it is added/edited.
- Implementation should reuse a **single shared validation function/API endpoint** (e.g., `checkFiscalYearDate(date)`) called from all 8 pages, instead of duplicating logic per page.
- Also validate again on the server side (API/backend) before saving — client-side validation alone is not sufficient.

### 1B. Report / List / Filter pages (date-range filters)

For pages where reports or lists are filtered by date (Sale, Purchase, Expense, Journal Voucher, purchase_bill, receipt_purchase, receipt, and any similar listing page):

- Add a **Fiscal Year filter dropdown** with these options:
  1. **Current Fiscal Year** (default selected)
  2. **Previous Fiscal Year**
  3. **Other** → when selected, reveal manual "From Date" / "To Date" pickers for a custom range
- Selecting "Current Fiscal Year" or "Previous Fiscal Year" should auto-fill the date range from the Fiscal Year master table and reload the list/report.
- This filter should not remove any existing filters already present on these pages — it is an **additional** option alongside existing ones.

---

## TASK 2 — Opening & Closing Balance System (Professional Accounting Style)

Implement a **professional-standard fiscal-year opening/closing system**, similar to standard accounting software, covering:

- **Customers** (Receivable)
- **Suppliers** (Payable)
- **Owner** (Capital/Equity accounts)
- **Employees**
- **Chart of Accounts** (general ledger heads)
- **Inventory** (stock quantities/valuation)

### Requirements

1. Each Fiscal Year record must store, per ledger account/partner/inventory item:
   - Opening Balance (brought forward from previous year's closing)
   - All transactions during the year (already captured via existing tables)
   - Closing Balance (computed at year-end)
2. Provide a **"Close Fiscal Year"** function that:
   - Calculates the closing balance of every account/customer/supplier/owner/employee/inventory item as of the fiscal year end date.
   - Freezes/locks that fiscal year (see Task 3).
   - Automatically **creates the next Fiscal Year** (if not already created) and **posts the closing balances as opening balances** for the new fiscal year.
3. This must work per-entity type:
   - Ledger/Chart of Accounts → opening/closing balance per account.
   - Receivable (Customers) → opening/closing balance per customer.
   - Payable (Suppliers) → opening/closing balance per supplier.
   - Owner/Capital accounts → opening/closing balance.
   - Employees (if they carry a running balance, e.g., advances) → opening/closing balance.
   - Inventory → opening/closing quantity and value per item.

---

## TASK 3 — Lock Entries Until Fiscal Year Is Closed

- While a Fiscal Year is **Open/Active**, all data entry (Sales, Purchase, Expense, Journal Voucher, Receipt, Payment, etc.) is allowed **only within that fiscal year's date range**.
- A user **cannot** post a transaction into a fiscal year that is already marked **Closed**.
- If a user tries to select/enter a date belonging to a closed fiscal year, block the action and show a message such as:
  > "⚠️ This Fiscal Year is closed. New entries are not allowed. Please contact Admin to reopen it if needed."
- This rule applies across all 8 mapped pages (Task 1) and any backend/API save action tied to those tables.

---

## TASK 4 — Reopen a Closed Fiscal Year

- Provide an **Admin-only** function: **"Reopen Fiscal Year."**
- When a closed fiscal year is reopened:
  - Its status changes back to **Active/Open**.
  - Entries become allowed again within that fiscal year's date range.
  - The system must **recalculate and update** the Opening Balances of the *next* fiscal year (and cascade forward if more years exist) after any new entries are made, so figures stay consistent across years.
  - Log this action (who reopened it, when, and why) for audit purposes.
- If the reopened year is edited and then re-closed, closing balances and next year's opening balances must be **recomputed and reposted** — not left stale.

---

## TASK 5 — Single Unified Fiscal Year Ledger Table

- All fiscal-year-wise opening/closing data should be maintained through **one central table** (e.g., `FiscalYearLedger` or similar — extend/use `Ledger` table structure logically), rather than creating separate opening/closing tables per module.
- This table should hold, at minimum:
  - Fiscal Year ID (linked to a Fiscal Year master table: Name, Start Date, End Date, Status [Open/Closed])
  - Account/Entity Type (Customer, Supplier, Owner, Employee, Chart of Account, Inventory Item)
  - Entity Reference ID (Customer ID / Supplier ID / Account ID / Inventory Item ID, etc.)
  - Opening Balance
  - Closing Balance
  - Last Updated Date/Time
  - Closed By / Reopened By (user reference)
- All modules (Sales, Purchase, Expense, Journal Voucher, Receipt, Payment) continue to post their transactions into their **existing** tables exactly as they do now — this unified table is only for maintaining the **opening/closing summary per fiscal year**, not for replacing existing transaction tables.

---

## TASK 6 — Role-Based Access for Closing Fiscal Year

- Only users with the **Admin role** can:
  - Close a Fiscal Year
  - Reopen a Fiscal Year
- All other roles can only **view** fiscal year status (Open/Closed) and are restricted from entering data into closed years (per Task 3).
- Enforce this both on the UI (hide/disable the Close/Reopen buttons for non-admins) and on the backend/API (reject the request server-side even if called directly).

---

## DELIVERABLES EXPECTED FROM THE AGENT

1. **Fiscal Year Master table** design (Id, Name, StartDate, EndDate, Status, CreatedBy, ClosedBy, ClosedDate, ReopenedBy, ReopenedDate).
2. **Unified Opening/Closing Ledger table** (Task 5) design.
3. Shared client-side + server-side **date validation logic** reusable across the 8 listed pages.
4. **Fiscal Year filter dropdown component** (Current / Previous / Other) reusable across all report/list pages.
5. **Close Fiscal Year** workflow (calculation + locking + auto-create next year + post opening balances).
6. **Reopen Fiscal Year** workflow (unlock + recalculation + audit log).
7. **Role-based permission checks** (Admin-only) for close/reopen actions, enforced client- and server-side.
8. No change to any existing calculation, page layout, or business logic outside of what is explicitly requested above.

---

## OUT OF SCOPE / DO NOT TOUCH

- Do not alter existing Sales, Purchase, Expense, Journal Voucher calculation logic.
- Do not change table structures of existing modules beyond adding necessary fiscal-year-related fields/relations if strictly required (e.g., a `FiscalYearId` foreign key) — and even then, only additive changes, never destructive ones.
- Do not modify pages other than the 8 listed entry pages and the report/list pages that use date filters.