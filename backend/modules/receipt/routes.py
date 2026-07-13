"""
modules/receipt/routes.py
Receipt blueprint for customer payments and receipts.
"""
import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from extensions import get_db_connection, login_required, role_required, paginate_query, save_attachments_for, delete_active_form_draft, get_account_id
from utils.fiscal_year import fiscal_year_required
from datetime import datetime
from decimal import Decimal
receipt_bp = Blueprint('receipt', __name__)

@receipt_bp.route('/receipt', methods=['GET', 'POST'])
@login_required
@fiscal_year_required(["voucherDate"], redirect_endpoint="receipt")
def receipt():

    def load_customers_and_banks(conn):
        cur = conn.cursor()

        # Customers (PartnerTypeID = 14)
        cur.execute("""
            SELECT PartnerID, PartnerName
            FROM Partners
            WHERE PartnerTypeID = 14
            ORDER BY PartnerName
        """)
        customers = cur.fetchall()

        # Vicinities (Location)
        cur.execute("""
            SELECT VicinityID, VicinityName
            FROM Vicinity
            WHERE VicinityTypeID IN (1, 2, 9090)
            ORDER BY VicinityName
        """)
        vicinities = cur.fetchall()

        # Banks
        cur.execute("""
            SELECT BankID, BankName, BankAccountNo
            FROM Banks
            ORDER BY BankName
        """)
        banks = [(bank_id, f"{name} - {acc}") for bank_id, name, acc in cur.fetchall()]

        return customers, banks, vicinities

    def generate_next_voucher_no(conn, prefix='REC-', start=1000001):
        cur = conn.cursor()
        cur.execute("""
            SELECT TOP 1 VoucherNo
            FROM Receivable
            WHERE VoucherNo LIKE ?
            ORDER BY ReceivableID DESC
        """, (prefix + '%',))
        row = cur.fetchone()

        if not row or not row[0]:
            return f"{prefix}{start}"

        last_vno = row[0]
        try:
            num_part = int(last_vno.replace(prefix, '').strip())
        except ValueError:
            num_part = start - 1

        return f"{prefix}{num_part + 1}"

    # ─────────────────────────────────────────────
    # POST: SAVE RECEIPT
    # ─────────────────────────────────────────────
    if request.method == 'POST':

        conn = get_db_connection()
        conn.autocommit = False
        cursor = conn.cursor()

        # ✅ Grab files ONCE (don’t do it later after rollbacks/redirects)
        receipt_files = request.files.getlist("attachments")  # name="attachments"
        print("Attachments received:", len(receipt_files), [f.filename for f in receipt_files])

        def render_form_with_data(error_msg=None, rows=None):
            if error_msg:
                flash(error_msg, "danger")

            try:
                customers, banks, vicinities = load_customers_and_banks(conn)
            except Exception:
                customers, banks, vicinities = [], [], []

            voucher_from_form = (request.form.get("voucherNo", "") or "").strip()
            v_no = voucher_from_form if voucher_from_form else generate_next_voucher_no(conn)

            rows_for_tpl = []
            if rows:
                for r in rows:
                    rows_for_tpl.append({
                        "customer_id":  r.get("customer_id"),
                        "description":  r.get("description"),
                        "amount":       float(r.get("amount", 0) or 0),
                        "vicinity_id":  r.get("vicinity_id"),
                        "payment_mode": r.get("payment_mode", "cash"),
                        "bank_id":      r.get("bank_id"),
                    })

            return render_template(
                "receipt.html",
                customers=customers,
                banks=banks,
                vicinities=vicinities,
                rows=rows_for_tpl,
                voucher_no=v_no,
                voucher_date=request.form.get("voucherDate"),
                cheque_date=None,
                payment_mode=None,
                deposit_bank_id=None
            )

        try:
            voucher_no = generate_next_voucher_no(conn)
            
            from datetime import datetime

            vdate_raw = request.form.get("voucherDate")

            try:
                vdate = datetime.strptime(vdate_raw, "%d/%m/%Y").date()
            except Exception:
                conn.rollback()
                return render_form_with_data("Invalid Voucher Date format. Use DD/MM/YYYY.")

            user_id    = session["user_id"]
            # 🔹 Hold / Post (default = Hold)
            receipt_status_id = request.form.get("receipt_status", "9101")
            receipt_status_id = int(receipt_status_id)


            if not voucher_no:
                conn.rollback()
                return render_form_with_data("Voucher No is required.", rows=None)

            if not vdate:
                conn.rollback()
                return render_form_with_data("Voucher Date is required.", rows=None)

            cust_ids_raw = request.form.getlist("customer_id[]")
            descs_raw    = request.form.getlist("description[]")
            vic_ids_raw  = request.form.getlist("vicinity_id[]")
            pmodes_raw   = request.form.getlist("paymentMode[]")
            amounts_raw  = request.form.getlist("amount[]")

            # Only enabled bank selects submit → iterator approach OK
            bank_ids_raw = request.form.getlist("bank_id[]")
            bank_iter    = iter(bank_ids_raw)

            rows = []
            missing_bank = False

            for cust_id_str, desc, vic_str, pm_raw, amt_str in zip(
                cust_ids_raw, descs_raw, vic_ids_raw, pmodes_raw, amounts_raw
            ):
                cust_id_str = (cust_id_str or "").strip()
                if not cust_id_str:
                    continue

                amount = float(amt_str or 0)
                if amount <= 0:
                    continue

                desc_final = (desc or f"Receipt {voucher_no}").strip()

                vic_str = (vic_str or "").strip()
                vicinity_id = int(vic_str) if vic_str else None

                pmode = (pm_raw or "cash").strip().lower()
                if pmode not in ("cash", "bank"):
                    pmode = "cash"

                bank_id = None
                if pmode == "bank":
                    bank_str = (next(bank_iter, "") or "").strip()
                    if not bank_str:
                        missing_bank = True
                    else:
                        bank_id = int(bank_str)

                rows.append({
                    "customer_id": int(cust_id_str),
                    "description": desc_final,
                    "amount": amount,
                    "vicinity_id": vicinity_id,
                    "payment_mode": pmode,
                    "bank_id": bank_id
                })

            if not rows:
                conn.rollback()
                return render_form_with_data(
                    "Please enter at least one customer with a positive amount.",
                    rows=None
                )

            total_paid = sum(r["amount"] for r in rows)
            if total_paid <= 0:
                conn.rollback()
                return render_form_with_data("Total receipt amount must be greater than zero.", rows=rows)

            if missing_bank:
                conn.rollback()
                return render_form_with_data("Please select a bank for all rows with Bank payment mode.", rows=rows)

            # Duplicate voucher check
            cursor.execute("SELECT COUNT(*) FROM Ledger WHERE VoucherNo = ?", (voucher_no,))
            if cursor.fetchone()[0] > 0:
                conn.rollback()
                return render_form_with_data(f"Voucher No {voucher_no} already exists.", rows=rows)

            # Mode of payment mapping
            cursor.execute("""
                SELECT ParameterID, LOWER(ParameterName) AS name
                FROM Parameter
                WHERE ParameterCategory='Mode Of Payment'
            """)
            mop_map = {name: mid for (mid, name) in cursor.fetchall()}
            cash_mop_id   = mop_map.get("cash")
            bank_mop_id   = mop_map.get("bank")
            credit_mop_id = mop_map.get("credit")
            if not cash_mop_id or not bank_mop_id or not credit_mop_id:
                raise Exception("Mode Of Payment entries for Cash/Bank/Credit not configured correctly.")

            # Accounts Receivable
            cursor.execute("""
                SELECT AccountID
                FROM ChartOfAccounts
                WHERE AccountName='Accounts Receivable'
            """)
            ar_row = cursor.fetchone()
            if not ar_row:
                raise Exception("Accounts Receivable account not found in ChartOfAccounts.")
            ar_acct = ar_row[0]

            # Cash / Bank GL
            cash_acct = None
            bank_acct = None
            cursor.execute("""
                SELECT AccountID, AccountName
                FROM ChartOfAccounts
                WHERE AccountName IN ('Cash', 'Bank')
            """)
            for acc_id, acc_name in cursor.fetchall():
                if acc_name == 'Cash':
                    cash_acct = acc_id
                elif acc_name == 'Bank':
                    bank_acct = acc_id
            if not cash_acct or not bank_acct:
                raise Exception("Cash / Bank GL accounts not found in ChartOfAccounts.")

            bank_cache = {}
            def get_bank_info(bank_id):
                if bank_id in bank_cache:
                    return bank_cache[bank_id]
                cursor.execute("SELECT BankName, PartnerID FROM Banks WHERE BankID = ?", (bank_id,))
                row = cursor.fetchone()
                if not row:
                    raise Exception(f"BankID {bank_id} not found.")
                bank_cache[bank_id] = (row[0], row[1])
                return bank_cache[bank_id]

            first_receivable_id = None

            # Insert rows
            for r in rows:
                cust_id     = r["customer_id"]
                desc        = r["description"]
                amount_dec  = r["amount"]
                amount      = float(amount_dec)
                vicinity_id = r["vicinity_id"]
                pmode       = r["payment_mode"]
                bank_id     = r["bank_id"]

                # Receivable
                cursor.execute("""
                    INSERT INTO Receivable (
                        ReferenceID,
                        VoucherDate,
                        Description,
                        VoucherNo,
                        AccountID,
                        DebitAmount,
                        CreditAmount,
                        PartnerID,
                        EmployeeID,
                        VicinityID,
                        StatusID
                               
                    )
                    OUTPUT INSERTED.ReceivableID
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    None,
                    vdate,
                    desc,
                    voucher_no,
                    ar_acct,
                    0.0,
                    amount,
                    cust_id,
                    user_id,
                    vicinity_id,
                    receipt_status_id   
                ))
                receivable_id = cursor.fetchone()[0]
                r["receivable_id"] = receivable_id

                if first_receivable_id is None:
                    first_receivable_id = receivable_id

                # DR side
                if pmode == "cash":
                    mop_id_row      = cash_mop_id
                    dr_acct         = cash_acct
                    bank_partner_id = None
                    code_value      = None
                else:
                    mop_id_row      = bank_mop_id
                    dr_acct         = bank_acct
                    bank_partner_id = cust_id
                    code_value      = bank_id

                # Ledger DR
                cursor.execute("""
                    INSERT INTO Ledger (
                        ReferenceID, [Date], Description, VoucherNo,
                        ModeOfPayment, AccountID,
                        DebitAmount, CreditAmount,
                        PartnerID, EmployeeID,
                        LedgerDate, VoucherDate,
                        Tran_type, Code
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    receivable_id,
                    vdate,
                    desc,
                    voucher_no,
                    mop_id_row,
                    dr_acct,
                    amount,
                    0.0,
                    bank_partner_id,
                    user_id,
                    vdate,
                    vdate,
                    'S',
                    code_value
                ))

                # Ledger CR (AR)
                cursor.execute("""
                    INSERT INTO Ledger (
                        ReferenceID, [Date], Description, VoucherNo,
                        ModeOfPayment, AccountID,
                        DebitAmount, CreditAmount,
                        PartnerID, EmployeeID,
                        LedgerDate, VoucherDate,
                        Tran_type, Code
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    receivable_id,
                    vdate,
                    desc,
                    voucher_no,
                    credit_mop_id,
                    ar_acct,
                    0.0,
                    amount,
                    cust_id,
                    user_id,
                    vdate,
                    vdate,
                    'S',
                    None
                ))

                # Update customer balance
                cursor.execute("""
                    UPDATE Partners
                    SET CurrentBalance = ISNULL(CurrentBalance,0) - ?
                    WHERE PartnerID = ?
                """, (amount, cust_id))

                # FIFO apply
                remaining = amount
                cursor.execute("""
                    SELECT SalesID, BalanceAmount
                    FROM Sales
                    WHERE PartnerID = ? AND BalanceAmount > 0
                    ORDER BY InvoiceDate ASC, SalesID ASC
                """, (cust_id,))
                open_sales = cursor.fetchall()

                for sale_id, bal in open_sales:
                    if remaining <= 0:
                        break
                    bal = float(bal)
                    if bal <= 0:
                        continue

                    bal = float(bal)
                    apply_amt = min(remaining, bal)
                    cursor.execute("""
                        UPDATE Sales
                        SET PaidAmount   = ISNULL(PaidAmount,0) + ?,
                            BalanceAmount = BalanceAmount - ?,
                            IsPaid = CASE
                                        WHEN BalanceAmount - ? = 0 THEN 1
                                        ELSE IsPaid
                                    END,
                            SalesStatusID = CASE
                                                WHEN BalanceAmount - ? = 0 THEN 1008
                                                ELSE SalesStatusID
                                            END
                        WHERE SalesID = ?
                    """, (apply_amt, apply_amt, apply_amt, apply_amt, sale_id))
                    remaining -= apply_amt
                    

                # BankTransaction if bank
                if pmode == "bank":
                    bank_name, bank_partner_id = get_bank_info(bank_id)
                    bank_desc = f"Receipt {voucher_no} - {bank_name}"

                    cursor.execute("""
                        INSERT INTO BankTransaction (
                            BankID,
                            Description,
                            DRAmount,
                            CRAmount,
                            ChequeNo,
                            ChequeDate,
                            ChequeClearenceDate,
                            PartnerID,
                            TransactionDate,
                            OpeningBalance,
                            ReferenceID
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """, (
                        bank_id,
                        bank_desc,
                        0.0,
                        amount,
                        None,
                        None,
                        None,
                        bank_partner_id,
                        vdate,
                        receivable_id
                    ))

                    cursor.execute("""
                        UPDATE Banks
                        SET CurrentBalance = ISNULL(CurrentBalance,0) + ?
                        WHERE BankID = ?
                    """, (amount, bank_id))

            
            if first_receivable_id and receipt_files:
                try:
                    save_attachments_for(
                        cursor,
                        ref_type='R',
                        ref_id=first_receivable_id,
                        request_files=receipt_files,
                        doc_date=vdate,
                        ref_code=voucher_no,
                        attach_column_name='AttachID'
                    )
                    # 💥 ADDED VOUCHER NO TO FLASH MESSAGE
                    flash(f"Receipt {voucher_no} saved successfully", "success")
                except Exception as e:
                    # 💥 ADDED VOUCHER NO TO FLASH MESSAGE
                    flash(f"Receipt {voucher_no} saved, but attachment save failed: {e}", "warning")
            else:
                # 💥 ADDED VOUCHER NO TO FLASH MESSAGE
                flash(f"Receipt {voucher_no} saved successfully.", "success")


            conn.commit()

            delete_active_form_draft(cursor, "receipt")
            conn.commit()

            return redirect(url_for("receipt", saved="1"))

            

        except Exception as e:
            conn.rollback()
            flash(f"Error: {e}", "danger")

            # rebuild rows for re-render
            try:
                customers, banks, vicinities = load_customers_and_banks(conn)
            except Exception:
                customers, banks, vicinities = [], [], []

            cust_ids_raw = request.form.getlist("customer_id[]")
            descs_raw    = request.form.getlist("description[]")
            vic_ids_raw  = request.form.getlist("vicinity_id[]")
            pmodes_raw   = request.form.getlist("paymentMode[]")
            amounts_raw  = request.form.getlist("amount[]")
            bank_ids_raw = request.form.getlist("bank_id[]")
            bank_iter    = iter(bank_ids_raw)

            rows = []
            for cust_id_str, desc, vic_str, pm_raw, amt_str in zip(
                cust_ids_raw, descs_raw, vic_ids_raw, pmodes_raw, amounts_raw
            ):
                cust_id_str = (cust_id_str or "").strip()
                if not cust_id_str:
                    continue

                vic_str  = (vic_str or "").strip()
                pmode    = (pm_raw or "cash").strip().lower()
                if pmode not in ("cash", "bank"):
                    pmode = "cash"

                bank_str = (next(bank_iter, "") or "").strip() if pmode == "bank" else ""

                rows.append({
                    "customer_id":  cust_id_str,
                    "description":  desc,
                    "amount":       amt_str,
                    "vicinity_id":  vic_str or None,
                    "payment_mode": pmode,
                    "bank_id":      bank_str or None
                })


            return render_template(
                "receipt.html",
                customers=customers,
                banks=banks,
                vicinities=vicinities,
                rows=None,
                voucher_no=next_voucher_no,
                voucher_date=today_str,
                cheque_date=None,
                payment_mode="cash",
                deposit_bank_id=None,
                edit_mode=False,
                view_mode=False
            )

        finally:
            conn.close()

    # ─────────────────────────────────────────────
    # GET
    # ─────────────────────────────────────────────
    conn = get_db_connection()
    customers, banks, vicinities = load_customers_and_banks(conn)
    next_voucher_no = generate_next_voucher_no(conn)
    conn.close()

    from datetime import datetime
    today_str = datetime.today().strftime("%d/%m/%Y")

    return render_template(
        "receipt.html",
        customers=customers,
        banks=banks,
        vicinities=vicinities,
        rows=None,
        voucher_no=next_voucher_no,
        voucher_date=today_str,   # ✅ now defined
        cheque_date=None,
        payment_mode="cash",
        deposit_bank_id=None,
        edit_mode=False,
        view_mode=False

    )


@receipt_bp.route('/receipt/edit/<int:receivable_id>', methods=['GET', 'POST'])
@login_required
def edit_receipt(receivable_id):
    

    # ─────────────────────────────────────────────
    # Helpers (reuse from add route)
    # ─────────────────────────────────────────────
    def load_customers_and_banks():
        cur = conn.cursor()

        cur.execute("""
            SELECT PartnerID, PartnerName
            FROM Partners
            WHERE PartnerTypeID = 14
            ORDER BY PartnerName
        """)
        customers = cur.fetchall()

        cur.execute("""
            SELECT VicinityID, VicinityName
            FROM Vicinity
            WHERE VicinityTypeID IN (1, 2, 9090)
            ORDER BY VicinityName
        """)
        vicinities = cur.fetchall()

        cur.execute("""
            SELECT BankID, BankName, BankAccountNo
            FROM Banks
            ORDER BY BankName
        """)
        banks = [(b, f"{n} - {a}") for b, n, a in cur.fetchall()]

        return customers, banks, vicinities

    if request.method == 'POST':

        conn = get_db_connection()
        conn.autocommit = False
        cursor = conn.cursor()

        try:
            from datetime import datetime

            # =========================================================
            # BASIC INPUTS
            # =========================================================
            voucher_no = None
            cursor.execute("SELECT VoucherNo FROM Receivable WHERE ReceivableID=?", (receivable_id,))
            row = cursor.fetchone()
            if not row:
                raise Exception("Receipt not found.")
            voucher_no = row[0]

            vdate_raw = request.form.get("voucherDate")
            try:
                vdate = datetime.strptime(vdate_raw, "%d/%m/%Y").date()
            except Exception:
                raise Exception("Invalid Voucher Date format. Use DD/MM/YYYY.")

            receipt_status_id = int(request.form.get("receipt_status", 9101))
            user_id = session["user_id"]

            # =========================================================
            # 1. GET OLD DATA (REVERSAL)
            # =========================================================
            cursor.execute("""
                SELECT PartnerID, CreditAmount
                FROM Receivable
                WHERE VoucherNo = ?
            """, (voucher_no,))
            old_rows = cursor.fetchall()

            # Reverse Partner balance
            for cust_id, amt in old_rows:
                cursor.execute("""
                    UPDATE Partners
                    SET CurrentBalance = ISNULL(CurrentBalance,0) + ?
                    WHERE PartnerID = ?
                """, (amt, cust_id))

            # Reverse Bank balance
            cursor.execute("""
                SELECT BankID, CRAmount
                FROM BankTransaction
                WHERE ReferenceID IN (
                    SELECT ReceivableID FROM Receivable WHERE VoucherNo = ?
                )
            """, (voucher_no,))
            for bank_id, amt in cursor.fetchall():
                cursor.execute("""
                    UPDATE Banks
                    SET CurrentBalance = ISNULL(CurrentBalance,0) - ?
                    WHERE BankID = ?
                """, (amt, bank_id))

            
            customer_ids = list(set([r[0] for r in old_rows]))

            # Reverse FIFO effect
            cursor.execute("""
                SELECT PartnerID, CreditAmount
                FROM Receivable
                WHERE VoucherNo = ?
            """, (voucher_no,))

            for cust_id, amt in old_rows:

                remaining = float(amt)

                cursor.execute("""
                    SELECT SalesID, PaidAmount
                    FROM Sales
                    WHERE PartnerID = ? AND PaidAmount > 0
                    ORDER BY InvoiceDate DESC, SalesID DESC
                """, (cust_id,))

                for sid, paid in cursor.fetchall():
                    if remaining <= 0:
                        break

                    paid = float(paid)
                    reverse_amt = min(remaining, paid)

                    cursor.execute("""
                        UPDATE Sales
                        SET PaidAmount = PaidAmount - ?,
                            BalanceAmount = BalanceAmount + ?,
                            IsPaid = CASE WHEN BalanceAmount + ? > 0 THEN 0 ELSE IsPaid END,
                            SalesStatusID = CASE 
                                                WHEN BalanceAmount + ? > 0 THEN SalesStatusID
                                                ELSE SalesStatusID
                                            END
                        WHERE SalesID = ?
                    """, (reverse_amt, reverse_amt, reverse_amt, reverse_amt, sid))

                    remaining -= reverse_amt

            # =========================================================
            # DELETE OLD LEDGER & BANK TXN
            # =========================================================
            cursor.execute("DELETE FROM Ledger WHERE VoucherNo = ?", (voucher_no,))
            cursor.execute("""
                DELETE FROM BankTransaction
                WHERE ReferenceID IN (
                    SELECT ReceivableID FROM Receivable WHERE VoucherNo = ?
                )
            """, (voucher_no,))

            # =========================================================
            # PREPARE NEW ROWS (SAME AS ADD)
            # =========================================================
            cust_ids = request.form.getlist("customer_id[]")
            descs = request.form.getlist("description[]")
            vic_ids = request.form.getlist("vicinity_id[]")
            pmodes = request.form.getlist("paymentMode[]")
            amounts = request.form.getlist("amount[]")
            bank_ids = request.form.getlist("bank_id[]")
            bank_iter = iter(bank_ids)

            rows = []
            missing_bank = False
            cursor.execute("""
                SELECT ParameterID, LOWER(ParameterName)
                FROM Parameter
                WHERE ParameterCategory='Mode Of Payment'
            """)
            mop_map = {name: pid for pid, name in cursor.fetchall()}

            cash_mop_id = mop_map.get("cash")
            bank_mop_id = mop_map.get("bank")
            credit_mop_id = mop_map.get("credit")

            for c, d, v, p, a in zip(cust_ids, descs, vic_ids, pmodes, amounts):

                if not c:
                    continue

                amt = float(a or 0)
                if amt <= 0:
                    continue

                bank_id = None
                if p == "bank":
                    bank_str = (next(bank_iter, "") or "").strip()
                    if not bank_str:
                        missing_bank = True
                    else:
                        bank_id = int(bank_str)

                rows.append({
                    "customer_id": int(c),
                    "desc": (d or f"Receipt {voucher_no}").strip(),
                    "amount": amt,
                    "vicinity": int(v) if v else None,
                    "pmode": p if p in ("cash", "bank") else "cash",
                    "bank_id": bank_id
                })

            if not rows:
                raise Exception("No valid rows found.")

            if missing_bank:
                raise Exception("Bank required for bank payment mode.")

            # =========================================================
            # UPDATE RECEIVABLE
            # =========================================================
            cursor.execute("SELECT ReceivableID FROM Receivable WHERE VoucherNo=?", (voucher_no,))
            rec_ids = [r[0] for r in cursor.fetchall()]

            for rec_id, r in zip(rec_ids, rows):
                cursor.execute("""
                    UPDATE Receivable
                    SET VoucherDate=?, Description=?, CreditAmount=?,
                        PartnerID=?, VicinityID=?, StatusID=?, EmployeeID=?
                    WHERE ReceivableID=?
                """, (
                    vdate, r["desc"], r["amount"],
                    r["customer_id"], r["vicinity"],
                    receipt_status_id, user_id, rec_id
                ))

            # =========================================================
            # LOAD ACCOUNTS (same as add)
            # =========================================================
            cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName='Accounts Receivable'")
            ar_acct = cursor.fetchone()[0]

            cursor.execute("SELECT AccountID, AccountName FROM ChartOfAccounts WHERE AccountName IN ('Cash','Bank')")
            accs = cursor.fetchall()
            cash_acct = [a[0] for a in accs if a[1]=='Cash'][0]
            bank_acct = [a[0] for a in accs if a[1]=='Bank'][0]

            # =========================================================
            # REBUILD EVERYTHING (LIKE ADD)
            # =========================================================
            for rec_id, r in zip(rec_ids, rows):

                amt = r["amount"]
                cust = r["customer_id"]

                # DR
                dr_acct = cash_acct if r["pmode"] == "cash" else bank_acct

                # DR side
                if r["pmode"] == "cash":
                    mop_id_row = cash_mop_id
                    dr_acct = cash_acct
                    bank_partner_id = None
                    code_value = None
                else:
                    mop_id_row = bank_mop_id
                    dr_acct = bank_acct

                    cursor.execute("SELECT BankName, PartnerID FROM Banks WHERE BankID=?", (r["bank_id"],))
                    bank_name, bank_partner_id = cursor.fetchone()
                    code_value = r["bank_id"]

                cursor.execute("""
                    INSERT INTO Ledger (
                        ReferenceID, [Date], Description, VoucherNo,
                        ModeOfPayment, AccountID,
                        DebitAmount, CreditAmount,
                        PartnerID, EmployeeID,
                        LedgerDate, VoucherDate,
                        Tran_type, Code
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    rec_id,
                    vdate,
                    r["desc"],
                    voucher_no,
                    mop_id_row,
                    dr_acct,
                    amt,
                    0.0,
                    bank_partner_id,
                    user_id,
                    vdate,
                    vdate,
                    'S',
                    code_value
                ))

                # CR
                cursor.execute("""
                    INSERT INTO Ledger (
                        ReferenceID, [Date], Description, VoucherNo,
                        ModeOfPayment, AccountID,
                        DebitAmount, CreditAmount,
                        PartnerID, EmployeeID,
                        LedgerDate, VoucherDate,
                        Tran_type, Code
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    rec_id,
                    vdate,
                    r["desc"],
                    voucher_no,
                    credit_mop_id,
                    ar_acct,
                    0.0,
                    amt,
                    cust,
                    user_id,
                    vdate,
                    vdate,
                    'S',
                    None
                ))

                # Partner Balance
                cursor.execute("""
                    UPDATE Partners
                    SET CurrentBalance = ISNULL(CurrentBalance,0) - ?
                    WHERE PartnerID=?
                """, (amt, cust))

                # FIFO APPLY
                remaining = amt

                cursor.execute("""
                    SELECT SalesID, BalanceAmount
                    FROM Sales
                    WHERE PartnerID=? AND BalanceAmount>0
                    ORDER BY InvoiceDate
                """, (cust,))

                

                for sid, bal in cursor.fetchall():
                    bal = float(bal)
                    if remaining <= 0:
                        break

                    apply_amt = min(remaining, bal)

                    cursor.execute("""
                        UPDATE Sales
                        SET PaidAmount = ISNULL(PaidAmount,0) + ?,
                        BalanceAmount = BalanceAmount - ?,
                        IsPaid = CASE 
                                    WHEN BalanceAmount - ? = 0 THEN 1 
                                    ELSE IsPaid 
                                END,
                        SalesStatusID = CASE 
                                            WHEN BalanceAmount - ? = 0 THEN 1008 
                                            ELSE SalesStatusID 
                                        END
                        WHERE SalesID=?
                    """, (apply_amt, apply_amt, apply_amt, apply_amt, sid))

                    remaining -= apply_amt

                # Bank
                if r["pmode"] == "bank" and r["bank_id"]:
                    cursor.execute("""
                        INSERT INTO BankTransaction (
                            BankID,
                            Description,
                            DRAmount,
                            CRAmount,
                            ChequeNo,
                            ChequeDate,
                            ChequeClearenceDate,
                            PartnerID,
                            TransactionDate,
                            OpeningBalance,
                            ReferenceID
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                    """, (
                        r["bank_id"],
                        f"Receipt {voucher_no}",
                        0.0,
                        amt,
                        None,
                        None,
                        None,
                        r["customer_id"],   # ✅ THIS IS YOUR REQUIREMENT
                        vdate,
                        rec_id
                    ))

                    cursor.execute("""
                        UPDATE Banks
                        SET CurrentBalance = ISNULL(CurrentBalance,0) + ?
                        WHERE BankID=?
                    """, (amt, r["bank_id"]))

            conn.commit()
            flash("Receipt updated successfully.", "success")
            return redirect(url_for("receipt_list"))

        except Exception as e:
            conn.rollback()
            flash(f"Error: {e}", "danger")

        finally:
            conn.close()

    # ─────────────────────────────────────────────
    # GET → LOAD DATA FOR EDIT
    # ─────────────────────────────────────────────
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT VoucherNo, VoucherDate, StatusID
        FROM Receivable
        WHERE ReceivableID = ?
    """, (receivable_id,))
    header = cursor.fetchone()

    if not header:
        conn.close()
        flash("Receipt not found.", "danger")
        return redirect(url_for("receipt"))

    voucher_no, voucher_date, receipt_status_id = header

    # Load Mode of Payment IDs
    cursor.execute("""
        SELECT ParameterID, LOWER(ParameterName)
        FROM Parameter
        WHERE ParameterCategory = 'Mode Of Payment'
    """)
    mop_map = {name: pid for pid, name in cursor.fetchall()}

    cash_mop_id = mop_map.get("cash")
    bank_mop_id = mop_map.get("bank")

    # Load rows WITH ledger join
    cursor.execute("""
        SELECT r.ReceivableID,
            r.PartnerID,
            r.Description,
            r.VicinityID,
            r.CreditAmount,
            l.ModeOfPayment,
            l.Code AS BankID
        FROM Receivable r
        JOIN Ledger l ON r.ReceivableID = l.ReferenceID
        WHERE r.VoucherNo = ?
        AND l.DebitAmount > 0
        ORDER BY r.ReceivableID
    """, (voucher_no,))

    rows_raw = cursor.fetchall()

    rows = []
    for row in rows_raw:
        mop_id = row[5]

        rows.append({
            "customer_id": row[1],
            "description": row[2],
            "amount": float(row[4]),
            "vicinity_id": row[3],
            "payment_mode": "cash" if mop_id == cash_mop_id else "bank",
            "bank_id": row[6]
        })

    customers, banks, vicinities = load_customers_and_banks()
    conn.close()

    voucher_date_str = voucher_date.strftime("%d/%m/%Y") if voucher_date else ""

    return render_template(
        "receipt.html",
        customers=customers,
        banks=banks,
        vicinities=vicinities,
        rows=rows,
        voucher_no=voucher_no,
        voucher_date=voucher_date_str,
        receipt_status_id=receipt_status_id,
        view_mode=False,  # editable
        edit_mode=True,
        receivable_id=receivable_id
    )


@receipt_bp.route('/receipt/view/<int:rid>')
@login_required
def receipt_view(rid):
    conn = get_db_connection()
    cur = conn.cursor()

    # Load header
    cur.execute("""
        SELECT VoucherNo, VoucherDate, StatusID
        FROM Receivable
        WHERE ReceivableID = ?

    """, (rid,))
    header = cur.fetchone()

    if not header:
        flash("Receipt not found.", "danger")
        return redirect(url_for("receipt_list"))

    voucher_no, voucher_date, receipt_status_id = header


    # Load Mode of Payment IDs (cash/bank)
    cur.execute("""
        SELECT ParameterID, LOWER(ParameterName)
        FROM Parameter
        WHERE ParameterCategory = 'Mode Of Payment'
    """)
    mop_map = {name: pid for pid, name in cur.fetchall()}

    cash_mop_id = mop_map.get("cash")
    bank_mop_id = mop_map.get("bank")

    # Load rows
    cur.execute("""
        SELECT r.ReceivableID,
               r.PartnerID,
               r.Description,
               r.VicinityID,
               r.CreditAmount AS Amount,
               l.ModeOfPayment,
               l.Code AS BankID
        FROM Receivable r
        JOIN Ledger l ON r.ReceivableID = l.ReferenceID
        WHERE r.VoucherNo = ? AND l.DebitAmount > 0
    """, (voucher_no,))
    rows_raw = cur.fetchall()

    rows = []
    for row in rows_raw:
        mop_id = row[5]

        rows.append({
            "customer_id": row[1],
            "description": row[2],
            "vicinity_id": row[3],
            "amount": float(row[4]),
            "payment_mode": "cash" if mop_id == cash_mop_id else "bank",
            "bank_id": row[6]
        })

    # Load dropdown data
    # (use same helper as receipt() function)
    def load_cbv(conn):
        c = conn.cursor()
        c.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerTypeID = 14 ORDER BY PartnerName")
        customers = c.fetchall()

        c.execute("SELECT BankID, BankName, BankAccountNo FROM Banks")
        banks = [(bid, f"{bn} - {acc}") for bid, bn, acc in c.fetchall()]

        c.execute("SELECT VicinityID, VicinityName FROM Vicinity WHERE VicinityTypeID IN (1,2,9090)")
        vicinities = c.fetchall()

        return customers, banks, vicinities

    customers, banks, vicinities = load_cbv(conn)

    conn.close()

    return render_template(
        "receipt.html",
        customers=customers,
        banks=banks,
        vicinities=vicinities,
        rows=rows,
        voucher_no=voucher_no,
        voucher_date=voucher_date,
        receipt_status_id=receipt_status_id,
        view_mode=True
    )


@receipt_bp.route('/api/pending_sales/<int:customer_id>')
@login_required
def api_pending_sales(customer_id):
    conn   = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
      SELECT
        SalesID,
        InvoiceNo,
        CONVERT(VARCHAR(10), InvoiceDate, 120) AS InvoiceDate,
        DATEDIFF(day, InvoiceDate, GETDATE())  AS DueDays,
        (BalanceAmount + PaidAmount)           AS InvoiceAmount,
        BalanceAmount                          AS BalanceAmount
      FROM Sales
      WHERE PartnerID=? AND BalanceAmount>0
      ORDER BY InvoiceDate ASC
    """, (customer_id,))
    cols = [c[0] for c in cursor.description]
    rows = cursor.fetchall()
    conn.close()
    return jsonify([dict(zip(cols, r)) for r in rows])


@receipt_bp.route('/record_payment', methods=['POST'])
@login_required
def record_payment():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        data = request.get_json()
        partner_id = data['partner_id']
        amount = float(data['amount'])
        payment_mode = data['payment_mode']
        invoice_no = data.get('invoice_no', '')
        
        # Get current date
        payment_date = datetime.datetime.now().strftime('%Y-%-m-%d')

        # Determine account based on payment mode
        account_map = {
            'Cash': 501,
            'Bank': 503,
            'Advance': 504
        }
        debit_account = account_map.get(payment_mode, 501)

        # Record payment receipt
        cursor.execute('''
            INSERT INTO Ledger ([Date], [Description], AccountID, DebitAmount, CreditAmount, PartnerID)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            payment_date,
            f"Payment Received - {invoice_no}" if invoice_no else "General Payment",
            debit_account,
            amount,
            0,
            partner_id
        ))

        # Reduce accounts receivable
        cursor.execute('''
            INSERT INTO Ledger ([Date], [Description], AccountID, DebitAmount, CreditAmount, PartnerID)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (
            payment_date,
            f"AR Adjustment - {invoice_no}" if invoice_no else "AR Adjustment",
            502,  # Accounts Receivable
            0,
            amount,
            partner_id
        ))

        # Update sales record if specific invoice
        if invoice_no:
            cursor.execute('''
                UPDATE Sales SET 
                    PaidAmount = PaidAmount + ?,
                    BalanceAmount = BalanceAmount - ?,
                    IsPaid = CASE WHEN BalanceAmount - ? <= 0 THEN 'Yes' ELSE 'No' END
                WHERE InvoiceNo = ?
            ''', (amount, amount, amount, invoice_no))

        conn.commit()
        return jsonify({"message": "Payment recorded successfully"}), 200

    except pyodbc.Error as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()


@receipt_bp.route('/receive_payment', methods=['POST'])
@login_required
def receive_payment():
    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        payment_data = {
            'date': request.form['paymentDate'],
            'amount': float(request.form['amount']),
            'mode': request.form['paymentMode'],
            'partner_id': int(request.form['partnerId']),
            'sale_id': int(request.form.get('saleId', 0)),
            'employee_id': session.get('user_id', 1)
        }

        # Determine account based on payment mode
        account_map = {
            'Cash': 501,
            'Bank': 503,
            'Advance': 504
        }
        debit_account = account_map.get(payment_data['mode'], 501)

        # Record payment receipt
        cursor.execute('''
            INSERT INTO Ledger (
                [Date], [Description], AccountID, DebitAmount, CreditAmount,
                PartnerID, EmployeeID, ReferenceID
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            payment_data['date'],
            f"Payment Received - Partner {payment_data['partner_id']}",
            debit_account,
            payment_data['amount'],
            0,
            payment_data['partner_id'],
            payment_data['employee_id'],
            payment_data['sale_id']
        ))

        # Reduce accounts receivable
        cursor.execute('''
            INSERT INTO Ledger (
                [Date], [Description], AccountID, DebitAmount, CreditAmount,
                PartnerID, EmployeeID, ReferenceID
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ''', (
            payment_data['date'],
            f"AR Adjustment - Partner {payment_data['partner_id']}",
            502,  # Accounts Receivable
            0,
            payment_data['amount'],
            payment_data['partner_id'],
            payment_data['employee_id'],
            payment_data['sale_id']
        ))

        # Update sales record if linked to specific invoice
        if payment_data['sale_id'] > 0:
            cursor.execute('''
                UPDATE Sales SET 
                    PaidAmount = PaidAmount + ?,
                    BalanceAmount = BalanceAmount - ?,
                    IsPaid = CASE WHEN BalanceAmount - ? <= 0 THEN 'Yes' ELSE 'No' END
                WHERE SalesID = ?
            ''', (payment_data['amount'], payment_data['amount'], payment_data['amount'], payment_data['sale_id']))

        conn.commit()
        flash("Payment recorded successfully!", "success")
        return redirect(url_for('dashboard'))

    except pyodbc.Error as e:
        conn.rollback()
        flash(f"Error processing payment: {str(e)}", "error")
        return redirect(url_for('dashboard'))
    finally:
        conn.close()


@receipt_bp.route('/receipt_list')
@login_required
def receipt_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    # ─── Get filters from query string ───────────────────────────────
    customer_id = request.args.get('customer_id')
    date_from = request.args.get('dateFrom')
    date_to = request.args.get('dateTo')
    page = request.args.get('page', default=1, type=int)
    per_page = 20

    try:
        # ─── Get customers for dropdown (PartnerTypeID = 10 or whatever type) ───
        cursor.execute("""
            SELECT PartnerID, PartnerName
FROM Partners
WHERE PartnerTypeID = 14

        """)
        customers = cursor.fetchall()

        # ─── Filters ───────────────────────────────────────────────
        filters = ["p.CreditAmount > 0"]  # Only include receipts with positive CreditAmount
        params = []

        if customer_id:
            filters.append("p.PartnerID = ?")
            params.append(customer_id)
        if date_from:
            filters.append("p.VoucherDate >= ?")
            params.append(date_from)
        if date_to:
            filters.append("p.VoucherDate <= ?")
            params.append(date_to)

        where_clause = "WHERE " + " AND ".join(filters)

        # ─── Count Query ─────────────────────────────────────────────
        count_query = f"""
            SELECT COUNT(*)
            FROM Receivable p
            LEFT JOIN Partners partner ON p.PartnerID = partner.PartnerID
            {where_clause}
        """

        # ─── Base Query ──────────────────────────────────────────────
        base_query = f"""
            SELECT
                p.ReceivableID,
                p.VoucherNo,
                FORMAT(p.VoucherDate, 'yyyy-MM-dd') AS VoucherDate,
                partner.PartnerName AS Customer,
                p.CreditAmount,
                param.ParameterName AS Status

            FROM Receivable p
            LEFT JOIN Partners partner ON p.PartnerID = partner.PartnerID
            LEFT JOIN Parameter param ON p.StatusID = param.ParameterID

            {where_clause}
            ORDER BY p.ReceivableID DESC
        """

        # ─── Execute paginated query ────────────────────────────────
        result = paginate_query(cursor, base_query, count_query, params, page, per_page)
        receipt_rows = result['results']

    except Exception as exc:
        flash(f"Error fetching receipts: {exc}", "error")
        receipt_rows = []
        customers = []
        result = {
            'page': 1, 'total_pages': 1, 'total_records': 0,
            'start_index': 0, 'end_index': 0
        }

    finally:
        conn.close()

    return render_template(
        'receipt_list.html',
        receipts=receipt_rows,
        customers=customers,
        customer_id=customer_id,
        dateFrom=date_from,
        dateTo=date_to,
        page=page,
        total_pages=result['total_pages'],
        total_records=result['total_records'],
        start_index=result['start_index'],
        end_index=result['end_index']
    )


