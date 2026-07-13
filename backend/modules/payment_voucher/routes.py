"""
modules/payment_voucher/routes.py
Payment Voucher blueprint for cash and bank payments.
"""
import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from extensions import get_db_connection, login_required, role_required, paginate_query
from utils.fiscal_year import fiscal_year_required
from datetime import datetime
from decimal import Decimal
payment_voucher_bp = Blueprint('payment_voucher', __name__)

def _parse_pv_date(s):
    """Parse date from DD/MM/YYYY, DD-MM-YYYY, DDMMYY, DDMMYYYY, or YYYY-MM-DD.
    Returns a date string in YYYY-MM-DD format for SQL, or None on failure."""
    if not s:
        return None
    s = s.strip()
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d%m%y", "%d%m%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None

@payment_voucher_bp.route("/voucher_pay/add", methods=["GET","POST"])
@login_required
@fiscal_year_required(["TransactionDate"], redirect_endpoint="add_voucher_pay")
def add_voucher_pay():

    conn = get_db_connection()
    cursor = conn.cursor()

    # ─────────────────────────────────────────────
    # Load dropdowns (SAME as JV)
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
    # Voucher No (ONLY CHANGE = PV)
    # ─────────────────────────────────────────────
    year = datetime.now().year
    cursor.execute("""
        SELECT ISNULL(MAX(
            TRY_CAST(PARSENAME(REPLACE(JVNumber,'-','.'), 2) AS INT)
        ), 0) + 1
        FROM JournalVouchers
        WHERE RIGHT(JVNumber,4) = ?
    """, (str(year),))
    seq = cursor.fetchone()[0]
    next_voucher_no = f"PV-{seq}-{year}"

    # ─────────────────────────────────────────────
    # Helpers (SAME as JV)
    # ─────────────────────────────────────────────
    def safe_decimal(x):
        try:
            s = (str(x) if x is not None else "").strip()
            if s == "":
                return Decimal("0")
            return Decimal(s)
        except:
            return Decimal("0")

    def parse_party_value(party_val):
        if not party_val:
            return None, None, None

        party_val = str(party_val).strip()

        if party_val.startswith("P:"):
            try:
                return int(party_val.split(":")[1]), None, None
            except:
                return None, None, None

        if party_val.startswith("E:"):
            try:
                return None, int(party_val.split(":")[1]), None
            except:
                return None, None, None

        if party_val.startswith("B:"):
            try:
                return None, None, int(party_val.split(":")[1])
            except:
                return None, None, None

        return None, None, None

    def get_at(lst, i, default=""):
        return lst[i] if i < len(lst) else default

    # ─────────────────────────────────────────────
    # POST
    # ─────────────────────────────────────────────
    if request.method == "POST":

        jv_date     = request.form.get("TransactionDate","").strip()
        description = request.form.get("description") or None
        acct_no     = request.form.get("AccountNo") or None
        cheque_no   = request.form.get("ChequeNo") or None
        cheque_date = request.form.get("ChequeDate") or None
        status_id   = request.form.get("jv_status", "9101")

        created_by = session.get("user_id")

        if not jv_date:
            flash("Transaction Date is required.", "error")
            return render_template("voucher_pay.html",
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

        parsed_date = _parse_pv_date(jv_date)
        if parsed_date:
            jv_date = parsed_date

        # Lists
        acct_ids    = request.form.getlist("account_id[]")
        party_vals  = request.form.getlist("party_emp_id[]")
        product_ids = request.form.getlist("product_id[]")
        debits      = request.form.getlist("debit_amount[]")
        credits     = request.form.getlist("credit_amount[]")
        line_descs  = request.form.getlist("line_description[]")

        row_count = max(len(acct_ids), len(party_vals), len(product_ids),
                        len(debits), len(credits), len(line_descs))

        lines = []

        for idx in range(row_count):

            acct_str  = (get_at(acct_ids, idx) or "").strip()
            party_val = (get_at(party_vals, idx) or "").strip() or None
            prod_str  = (get_at(product_ids, idx) or "").strip() or None

            d = safe_decimal(get_at(debits, idx))
            c = safe_decimal(get_at(credits, idx))

            ld = (get_at(line_descs, idx) or "").strip() or None

            has_amount = (d > 0) or (c > 0)

            if has_amount and not acct_str:
                flash(f"Row {idx+1}: Select Account.", "error")
                return render_template("voucher_pay.html",
                                       accounts=accounts,
                                       party_options=party_options,
                                       bank_options=bank_options,
                                       bank_account_ids=bank_account_ids,
                                       products=products,
                                       next_voucher_no=next_voucher_no,
                                       form_data=request.form,
                                       edit_mode=False,
                                       view_mode=False)

            if not acct_str and not has_amount and not party_val and not prod_str and not ld:
                continue

            acct_id = int(acct_str)

            if (d == 0 and c == 0) or (d > 0 and c > 0):
                flash(f"Row {idx+1}: Enter Debit OR Credit.", "error")
                return render_template("voucher_pay.html",
                                       accounts=accounts,
                                       party_options=party_options,
                                       bank_options=bank_options,
                                       bank_account_ids=bank_account_ids,
                                       products=products,
                                       next_voucher_no=next_voucher_no,
                                       form_data=request.form,
                                       edit_mode=False,
                                       view_mode=False)

            partner_id, employee_id, bank_id = parse_party_value(party_val)

            product_id = int(prod_str) if prod_str else None

            lines.append({
                "account_id": acct_id,
                "partner_id": partner_id,
                "employee_id": employee_id,
                "bank_id": bank_id,
                "party_val": party_val,
                "product_id": product_id,
                "debit": d,
                "credit": c,
                "line_desc": ld
            })

        if not lines:
            flash("Add at least one row.", "error")
            return render_template("voucher_pay.html",
                                   accounts=accounts,
                                   party_options=party_options,
                                   bank_options=bank_options,
                                   bank_account_ids=bank_account_ids,
                                   products=products,
                                   next_voucher_no=next_voucher_no,
                                   form_data=request.form,
                                   edit_mode=False,
                                   view_mode=False)

        total_d = sum(x["debit"] for x in lines)
        total_c = sum(x["credit"] for x in lines)

        if total_d != total_c:
            flash("Debit & Credit must match.", "error")
            return render_template("voucher_pay.html",
                                   accounts=accounts,
                                   party_options=party_options,
                                   bank_options=bank_options,
                                   bank_account_ids=bank_account_ids,
                                   products=products,
                                   next_voucher_no=next_voucher_no,
                                   form_data=request.form,
                                   edit_mode=False,
                                   view_mode=False)

        try:
            # Generate final PV number
            cursor.execute("""
                SELECT ISNULL(MAX(
                    TRY_CAST(PARSENAME(REPLACE(JVNumber,'-','.'), 2) AS INT)
                ), 0) + 1
                FROM JournalVouchers
                WHERE RIGHT(JVNumber,4) = ?
            """, (str(year),))
            seq = cursor.fetchone()[0]

            jv_number = f"PV-{seq}-{year}"

            # Insert header
            cursor.execute("""
                INSERT INTO JournalVouchers
                (JVNumber, JVDate, Description, CreatedBy, AccountNo, ChequeNo, ChequeDate, StatusID)
                OUTPUT inserted.JVId
                VALUES (?,?,?,?,?,?,?,?)
            """, (jv_number, jv_date, description,
                  created_by, acct_no, cheque_no, cheque_date, status_id))

            jv_id = cursor.fetchone()[0]

            # Insert detail + ledger
            for x in lines:

                cursor.execute("""
                    INSERT INTO JournalVoucherDetail
                    (JVId, AccountID, DebitAmount, CreditAmount, LineDescription, ProductID, PartnerID, EmployeeID)
                    VALUES (?,?,?,?,?,?,?,?)
                """, (jv_id,
                      x["account_id"],
                      x["debit"] if x["debit"] > 0 else None,
                      x["credit"] if x["credit"] > 0 else None,
                      x["line_desc"],
                      x["product_id"],
                      x["partner_id"],
                      x["employee_id"]))

                cursor.execute("""
                    INSERT INTO Ledger
                    (ReferenceID, Date, VoucherNo, ModeOfPayment, AccountID,
                     DebitAmount, CreditAmount, PartnerID, EmployeeID,
                     LedgerDate, VoucherDate, Description, Tran_type, Code, ProductID)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """, (jv_id,
                      jv_date,
                      jv_number,
                      0,
                      x["account_id"],
                      x["debit"],
                      x["credit"],
                      x["partner_id"],
                      x["employee_id"],
                      jv_date,
                      jv_date,
                      x["line_desc"],
                      "P",
                      "PV",
                      x["product_id"]))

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
                delete_active_form_draft(cursor, "add_payment_voucher")
                conn.commit()
            except Exception:
                pass


            flash(f"Pay Voucher {jv_number} saved.", "success")
            return redirect(url_for("list_journal_vouchers"))



        except Exception as e:
            conn.rollback()
            flash(str(e), "error")

    conn.close()
    return render_template("voucher_pay.html",
                           accounts=accounts,
                           party_options=party_options,
                           bank_options=bank_options,
                           bank_account_ids=bank_account_ids,
                           products=products,
                           next_voucher_no=next_voucher_no,
                           form_data=None,
                           edit_mode=False,
                           view_mode=False)


@payment_voucher_bp.route("/bank/<int:bank_id>/details")
def get_bank_details(bank_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT b.BankAccountNo, b.BranchName, ISNULL(b.CurrentBalance, 0) AS CurrentBalance,
               p.ParameterName AS CityName
        FROM Banks b
        LEFT JOIN Parameter p ON p.ParameterID = b.CityID
        WHERE b.BankID = ?
    """, (bank_id,))
    row = cursor.fetchone()
    conn.close()

    if row:
        return jsonify({
            "account_no": row.BankAccountNo or "",
            "branch_name": row.BranchName or "",
            "city": row.CityName or "",
            "current_balance": int(row.CurrentBalance or 0)  # ensure 0, not None
        })
    else:
        return jsonify({"error": "Bank not found"}), 404


