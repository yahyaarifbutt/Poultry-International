"""
modules/expense/routes.py
Expense blueprint with expense recording.
"""
import pyodbc
import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app, session
from extensions import get_db_connection, login_required, role_required, paginate_query, save_attachments_for, delete_active_form_draft, load_farms
from utils.fiscal_year import fiscal_year_required
from datetime import datetime
from decimal import Decimal
expense_bp = Blueprint('expense', __name__)

@expense_bp.route('/add_expense', methods=['GET', 'POST'])
@login_required
@fiscal_year_required("expenseDate", redirect_endpoint="add_expense")
def add_expense():
    conn = get_db_connection()
    cursor = conn.cursor()

    # --- ADD THIS HELPER FUNCTION HERE ---
    def generate_legacy_voucher_no(db_cursor, year):
        prefix = 'EXP'
        suffix = str(year)
        
        # Lock the table to prevent concurrent users from getting the same number
        db_cursor.execute("""
            SELECT TOP 1 LegacyVoucherNo
            FROM Expense WITH (UPDLOCK, HOLDLOCK)
            WHERE LegacyVoucherNo LIKE ? AND LegacyVoucherNo LIKE ?
            ORDER BY ExpenseID DESC
        """, (f"{prefix}%", f"%{suffix}"))
        
        row = db_cursor.fetchone()
        
        if not row or not row[0]:
            # First expense of the year!
            return f"{prefix}000001{suffix}"
            
        last_vno = row[0]
        try:
            # Slice off "EXP" from the front and "YYYY" from the back
            # Example: EXP0000012026 -> slices to 000001 -> converts to int 1
            num_part = int(last_vno[len(prefix):-len(suffix)])
            next_num = num_part + 1
        except Exception:
            next_num = 1
            
        # Format: EXP + 6-digit padded number + YYYY (e.g., EXP0000022026)
        return f"{prefix}{next_num:06d}{suffix}"
    # ---------------------------------------

    farms = load_farms()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Partner Type'
        ORDER BY ParameterName
    """)
    partner_types = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Status'
        ORDER BY ParameterName
    """)
    statuses = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    cursor.execute("""
        SELECT p.PartnerID, p.PartnerName, p.ContactNo
        FROM Partners p
        JOIN Parameter par ON p.PartnerTypeID = par.ParameterID
        WHERE par.ParameterCategory = 'Partner Type'
          AND par.ParameterName = 'Supplier'
    """)
    suppliers = cursor.fetchall()

    cursor.execute("""
        SELECT coa.AccountID, coa.AccountName
        FROM ChartOfAccounts coa
        JOIN Parameter par ON coa.AccountTypeID = par.ParameterID
        WHERE par.ParameterCategory = 'Account Type'
          AND par.ParameterName = 'Expense'
          AND coa.ParentAccountID IS NOT NULL
        ORDER BY coa.AccountName
    """)
    accounts = cursor.fetchall()

    cursor.execute("SELECT InventoryID, ItemDescription FROM Inventory")
    inventory = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Mode of Payment'
        ORDER BY ParameterName
    """)
    payment_modes = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID AS id, ParameterName AS name
        FROM Parameter
        WHERE ParameterCategory = 'Account Type'
        ORDER BY ParameterName
    """)
    account_groups = cursor.fetchall()

    
    cursor.execute("SELECT BankID, BankName FROM Banks ORDER BY BankName")
    banks = cursor.fetchall()

    cursor.execute("""
        SELECT ca.AccountID AS id, ca.AccountName AS name
        FROM ChartOfAccounts ca
        JOIN Parameter pt ON pt.ParameterID = ca.AccountTypeID
        WHERE pt.ParameterCategory = 'Account Type'
        ORDER BY ca.AccountName
    """)
    parent_accounts = cursor.fetchall()

    cursor.execute("""
        SELECT PartnerID, PartnerName
        FROM Partners
        WHERE PartnerTypeID IN (14, 15)
        ORDER BY PartnerName
    """)
    partners = [tuple(row) for row in cursor.fetchall()]

    cursor.execute("""
        SELECT EmployeeID, EmployeeName
        FROM Employees
        ORDER BY EmployeeName
    """)
    employees = [tuple(row) for row in cursor.fetchall()]

    def parse_expense_date(raw_date):
        from datetime import datetime, date

        if raw_date and raw_date.strip():
            raw_date = raw_date.strip()
            for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y"):
                try:
                    return datetime.strptime(raw_date, fmt).date()
                except ValueError:
                    continue

        return date.today()

    def get_payment_account_id(mop_name: str):
        if not mop_name:
            return None

        mop = mop_name.strip().lower()

        if mop == "cash":
            return 10005

        if mop in ("bank", "online"):
            return 10006

        return None

    if request.method == 'POST':
        try:
            conn.autocommit = False
            from datetime import date

            today = date.today()

            expense_dates = request.form.getlist('expenseDate')
            if not expense_dates:
                expense_dates = request.form.getlist('expenseDate[]')

            expense_date = today
            for raw_date in expense_dates:
                if raw_date and raw_date.strip():
                    expense_date = parse_expense_date(raw_date)
                    break
            
            legacy_voucher_no = generate_legacy_voucher_no(cursor, expense_date.year)
            vicinity_id = request.form.get('farm_id') or None
            notes = request.form.get('notes') or None
            tax_amount = float(request.form.get('taxAmount') or 0)
            total_amount = float(request.form.get('grandTotal') or 0)
            status_id = int(request.form.get('expense_status') or 9101)

            # --- HARDCODED HEADER VALUES ---
            mop_id = 27 
            balance = 0
            bank_id = None
            cheque_no = None

            # =========================
            # INSERT EXPENSE HEADER
            # =========================
            cursor.execute("""
                SET NOCOUNT ON;
                INSERT INTO Expense
                    (VicinityID, BankID, [Date], ModeOfPaymentID, ChequeNo, BalanceAmount, TotalAmount, Notes, TaxAmount, StatusID, LegacyVoucherNo)
                VALUES (?,?,?,?,?,?,?,?,?,?,?);
                SELECT CAST(SCOPE_IDENTITY() AS BIGINT) AS ExpenseID;
            """, (vicinity_id, bank_id, expense_date, mop_id, cheque_no, balance, total_amount, notes, tax_amount, status_id, legacy_voucher_no))

            expense_id_row = cursor.fetchone()
            if not expense_id_row or expense_id_row[0] is None:
                raise RuntimeError("Failed to retrieve ExpenseID after insert.")

            expense_id = int(expense_id_row[0])

            # =========================
            # ATTACHMENTS
            # =========================
            files = request.files.getlist('attachments')
            if files:
                save_attachments_for(
                    cursor=cursor, ref_type='E', ref_id=expense_id, request_files=files,
                    doc_date=expense_date, ref_code=f"E{expense_id}", attach_column_name='AttachID'
                )

            # =========================
            # DETAIL ROWS
            # =========================
            items_desc = request.form.getlist('ItemDescriptions[]')
            items_acc_id = request.form.getlist('DetailAccountID[]')
            items_party = request.form.getlist('PartyOrEmployee[]')
            items_amt = request.form.getlist('Amount[]')
            items_qty = request.form.getlist('Quantity[]')
            
            # --- NEW ROW LEVEL LISTS ---
            items_pay_mode = request.form.getlist('PaymentMode[]')
            items_bank_id = request.form.getlist('BankID[]')

            row_count = len(items_desc)

            for i in range(row_count):
                detail_date_raw = expense_dates[i] if i < len(expense_dates) else None
                detail_invoice_date = parse_expense_date(detail_date_raw) if detail_date_raw else expense_date

                desc = items_desc[i] if i < len(items_desc) else None
                acc_id = items_acc_id[i] if i < len(items_acc_id) else None
                party_value = items_party[i] if i < len(items_party) else None
                amount_raw = items_amt[i] if i < len(items_amt) else 0
                qty_raw = items_qty[i] if i < len(items_qty) else None

                # --- EXTRACT ROW PAYMENT LOGIC ---
                row_pay_mode = items_pay_mode[i] if i < len(items_pay_mode) else 'Cash'
                row_bank_id = items_bank_id[i] if i < len(items_bank_id) and items_bank_id[i] else None
                
                # Clear bank ID if Cash was selected
                if row_pay_mode == 'Cash':
                    row_bank_id = None

                amount = float(amount_raw or 0)
                try:
                    qty = int(qty_raw) if qty_raw not in (None, "", "null") else 1
                except Exception:
                    qty = 1

                if qty <= 0: qty = 1
                line_total = round(qty * amount, 2)

                emp_id = None
                line_partner_id = None

                if party_value:
                    if party_value.startswith("partner_"):
                        line_partner_id = int(party_value.split("_")[1])
                    elif party_value.startswith("employee_"):
                        emp_id = int(party_value.split("_")[1])

                # ==========================================
                # INSERT EXPENSE DETAIL & GET ID
                # ==========================================
                cursor.execute("""
                    SET NOCOUNT ON;
                    INSERT INTO ExpenseDetail
                        (ExpenseID, AccountID, ItemDescription, DebitAmount, EmployeeID, PartnerID, Quantity, InvoiceDate, BankID)
                    VALUES (?,?,?,?,?,?,?,?,?);
                    SELECT CAST(SCOPE_IDENTITY() AS INT);
                """, (
                    expense_id, int(acc_id) if acc_id else None, (desc or "").strip() or None, 
                    amount, emp_id, line_partner_id, qty, detail_invoice_date, row_bank_id
                ))
                
                # Fetch the ID of the row we just inserted
                expense_detail_id = cursor.fetchone()[0]

                if line_total > 0:
                    # 1. Debit Ledger Row (Expense)
                    cursor.execute("""
                        INSERT INTO Ledger
                            (ReferenceID, [Date], VoucherNo, ModeOfPayment, AccountID, DebitAmount, CreditAmount, PartnerID, LedgerDate, VoucherDate, Description, Tran_type)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        expense_id, detail_invoice_date, legacy_voucher_no, mop_id, int(acc_id) if acc_id else None, 
                        line_total, 0, line_partner_id, detail_invoice_date, detail_invoice_date, (desc or "").strip() or None, 'E'
                    ))

                    # 2. Credit Ledger Row (Payment per row)
                    payment_account_id = 10005 if row_pay_mode == "Cash" else 10006
                    payment_desc = f"Expense Payment - {row_pay_mode}"

                    cursor.execute("""
                        INSERT INTO Ledger
                            (ReferenceID, [Date], VoucherNo, ModeOfPayment, AccountID, DebitAmount, CreditAmount, PartnerID, LedgerDate, VoucherDate, Description, Tran_type)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        expense_id, detail_invoice_date, legacy_voucher_no, mop_id, payment_account_id, 
                        0, line_total, None, detail_invoice_date, detail_invoice_date, payment_desc, 'E'
                    ))

                    # 3. BankTransaction Insertion (ONLY if Bank is selected)
                    if row_pay_mode == 'Bank' and row_bank_id:
                        safe_partner_id = line_partner_id if line_partner_id is not None else 0
                        
                        cursor.execute("""
                            INSERT INTO BankTransaction 
                                (BankID, Description, DRAmount, CRAmount, PartnerID, TransactionDate, ReferenceID)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        """, (
                            row_bank_id,
                            (desc or "Expense Bank Payment").strip()[:100],
                            line_total,
                            0,
                            safe_partner_id,
                            detail_invoice_date,
                            str(expense_detail_id)
                        ))


            conn.commit()

            delete_active_form_draft(cursor, "add_expense")
            conn.commit()

            flash("Expense recorded successfully!", "success")
            return redirect(url_for('add_expense', saved='1'))
         


        except Exception as exc:
            conn.rollback()
            flash(f"Error saving expense: {exc}", "danger")
            return redirect(url_for('add_expense'))

        finally:
            conn.close()

    conn.close()

    return render_template(
        'expense_form.html',
        farms=farms,
        suppliers=suppliers,
        accounts=accounts,
        inventory=inventory,
        payment_modes=payment_modes,
        account_groups=account_groups,
        parent_accounts=parent_accounts,
        partners=partners,
        employees=employees,
        partner_types=partner_types,
        statuses=statuses,
        cities=cities,
        banks=banks,
        edit_mode=False
    )


@expense_bp.route('/edit_expense/<int:expense_id>', methods=['GET', 'POST'])
@login_required
def edit_expense(expense_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    farms = load_farms()

    # =========================
    # LOOKUPS
    # =========================
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Partner Type'
        ORDER BY ParameterName
    """)
    partner_types = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Status'
        ORDER BY ParameterName
    """)
    statuses = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    cursor.execute("""
        SELECT p.PartnerID, p.PartnerName, p.ContactNo
        FROM Partners p
        JOIN Parameter par ON p.PartnerTypeID = par.ParameterID
        WHERE par.ParameterCategory = 'Partner Type'
          AND par.ParameterName = 'Supplier'
    """)
    suppliers = cursor.fetchall()

    cursor.execute("""
        SELECT coa.AccountID, coa.AccountName
        FROM ChartOfAccounts coa
        JOIN Parameter par ON coa.AccountTypeID = par.ParameterID
        WHERE par.ParameterCategory = 'Account Type'
          AND par.ParameterName = 'Expense'
          AND coa.ParentAccountID IS NOT NULL
        ORDER BY coa.AccountName
    """)
    accounts = cursor.fetchall()

    cursor.execute("SELECT InventoryID, ItemDescription FROM Inventory")
    inventory = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Mode of Payment'
        ORDER BY ParameterName
    """)
    payment_modes = cursor.fetchall()

    cursor.execute("SELECT BankID, BankName FROM Banks ORDER BY BankName")
    banks = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID AS id, ParameterName AS name
        FROM Parameter
        WHERE ParameterCategory = 'Account Type'
        ORDER BY ParameterName
    """)
    account_groups = cursor.fetchall()

    cursor.execute("""
        SELECT ca.AccountID AS id, ca.AccountName AS name
        FROM ChartOfAccounts ca
        JOIN Parameter pt ON pt.ParameterID = ca.AccountTypeID
        WHERE pt.ParameterCategory = 'Account Type'
        ORDER BY ca.AccountName
    """)
    parent_accounts = cursor.fetchall()

    cursor.execute("""
        SELECT PartnerID, PartnerName
        FROM Partners
        ORDER BY PartnerName
    """)
    partners = [tuple(row) for row in cursor.fetchall()]

    cursor.execute("""
        SELECT EmployeeID, EmployeeName
        FROM Employees
        ORDER BY EmployeeName
    """)
    employees = [tuple(row) for row in cursor.fetchall()]

    def parse_expense_date(raw_date):
        from datetime import datetime, date

        if raw_date and raw_date.strip():
            raw_date = raw_date.strip()
            for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y"):
                try:
                    return datetime.strptime(raw_date, fmt).date()
                except ValueError:
                    continue

        return date.today()

    def format_expense_date_for_input(value):
        if not value:
            return ""

        try:
            return value.strftime("%d/%m/%Y")
        except Exception:
            return str(value)

    def get_payment_account_id(mop_name: str):
        if not mop_name:
            return None

        mop = mop_name.strip().lower()

        if mop == "cash":
            return 10005

        if mop in ("bank", "online"):
            return 10006

        return None

    # =========================
    # GET EXISTING EXPENSE
    # =========================
    cursor.execute("""
        SELECT *
        FROM Expense
        WHERE ExpenseID = ?
    """, (expense_id,))
    row = cursor.fetchone()

    if row:
        expense_columns = [col[0] for col in cursor.description]
        expense = dict(zip(expense_columns, row))

        # Template compatibility
        expense['ExpenseDate'] = expense.get('Date')
        expense['ExpenseDateStr'] = format_expense_date_for_input(expense.get('Date'))
    else:
        conn.close()
        flash("Expense not found.", "danger")
        return redirect(url_for('expense_list'))

    cursor.execute("""
        SELECT *
        FROM ExpenseDetail
        WHERE ExpenseID = ?
        ORDER BY ExpenseDetailID
    """, (expense_id,))
    rows = cursor.fetchall()

    if rows:
        detail_columns = [col[0] for col in cursor.description]
        expense_details = [dict(zip(detail_columns, r)) for r in rows]

        for d in expense_details:
            # Each row date comes from ExpenseDetail.InvoiceDate
            row_date = d.get('InvoiceDate') or expense.get('Date')
            d['ExpenseDate'] = row_date
            d['ExpenseDateStr'] = format_expense_date_for_input(row_date)
    else:
        expense_details = []

    if request.method == 'POST':
        try:
            from datetime import date
            today = date.today()

            expense_dates = request.form.getlist('expenseDate')
            if not expense_dates:
                expense_dates = request.form.getlist('expenseDate[]')

            expense_date = today
            for raw_date in expense_dates:
                if raw_date and raw_date.strip():
                    expense_date = parse_expense_date(raw_date)
                    break

            vicinity_id = request.form.get('farm_id') or None
            notes = request.form.get('notes') or None
            tax_amount = float(request.form.get('taxAmount') or 0)
            total_amount = float(request.form.get('grandTotal') or 0)
            status_id = int(request.form.get('expense_status') or 9101)

            # --- HARDCODED HEADER VALUES ---
            mop_id = 27 
            balance = 0
            bank_id = None
            cheque_no = None

            # FETCH EXISTING VOUCHER NO FOR LEDGER
            cursor.execute("SELECT LegacyVoucherNo FROM Expense WHERE ExpenseID = ?", (expense_id,))
            legacy_row = cursor.fetchone()
            legacy_voucher_no = legacy_row[0] if legacy_row else None

            # =========================
            # UPDATE EXPENSE HEADER
            # =========================
            cursor.execute("""
                UPDATE Expense
                SET VicinityID = ?, BankID = ?, [Date] = ?, ModeOfPaymentID = ?, ChequeNo = ?,
                    BalanceAmount = ?, TotalAmount = ?, Notes = ?, TaxAmount = ?, StatusID = ?
                WHERE ExpenseID = ?
            """, (vicinity_id, bank_id, expense_date, mop_id, cheque_no, balance, total_amount, notes, tax_amount, status_id, expense_id))

            # =========================
            # REBUILD DETAILS FROM SUBMITTED ROWS
            # =========================
            items_desc = request.form.getlist('ItemDescriptions[]')
            items_acc_id = request.form.getlist('DetailAccountID[]')
            items_party = request.form.getlist('PartyOrEmployee[]')
            items_amt = request.form.getlist('Amount[]')
            items_qty = request.form.getlist('Quantity[]')
            
            # --- NEW ROW LEVEL LISTS ---
            items_pay_mode = request.form.getlist('PaymentMode[]')
            items_bank_id = request.form.getlist('BankID[]')

            # Delete Bank Transactions linked to these ExpenseDetails first
            cursor.execute("""
                DELETE FROM BankTransaction 
                WHERE ReferenceID IN (
                    SELECT CAST(ExpenseDetailID AS NVARCHAR(20)) 
                    FROM ExpenseDetail 
                    WHERE ExpenseID = ?
                )
            """, (expense_id,))

            cursor.execute("DELETE FROM ExpenseDetail WHERE ExpenseID = ?", (expense_id,))
            cursor.execute("DELETE FROM Ledger WHERE ReferenceID = ? AND Tran_type = 'E'", (expense_id,))

            updated_rows = []
            row_count = len(items_desc)

            for i in range(row_count):
                detail_date_raw = expense_dates[i] if i < len(expense_dates) else None
                detail_invoice_date = parse_expense_date(detail_date_raw) if detail_date_raw else expense_date

                desc = items_desc[i] if i < len(items_desc) else None
                acc_id = items_acc_id[i] if i < len(items_acc_id) else None
                party_value = items_party[i] if i < len(items_party) else None
                amount_raw = items_amt[i] if i < len(items_amt) else 0
                qty_raw = items_qty[i] if i < len(items_qty) else None
                
                # --- EXTRACT ROW PAYMENT LOGIC ---
                row_pay_mode = items_pay_mode[i] if i < len(items_pay_mode) else 'Cash'
                row_bank_id = items_bank_id[i] if i < len(items_bank_id) and items_bank_id[i] else None
                
                if row_pay_mode == 'Cash':
                    row_bank_id = None

                amount = float(amount_raw or 0)
                try:
                    qty = int(qty_raw) if qty_raw not in (None, "", "null") else 1
                except Exception:
                    qty = 1

                if qty <= 0: qty = 1
                line_total = round(qty * amount, 2)

                emp_id = None
                line_partner_id = None

                if party_value:
                    if party_value.startswith("partner_"):
                        line_partner_id = int(party_value.split("_")[1])
                    elif party_value.startswith("employee_"):
                        emp_id = int(party_value.split("_")[1])

                cursor.execute("""
                    SET NOCOUNT ON;
                    INSERT INTO ExpenseDetail
                        (ExpenseID, AccountID, ItemDescription, DebitAmount, EmployeeID, PartnerID, Quantity, InvoiceDate, BankID)
                    VALUES (?,?,?,?,?,?,?,?,?);
                    SELECT CAST(SCOPE_IDENTITY() AS INT);
                """, (
                    expense_id, int(acc_id) if acc_id else None, (desc or "").strip() or None, 
                    amount, emp_id, line_partner_id, qty, detail_invoice_date, row_bank_id
                ))
                
                # Get the new ID
                expense_detail_id = cursor.fetchone()[0]

                updated_rows.append({
                    "acc_id": acc_id,
                    "desc": desc,
                    "amount": amount,
                    "qty": qty,
                    "partner_id": line_partner_id,
                    "invoice_date": detail_invoice_date,
                    "row_pay_mode": row_pay_mode,
                    "row_bank_id": row_bank_id,
                    "expense_detail_id": expense_detail_id,
                    "line_total": line_total
                })

            # =========================
            # DELETE OLD LEDGER
            # =========================
            cursor.execute("DELETE FROM Ledger WHERE ReferenceID = ? AND Tran_type = 'E'", (expense_id,))

            # =========================
            # REBUILD LEDGER ROWS
            # =========================
            # =========================
            # REBUILD LEDGER & BANK ROWS
            # =========================
            for row in updated_rows:
                if row["line_total"] > 0:
                    # 1. Debit Ledger Row (Expense)
                    cursor.execute("""
                        INSERT INTO Ledger
                            (ReferenceID, [Date], VoucherNo, ModeOfPayment, AccountID, DebitAmount, CreditAmount, PartnerID, LedgerDate, VoucherDate, Description, Tran_type)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        expense_id, row["invoice_date"], legacy_voucher_no, mop_id, int(row["acc_id"]) if row["acc_id"] else None, 
                        row["line_total"], 0, row["partner_id"], row["invoice_date"], row["invoice_date"], (row["desc"] or "").strip(), 'E'
                    ))

                    # 2. Credit Ledger Row (Payment per row)
                    payment_account_id = 10005 if row["row_pay_mode"] == "Cash" else 10006
                    payment_desc = f"Expense Payment - {row['row_pay_mode']}"

                    cursor.execute("""
                        INSERT INTO Ledger
                            (ReferenceID, [Date], VoucherNo, ModeOfPayment, AccountID, DebitAmount, CreditAmount, PartnerID, LedgerDate, VoucherDate, Description, Tran_type)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        expense_id, row["invoice_date"], legacy_voucher_no, mop_id, payment_account_id, 
                        0, row["line_total"], None, row["invoice_date"], row["invoice_date"], payment_desc, 'E'
                    ))

                    # 3. BankTransaction Insertion (ONLY if Bank is selected)
                    if row["row_pay_mode"] == 'Bank' and row["row_bank_id"]:
                        safe_partner_id = row["partner_id"] if row["partner_id"] is not None else 0
                        
                        cursor.execute("""
                            INSERT INTO BankTransaction 
                                (BankID, Description, DRAmount, CRAmount, PartnerID, TransactionDate, ReferenceID)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                        """, (
                            row["row_bank_id"],
                            (row["desc"] or "Expense Bank Payment").strip()[:100],
                            row["line_total"],
                            0,
                            
                            safe_partner_id,
                            row["invoice_date"],
                            str(row["expense_detail_id"])
                        ))

            conn.commit()
            flash("Expense updated successfully!", "success")
            return redirect(url_for('edit_expense', expense_id=expense_id))

        except Exception as exc:
            conn.rollback()
            flash(f"Error updating expense: {exc}", "danger")
            return redirect(url_for('edit_expense', expense_id=expense_id))

        finally:
            conn.close()

    conn.close()

    return render_template(
        'expense_form.html',
        farms=farms,
        suppliers=suppliers,
        accounts=accounts,
        inventory=inventory,
        payment_modes=payment_modes,
        account_groups=account_groups,
        parent_accounts=parent_accounts,
        partners=partners,
        employees=employees,
        partner_types=partner_types,
        statuses=statuses,
        cities=cities,
        expense=expense,
        expense_details=expense_details,
        edit_mode=True,
        banks=banks
    )


@expense_bp.route('/expense_list')
@login_required
def expense_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    # ─── Filters ─────────────────────────────────────────────
    date_from = request.args.get('dateFrom', '').strip()
    date_to = request.args.get('dateTo', '').strip()
    page = request.args.get('page', default=1, type=int)
    per_page = 20

    def parse_filter_date(raw_date):
        """
        Supports both:
        - DD/MM/YYYY from auto-date input
        - YYYY-MM-DD from browser/date inputs
        """
        if not raw_date:
            return None

        for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y", "%m/%d/%Y"):
            try:
                return datetime.strptime(raw_date.strip(), fmt).date()
            except ValueError:
                continue

        return None

    try:
        filters = []
        params = []

        # ✅ Row-level date:
        # ExpenseDetail.InvoiceDate first, fallback to Expense.[Date]
        date_expr = "CAST(ISNULL(ed.InvoiceDate, e.[Date]) AS DATE)"

        date_from_dt = parse_filter_date(date_from)
        date_to_dt = parse_filter_date(date_to)

        if date_from and not date_from_dt:
            flash("Invalid Date From format. Use DD/MM/YYYY.", "error")

        if date_to and not date_to_dt:
            flash("Invalid Date To format. Use DD/MM/YYYY.", "error")

        if date_from_dt:
            filters.append(f"{date_expr} >= ?")
            params.append(date_from_dt)

        if date_to_dt:
            filters.append(f"{date_expr} <= ?")
            params.append(date_to_dt)

        where_clause = ""
        if filters:
            where_clause = "WHERE " + " AND ".join(filters)

        # ─── Count Query ──────────────────────────────────────
        count_query = f"""
            SELECT COUNT(*)
            FROM ExpenseDetail ed
            INNER JOIN Expense e
                ON ed.ExpenseID = e.ExpenseID
            {where_clause}
        """

        # ─── Main Query ───────────────────────────────────────
        base_query = f"""
            SELECT
                e.ExpenseID,

                -- HTML uses expense.ExpenseDate
                -- This is now row-wise date from ExpenseDetail.InvoiceDate
                FORMAT(ISNULL(ed.InvoiceDate, e.[Date]), 'yyyy-MM-dd') AS ExpenseDate,

                -- Extra field if needed later
                FORMAT(e.[Date], 'yyyy-MM-dd') AS HeaderDate,

                ed.ItemDescription,

                coa.AccountName,

                (
                    ISNULL(ed.DebitAmount, 0)
                    * ISNULL(ed.Quantity, 0)
                ) AS DebitAmount,

                param.ParameterName AS Status

            FROM ExpenseDetail ed

            INNER JOIN Expense e
                ON ed.ExpenseID = e.ExpenseID

            LEFT JOIN ChartOfAccounts coa
                ON ed.AccountID = coa.AccountID

            LEFT JOIN Parameter param
                ON e.StatusID = param.ParameterID

            {where_clause}

            ORDER BY
                ISNULL(ed.InvoiceDate, e.[Date]) DESC,
                e.ExpenseID DESC,
                ed.ExpenseDetailID DESC
        """

        result = paginate_query(
            cursor,
            base_query,
            count_query,
            params,
            page,
            per_page
        )

        expense_rows = result['results']

    except Exception as exc:
        flash(f"Error fetching expenses: {exc}", "error")
        expense_rows = []
        result = {
            'page': 1,
            'total_pages': 1,
            'total_records': 0,
            'start_index': 0,
            'end_index': 0
        }

    finally:
        conn.close()

    return render_template(
        'expense_list.html',
        expenses=expense_rows,
        dateFrom=date_from,
        dateTo=date_to,
        page=page,
        total_pages=result['total_pages'],
        total_records=result['total_records'],
        start_index=result['start_index'],
        end_index=result['end_index']
    )


