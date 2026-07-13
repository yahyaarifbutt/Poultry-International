"""
modules/journal_voucher/routes.py
Journal Voucher blueprint for double entry journal adjustments.
"""
import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from extensions import get_db_connection, login_required, role_required, paginate_query
from utils.fiscal_year import fiscal_year_required
from datetime import datetime
from decimal import Decimal, InvalidOperation
journal_voucher_bp = Blueprint('journal_voucher', __name__)

def _parse_jv_date(s):
    """Parse date from DD/MM/YYYY, DD/MM/YY, DD-MM-YYYY, DD-MM-YY, DDMMYY, DDMMYYYY, or YYYY-MM-DD.
    Returns a date string in YYYY-MM-DD format for SQL, or None on failure."""
    if not s:
        return None
    s = s.strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d%m%y", "%d%m%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None

@journal_voucher_bp.route("/journal_vouchers/add", methods=["GET", "POST"])
@login_required
@fiscal_year_required(["TransactionDate"], redirect_endpoint="add_journal_voucher")
def add_journal_voucher():
    conn = get_db_connection()
    cursor = conn.cursor()

    # ─────────────────────────────────────────────────────────────────────────
    # Load dropdown data
    # ─────────────────────────────────────────────────────────────────────────
    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        ORDER BY AccountName
    """)
    accounts = cursor.fetchall()

    cursor.execute("""
        SELECT PartnerID, PartnerName
        FROM Partners
        WHERE PartnerTypeID IN (14,15,16)
        ORDER BY PartnerName
    """)
    partners = cursor.fetchall()

    cursor.execute("""
        SELECT EmployeeID, EmployeeName
        FROM Employees
        ORDER BY EmployeeName
    """)
    employees = cursor.fetchall()

    cursor.execute("""
        SELECT BankID, BankName, BankAccountNo
        FROM Banks
        ORDER BY BankName
    """)
    banks = cursor.fetchall()

    cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName LIKE '%Bank%'")
    bank_account_ids = [r[0] for r in cursor.fetchall()]

    party_options = []
    for pid, pname in partners:
        party_options.append((f"P:{pid}", pname))
    for eid, ename in employees:
        party_options.append((f"E:{eid}", ename))
        
    bank_options = []
    for bid, bname, bacc in banks:
        bank_options.append((f"B:{bid}", f"{bname} - {bacc}"))

    cursor.execute("""
        SELECT ProductID, ProductName
        FROM Products
        ORDER BY ProductName
    """)
    products = cursor.fetchall()

    # ─────────────────────────────────────────────────────────────────────────
    # Voucher number (display only)
    # ─────────────────────────────────────────────────────────────────────────
    year = datetime.now().year
    cursor.execute("""
        SELECT ISNULL(MAX(
            TRY_CAST(PARSENAME(REPLACE(JVNumber,'-','.'), 2) AS INT)
        ), 0) + 1
        FROM JournalVouchers
        WHERE RIGHT(JVNumber,4) = ?
    """, (str(year),))
    seq = cursor.fetchone()[0]
    next_voucher_no = f"JV-{seq}-{year}"

    # ─────────────────────────────────────────────────────────────────────────
    # Helpers
    # ─────────────────────────────────────────────────────────────────────────
    def safe_decimal(x) -> Decimal:
        try:
            s = (str(x) if x is not None else "").strip()
            if s == "":
                return Decimal("0")
            return Decimal(s)
        except (InvalidOperation, ValueError, TypeError):
            return Decimal("0")

    def parse_party_value(party_val: str):
        """
        'P:12' -> (partner_id=12, employee_id=None, bank_id=None)
        'E:7'  -> (partner_id=None, employee_id=7, bank_id=None)
        'B:5'  -> (partner_id=None, employee_id=None, bank_id=5)
        empty/invalid -> (None, None, None)
        """
        if not party_val:
            return None, None, None

        party_val = str(party_val).strip()
        if not party_val:
            return None, None, None

        if party_val.startswith("P:"):
            try:
                return int(party_val.split(":", 1)[1]), None, None
            except ValueError:
                return None, None, None

        if party_val.startswith("E:"):
            try:
                return None, int(party_val.split(":", 1)[1]), None
            except ValueError:
                return None, None, None
                
        if party_val.startswith("B:"):
            try:
                return None, None, int(party_val.split(":", 1)[1])
            except ValueError:
                return None, None, None

        return None, None, None

    def get_at(lst, i, default=""):
        return lst[i] if i < len(lst) else default

    # ─────────────────────────────────────────────────────────────────────────
    # POST
    # ─────────────────────────────────────────────────────────────────────────
    if request.method == "POST":
        jv_date     = (request.form.get("TransactionDate", "") or "").strip()
        description = (request.form.get("description") or "").strip() or None
        acct_no     = (request.form.get("AccountNo") or "").strip() or None
        cheque_no   = (request.form.get("ChequeNo") or "").strip() or None
        cheque_date = (request.form.get("ChequeDate") or "").strip() or None
        status_id   = request.form.get("jv_status", "9101")

        created_by = session.get("user_id")

        if not jv_date:
            flash("Transaction Date is required.", "error")
            conn.close()

            return render_template(
                "journal_voucher.html",
                accounts=accounts,
                party_options=party_options,
                bank_options=bank_options,
                bank_account_ids=bank_account_ids,
                products=products,
                next_voucher_no=next_voucher_no,
                form_data=request.form,
                edit_mode=False,
                view_mode=False
            )

        jv_date = _parse_jv_date(jv_date)
        if not jv_date:
            flash("Invalid Transaction Date format. Use DD/MM/YYYY, DD-MM-YYYY, DDMMYY, DDMMYYYY, or YYYY-MM-DD.", "error")
            conn.close()
            return render_template(
                "journal_voucher.html",
                accounts=accounts,
                party_options=party_options,
                bank_options=bank_options,
                bank_account_ids=bank_account_ids,
                products=products,
                next_voucher_no=next_voucher_no,
                form_data=request.form,
                edit_mode=False,
                view_mode=False
            )

        try:
            status_id = int(status_id)
        except ValueError:
            status_id = 9101

        # Read raw lists (now product is always enabled, so it should post normally)
        acct_ids    = request.form.getlist("account_id[]")
        party_vals  = request.form.getlist("party_emp_id[]")
        product_ids = request.form.getlist("product_id[]")
        debits      = request.form.getlist("debit_amount[]")
        credits     = request.form.getlist("credit_amount[]")
        line_descs  = request.form.getlist("line_description[]")

        # Determine row count safely (still using max for robustness)
        row_count = max(
            len(acct_ids), len(party_vals), len(product_ids),
            len(debits), len(credits), len(line_descs), 0
        )

        lines = []
        for idx in range(row_count):
            acct_str  = (get_at(acct_ids, idx, "") or "").strip()
            party_val = (get_at(party_vals, idx, "") or "").strip() or None
            prod_str  = (get_at(product_ids, idx, "") or "").strip() or None
            d         = safe_decimal(get_at(debits, idx, "0"))
            c         = safe_decimal(get_at(credits, idx, "0"))
            ld        = (get_at(line_descs, idx, "") or "").strip() or None

            has_amount = (d > 0) or (c > 0)

            # amount but no account => error
            if has_amount and not acct_str:
                flash(f"Row {idx+1}: Please select Account Title (you entered Debit/Credit).", "error")
                conn.close()
                return render_template(
                    "journal_voucher.html",
                    accounts=accounts,
                    party_options=party_options,
                    bank_options=bank_options,
                    bank_account_ids=bank_account_ids,
                    products=products,
                    next_voucher_no=next_voucher_no,
                    form_data=request.form,
                    edit_mode=False,
                    view_mode=False
                )

            # empty row => skip
            if not acct_str and not has_amount and not party_val and not prod_str and not ld:
                continue

            # parse account id (if row not skipped)
            if not acct_str:
                flash(f"Row {idx+1}: Please select Account Title.", "error")
                conn.close()
                return render_template(
                    "journal_voucher.html",
                    accounts=accounts,
                    party_options=party_options,
                    bank_options=bank_options,
                    bank_account_ids=bank_account_ids,
                    products=products,
                    next_voucher_no=next_voucher_no,
                    form_data=request.form,
                    edit_mode=False,
                    view_mode=False
                )

            try:
                acct_id = int(acct_str)
            except (ValueError, TypeError):
                flash(f"Row {idx+1}: Invalid Account Title selected.", "error")
                conn.close()
                return render_template(
                    "journal_voucher.html",
                    accounts=accounts,
                    party_options=party_options,
                    bank_options=bank_options,
                    bank_account_ids=bank_account_ids,
                    products=products,
                    next_voucher_no=next_voucher_no,
                    form_data=request.form,
                    edit_mode=False,
                    view_mode=False
                )

            # must be either debit or credit (not both, not neither)
            if (d == 0 and c == 0) or (d > 0 and c > 0):
                flash(f"Row {idx+1}: Enter either Debit OR Credit (not both).", "error")
                conn.close()
                return render_template(
                    "journal_voucher.html",
                    accounts=accounts,
                    party_options=party_options,
                    bank_options=bank_options,
                    bank_account_ids=bank_account_ids,
                    products=products,
                    next_voucher_no=next_voucher_no,
                    form_data=request.form,
                    edit_mode=False,
                    view_mode=False
                )

            partner_id_line, employee_id_line, bank_id_line = parse_party_value(party_val)

            # ✅ NEW: product can be selected with or without Partner/Employee
            product_id_line = None
            if prod_str:
                try:
                    product_id_line = int(prod_str)
                except (ValueError, TypeError):
                    product_id_line = None

            lines.append({
                "row_no": idx + 1,
                "account_id": acct_id,
                "partner_id": partner_id_line,
                "employee_id": employee_id_line,
                "bank_id": bank_id_line,
                "party_val": party_val,
                "product_id": product_id_line,
                "debit": d,
                "credit": c,
                "line_desc": ld
            })

        if not lines:
            flash("Please enter at least one valid JV line.", "error")
            conn.close()
            return render_template(
                "journal_voucher.html",
                accounts=accounts,
                party_options=party_options,
                bank_options=bank_options,
                bank_account_ids=bank_account_ids,
                products=products,
                next_voucher_no=next_voucher_no,
                form_data=request.form,
                edit_mode=False,
                view_mode=False
            )

        total_d = sum(x["debit"] for x in lines)
        total_c = sum(x["credit"] for x in lines)

        if total_d != total_c:
            flash(f"Total Debit ({total_d}) and Credit ({total_c}) must be equal before saving.", "error")
            conn.close()
            return render_template(
                "journal_voucher.html",
                accounts=accounts,
                party_options=party_options,
                bank_options=bank_options,
                bank_account_ids=bank_account_ids,
                products=products,
                next_voucher_no=next_voucher_no,
                form_data=request.form,
                edit_mode=False,
                view_mode=False
            )

        try:
            # recompute seq for actual insert
            cursor.execute("""
                SELECT ISNULL(MAX(
                    TRY_CAST(PARSENAME(REPLACE(JVNumber,'-','.'), 2) AS INT)
                ), 0) + 1
                FROM JournalVouchers
                WHERE RIGHT(JVNumber,4) = ?
            """, (str(year),))
            seq = cursor.fetchone()[0]
            jv_number = f"JV-{seq}-{year}"

            # insert header (NO PartnerID/EmployeeID in header)
            cursor.execute("""
                INSERT INTO JournalVouchers
                    (JVNumber, JVDate, Description, CreatedBy, AccountNo, ChequeNo, ChequeDate, StatusID)
                OUTPUT inserted.JVId
                VALUES (?,?,?,?,?,?,?,?)
            """, (
                jv_number, jv_date, description,
                created_by, acct_no, cheque_no, cheque_date, status_id
            ))
            jv_id = cursor.fetchone()[0]

            # insert detail + ledger
            for x in lines:
                acct_id = x["account_id"]
                d = x["debit"]
                c = x["credit"]

                # Detail now stores PartnerID/EmployeeID + ProductID (optional)
                cursor.execute("""
                    INSERT INTO JournalVoucherDetail
                        (JVId, AccountID, DebitAmount, CreditAmount, LineDescription, ProductID, PartnerID, EmployeeID)
                    VALUES (?,?,?,?,?,?,?,?)
                """, (
                    jv_id,
                    acct_id,
                    (d if d > 0 else None),
                    (c if c > 0 else None),
                    x["line_desc"],
                    x["product_id"],
                    x["partner_id"],
                    x["employee_id"]
                ))

                cursor.execute("""
                    INSERT INTO Ledger
                        (ReferenceID, Date, VoucherNo,
                         ModeOfPayment, AccountID,
                         DebitAmount, CreditAmount,
                         PartnerID, EmployeeID,
                         LedgerDate, VoucherDate,
                         Description, Tran_type, Code, ProductID)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    jv_id,
                    jv_date,
                    jv_number,
                    0,
                    acct_id,
                    (d if d > 0 else Decimal("0")),
                    (c if c > 0 else Decimal("0")),
                    x["partner_id"],
                    x["employee_id"],
                    jv_date,
                    jv_date,
                    x["line_desc"],
                    "J",
                    "JV",
                    x["product_id"]
                ))
                
                # Bank Transaction logic
                if x["bank_id"]:
                    bank_id = x["bank_id"]
                    cursor.execute("SELECT CurrentBalance, PartnerID FROM Banks WHERE BankID = ?", (bank_id,))
                    b_row = cursor.fetchone()
                    if b_row:
                        bank_bal = Decimal(str(b_row[0] or 0))
                        b_partner_id = b_row[1]
                        
                        # Debit means Bank balance increases, Credit means Bank balance decreases
                        new_balance = bank_bal + d - c
                        
                        cursor.execute("""
                            INSERT INTO BankTransaction (
                                BankID, Description, DRAmount, CRAmount,
                                ChequeNo, ChequeDate, ChequeClearenceDate,
                                PartnerID, TransactionDate, OpeningBalance, CurrentBalance, ReferenceID
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            bank_id, x["line_desc"] or description, float(d), float(c),
                            cheque_no, cheque_date, None,
                            b_partner_id, jv_date, float(bank_bal), float(new_balance), str(jv_id)
                        ))
                        
                        cursor.execute("""
                            UPDATE Banks
                            SET CurrentBalance = ISNULL(CurrentBalance,0) + ? - ?
                            WHERE BankID = ?
                        """, (float(d), float(c), bank_id))

            conn.commit()

            try:
                delete_active_form_draft(cursor, "add_journal_voucher")
                conn.commit()
            except Exception:
                pass

            conn.close()
            flash(f"Journal Voucher {jv_number} saved.", "success")
            return redirect(url_for("list_journal_vouchers"))               



        except Exception as e:
            conn.rollback()
            conn.close()
            flash(f"Error saving journal voucher: {e}", "error")
            return render_template(
                "journal_voucher.html",
                accounts=accounts,
                party_options=party_options,
                bank_options=bank_options,
                bank_account_ids=bank_account_ids,
                products=products,
                next_voucher_no=next_voucher_no,
                form_data=request.form,
                edit_mode=False,
                view_mode=False
            )

    # ─────────────────────────────────────────────────────────────────────────
    # GET
    # ─────────────────────────────────────────────────────────────────────────
    conn.close()
    return render_template(
        "journal_voucher.html",
        accounts=accounts,
        party_options=party_options,
        bank_options=bank_options,
        bank_account_ids=bank_account_ids,
        products=products,
        next_voucher_no=next_voucher_no,
        form_data=None,
        edit_mode=False,
        view_mode=False
    )


@journal_voucher_bp.route("/journal_vouchers/edit/<int:jv_id>", methods=["GET", "POST"])
@login_required
def edit_journal_voucher(jv_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # ─────────────────────────────────────────────
    # Load dropdowns
    # ─────────────────────────────────────────────
    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        ORDER BY AccountName
    """)
    accounts = cursor.fetchall()

    cursor.execute("""
        SELECT PartnerID, PartnerName
        FROM Partners
        WHERE PartnerTypeID IN (14,15,16)
        ORDER BY PartnerName
    """)
    partners = cursor.fetchall()

    cursor.execute("""
        SELECT EmployeeID, EmployeeName
        FROM Employees
        ORDER BY EmployeeName
    """)
    employees = cursor.fetchall()

    cursor.execute("""
        SELECT BankID, BankName, BankAccountNo
        FROM Banks
        ORDER BY BankName
    """)
    banks = cursor.fetchall()

    cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName LIKE '%Bank%'")
    bank_account_ids = [r[0] for r in cursor.fetchall()]

    party_options = []
    for pid, pname in partners:
        party_options.append((f"P:{pid}", pname))
    for eid, ename in employees:
        party_options.append((f"E:{eid}", ename))
        
    bank_options = []
    for bid, bname, bacc in banks:
        bank_options.append((f"B:{bid}", f"{bname} - {bacc}"))

    cursor.execute("""
        SELECT ProductID, ProductName
        FROM Products
        ORDER BY ProductName
    """)
    products = cursor.fetchall()

    # ─────────────────────────────────────────────
    # Helpers
    # ─────────────────────────────────────────────
    def safe_decimal(x) -> Decimal:
        try:
            s = (str(x) if x is not None else "").strip()
            if s == "":
                return Decimal("0")
            return Decimal(s)
        except (InvalidOperation, ValueError, TypeError):
            return Decimal("0")

    def parse_party_value(party_val: str):
        if not party_val:
            return None, None, None

        party_val = str(party_val).strip()

        if party_val.startswith("P:"):
            try:
                return int(party_val.split(":", 1)[1]), None, None
            except ValueError:
                return None, None, None

        if party_val.startswith("E:"):
            try:
                return None, int(party_val.split(":", 1)[1]), None
            except ValueError:
                return None, None, None

        if party_val.startswith("B:"):
            try:
                return None, None, int(party_val.split(":", 1)[1])
            except ValueError:
                return None, None, None

        return None, None, None

    def get_at(lst, i, default=""):
        return lst[i] if i < len(lst) else default

    # ─────────────────────────────────────────────
    # POST
    # ─────────────────────────────────────────────
    if request.method == "POST":
        jv_date     = (request.form.get("TransactionDate") or "").strip()
        description = (request.form.get("description") or "").strip() or None
        acct_no     = (request.form.get("AccountNo") or "").strip() or None
        cheque_no   = (request.form.get("ChequeNo") or "").strip() or None
        cheque_date = (request.form.get("ChequeDate") or "").strip() or None
        status_id   = request.form.get("jv_status", "9101")

        if not jv_date:
            flash("Transaction Date is required.", "error")
            conn.close()
            return redirect(request.url)

        jv_date = _parse_jv_date(jv_date)
        if not jv_date:
            flash("Invalid Transaction Date format. Use DD/MM/YYYY, DD-MM-YYYY, DDMMYY, DDMMYYYY, or YYYY-MM-DD.", "error")
            conn.close()
            return redirect(request.url)

        try:
            status_id = int(status_id)
        except ValueError:
            status_id = 9101

        acct_ids    = request.form.getlist("account_id[]")
        party_vals  = request.form.getlist("party_emp_id[]")
        product_ids = request.form.getlist("product_id[]")
        debits      = request.form.getlist("debit_amount[]")
        credits     = request.form.getlist("credit_amount[]")
        line_descs  = request.form.getlist("line_description[]")

        row_count = max(
            len(acct_ids), len(party_vals), len(product_ids),
            len(debits), len(credits), len(line_descs), 0
        )

        lines = []

        for idx in range(row_count):
            acct_str  = (get_at(acct_ids, idx, "") or "").strip()
            party_val = (get_at(party_vals, idx, "") or "").strip() or None
            prod_str  = (get_at(product_ids, idx, "") or "").strip() or None
            d         = safe_decimal(get_at(debits, idx, "0"))
            c         = safe_decimal(get_at(credits, idx, "0"))
            ld        = (get_at(line_descs, idx, "") or "").strip() or None

            has_amount = (d > 0) or (c > 0)

            if has_amount and not acct_str:
                flash(f"Row {idx+1}: Please select Account Title (you entered Debit/Credit).", "error")
                conn.close()
                return redirect(request.url)

            if not acct_str and not has_amount and not party_val and not prod_str and not ld:
                continue

            if not acct_str:
                flash(f"Row {idx+1}: Please select Account Title.", "error")
                conn.close()
                return redirect(request.url)

            try:
                acct_id = int(acct_str)
            except (ValueError, TypeError):
                flash(f"Row {idx+1}: Invalid Account Title selected.", "error")
                conn.close()
                return redirect(request.url)

            if (d == 0 and c == 0) or (d > 0 and c > 0):
                flash(f"Row {idx+1}: Enter either Debit OR Credit (not both).", "error")
                conn.close()
                return redirect(request.url)

            partner_id_line, employee_id_line, bank_id_line = parse_party_value(party_val)

            product_id_line = None
            if prod_str:
                try:
                    product_id_line = int(prod_str)
                except:
                    product_id_line = None

            lines.append({
                "account_id": acct_id,
                "partner_id": partner_id_line,
                "employee_id": employee_id_line,
                "bank_id": bank_id_line,
                "party_val": party_val,
                "product_id": product_id_line,
                "debit": d,
                "credit": c,
                "line_desc": ld
            })

        if not lines:
            flash("Please enter at least one valid JV line.", "error")
            conn.close()
            return redirect(request.url)

        total_d = sum(x["debit"] for x in lines)
        total_c = sum(x["credit"] for x in lines)

        if total_d != total_c:
            flash(f"Total Debit ({total_d}) and Credit ({total_c}) must be equal.", "error")
            conn.close()
            return redirect(request.url)

        try:
            cursor.execute("""
                SELECT JVNumber
                FROM JournalVouchers
                WHERE JVId = ?
            """, (jv_id,))
            row = cursor.fetchone()

            if not row:
                flash("Journal Voucher not found.", "error")
                conn.close()
                return redirect(url_for("list_journal_vouchers"))

            jv_number = row[0]

            # ✅ NEW: detect type
            tran_type = "P" if jv_number.startswith("PV") else "J"
            code = "PV" if jv_number.startswith("PV") else "JV"

            cursor.execute("""
                UPDATE JournalVouchers
                SET JVDate = ?,
                    Description = ?,
                    AccountNo = ?,
                    ChequeNo = ?,
                    ChequeDate = ?,
                    StatusID = ?
                WHERE JVId = ?
            """, (
                jv_date,
                description,
                acct_no,
                cheque_no,
                cheque_date,
                status_id,
                jv_id
            ))

            cursor.execute("DELETE FROM JournalVoucherDetail WHERE JVId = ?", (jv_id,))

            # Reverse old BankTransactions first
            cursor.execute("SELECT BankID, DRAmount, CRAmount FROM BankTransaction WHERE ReferenceID = ?", (str(jv_id),))
            for old_bid, old_dr, old_cr in cursor.fetchall():
                cursor.execute("""
                    UPDATE Banks
                    SET CurrentBalance = ISNULL(CurrentBalance,0) - ? + ?
                    WHERE BankID = ?
                """, (float(old_dr or 0), float(old_cr or 0), old_bid))
                
            cursor.execute("DELETE FROM BankTransaction WHERE ReferenceID = ?", (str(jv_id),))

            # ✅ FIXED: delete all ledger rows
            cursor.execute("DELETE FROM Ledger WHERE ReferenceID = ?", (jv_id,))

            for x in lines:
                cursor.execute("""
                    INSERT INTO JournalVoucherDetail
                    (JVId, AccountID, DebitAmount, CreditAmount,
                     LineDescription, ProductID, PartnerID, EmployeeID)
                    VALUES (?,?,?,?,?,?,?,?)
                """, (
                    jv_id,
                    x["account_id"],
                    x["debit"] if x["debit"] > 0 else None,
                    x["credit"] if x["credit"] > 0 else None,
                    x["line_desc"],
                    x["product_id"],
                    x["partner_id"],
                    x["employee_id"]
                ))

                cursor.execute("""
                    INSERT INTO Ledger
                    (ReferenceID, Date, VoucherNo,
                     ModeOfPayment, AccountID,
                     DebitAmount, CreditAmount,
                     PartnerID, EmployeeID,
                     LedgerDate, VoucherDate,
                     Description, Tran_type, Code, ProductID)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    jv_id,
                    jv_date,
                    jv_number,
                    0,
                    x["account_id"],
                    x["debit"] if x["debit"] > 0 else Decimal("0"),
                    x["credit"] if x["credit"] > 0 else Decimal("0"),
                    x["partner_id"],
                    x["employee_id"],
                    jv_date,
                    jv_date,
                    x["line_desc"],
                    tran_type,   # ✅ FIXED
                    code,        # ✅ FIXED
                    x["product_id"]
                ))
                
                if x["bank_id"]:
                    bank_id = x["bank_id"]
                    cursor.execute("SELECT CurrentBalance, PartnerID FROM Banks WHERE BankID = ?", (bank_id,))
                    b_row = cursor.fetchone()
                    if b_row:
                        bank_bal = Decimal(str(b_row[0] or 0))
                        b_partner_id = b_row[1]
                        
                        d = x["debit"]
                        c = x["credit"]
                        new_balance = bank_bal + d - c
                        
                        cursor.execute("""
                            INSERT INTO BankTransaction (
                                BankID, Description, DRAmount, CRAmount,
                                ChequeNo, ChequeDate, ChequeClearenceDate,
                                PartnerID, TransactionDate, OpeningBalance, CurrentBalance, ReferenceID
                            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """, (
                            bank_id, x["line_desc"] or description, float(d), float(c),
                            cheque_no, cheque_date, None,
                            b_partner_id, jv_date, float(bank_bal), float(new_balance), str(jv_id)
                        ))
                        
                        cursor.execute("""
                            UPDATE Banks
                            SET CurrentBalance = ISNULL(CurrentBalance,0) + ? - ?
                            WHERE BankID = ?
                        """, (float(d), float(c), bank_id))

            conn.commit()

            # ✅ FIXED message
            msg = "Pay Voucher" if jv_number.startswith("PV") else "Journal Voucher"
            flash(f"{msg} updated successfully.", "success")

            return redirect(url_for("list_journal_vouchers"))

        except Exception as e:
            conn.rollback()
            flash(f"Error updating journal voucher: {e}", "error")
            return redirect(request.url)

        finally:
            conn.close()

    # GET
    cursor.execute("SELECT * FROM JournalVouchers WHERE JVId = ?", (jv_id,))
    header = cursor.fetchone()

    if header:
        header = dict(zip([column[0] for column in cursor.description], header))
        # Expose TransactionDate in DD/MM/YYYY so the template text field shows the saved date
        jv_date_val = header.get("JVDate")
        if jv_date_val:
            if hasattr(jv_date_val, "strftime"):
                header["TransactionDate"] = jv_date_val.strftime("%d/%m/%Y")
            else:
                # Already a string — normalize via _parse_jv_date then reformat
                normalized = _parse_jv_date(str(jv_date_val))
                if normalized:
                    from datetime import datetime as _dt
                    header["TransactionDate"] = _dt.strptime(normalized, "%Y-%m-%d").strftime("%d/%m/%Y")
                else:
                    header["TransactionDate"] = str(jv_date_val)
        else:
            header["TransactionDate"] = ""

    cursor.execute("""
        SELECT *
        FROM JournalVoucherDetail
        WHERE JVId = ?
        ORDER BY JVDetailID
    """, (jv_id,))
    
    rows = cursor.fetchall()
    col_names = [col[0] for col in cursor.description]
    
    cursor.execute("""
        SELECT BankID, DRAmount, CRAmount
        FROM BankTransaction
        WHERE ReferenceID = ?
    """, (str(jv_id),))
    bt_rows = cursor.fetchall()

    details = []
    for r in rows:
        d_dict = dict(zip(col_names, r))
        d_dict["BankID"] = None
        details.append(d_dict)
        
    # Map BankID based on Debit/Credit match
    for bt in bt_rows:
        b_id = bt[0]
        dr = float(bt[1] or 0)
        cr = float(bt[2] or 0)
        for d in details:
            if d["BankID"] is None:
                d_val = float(d["DebitAmount"] or 0)
                c_val = float(d["CreditAmount"] or 0)
                if abs(d_val - dr) < 0.01 and abs(c_val - cr) < 0.01:
                    d["BankID"] = b_id
                    break

    conn.close()

    return render_template(
        "journal_voucher.html",
        accounts=accounts,
        party_options=party_options,
        bank_options=bank_options,
        bank_account_ids=bank_account_ids,
        products=products,
        form_data=header,
        details=details,
        view_mode=False,
        edit_mode=True
    )


@journal_voucher_bp.route("/journal_vouchers")
@login_required
def list_journal_vouchers():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        ;WITH LedgerAgg AS (
            SELECT
                l.ReferenceID AS JVId,
                SUM(ISNULL(l.DebitAmount, 0))  AS TotalDebit,
                SUM(ISNULL(l.CreditAmount, 0)) AS TotalCredit
            FROM Ledger l
            GROUP BY l.ReferenceID
        ),
        PartyAgg AS (
            SELECT
                x.JVId,
                STRING_AGG(x.PartyLabel, ', ') AS PartyList
            FROM (
                SELECT DISTINCT
                    d.JVId,
                    CASE
                        WHEN d.PartnerID IS NOT NULL THEN p.PartnerName
                        WHEN d.EmployeeID IS NOT NULL THEN e.EmployeeName
                        ELSE NULL
                    END AS PartyLabel
                FROM JournalVoucherDetail d
                LEFT JOIN Partners  p ON p.PartnerID  = d.PartnerID
                LEFT JOIN Employees e ON e.EmployeeID = d.EmployeeID
            ) x
            WHERE x.PartyLabel IS NOT NULL
            GROUP BY x.JVId
        ),
        ProductAgg AS (
            SELECT
                x.JVId,
                STRING_AGG(x.ProductName, ', ') AS ProductList
            FROM (
                SELECT DISTINCT
                    d.JVId,
                    pr.ProductName AS ProductName
                FROM JournalVoucherDetail d
                LEFT JOIN Products pr ON pr.ProductID = d.ProductID
                WHERE d.ProductID IS NOT NULL
            ) x
            WHERE x.ProductName IS NOT NULL
            GROUP BY x.JVId
        )
        SELECT
            jv.JVId,
            jv.JVNumber,
            jv.JVDate,

            pa.PartyList,
            pra.ProductList,

            ISNULL(la.TotalDebit, 0)  AS TotalDebit,
            ISNULL(la.TotalCredit, 0) AS TotalCredit,

            p.ParameterName AS StatusName   -- THIS IS WHAT WE NEED

        FROM JournalVouchers jv
        LEFT JOIN LedgerAgg  la  ON la.JVId  = jv.JVId
        LEFT JOIN PartyAgg   pa  ON pa.JVId  = jv.JVId
        LEFT JOIN ProductAgg pra ON pra.JVId = jv.JVId
        LEFT JOIN Parameter  p   ON p.ParameterID = jv.StatusID
        ORDER BY jv.JVDate DESC, jv.JVId DESC;
    """)

    headers = cursor.fetchall()
    conn.close()

    return render_template("journal_voucher_list.html", headers=headers)


@journal_voucher_bp.route("/journal_vouchers/<int:jv_id>")
@login_required
def view_journal_voucher(jv_id):

    conn = get_db_connection()
    cursor = conn.cursor()

    # ─────────────────────────────────────────────
    # 1️⃣ Fetch Header
    # ─────────────────────────────────────────────
    cursor.execute("""
        SELECT 
            JVId,
            JVNumber,
            JVDate,
            Description,
            AccountNo,
            ChequeNo,
            ChequeDate,
            CreatedOn
        FROM JournalVouchers
        WHERE JVId = ?
    """, (jv_id,))
    
    header = cursor.fetchone()

    if not header:
        conn.close()
        flash("Journal Voucher not found.", "error")
        return redirect(url_for("list_journal_vouchers"))

    # ─────────────────────────────────────────────
    # 2️⃣ Fetch Detail Lines FROM LEDGER
    # ─────────────────────────────────────────────
    cursor.execute("""
        SELECT
            l.AccountID,
            a.AccountName,

            l.PartnerID,
            p.PartnerName,

            l.EmployeeID,
            e.EmployeeName,

            l.ProductID,
            pr.ProductName,

            ISNULL(l.DebitAmount,0)  AS DebitAmount,
            ISNULL(l.CreditAmount,0) AS CreditAmount,

            l.Description

        FROM Ledger l
        LEFT JOIN ChartOfAccounts a ON a.AccountID = l.AccountID
        LEFT JOIN Partners p       ON p.PartnerID  = l.PartnerID
        LEFT JOIN Employees e      ON e.EmployeeID = l.EmployeeID
        LEFT JOIN Products pr      ON pr.ProductID = l.ProductID

        WHERE l.ReferenceID = ?
          AND l.Tran_type = 'J'
          AND l.Code = 'JV'

        ORDER BY l.LedgerID
    """, (jv_id,))

    details = cursor.fetchall()

    # ─────────────────────────────────────────────
    # 3️⃣ Fetch ChartOfAccounts (for dropdown display)
    # ─────────────────────────────────────────────
    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        ORDER BY AccountName
    """)
    accounts = cursor.fetchall()

    conn.close()

    # ─────────────────────────────────────────────
    # 4️⃣ Prepare header form data
    # ─────────────────────────────────────────────
    form_data = {
        'JVId':        header[0],
        'JVNumber':    header[1] or '',
        'JVDate':      header[2].strftime('%Y-%m-%d') if header[2] else '',
        'Description': header[3] or '',
        'AccountNo':   header[4] or '',
        'ChequeNo':    header[5] or '',
        'ChequeDate':  header[6].strftime('%Y-%m-%d') if header[6] else ''
    }
    return render_template(
        "journal_voucher.html",
        view_mode=True,
        form_data=form_data,
        details=details,
        accounts=accounts,
        party_options=[],
        products=[]
    )


