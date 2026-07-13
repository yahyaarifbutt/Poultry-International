"""
modules/purchase/routes.py
Purchase blueprint with purchase CRUD and supplier bills.
"""
import pyodbc
import os
import math
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app, session
from extensions import get_db_connection, login_required, role_required, paginate_query, safe_int, parse_date, save_attachments_for, delete_active_form_draft, load_farms
from utils.fiscal_year import fiscal_year_required
from datetime import datetime, date
from decimal import Decimal
purchase_bp = Blueprint('purchase', __name__)

def format_dd_mm_yyyy(value):
    if not value:
        return ""
    try:
        if isinstance(value, str):
            return value
        return value.strftime("%d-%m-%Y")
    except Exception:
        return str(value)

@purchase_bp.route('/purchase-bill-list')
@login_required
def purchase_bill_list():
    page = int(request.args.get("page", 1))
    supplier_id = request.args.get("supplier_id", "")
    dateFrom = request.args.get("dateFrom", "")
    dateTo = request.args.get("dateTo", "")

    conn = get_db_connection()
    cur = conn.cursor()

    # -------- SUPPLIERS (PartnerTypeID = 15) --------
    cur.execute("""
        SELECT PartnerID, PartnerName
        FROM Partners
        WHERE PartnerTypeID = 15
        ORDER BY PartnerName
    """)
    suppliers = cur.fetchall()

    # -------- BASE QUERY --------
    # CHANGED: Added `AND p.ReferenceID IS NULL` to the base WHERE clause
    query = """
        SELECT 
            p.PayableID,
            p.VoucherNo,
            p.LineItemDate AS VoucherDate, 
            pr.PartnerName,
            p.DebitAmount,
            pm.ParameterName AS Status
        FROM Payable p
        LEFT JOIN Partners  pr ON pr.PartnerID = p.PartnerID
        LEFT JOIN Parameter pm ON pm.ParameterID = p.StatusID
        WHERE p.ReferenceID IS NULL
    """
    params = []

    # -------- FILTER: SUPPLIER --------
    if supplier_id:
        query += " AND p.PartnerID = ?"
        params.append(supplier_id)

    # -------- FILTER: DATE FROM --------
    if dateFrom:
        query += " AND p.LineItemDate >= ?"
        params.append(dateFrom)

    # -------- FILTER: DATE TO --------
    if dateTo:
        query += " AND p.LineItemDate <= ?"
        params.append(dateTo)

    # -------- COUNT TOTAL RECORDS --------
    count_query = "SELECT COUNT(*) FROM (" + query + ") AS X"
    cur.execute(count_query, params)
    total_records = cur.fetchone()[0]

    # -------- PAGINATION --------
    page_size = 10
    offset = (page - 1) * page_size
    total_pages = math.ceil(total_records / page_size) if total_records > 0 else 0

    query += " ORDER BY p.PayableID DESC OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
    params.extend([offset, page_size])

    cur.execute(query, params)
    bills = cur.fetchall()

    start_index = offset + 1 if total_records > 0 else 0
    end_index = min(offset + page_size, total_records)

    return render_template(
        "purchase_bill_list.html",
        suppliers=suppliers,
        bills=bills,
        page=page,
        supplier_id=supplier_id,
        dateFrom=dateFrom,
        dateTo=dateTo,
        start_index=start_index,
        end_index=end_index,
        total_records=total_records,
        total_pages=total_pages
    )


@purchase_bp.route('/check_rrno', methods=['POST'])
@login_required
def check_rrno():
    rrno = request.json.get('rrno', '').strip()
    purchase_id = request.json.get('purchase_id')  # optional: to exclude current record in edit

    if not rrno:
        return jsonify({"exists": False})

    conn = get_db_connection()
    cursor = conn.cursor()

    if purchase_id:
        cursor.execute("""
            SELECT 1 FROM Purchase 
            WHERE RRNo = ? AND PurchaseID <> ?
        """, (rrno, purchase_id))
    else:
        cursor.execute("SELECT 1 FROM Purchase WHERE RRNo = ?", (rrno,))

    exists = cursor.fetchone() is not None
    conn.close()

    return jsonify({"exists": exists})


@purchase_bp.route('/add_purchase', methods=['GET', 'POST'])
@login_required
@fiscal_year_required(["invoiceDate"], redirect_endpoint="add_purchase")
def add_purchase():
    conn   = get_db_connection()
    cursor = conn.cursor()

    # ─── Helper: generate next Bill No safely on submit ─────────────
    def generate_next_invoice_no(prefix='PR-', start=1000001):
        """
        Generates next Purchase InvoiceNo safely.
        Must be called inside POST transaction only.
        UPDLOCK + HOLDLOCK prevents two users getting same Bill No.
        """
        cursor.execute("""
            SELECT TOP 1 InvoiceNo
            FROM Purchase WITH (UPDLOCK, HOLDLOCK)
            WHERE InvoiceNo LIKE ?
            ORDER BY PurchaseID DESC
        """, (prefix + '%',))

        row = cursor.fetchone()

        if not row or not row[0]:
            return f"{prefix}{start:07d}"

        last_invoice_no = str(row[0]).strip()

        try:
            last_number = int(last_invoice_no.replace(prefix, '').strip())
        except Exception:
            last_number = start - 1

        return f"{prefix}{last_number + 1:07d}"

    # ─── Load lookups ────────────────────────────────────────
    farms = load_farms()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory='Partner Type'
        ORDER BY ParameterName
    """)
    partner_types = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory='City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    cursor.execute("""
        SELECT p.PartnerID,
               p.PartnerName,
               p.PartyOldCode,
               p.ContactNo,
               par_stat.ParameterName AS StatusName
        FROM Partners p
        JOIN Parameter par_type
          ON p.PartnerTypeID = par_type.ParameterID
         AND par_type.ParameterCategory='Partner Type'
         AND par_type.ParameterName='Supplier'
        LEFT JOIN Parameter par_stat
          ON p.StatusID = par_stat.ParameterID
         AND par_stat.ParameterCategory='Status'
        ORDER BY p.PartnerName
    """)
    partners = cursor.fetchall()

    cursor.execute("SELECT BankID, BankName FROM Banks ORDER BY BankName")
    banks = cursor.fetchall()

    cursor.execute("""
        SELECT ProductID, ProductName
        FROM Products
        ORDER BY ProductName
    """)
    products = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory='Mode of Payment'
        ORDER BY ParameterName
    """)
    payment_modes = cursor.fetchall()

    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        WHERE AccountName IN ('Inventory','Cost of Goods Sold')
        ORDER BY AccountName
    """)
    goods_accounts = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory='Status'
        ORDER BY ParameterName
    """)
    status_list = cursor.fetchall()

    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        WHERE AccountName IN (
          'Fixed Assest','Non-Current Assets','Poultry Equipment',
          'Land & Buildings','Vehicles','Goodwill',
          'Miscellaneous Assets','Machinery'
        )
        ORDER BY AccountName
    """)
    asset_accounts = cursor.fetchall()

    cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName='Accounts Payable'")
    row = cursor.fetchone()
    payable_acct = row[0] if row else None

    if not payable_acct:
        flash("System error: missing Accounts Payable account.", "error")
        conn.close()
        return redirect(url_for('dashboard'))

    # ─── POST: save Purchase + Details + Ledger + Attachments ───────────────
    if request.method == 'POST':
        invoice_no = None

        try:
            conn.autocommit = False

            today = date.today()

            invoice_date_raw = request.form.get('invoiceDate')
            invoice_date = parse_date(invoice_date_raw)

            partner_id = int(request.form['PartnerID'])

            # IMPORTANT:
            # Your HTML field name is farm_id, not vicinity_id.
            vicinity_id = request.form.get('farm_id') or None

            # IMPORTANT:
            # Do NOT read invoiceNo from form.
            # Generate final Bill No only on submit.
            invoice_no = generate_next_invoice_no()

            rr_no = request.form.get('RR-No') or None
            notes = request.form.get('notes') or None

            total_amt = Decimal(request.form.get('totalInvoiceAmount') or '0')
            tax_amt   = Decimal(request.form.get('taxAmount') or '0')

            purchase_status_id = int(request.form.get('purchase_status') or 9101)

            # Always CREDIT for purchase
            cursor.execute("""
                SELECT ParameterID
                FROM Parameter
                WHERE ParameterCategory='Mode of Payment'
                  AND LOWER(ParameterName)='credit'
            """)
            credit_row = cursor.fetchone()

            if not credit_row:
                raise RuntimeError("System error: Missing 'Credit' in Mode of Payment")

            credit_mode_id = credit_row[0]

            # ─── Insert Purchase header ─────────────────
            cursor.execute("""
                SET NOCOUNT ON;

                INSERT INTO Purchase
                  (PartnerID, VicinityID, BankID, [Date],
                   InvoiceDate, InvoiceNo, RRNo,
                   PurchaseStatusID, ModeOfPayment,
                   ChequeNo, BalanceAmount, TotalAmount,
                   Notes, TaxAmount)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?);

                SELECT CAST(SCOPE_IDENTITY() AS BIGINT) AS PurchaseID;
            """, (
                partner_id,
                vicinity_id,
                None,
                today,
                invoice_date,
                invoice_no,
                rr_no,
                purchase_status_id,
                credit_mode_id,
                None,
                total_amt,
                total_amt,
                notes,
                tax_amt
            ))

            purchase_id_row = cursor.fetchone()

            if not purchase_id_row or purchase_id_row[0] is None:
                raise RuntimeError("Failed to retrieve PurchaseID after insert.")

            purchase_id = int(purchase_id_row[0])

            # ─── Attachments ─────────────────
            files = request.files.getlist('attachments')

            if files:
                save_attachments_for(
                    cursor=cursor,
                    ref_type='P',
                    ref_id=purchase_id,
                    request_files=files,
                    doc_date=invoice_date,
                    ref_code=invoice_no,
                    attach_column_name='AttachID'
                )

            # ─── Line items ─────────────────
            product_ids  = request.form.getlist('ProductID[]')
            qtys         = request.form.getlist('Quantity[]')
            prices       = request.form.getlist('UnitPrice[]')
            discounts_li = request.form.getlist('Discount[]')

            if not product_ids:
                raise RuntimeError("Please add at least one purchase item.")

            debit_account = 80001

            for prod_id, q, pr, d in zip(product_ids, qtys, prices, discounts_li):
                if not prod_id:
                    continue

                qty = Decimal(q or '0')
                unit_price = Decimal(pr or '0')
                disc_amt = Decimal(d or '0')

                if qty <= 0:
                    raise RuntimeError("Quantity must be greater than zero.")

                if unit_price < 0:
                    raise RuntimeError("Unit price cannot be negative.")

                # Fixed: Changed logic to flat amount and using disc_amt
                line_total = (qty * unit_price) - disc_amt

                cursor.execute("SELECT ProductName FROM Products WHERE ProductID = ?", (prod_id,))
                prod_row = cursor.fetchone()

                if not prod_row:
                    raise RuntimeError(f"Invalid ProductID: {prod_id}")

                prod_name = prod_row[0]

                cursor.execute("""
                    INSERT INTO PurchaseDetails
                    (PurchaseID, ItemDescriptions, ProductID,
                     Quantity, UnitPrice, DiscountAmount)
                    VALUES (?,?,?,?,?,?)
                """, (
                    purchase_id,
                    prod_name,
                    int(prod_id),
                    float(qty),
                    float(unit_price),
                    float(disc_amt) # Fixed: using disc_amt
                ))

                # Ledger: DR expense/inventory account, CR Accounts Payable
                for dr_amt, cr_amt, acct in (
                    (line_total, 0, debit_account),
                    (0, line_total, payable_acct)
                ):
                    this_partner = partner_id if cr_amt > 0 else None

                    cursor.execute("""
                        INSERT INTO Ledger (
                            LedgerDate, ReferenceID, [Date],
                            VoucherNo, VoucherDate, ModeOfPayment,
                            AccountID, DebitAmount, CreditAmount,
                            PartnerID, EmployeeID
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        today,
                        purchase_id,
                        today,
                        invoice_no,
                        invoice_date,
                        credit_mode_id,
                        acct,
                        float(dr_amt),
                        float(cr_amt),
                        this_partner,
                        session.get('user_id')
                    ))

            # ─── TAX LEDGER ENTRY (Summary Level) ────────────────────
            if tax_amt > 0:
                tax_account = 20010
                
                # Double entry: Debit Sales Tax, Credit Accounts Payable
                for dr_amt, cr_amt, acct in (
                    (tax_amt, 0.0, tax_account),     # Debit Tax Account
                    (0.0, tax_amt, payable_acct)     # Credit Accounts Payable
                ):
                    cursor.execute("""
                        INSERT INTO Ledger (
                            LedgerDate, ReferenceID, [Date],
                            VoucherNo, VoucherDate, ModeOfPayment,
                            AccountID, DebitAmount, CreditAmount,
                            PartnerID, EmployeeID, Description
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        today,
                        purchase_id,
                        today,
                        invoice_no,
                        invoice_date,
                        credit_mode_id,
                        acct,
                        float(dr_amt),
                        float(cr_amt),
                        partner_id,        
                        session.get('user_id'),
                        'GST Added in Purchase Bill'  # Dropping 'GST' into the description
                    ))
            # ─────────────────────────────────────────────────────────
           

                
            # ─── Insert into Payable ─────────────────
            cursor.execute("""
                INSERT INTO Payable (
                    ReferenceID, VoucherDate, Description, VoucherNo,
                    AccountID, DebitAmount, CreditAmount, PartnerID,
                    EmployeeID, VicinityID, StatusID, LineItemDate
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                purchase_id, invoice_date, notes or f"Payable for Purchase {invoice_no}", invoice_no,
                payable_acct, 0, float(total_amt), partner_id,
                session.get('user_id'), vicinity_id, purchase_status_id, today
            ))

            conn.commit()

            # Clear auto-save draft only after successful transaction save
            delete_active_form_draft(cursor, "add_purchase")
            conn.commit()

            flash(f"Purchase recorded successfully! Bill No: {invoice_no}", "success")
            return redirect(url_for('add_purchase', saved='1'))

        except Exception as exc:
            conn.rollback()
            flash(f"Error saving purchase: {exc}", "error")

        finally:
            conn.close()

        # fallback render on error
        return render_template(
            'purchase_form.html',
            purchase=None,
            partners=partners,
            farms=farms,
            banks=banks,
            products=products,
            payment_modes=payment_modes,
            partner_types=partner_types,
            cities=cities,
            goods_accounts=goods_accounts,
            asset_accounts=asset_accounts,
            invoice_date_str=request.form.get('invoiceDate', ''),
            generated_invoice_no="Auto Generated on Submit",
            status_list=status_list,
            view_mode=False
        )

    # ─── GET: blank form only, no real Bill No generation ─────────────────
    invoice_date_str = format_dd_mm_yyyy(None)

    conn.close()

    return render_template(
        'purchase_form.html',
        purchase=None,
        partners=partners,
        farms=farms,
        banks=banks,
        products=products,
        payment_modes=payment_modes,
        partner_types=partner_types,
        cities=cities,
        goods_accounts=goods_accounts,
        asset_accounts=asset_accounts,
        invoice_date_str=invoice_date_str,
        generated_invoice_no="Auto Generated on Submit",
        status_list=status_list,
        view_mode=False
    )


@purchase_bp.route('/edit_purchase/<int:purchase_id>', methods=['GET', 'POST'])
@login_required
def edit_purchase(purchase_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # ─── Load lookups ──────────────────────────────────────────────
        farms = load_farms()

        cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Partner Type' ORDER BY ParameterName")
        partner_types = cursor.fetchall()

        cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='City' ORDER BY ParameterName")
        cities = cursor.fetchall()

        cursor.execute("""
            SELECT p.PartnerID, p.PartnerName, p.PartyOldCode, p.ContactNo, par_stat.ParameterName AS StatusName
            FROM Partners p
            JOIN Parameter par_type 
              ON p.PartnerTypeID = par_type.ParameterID
             AND par_type.ParameterCategory='Partner Type'
             AND par_type.ParameterName='Supplier'
            LEFT JOIN Parameter par_stat
              ON p.StatusID = par_stat.ParameterID
             AND par_stat.ParameterCategory='Status'
            ORDER BY p.PartnerName
        """)
        partners = cursor.fetchall()

        cursor.execute("SELECT BankID, BankName FROM Banks ORDER BY BankName")
        banks = cursor.fetchall()

        cursor.execute("SELECT ProductID, ProductName FROM Products ORDER BY ProductName")
        products = cursor.fetchall()

        cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Mode of Payment' ORDER BY ParameterName")
        payment_modes = cursor.fetchall()

        


        cursor.execute("SELECT AccountID, AccountName FROM ChartOfAccounts WHERE AccountName IN ('Inventory','Cost of Goods Sold') ORDER BY AccountName")
        goods_accounts = cursor.fetchall()

        cursor.execute("""
            SELECT AccountID, AccountName FROM ChartOfAccounts 
            WHERE AccountName IN ('Fixed Assest','Non-Current Assets','Poultry Equipment','Land & Buildings','Vehicles','Goodwill','Miscellaneous Assets','Machinery')
            ORDER BY AccountName
        """)
        asset_accounts = cursor.fetchall()

        cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Status' ORDER BY ParameterName")
        status_list = cursor.fetchall()

        
        

        # ─── POST: update purchase + details ─────────────────────────
        if request.method == 'POST':
            try:
                today = date.today()

                invoice_date = parse_date(request.form.get('invoiceDate'))
                partner_id   = int(request.form['PartnerID'])
                vicinity_id  = request.form.get('vicinity_id') or None
                cursor.execute("SELECT InvoiceNo FROM Purchase WHERE PurchaseID=?", (purchase_id,))
                invoice_no = cursor.fetchone()[0]
                rr_no        = request.form.get('RR-No') or None
                notes        = request.form.get('notes') or None

                total_amt = Decimal(request.form.get('totalInvoiceAmount') or '0')
                tax_amt   = Decimal(request.form.get('taxAmount') or '0')
                purchase_status_id = int(request.form.get('purchase_status') or 9101)

                # CREDIT MODE
                cursor.execute("""
                    SELECT ParameterID
                    FROM Parameter
                    WHERE ParameterCategory='Mode of Payment'
                    AND LOWER(ParameterName)='credit'
                """)
                credit_mode_id = cursor.fetchone()[0]

                cursor.execute("""
                    SELECT TotalAmount, BalanceAmount
                    FROM Purchase
                    WHERE PurchaseID=?
                """, (purchase_id,))

                row = cursor.fetchone()

                if not row:
                    raise Exception("Purchase not found")

                old_total = float(row[0] or 0)
                old_balance = float(row[1] or 0)

                # 🔥 derive paid amount
                old_paid = old_total - old_balance
                new_balance = float(total_amt) - old_paid

                # ─── UPDATE PURCHASE HEADER ───
                cursor.execute("""
                    UPDATE Purchase
                    SET PartnerID=?, VicinityID=?, InvoiceDate=?, RRNo=?,
                        PurchaseStatusID=?, BalanceAmount=?, TotalAmount=?, Notes=?, TaxAmount=?
                    WHERE PurchaseID=?
                """, (
                    partner_id,
                    vicinity_id,
                    invoice_date,
                    rr_no,
                    purchase_status_id,
                    new_balance,          # ✅ FIXED
                    total_amt,
                    notes,
                    tax_amt,
                    purchase_id
                ))
                                # ─── EXISTING DETAILS ───
                cursor.execute("""
                    SELECT PurchaseDetailID FROM PurchaseDetails WHERE PurchaseID=?
                """, (purchase_id,))
                existing_ids = {row[0] for row in cursor.fetchall()}

                # ─── FORM DATA ───
                detail_ids = request.form.getlist('DetailID[]')   # IMPORTANT (hidden input)
                product_ids = request.form.getlist('ProductID[]')
                qtys = request.form.getlist('Quantity[]')
                prices = request.form.getlist('UnitPrice[]')
                discounts = request.form.getlist('Discount[]')

                used_ids = set()

                # ─── UPDATE / INSERT DETAILS ───
                for did, prod_id, q, pr, d in zip(detail_ids, product_ids, qtys, prices, discounts):

                    qty = Decimal(q or '0')
                    unit_price = Decimal(pr or '0')
                    disc_amt = Decimal(d or '0')

                    cursor.execute("SELECT ProductName FROM Products WHERE ProductID=?", (prod_id,))
                    prod_name = cursor.fetchone()[0]

                    if did:  # UPDATE
                        did = int(did)
                        used_ids.add(did)

                        cursor.execute("""
                            UPDATE PurchaseDetails
                            SET ProductID=?, ItemDescriptions=?, Quantity=?, UnitPrice=?, DiscountAmount=?
                            WHERE PurchaseDetailID=?
                        """, (
                            int(prod_id), prod_name,
                            float(qty), float(unit_price), float(disc_amt),
                            did
                        ))

                    else:  # INSERT NEW
                        cursor.execute("""
                            INSERT INTO PurchaseDetails
                            (PurchaseID, ItemDescriptions, ProductID, Quantity, UnitPrice, DiscountAmount)
                            VALUES (?,?,?,?,?,?)
                        """, (
                            purchase_id, prod_name,
                            int(prod_id), float(qty),
                            float(unit_price), float(disc_amt)
                        ))

                # ─── DELETE REMOVED DETAILS ───
                for old_id in existing_ids:
                    if old_id not in used_ids:
                        cursor.execute("DELETE FROM PurchaseDetails WHERE PurchaseDetailID=?", (old_id,))

                # ─── ATTACHMENTS ───
                files = request.files.getlist('attachments')
                if files:
                    save_attachments_for(
                        cursor=cursor,
                        ref_type='P',
                        ref_id=purchase_id,
                        request_files=files,
                        doc_date=invoice_date,
                        ref_code=invoice_no,
                        attach_column_name='AttachID'
                    )

                # ─── LEDGER (DELETE + REBUILD — SAME AS SALES) ───
                cursor.execute("DELETE FROM Ledger WHERE ReferenceID=?", (purchase_id,))
                
                cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName='Accounts Payable'")
                payable_acct = cursor.fetchone()[0]

                
                # ─── PAYABLE (DELETE + REBUILD) ───
                cursor.execute("DELETE FROM Payable WHERE ReferenceID=?", (purchase_id,))

                cursor.execute("""
                    INSERT INTO Payable (
                        ReferenceID, VoucherDate, Description, VoucherNo,
                        AccountID, DebitAmount, CreditAmount, PartnerID,
                        EmployeeID, VicinityID, StatusID, LineItemDate
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    purchase_id, invoice_date, notes or f"Payable for Purchase {invoice_no}", invoice_no,
                    payable_acct, 0, float(total_amt), partner_id,
                    session.get('user_id'), vicinity_id, purchase_status_id, today
                ))

                

                debit_account = 80001  # same as add

                # rebuild from updated details
                cursor.execute("""
                    SELECT Quantity, UnitPrice, DiscountAmount
                    FROM PurchaseDetails
                    WHERE PurchaseID=?
                """, (purchase_id,))
                rows = cursor.fetchall()

                for row in rows:
                    qty, price, disc = row
                    qty = Decimal(qty or 0)
                    price = Decimal(price or 0)
                    disc = Decimal(disc or 0)

                    line_total = (qty * price) - disc

                    for dr_amt, cr_amt, acct in (
                        (line_total, 0, debit_account),
                        (0, line_total, payable_acct)
                    ):
                        this_partner = partner_id if cr_amt > 0 else None

                        cursor.execute("""
                            INSERT INTO Ledger (
                                LedgerDate, ReferenceID, [Date],
                                VoucherNo, VoucherDate, ModeOfPayment,
                                AccountID, DebitAmount, CreditAmount,
                                PartnerID, EmployeeID
                            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
                        """, (
                            today,
                            purchase_id,
                            today,
                            invoice_no,
                            invoice_date,
                            credit_mode_id,
                            acct,
                            float(dr_amt),
                            float(cr_amt),
                            this_partner,
                            session.get('user_id')
                        ))

                        
                if tax_amt > 0:
                    tax_account = 20010
                            
                    # Double entry: Debit Sales Tax, Credit Accounts Payable
                    for dr_amt, cr_amt, acct in (
                        (tax_amt, 0.0, tax_account),     # Debit Tax Account
                        (0.0, tax_amt, payable_acct)     # Credit Accounts Payable
                    ):
                        cursor.execute("""
                            INSERT INTO Ledger (
                                LedgerDate, ReferenceID, [Date],
                                VoucherNo, VoucherDate, ModeOfPayment,
                                AccountID, DebitAmount, CreditAmount,
                                PartnerID, EmployeeID, Description
                            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                        """, (
                            today, 
                            purchase_id, 
                            today, 
                            invoice_no, 
                            invoice_date,
                            credit_mode_id, 
                            acct, 
                            float(dr_amt),    
                            float(cr_amt),              
                            partner_id,              
                            session.get('user_id'),
                            'GST Added in Purchase Bill'  # Dropping 'GST' into the description
                        ))
                

                

                conn.commit()
                flash("Purchase updated successfully!", "success")
                return redirect(url_for('purchase_bill'))

            except Exception as exc:
                conn.rollback()
                flash(f"Error updating purchase: {exc}", "error")

            

        # ─── GET: load purchase + details for editing/view ───────────
        cursor.execute("SELECT * FROM Purchase WHERE PurchaseID=?", (purchase_id,))
        purchase_row = cursor.fetchone()
        if not purchase_row:
            flash("Purchase not found.", "error")
            return redirect(url_for('dashboard'))

        columns = [col[0] for col in cursor.description]
        purchase = dict(zip(columns, purchase_row))
        invoice_date_str = format_dd_mm_yyyy(purchase['InvoiceDate'])


        cursor.execute("""
            SELECT ProductID, ItemDescriptions, Quantity, UnitPrice, DiscountAmount
            FROM PurchaseDetails
            WHERE PurchaseID=?
        """, (purchase_id,))

        items = [dict(zip([col[0] for col in cursor.description], row)) for row in cursor.fetchall()]

        # Determine view mode if needed (for template heading & readonly inputs)
        view_mode_flag = request.args.get('view', '0') == '1'

        return render_template(
            'purchase_form.html',
            purchase=purchase,
            items=items,
            partners=partners,
            farms=farms,
            banks=banks,
            products=products,
            payment_modes=payment_modes,
            partner_types=partner_types,
            cities=cities,
            
            goods_accounts=goods_accounts,
            asset_accounts=asset_accounts,
            status_list=status_list,
            generated_invoice_no=purchase['InvoiceNO'],
            invoice_date_str=invoice_date_str,
            view_mode=view_mode_flag
        )

    except Exception as exc:
        conn.rollback()
        flash(f"Error loading purchase: {exc}", "error")
        return redirect(url_for('dashboard'))

    finally:
        conn.close()


@purchase_bp.route('/view_purchase/<int:purchase_id>')
@login_required
def view_purchase(purchase_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # ── 1) HEADER ─────────────────────────────────────────
    cursor.execute("""
        SELECT
          p.PurchaseID,
          p.PurchaseStatusID,
          p.InvoiceNo,
          p.RRNo,
          CONVERT(VARCHAR(10), p.InvoiceDate, 120) AS InvoiceDate,
          p.Notes,
          par_stat.ParameterName AS Status,
          p.PartnerID,
          p.VicinityID AS FarmID,
          ISNULL(p.TaxAmount,0) AS TaxAmount,
          ISNULL(p.TotalAmount,0) AS TotalAmount,
          ISNULL(p.BalanceAmount,0) AS BalanceAmount
        FROM Purchase p
        LEFT JOIN Parameter par_stat ON par_stat.ParameterID = p.PurchaseStatusID
        WHERE p.PurchaseID = ?
    """, (purchase_id,))
    row = cursor.fetchone()
    if not row:
        conn.close()
        flash("Purchase not found.", "warning")
        return redirect(url_for('receipt_purchase'))

    header = dict(zip([c[0] for c in cursor.description], row))

    # ── 2) SUPPLIER ───────────────────────────────────────
    supplier = {}
    if header.get('PartnerID'):
        cursor.execute("""
            SELECT  p.PartnerID,
                    p.PartnerName,
                    p.PartyOldCode,
                    p.ContactNo,
                    st.ParameterName AS StatusName
            FROM Partners p
            LEFT JOIN Parameter st ON st.ParameterID = p.StatusID
            WHERE p.PartnerID = ?
        """, (header['PartnerID'],))
        crow = cursor.fetchone()
        if crow:
            supplier = dict(zip([c[0] for c in cursor.description], crow))

    # ── 3) FARM ───────────────────────────────────────────
    farm = {}
    if header.get('FarmID'):
        cursor.execute("""
            SELECT VicinityID AS FarmID, VicinityName AS FarmName
            FROM Vicinity
            WHERE VicinityID = ?
        """, (header['FarmID'],))
        frow = cursor.fetchone()
        if frow:
            farm = dict(zip([c[0] for c in cursor.description], frow))

    # ── 4) LINE ITEMS ────────────────────────────────────
    cursor.execute("""
    SELECT ProductID, ItemDescriptions, Quantity, UnitPrice, DiscountAmount
    FROM PurchaseDetails
    WHERE PurchaseID = ?
""", (purchase_id,))

    cols = [c[0] for c in cursor.description]
    items = [dict(zip(cols, r)) for r in cursor.fetchall()]

    # ── 5) ATTACHMENTS (ReferenceType = 'P') ──────────────
    cursor.execute("""
        SELECT AttachmentID, FileName, MimeType
        FROM Attachment
        WHERE ReferenceType = 'P'
          AND ReferenceID = ?
        ORDER BY ISNULL(SortOrder, 999999), AttachmentID
    """, (purchase_id,))
    attachments = []
    for (aid, fname, mt) in cursor.fetchall():
        attachments.append({
            "AttachmentID": aid,
            "FileName": fname,
            "MimeType": mt,
            "inline_url": url_for("attachment_inline", attachment_id=aid),
            "download_url": url_for("attachment_download", attachment_id=aid),
        })

    conn.close()

    return render_template(
        'purchase_form.html',
        view_mode=True,
        purchase=header,
        supplier=supplier,
        farm=farm,
        items=items,
        attachments=attachments,   # ✅ use this in template
    )


@purchase_bp.route('/purchase_bill')
@login_required
def purchase_bill():
    conn = get_db_connection()
    cursor = conn.cursor()

    # ─── Get filters from query string ───────────────────────────────
    supplier_id = request.args.get('supplier_id')
    rr_no = request.args.get('rr_no')  # ✅ New RR No filter
    date_from = request.args.get('dateFrom')
    date_to = request.args.get('dateTo')
    page = request.args.get('page', default=1, type=int)
    per_page = 20

    try:
        # ─── Get suppliers for dropdown (PartnerTypeID = 15) ───────────
        cursor.execute("""
            SELECT PartnerID, PartnerName
            FROM Partners
            WHERE PartnerTypeID = 15
        """)
        suppliers = cursor.fetchall()

        # ─── Get RRNo list for dropdown (distinct non-null) ───────────
        cursor.execute("""
            SELECT DISTINCT RRNo
            FROM Purchase
            WHERE RRNo IS NOT NULL AND RRNo <> ''
            ORDER BY RRNo
        """)
        rr_numbers = [r.RRNo for r in cursor.fetchall()]

        # ─── Filters ──────────────────────────────────────────────────
        filters = []
        params = []

        if supplier_id:
            filters.append("p.PartnerID = ?")
            params.append(supplier_id)
        if rr_no:
            filters.append("p.RRNo = ?")
            params.append(rr_no)
        if date_from:
            filters.append("p.InvoiceDate >= ?")
            params.append(date_from)
        if date_to:
            filters.append("p.InvoiceDate <= ?")
            params.append(date_to)

        where_clause = "WHERE " + " AND ".join(filters) if filters else ""

        # ─── Count Query ───────────────────────────────────────────────
        count_query = f"""
            SELECT COUNT(*)
            FROM Purchase p
            LEFT JOIN Partners partner ON p.PartnerID = partner.PartnerID
            LEFT JOIN Parameter status ON p.PurchaseStatusID = status.ParameterID
            {where_clause}
        """

        # ─── Base Query ────────────────────────────────────────────────
        base_query = f"""
            SELECT
                p.PurchaseID,
                p.InvoiceNo AS BillNo,
                FORMAT(p.InvoiceDate, 'yyyy-MM-dd') AS BillDate,
                p.RRNo,
                partner.PartnerName AS Customer,
                p.TotalAmount,
                p.BalanceAmount,
                status.ParameterName AS Status
            FROM Purchase p
            LEFT JOIN Partners partner ON p.PartnerID = partner.PartnerID
            LEFT JOIN Parameter status ON p.PurchaseStatusID = status.ParameterID
            {where_clause}
            ORDER BY p.PurchaseID DESC
        """

        result = paginate_query(cursor, base_query, count_query, params, page, per_page)
        purchase_rows = result['results']

        # ─── Fetch product names per PurchaseID ───────────────────────
        purchase_bills = []
        for row in purchase_rows:
            purchase_id = row['PurchaseID']

            cursor.execute("""
                SELECT ItemDescriptions
                FROM PurchaseDetails
                WHERE PurchaseID = ?
            """, (purchase_id,))
            items = cursor.fetchall()
            product_names = ', '.join(item.ItemDescriptions for item in items)

            bill = {
                **row,
                'RRNo': row['RRNo'],
                'ProductNames': product_names,
                'Status': row['Status'] or 'Pending'
            }
            purchase_bills.append(bill)

    except Exception as exc:
        flash(f"Error fetching purchase bills: {exc}", "error")
        purchase_bills = []
        suppliers = []
        rr_numbers = []
        result = {'page': 1, 'total_pages': 1, 'total_records': 0, 'start_index': 0, 'end_index': 0}

    finally:
        conn.close()

    return render_template(
        'purchase_bill.html',
        purchase_bills=purchase_bills,
        suppliers=suppliers,
        rr_numbers=rr_numbers,       # ✅ pass RR numbers
        supplier_id=supplier_id,
        rr_no=rr_no,                 # ✅ pass selected RR No
        dateFrom=date_from,
        dateTo=date_to,
        page=page,
        total_pages=result['total_pages'],
        total_records=result['total_records'],
        start_index=result['start_index'],
        end_index=result['end_index']
    )


