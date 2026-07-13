"""
modules/payable/routes.py
Payable blueprint for supplier payments.
"""
import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from extensions import get_db_connection, login_required, role_required, paginate_query, save_attachments_for, delete_active_form_draft
from utils.fiscal_year import fiscal_year_required
from datetime import datetime, date
from decimal import Decimal
from itertools import zip_longest
payable_bp = Blueprint('payable', __name__)

def parse_date_input(date_str):
    if not date_str:
        return None
    date_str = date_str.strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(date_str, fmt).date()
        except ValueError:
            pass
    return None

@payable_bp.route('/receipt_purchase', methods=['GET', 'POST'])
@login_required
@fiscal_year_required(["voucherDate"], redirect_endpoint="receipt_purchase")
def receipt_purchase():
    conn = get_db_connection()
    cursor = conn.cursor()

    # ---------- Helper: generate next voucher no ----------
    def generate_next_voucher_no(prefix='PAY-', start=1000001):
        # ADDED WITH (UPDLOCK, HOLDLOCK) for Concurrency Safety
        cursor.execute("""
            SELECT TOP 1 VoucherNo
            FROM Payable WITH (UPDLOCK, HOLDLOCK)
            WHERE VoucherNo LIKE ?
            ORDER BY PayableID DESC
        """, (prefix + '%',))
        row = cursor.fetchone()

        if not row or not row[0]:
            return f"{prefix}{start}"

        last_vno = row[0]
        try:
            num_part = int(last_vno.replace(prefix, '').strip())
        except ValueError:
            num_part = start - 1

        return f"{prefix}{num_part + 1}"

    # --- Pending & Paid status lookup ---
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory='Status'
          AND ParameterName IN ('Pending','Paid')
    """)
    pending_id = paid_id = None
    for pid, pname in cursor.fetchall():
        if pname.lower() == 'pending':
            pending_id = pid
        elif pname.lower() == 'paid':
            paid_id = pid

    if not pending_id or not paid_id:
        conn.close()
        flash("Missing Pending/Paid statuses.", "error")
        return redirect(url_for('dashboard'))

    # --- Chart of Accounts ---
    cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName='Accounts Payable'")
    payable_acct = cursor.fetchone()[0]

    cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName='Cash'")
    cash_acct = cursor.fetchone()[0]

    cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName='Bank'")
    bank_acct_row = cursor.fetchone()
    bank_acct = bank_acct_row[0] if bank_acct_row else None

    cursor.execute("""
        SELECT VicinityID, VicinityName
        FROM Vicinity
        WHERE VicinityTypeID IN (1, 2, 9090)
        ORDER BY VicinityName
    """)
    vicinities = cursor.fetchall()

    def render_form_with_data(error_msg=None, rows=None, voucher_date_obj=None):
        if error_msg:
            flash(error_msg, "error")

        cursor.execute("""
            SELECT PartnerID, PartnerName
            FROM Partners
            WHERE PartnerTypeID = ?
            ORDER BY PartnerName
        """, (15,))
        suppliers = cursor.fetchall()

        cursor.execute("SELECT BankID, BankName, BankAccountNo FROM Banks")
        banks = [(bid, f"{bname} - {acct_no}") for bid, bname, acct_no in cursor.fetchall()]

        voucher_no_form = request.form.get("voucherNo", "").strip()
        v_no = voucher_no_form if voucher_no_form else generate_next_voucher_no()

        rows_for_tpl = []
        if rows:
            for r in rows:
                rows_for_tpl.append({
                    "supplier_id":    r.get("supplier_id"),
                    "line_item_date": r.get("line_item_date", ""),
                    "description":    r.get("description", ""),
                    "amount":         float(r.get("amount") or 0),
                    "vicinity_id":    r.get("vicinity_id"),
                    "payment_mode":   r.get("payment_mode", "cash"),
                    "bank_id":        r.get("bank_id"),
                })

        return render_template(
            "receipt_purchase.html",
            suppliers=suppliers,
            banks=banks,
            vicinities=vicinities,
            rows=rows_for_tpl,
            voucher_no=v_no,
            voucher_date=voucher_date_obj.strftime("%d/%m/%Y") if voucher_date_obj else "",
            edit_mode=False,
            view_mode=False
        )

    # ======================================================
    #                      POST — SAVE
    # ======================================================
    if request.method == 'POST':
        try:
            conn.autocommit = False

            voucher_no = generate_next_voucher_no()
            voucher_date_raw = request.form.get('voucherDate', '').strip()

            if not voucher_date_raw:
                conn.rollback()
                return render_form_with_data("Voucher Date is required.", rows=None, voucher_date_obj=None)

            voucher_date_obj = parse_date_input(voucher_date_raw)
            if not voucher_date_obj:
                conn.rollback()
                return render_form_with_data("Invalid Voucher Date format.", rows=None, voucher_date_obj=None)

            payable_status_id = int(request.form.get("payable_status", pending_id))
            uploaded_files = request.files.getlist('attachments')

            if not voucher_no:
                conn.rollback()
                return render_form_with_data("Voucher No is required.", rows=None)

            supplier_ids = request.form.getlist('supplier_id[]')
            line_item_dates_raw = request.form.getlist('line_item_date[]')
            descriptions = request.form.getlist('description[]')
            row_vics_raw = request.form.getlist('vicinity_id[]')
            pmodes_raw = request.form.getlist('payment_mode[]')
            bank_ids_raw = request.form.getlist('bank_id[]')
            amounts_raw = request.form.getlist('amount[]')

            rows = []

            for i, (sup, row_date_str, desc, row_vic, pm_raw, bank_str, amt) in enumerate(
                zip_longest(
                    supplier_ids,
                    line_item_dates_raw,
                    descriptions,
                    row_vics_raw,
                    pmodes_raw,
                    bank_ids_raw,
                    amounts_raw,
                    fillvalue=""
                )
            ):
                sup = (sup or "").strip()
                amt = (amt or "").strip()

                if not sup and not amt:
                    continue

                if not sup:
                    conn.rollback()
                    return render_form_with_data(f"Row {i+1}: Supplier is required.", rows=None)

                row_date_str = (row_date_str or "").strip()
                line_item_date_obj = parse_date_input(row_date_str) if row_date_str else None
                if not line_item_date_obj:
                    conn.rollback()
                    return render_form_with_data(f"Row {i+1}: Invalid Row Date.", rows=None)

                try:
                    amt_dec = Decimal(amt)
                except Exception:
                    conn.rollback()
                    return render_form_with_data(f"Row {i+1}: Invalid amount.", rows=None)

                if amt_dec <= 0:
                    conn.rollback()
                    return render_form_with_data(f"Row {i+1}: Amount must be greater than zero.", rows=None)

                pmode = (pm_raw or "cash").strip().lower()
                if pmode not in ("cash", "bank"):
                    pmode = "cash"

                bank_id = None
                bank_str = (bank_str or "").strip()
                if pmode == "bank":
                    if not bank_str:
                        conn.rollback()
                        return render_form_with_data(f"Row {i+1}: Bank is required for Bank payment mode.", rows=None)
                    bank_id = int(bank_str)

                vic_id = int(row_vic) if row_vic else None

                rows.append({
                    "supplier_id": int(sup),
                    "line_item_date": line_item_date_obj,
                    "description": (desc or "").strip(),
                    "amount": amt_dec,
                    "vicinity_id": vic_id,
                    "payment_mode": pmode,
                    "bank_id": bank_id
                })

            if not rows:
                conn.rollback()
                return render_form_with_data("No valid rows entered.", rows=None)

            cursor.execute("""
                SELECT ParameterID, LOWER(ParameterName)
                FROM Parameter
                WHERE ParameterCategory='Mode Of Payment'
            """)
            mop_map = {name: pid for (pid, name) in cursor.fetchall()}

            first_payable_id = None

            for row in rows:
                supplier_id = row["supplier_id"]
                desc = row["description"] or "Payment"
                amt_dec = row["amount"]
                amt = float(amt_dec)
                vic_id = row["vicinity_id"]
                pmode = row["payment_mode"]
                bank_id = row["bank_id"]
                line_item_date = row["line_item_date"]

                mode_id = mop_map.get(pmode)
                if not mode_id:
                    conn.rollback()
                    return render_form_with_data(
                        f"Mode of Payment '{pmode}' not configured in Parameter table.",
                        rows=rows
                    )

                # 1️⃣ PAYABLE
                cursor.execute("""
                    INSERT INTO Payable
                    (PartnerID, ReferenceID, VoucherDate, LineItemDate, Description,
                     VoucherNo, AccountID, DebitAmount, EmployeeID, VicinityID, StatusID)
                    OUTPUT INSERTED.PayableID
                    VALUES (?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    supplier_id, None, voucher_date_obj, line_item_date, desc,
                    voucher_no, payable_acct, amt,
                    session["user_id"], vic_id, payable_status_id
                ))
                payable_id = cursor.fetchone()[0]

                if first_payable_id is None:
                    first_payable_id = payable_id

                # 2️⃣ FIFO AGAINST PURCHASE BILLS
                cursor.execute("""
                    SELECT PurchaseID, BalanceAmount
                    FROM Purchase
                    WHERE PartnerID=? AND BalanceAmount>0
                    ORDER BY InvoiceDate ASC, PurchaseID ASC
                """, (supplier_id,))
                open_bills = [(pid, Decimal(str(bal))) for pid, bal in cursor.fetchall()]

                remaining = amt_dec
                applied_to_bills = Decimal("0.00")

                for pid, bal in open_bills:
                    if remaining <= 0:
                        break

                    pay_amt_dec = min(remaining, bal)
                    new_bal = bal - pay_amt_dec
                    status = paid_id if new_bal == 0 else pending_id

                    cursor.execute("""
                        UPDATE Purchase
                        SET BalanceAmount=?, PurchaseStatusID=?
                        WHERE PurchaseID=?
                    """, (float(new_bal), status, pid))

                    applied_to_bills += pay_amt_dec
                    remaining -= pay_amt_dec

                # 3️⃣ SINGLE AP DEBIT FOR TOTAL APPLIED
                if applied_to_bills > 0:
                    cursor.execute("""
                        INSERT INTO Ledger (
                            LedgerDate, ReferenceID, [Date], Description,
                            VoucherNo, VoucherDate, ModeOfPayment,
                            AccountID, DebitAmount, CreditAmount,
                            PartnerID, EmployeeID
                        )
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        date.today(), payable_id, date.today(), desc,
                        voucher_no, line_item_date, mode_id,
                        payable_acct, float(applied_to_bills), 0.00,
                        supplier_id, session["user_id"]
                    ))

                # 4️⃣ ADVANCE IF ANY
                if remaining > 0:
                    advance_acct = 10026
                    cursor.execute("""
                        INSERT INTO Ledger (
                            LedgerDate, ReferenceID, [Date], Description,
                            VoucherNo, VoucherDate, ModeOfPayment,
                            AccountID, DebitAmount, CreditAmount,
                            PartnerID, EmployeeID
                        )
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        date.today(), payable_id, date.today(),
                        desc + " (Advance)",
                        voucher_no, line_item_date, mode_id,
                        advance_acct, float(remaining), 0.00,
                        supplier_id, session["user_id"]
                    ))

                # 5️⃣ SINGLE CASH / BANK CREDIT (FULL AMOUNT)
                credit_acct = cash_acct if pmode == "cash" else bank_acct
                cursor.execute("""
                    INSERT INTO Ledger (
                        LedgerDate, ReferenceID, [Date], Description,
                        VoucherNo, VoucherDate, ModeOfPayment,
                        AccountID, DebitAmount, CreditAmount,
                        PartnerID, EmployeeID
                    )
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    date.today(), payable_id, date.today(), desc,
                    voucher_no, line_item_date, mode_id,
                    credit_acct, 0.00, amt,
                    supplier_id, session["user_id"]
                ))

                # 6️⃣ BANK TRANSACTION
                if pmode == "bank" and bank_id:
                    cursor.execute("""
                        SELECT CurrentBalance, BankName, BankAccountNo
                        FROM Banks
                        WHERE BankID=?
                    """, (bank_id,))
                    bank_row = cursor.fetchone()
                    if not bank_row:
                        conn.rollback()
                        return render_form_with_data("Selected bank not found.", rows=rows)

                    opening_bal = Decimal(str(bank_row[0] or 0))
                    bank_name = bank_row[1]
                    bank_acctno = bank_row[2]
                    bank_display = f"{bank_name} - {bank_acctno}"

                    new_bal = opening_bal - amt_dec

                    cursor.execute("""
                        UPDATE Banks
                        SET CurrentBalance=?
                        WHERE BankID=?
                    """, (float(new_bal), bank_id))

                    bank_description = f"Supplier payment {voucher_no} - {bank_display}"

                    cursor.execute("""
                        INSERT INTO BankTransaction (
                            BankID, Description, CurrentBalance,
                            DRAmount, CRAmount,
                            ChequeNo, ChequeDate, ChequeClearenceDate,
                            PartnerID, TransactionDate, OpeningBalance, ReferenceID
                        )
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        bank_id,
                        bank_description,
                        float(new_bal),
                        amt,
                        0.0,
                        None, None, None,
                        supplier_id,
                        voucher_date_obj,
                        float(opening_bal),
                        payable_id
                    ))

            # 7️⃣ ATTACHMENTS
            if first_payable_id:
                save_attachments_for(
                    cursor=cursor,
                    ref_type='Y',
                    ref_id=first_payable_id,
                    request_files=uploaded_files,
                    doc_date=voucher_date_obj,
                    ref_code=voucher_no,
                    attach_column_name='AttachID'
                )

            conn.commit()

            delete_active_form_draft(cursor, "receipt_purchase")
            conn.commit()

            flash("Payment recorded successfully!", "success")
            return redirect(url_for('receipt_purchase', saved='1'))

        except Exception as e:
            conn.rollback()
            flash(f"Error: {e}", "error")

            supplier_ids = request.form.getlist('supplier_id[]')
            line_item_dates_raw = request.form.getlist('line_item_date[]')  # 🟢 FIX: Extracted properly
            descriptions = request.form.getlist('description[]')
            row_vics_raw = request.form.getlist('vicinity_id[]')
            pmodes_raw = request.form.getlist('payment_mode[]')
            bank_ids_raw = request.form.getlist('bank_id[]')
            amounts_raw = request.form.getlist('amount[]')

            rows = []
            # 🟢 FIX: Added line_item_dates_raw to the zipped fields
            for sup, row_date, desc, row_vic, pm_raw, bank_str, amt in zip(
                supplier_ids, line_item_dates_raw, descriptions, row_vics_raw, pmodes_raw, bank_ids_raw, amounts_raw
            ):
                if not (sup or "").strip():
                    continue
                pmode = (pm_raw or "cash").strip().lower()
                if pmode not in ("cash", "bank"):
                    pmode = "cash"
                rows.append({
                    "supplier_id":    sup,
                    "line_item_date": row_date,  # 🟢 FIX: Restored the row date value map
                    "description":    desc,
                    "amount":         amt,
                    "vicinity_id":    (row_vic or "").strip() or None,
                    "payment_mode":   pmode,
                    "bank_id":        (bank_str or "").strip() or None
                })

            voucher_date_raw = request.form.get('voucherDate', '').strip()
            voucher_date_obj = parse_date_input(voucher_date_raw)

            return render_form_with_data(rows=rows, voucher_date_obj=voucher_date_obj)

        finally:
            try:
                conn.close()
            except Exception:
                pass

    # ======================================================
    #                      GET — BLANK FORM
    # ======================================================
    cursor.execute("""
        SELECT PartnerID, PartnerName
        FROM Partners
        WHERE PartnerTypeID = ?
        ORDER BY PartnerName
    """, (15,))
    suppliers = cursor.fetchall()

    cursor.execute("SELECT BankID, BankName, BankAccountNo FROM Banks")
    banks = [(bid, f"{bname} - {acct_no}") for bid, bname, acct_no in cursor.fetchall()]

    next_voucher_no = generate_next_voucher_no()

    conn.close()

    return render_template(
        "receipt_purchase.html",
        suppliers=suppliers,
        banks=banks,
        vicinities=vicinities,
        rows=None,
        voucher_no=next_voucher_no,
        voucher_date=None,
        edit_mode=False,
        view_mode=False
    )


@payable_bp.route('/receipt_purchase/edit/<voucher_no>', methods=['GET', 'POST'])
@login_required
def edit_receipt_purchase(voucher_no):
    conn = get_db_connection()
    cursor = conn.cursor()

    # ---------------- LOOKUPS ----------------
    cursor.execute("""
        SELECT VicinityID, VicinityName
        FROM Vicinity
        WHERE VicinityTypeID IN (1, 2, 9090)
        ORDER BY VicinityName
    """)
    vicinities = cursor.fetchall()

    cursor.execute("""
        SELECT PartnerID, PartnerName
        FROM Partners
        WHERE PartnerTypeID = ?
        ORDER BY PartnerName
    """, (15,))
    suppliers = cursor.fetchall()

    cursor.execute("SELECT BankID, BankName, BankAccountNo FROM Banks")
    banks = [(bid, f"{bname} - {acct}") for bid, bname, acct in cursor.fetchall()]

    cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName='Accounts Payable'")
    payable_acct = cursor.fetchone()[0]

    cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName='Cash'")
    cash_acct = cursor.fetchone()[0]

    cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName='Bank'")
    bank_acct = cursor.fetchone()[0]

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory='Status'
    """)
    pending_id = paid_id = None
    for pid, pname in cursor.fetchall():
        if pname.lower() == "pending":
            pending_id = pid
        elif pname.lower() == "paid":
            paid_id = pid

    cursor.execute("""
        SELECT ParameterID, LOWER(ParameterName)
        FROM Parameter
        WHERE ParameterCategory='Mode Of Payment'
    """)
    mop_map = {name: pid for (pid, name) in cursor.fetchall()}

    def render_edit_form(error_msg=None, rows=None, voucher_date_str="", payable_status_id=None):
        if error_msg:
            flash(error_msg, "error")

        return render_template(
            "receipt_purchase.html",
            suppliers=suppliers,
            banks=banks,
            vicinities=vicinities,
            rows=rows,
            voucher_no=voucher_no,
            voucher_date=voucher_date_str,
            payable_status_id=payable_status_id,
            view_mode=False,
            edit_mode=True
        )

    # ---------------- POST → FULL REBUILD ----------------
    if request.method == 'POST':
        try:
            conn.autocommit = False

            voucher_date_raw = request.form.get("voucherDate", "").strip()
            if not voucher_date_raw:
                conn.rollback()
                return render_edit_form(
                    error_msg="Voucher Date is required.",
                    rows=[],
                    voucher_date_str="",
                    payable_status_id=request.form.get("payable_status")
                )

            voucher_date_obj = parse_date_input(voucher_date_raw)
            if not voucher_date_obj:
                conn.rollback()
                return render_edit_form(
                    error_msg="Invalid Voucher Date format.",
                    rows=[],
                    voucher_date_str=voucher_date_raw,
                    payable_status_id=request.form.get("payable_status")
                )

            payable_status_id = int(request.form.get("payable_status"))

            payable_ids_raw = request.form.getlist("payable_id[]")
            supplier_ids = request.form.getlist("supplier_id[]")
            line_item_dates_raw = request.form.getlist("line_item_date[]")
            descriptions = request.form.getlist("description[]")
            vic_ids = request.form.getlist("vicinity_id[]")
            amounts = request.form.getlist("amount[]")
            pmodes = request.form.getlist("payment_mode[]")
            bank_ids = request.form.getlist("bank_id[]")

            # Normalize posted rows
            input_rows = []
            for i, (pid_raw, sup, r_date, desc, vic, amt, pmode_raw, bank_raw) in enumerate(
                zip_longest(
                    payable_ids_raw,
                    supplier_ids,
                    line_item_dates_raw, # 🟢 NEW
                    descriptions,
                    vic_ids,
                    amounts,
                    pmodes,
                    bank_ids,
                    fillvalue=""
                )
            ):
                pid_raw = (pid_raw or "").strip()
                sup = (sup or "").strip()
                desc = (desc or "").strip()
                vic = (vic or "").strip()
                amt = (amt or "").strip()
                pmode = (pmode_raw or "cash").strip().lower()
                bank_raw = (bank_raw or "").strip()

                if not pid_raw and not sup and not amt and not desc and not vic and not bank_raw:
                    continue

                if not sup:
                    conn.rollback()
                    return render_edit_form(
                        error_msg=f"Row {i+1}: Supplier is required.",
                        rows=input_rows,
                        voucher_date_str=voucher_date_raw,
                        payable_status_id=payable_status_id
                    )

                # 🟢 NEW: Parse line item date for edit route
                line_item_date_obj = parse_date_input(r_date) if r_date else None
                if not line_item_date_obj:
                    conn.rollback()
                    return render_edit_form(
                        error_msg=f"Row {i+1}: Invalid Row Date.",
                        rows=input_rows,
                        voucher_date_str=voucher_date_raw,
                        payable_status_id=payable_status_id
                    )

                try:
                    amt_dec = Decimal(amt)
                except Exception:
                    conn.rollback()
                    return render_edit_form(
                        error_msg=f"Row {i+1}: Invalid amount.",
                        rows=input_rows,
                        voucher_date_str=voucher_date_raw,
                        payable_status_id=payable_status_id
                    )

                if amt_dec <= 0:
                    conn.rollback()
                    return render_edit_form(
                        error_msg=f"Row {i+1}: Amount must be greater than zero.",
                        rows=input_rows,
                        voucher_date_str=voucher_date_raw,
                        payable_status_id=payable_status_id
                    )

                if pmode not in ("cash", "bank"):
                    pmode = "cash"

                bank_id = None
                if pmode == "bank":
                    if not bank_raw:
                        conn.rollback()
                        return render_edit_form(
                            error_msg=f"Row {i+1}: Bank is required for Bank payment mode.",
                            rows=input_rows,
                            voucher_date_str=voucher_date_raw,
                            payable_status_id=payable_status_id
                        )
                    bank_id = int(bank_raw)

                input_rows.append({
                    "payable_id": int(pid_raw) if pid_raw else None,
                    "supplier_id": int(sup),
                    "line_item_date": line_item_date_obj, # 🟢 NEW
                    "description": desc or "Payment",
                    "amount": amt_dec,
                    "vicinity_id": int(vic) if vic else None,
                    "payment_mode": pmode,
                    "bank_id": bank_id
                })

            if not input_rows:
                conn.rollback()
                return render_edit_form(
                    error_msg="No valid rows entered.",
                    rows=[],
                    voucher_date_str=voucher_date_raw,
                    payable_status_id=payable_status_id
                )

            # Existing payable IDs in DB for this voucher
            cursor.execute("SELECT PayableID FROM Payable WHERE VoucherNo=?", (voucher_no,))
            old_payable_ids = [row[0] for row in cursor.fetchall()]

            # ================================
            # 1️⃣ REVERSE OLD BANK EFFECT
            # ================================
            if old_payable_ids:
                placeholders = ",".join(["?"] * len(old_payable_ids))

                cursor.execute(f"""
                    SELECT BankID, DRAmount
                    FROM BankTransaction
                    WHERE ReferenceID IN ({placeholders})
                """, tuple(old_payable_ids))
                bank_rows = cursor.fetchall()

                for bank_id, amt in bank_rows:
                    cursor.execute("""
                        UPDATE Banks
                        SET CurrentBalance = CurrentBalance + ?
                        WHERE BankID = ?
                    """, (amt, bank_id))

            # ================================
            # 2️⃣ REVERSE FIFO EFFECT
            # ================================
            for payable_id in old_payable_ids:
                cursor.execute("""
                    SELECT PartnerID, SUM(DebitAmount)
                    FROM Ledger
                    WHERE ReferenceID=? AND AccountID=?
                    GROUP BY PartnerID
                """, (payable_id, payable_acct))

                for partner_id, amt in cursor.fetchall():
                    remaining = Decimal(str(amt or 0))

                    cursor.execute("""
                        SELECT PurchaseID, BalanceAmount, TotalAmount
                        FROM Purchase
                        WHERE PartnerID=?
                        ORDER BY InvoiceDate DESC, PurchaseID DESC
                    """, (partner_id,))

                    for purchase_id, bal, total in cursor.fetchall():
                        if remaining <= 0:
                            break

                        bal = Decimal(str(bal or 0))
                        total = Decimal(str(total or 0))
                        paid_portion = total - bal

                        if paid_portion <= 0:
                            continue

                        reverse_amt = min(remaining, paid_portion)
                        new_bal = bal + reverse_amt

                        cursor.execute("""
                            UPDATE Purchase
                            SET BalanceAmount=?, PurchaseStatusID=?
                            WHERE PurchaseID=?
                        """, (float(new_bal), pending_id, purchase_id))

                        remaining -= reverse_amt

            # Fix statuses after reversal
            cursor.execute("""
                UPDATE Purchase
                SET PurchaseStatusID = ?
                WHERE BalanceAmount > 0
            """, (pending_id,))

            cursor.execute("""
                UPDATE Purchase
                SET PurchaseStatusID = ?
                WHERE BalanceAmount = 0
            """, (paid_id,))

            # ================================
            # 3️⃣ DELETE OLD LEDGER / BANK TXN
            # ================================
            cursor.execute("DELETE FROM Ledger WHERE VoucherNo=?", (voucher_no,))

            if old_payable_ids:
                placeholders = ",".join(["?"] * len(old_payable_ids))
                cursor.execute(f"""
                    DELETE FROM BankTransaction
                    WHERE ReferenceID IN ({placeholders})
                """, tuple(old_payable_ids))

            # Delete removed payable rows
            posted_existing_ids = [r["payable_id"] for r in input_rows if r["payable_id"]]
            removed_ids = [pid for pid in old_payable_ids if pid not in posted_existing_ids]

            if removed_ids:
                placeholders = ",".join(["?"] * len(removed_ids))
                cursor.execute(f"""
                    DELETE FROM Payable
                    WHERE PayableID IN ({placeholders})
                """, tuple(removed_ids))

            # ================================
            # 4️⃣ PROCESS EACH ROW AGAIN
            # ================================
            for row in input_rows:
                supplier_id = row["supplier_id"]
                line_item_date = row["line_item_date"]
                desc = row["description"]
                amt_dec = row["amount"]
                amt_f = float(amt_dec)
                vic_id = row["vicinity_id"]
                pmode = row["payment_mode"]
                bank_id = row["bank_id"]
                mode_id = mop_map.get(pmode)

                if not mode_id:
                    raise Exception(f"Mode of Payment '{pmode}' not configured in Parameter table.")

                payable_id = row["payable_id"]

                # Update old payable or insert new payable
                if payable_id:
                    cursor.execute("""
                        UPDATE Payable
                        SET PartnerID=?,
                            VoucherDate=?,
                            LineItemDate=?,
                            Description=?,
                            DebitAmount=?,
                            VicinityID=?,
                            StatusID=?
                        WHERE PayableID=? AND VoucherNo=?
                    """, (
                        supplier_id,
                        voucher_date_obj,
                        line_item_date,
                        desc,
                        amt_f,
                        vic_id,
                        payable_status_id,
                        payable_id,
                        voucher_no
                    ))
                else:
                    cursor.execute("""
                        INSERT INTO Payable
                        (PartnerID, ReferenceID, VoucherDate, LineItemDate, Description,
                         VoucherNo, AccountID, DebitAmount, EmployeeID, VicinityID, StatusID)
                        OUTPUT INSERTED.PayableID
                        VALUES (?,?,?,?,?,?,?,?,?,?)
                    """, (
                        supplier_id, None, voucher_date_obj, line_item_date, desc,
                        voucher_no, payable_acct, amt_f,
                        session["user_id"], vic_id, payable_status_id
                    ))
                    payable_id = cursor.fetchone()[0]

                # FIFO apply
                cursor.execute("""
                    SELECT PurchaseID, BalanceAmount
                    FROM Purchase
                    WHERE PartnerID=? AND BalanceAmount>0
                    ORDER BY InvoiceDate ASC, PurchaseID ASC
                """, (supplier_id,))
                open_bills = [(pid, Decimal(str(bal))) for pid, bal in cursor.fetchall()]

                remaining = amt_dec
                applied_to_bills = Decimal("0.00")

                for purchase_id, bal in open_bills:
                    if remaining <= 0:
                        break

                    pay_amt = min(remaining, bal)
                    new_bal = bal - pay_amt
                    status = paid_id if new_bal == 0 else pending_id

                    cursor.execute("""
                        UPDATE Purchase
                        SET BalanceAmount=?, PurchaseStatusID=?
                        WHERE PurchaseID=?
                    """, (float(new_bal), status, purchase_id))

                    applied_to_bills += pay_amt
                    remaining -= pay_amt

                # Single AP debit (🟢 NEW: map VoucherDate -> line_item_date)
                if applied_to_bills > 0:
                    cursor.execute("""
                        INSERT INTO Ledger (
                            LedgerDate, ReferenceID, [Date], Description,
                            VoucherNo, VoucherDate, ModeOfPayment,
                            AccountID, DebitAmount, CreditAmount,
                            PartnerID, EmployeeID
                        )
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        date.today(), payable_id, date.today(), desc,
                        voucher_no, line_item_date, mode_id,
                        payable_acct, float(applied_to_bills), 0.00,
                        supplier_id, session["user_id"]
                    ))

                # Advance if any (🟢 NEW: map VoucherDate -> line_item_date)
                if remaining > 0:
                    cursor.execute("""
                        INSERT INTO Ledger (
                            LedgerDate, ReferenceID, [Date], Description,
                            VoucherNo, VoucherDate, ModeOfPayment,
                            AccountID, DebitAmount, CreditAmount,
                            PartnerID, EmployeeID
                        )
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        date.today(), payable_id, date.today(),
                        desc + " (Advance)",
                        voucher_no, line_item_date, mode_id,
                        10026, float(remaining), 0.00,
                        supplier_id, session["user_id"]
                    ))

                # Single credit row (🟢 NEW: map VoucherDate -> line_item_date)
                cursor.execute("""
                    INSERT INTO Ledger (
                        LedgerDate, ReferenceID, [Date], Description,
                        VoucherNo, VoucherDate, ModeOfPayment,
                        AccountID, DebitAmount, CreditAmount,
                        PartnerID, EmployeeID
                    )
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    date.today(), payable_id, date.today(), desc,
                    voucher_no, line_item_date, mode_id,
                    (cash_acct if pmode == "cash" else bank_acct), 0.00, amt_f,
                    supplier_id, session["user_id"]
                ))

                # Bank transaction (🟢 NEW: TransactionDate -> line_item_date)
                if pmode == "bank" and bank_id:
                    cursor.execute("""
                        SELECT CurrentBalance, BankName, BankAccountNo
                        FROM Banks
                        WHERE BankID=?
                    """, (bank_id,))
                    bank_row = cursor.fetchone()

                    if not bank_row:
                        raise Exception("Selected bank not found.")

                    opening_bal = Decimal(str(bank_row[0] or 0))
                    bank_name = bank_row[1]
                    bank_acctno = bank_row[2]
                    bank_display = f"{bank_name} - {bank_acctno}"

                    new_bal = opening_bal - amt_dec

                    cursor.execute("""
                        UPDATE Banks
                        SET CurrentBalance=?
                        WHERE BankID=?
                    """, (float(new_bal), bank_id))

                    cursor.execute("""
                        INSERT INTO BankTransaction (
                            BankID, Description, CurrentBalance,
                            DRAmount, CRAmount,
                            ChequeNo, ChequeDate, ChequeClearenceDate,
                            PartnerID, TransactionDate, OpeningBalance, ReferenceID
                        )
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        bank_id,
                        f"Supplier payment {voucher_no} - {bank_display}",
                        float(new_bal),
                        amt_f,
                        0.0,
                        None, None, None,
                        supplier_id,
                        voucher_date_obj,
                        float(opening_bal),
                        payable_id
                    ))

            conn.commit()
            flash("Voucher updated successfully.", "success")
            return redirect(url_for("purchase_bill_list"))

        except Exception as e:
            conn.rollback()
            flash(f"Error: {e}", "error")

            # 🟢 NEW: Fallback for edit parsing to preserve row dates
            fallback_rows = []
            for pid_raw, sup, r_date, desc, vic, amt, pmode_raw, bank_raw in zip_longest(
                request.form.getlist("payable_id[]"),
                request.form.getlist("supplier_id[]"),
                request.form.getlist("line_item_date[]"), # 🟢 NEW
                request.form.getlist("description[]"),
                request.form.getlist("vicinity_id[]"),
                request.form.getlist("amount[]"),
                request.form.getlist("payment_mode[]"),
                request.form.getlist("bank_id[]"),
                fillvalue=""
            ):
                if not ((pid_raw or "").strip() or (sup or "").strip() or (amt or "").strip()):
                    continue

                pmode = (pmode_raw or "cash").strip().lower()
                if pmode not in ("cash", "bank"):
                    pmode = "cash"

                fallback_rows.append({
                    "payable_id": int(pid_raw) if (pid_raw or "").strip() else None,
                    "supplier_id": int(sup) if (sup or "").strip() else None,
                    "line_item_date": r_date, # 🟢 NEW
                    "description": (desc or "").strip(),
                    "amount": float(Decimal(amt)) if (amt or "").strip() else 0,
                    "vicinity_id": int(vic) if (vic or "").strip() else None,
                    "payment_mode": pmode,
                    "bank_id": int(bank_raw) if (bank_raw or "").strip() else None
                })

            return render_edit_form(
                rows=fallback_rows,
                voucher_date_str=request.form.get("voucherDate", "").strip(),
                payable_status_id=request.form.get("payable_status")
            )

        finally:
            conn.close()

    # ---------------- GET → LOAD EXISTING DATA ----------------
    cursor.execute("""
        SELECT
            PayableID,
            PartnerID,
            Description,
            DebitAmount,
            VicinityID,
            VoucherDate,
            StatusID,
            LineItemDate
        FROM Payable
        WHERE VoucherNo=?
        ORDER BY PayableID
    """, (voucher_no,))
    rows = cursor.fetchall()

    if not rows:
        conn.close()
        flash("Voucher not found.", "error")
        return redirect(url_for("purchase_bill_list"))

    voucher_date_str = rows[0][5].strftime("%d/%m/%Y")
    payable_status_id = rows[0][6]

    rows_for_tpl = []
    for r in rows:
        payable_id = r[0]

        cursor.execute("""
            SELECT TOP 1 BankID
            FROM BankTransaction
            WHERE ReferenceID = ?
        """, (payable_id,))
        bank_row = cursor.fetchone()

        if bank_row:
            payment_mode = "bank"
            bank_id = bank_row[0]
        else:
            payment_mode = "cash"
            bank_id = None

        rows_for_tpl.append({
            "payable_id": payable_id,
            "supplier_id": r[1],
            "description": r[2],
            "amount": float(r[3]),
            "vicinity_id": r[4],
            "payment_mode": payment_mode,
            "bank_id": bank_id,
            "line_item_date": r[7].strftime("%d/%m/%Y") if r[7] else "" # 🟢 NEW
        })

    conn.close()

    return render_template(
        "receipt_purchase.html",
        suppliers=suppliers,
        banks=banks,
        vicinities=vicinities,
        rows=rows_for_tpl,
        voucher_no=voucher_no,
        voucher_date=voucher_date_str,
        payable_status_id=payable_status_id,
        view_mode=False,
        edit_mode=True
    )


@payable_bp.route('/receipt_purchase/<int:payable_id>')
@login_required
def receipt_purchase_view(payable_id):
    conn = get_db_connection()
    cur = conn.cursor()

    try:
        # --- 0) Check if Attachment.ReferenceType exists (schema may vary)
        cur.execute("""
            SELECT 1
            FROM sys.columns
            WHERE object_id = OBJECT_ID('dbo.Attachment')
              AND name = 'ReferenceType'
        """)
        has_ref_type = cur.fetchone() is not None

        # --- 1) Load main voucher header
        cur.execute("""
            SELECT VoucherNo, VoucherDate, StatusID
            FROM Payable
            WHERE PayableID = ?

        """, (payable_id,))
        header = cur.fetchone()

        if not header:
            flash("Payment not found.", "error")
            return redirect(url_for('purchase_bill_list'))

        voucher_no, voucher_date, status_id = header


        # --- 2) Load all rows related to this voucher (your existing query)
        cur.execute("""
            SELECT 
                p.PartnerID,
                pa.PartnerName,
                p.Description,
                p.DebitAmount,
                p.VicinityID,
                v.VicinityName,
                mop.ParameterName AS PaymentMode,
                bt.BankID,
                b.BankName,
                b.BankAccountNo,
                p.LineItemDate  -- 🟢 NEW
            FROM Payable p
            LEFT JOIN Partners pa ON p.PartnerID = pa.PartnerID
            LEFT JOIN Vicinity v ON p.VicinityID = v.VicinityID
            LEFT JOIN Ledger l ON l.ReferenceID = p.PayableID
            LEFT JOIN Parameter mop ON mop.ParameterID = l.ModeOfPayment
            LEFT JOIN BankTransaction bt ON bt.ReferenceID = p.PayableID
            LEFT JOIN Banks b ON b.BankID = bt.BankID
            WHERE p.VoucherNo = ?
            GROUP BY p.PartnerID, pa.PartnerName, p.Description, 
                     p.DebitAmount, p.VicinityID, v.VicinityName,
                     mop.ParameterName, bt.BankID, b.BankName, b.BankAccountNo, p.LineItemDate
        """, (voucher_no,))

        rows = []
        for r in cur.fetchall():
            rows.append({
                "supplier_id": r.PartnerID,
                "line_item_date": r.LineItemDate.strftime("%d/%m/%Y") if r.LineItemDate else "", # 🟢 NEW
                "supplier_name": r.PartnerName,
                "description": r.Description,
                "amount": float(r.DebitAmount or 0),
                "vicinity_id": r.VicinityID,
                "vicinity_name": r.VicinityName,
                "payment_mode": (r.PaymentMode or "cash").lower(),
                "bank_id": r.BankID,
                "bank_name": f"{r.BankName} - {r.BankAccountNo}" if r.BankName else None
            })

        # --- 3) Fetch ALL PayableIDs for this voucher (so attachments saved on any row are shown)
        cur.execute("SELECT PayableID FROM Payable WHERE VoucherNo = ?", (voucher_no,))
        payable_ids = [int(x[0]) for x in cur.fetchall()]

        attachments = []
        if payable_ids:
            placeholders = ",".join(["?"] * len(payable_ids))

            if has_ref_type:
                # IMPORTANT: use the same ReferenceType you decided for Payable receipts.
                # You were using/asking for 'Y' earlier -> we'll use 'Y' here.
                sql = f"""
                    SELECT AttachmentID, FileName, MimeType
                    FROM dbo.Attachment
                    WHERE ReferenceType = 'Y'
                      AND ReferenceID IN ({placeholders})
                    ORDER BY ISNULL(SortOrder, 999999), AttachmentID
                """
                cur.execute(sql, tuple(payable_ids))
            else:
                sql = f"""
                    SELECT AttachmentID, FileName, MimeType
                    FROM dbo.Attachment
                    WHERE ReferenceID IN ({placeholders})
                    ORDER BY ISNULL(SortOrder, 999999), AttachmentID
                """
                cur.execute(sql, tuple(payable_ids))

            for a in cur.fetchall():
                attachments.append({
                    "AttachmentID": int(a.AttachmentID),
                    "FileName": a.FileName or f"Attachment-{a.AttachmentID}",
                    "MimeType": a.MimeType or "application/octet-stream",
                    "inline_url": url_for("attachment_inline", attachment_id=a.AttachmentID),
                    "download_url": url_for("attachment_download", attachment_id=a.AttachmentID),
                })

        # --- 4) Load dropdown data (template needs them)
        cur.execute("""
            SELECT PartnerID, PartnerName 
            FROM Partners 
            WHERE PartnerTypeID = 15 
            ORDER BY PartnerName
        """)
        suppliers = cur.fetchall()

        cur.execute("SELECT BankID, BankName, BankAccountNo FROM Banks")
        banks = [(bid, f"{bname} - {acct}") for bid, bname, acct in cur.fetchall()]

        cur.execute("SELECT VicinityID, VicinityName FROM Vicinity")
        vicinities = cur.fetchall()

        return render_template(
            "receipt_purchase.html",
            suppliers=suppliers,
            banks=banks,
            vicinities=vicinities,
            rows=rows,
            voucher_no=voucher_no,
            voucher_date=voucher_date,
            attachments=attachments,     # ✅ PASS ATTACHMENTS
            payable_status_id=status_id,
            view_mode=True
        )

    finally:
        conn.close()


@payable_bp.route('/receipt_purchase/due/<int:partner_id>')
@login_required
def get_due_purchases(partner_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
          p.PurchaseID,                    -- ← include the PK
          p.InvoiceNO,
          p.RRNo,
          p.[Date]       AS bill_date,
          p.InvoiceDate  AS due_date,
          ISNULL(SUM(pd.DiscountAmount),0) AS discount,
          p.TotalAmount      AS original_amount,
          p.BalanceAmount    AS open_balance
        FROM Purchase p
        LEFT JOIN PurchaseDetails pd
          ON p.PurchaseID = pd.PurchaseID
        WHERE p.PartnerID    = ?
          AND p.BalanceAmount > 0
        GROUP BY
          p.PurchaseID,                    -- ← group by it too
          p.InvoiceNO,
          p.RRNo,
          p.[Date],
          p.InvoiceDate,
          p.TotalAmount,
          p.BalanceAmount
        ORDER BY p.InvoiceDate ASC
    """, (partner_id,))

    rows = cursor.fetchall()
    conn.close()

    due_list = []
    for pid, invoice_no, rr_no, bill_dt, due_dt, discount_amt, total_amt, bal_amt in rows:
        due_list.append({
            "PurchaseID":     pid,                  # ← include here
            "bill_no":        invoice_no,
            "rr_no":          rr_no or "",
            "bill_date":      bill_dt.isoformat(),
            "due_date":       due_dt.isoformat() if due_dt else "",
            "discount":       float(discount_amt),
            "original_amount":float(total_amt),
            "open_balance":   float(bal_amt)
        })

    return jsonify(due_list)


@payable_bp.route('/receipt_purchase/validate_voucher')
@login_required
def validate_voucher():
    voucher = request.args.get('voucherNo', '').strip()
    if not voucher:
        return jsonify(unique=False, message="Voucher No cannot be blank"), 400

    conn   = get_db_connection()
    cursor = conn.cursor()
    cursor.execute(
        "SELECT COUNT(1) FROM Ledger WHERE VoucherNo = ?",
        (voucher,)
    )
    exists = cursor.fetchone()[0] > 0
    conn.close()

    if exists:
        return jsonify(unique=False, message="Voucher No  already used.")
    else:
        return jsonify(unique=True)


