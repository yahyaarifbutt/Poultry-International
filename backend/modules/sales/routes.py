"""
modules/sales/routes.py
Sales blueprint with sales CRUD and invoice listings.
"""
import pyodbc
import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, current_app, session
from extensions import get_db_connection, login_required, role_required, paginate_query, load_farms, get_account_id, safe_int, parse_date, save_attachments_for, delete_active_form_draft
from utils.fiscal_year import fiscal_year_required
from decimal import Decimal
from datetime import datetime
sales_bp = Blueprint('sales', __name__)

@sales_bp.route('/check_dcno', methods=['POST'])
@login_required
def check_dcno():
    data = request.get_json()

    dcno = data.get('dcno')
    sale_id = data.get('sale_id')  # ← important

    conn = get_db_connection()
    cursor = conn.cursor()

    if sale_id:
        cursor.execute("""
            SELECT 1 FROM Sales
            WHERE DeliveryChallanNo = ?
            AND SalesID <> ?
        """, (dcno, sale_id))
    else:
        cursor.execute("""
            SELECT 1 FROM Sales
            WHERE DeliveryChallanNo = ?
        """, (dcno,))

    exists = cursor.fetchone() is not None

    conn.close()

    return jsonify({"exists": exists})


@sales_bp.route('/add_sale', methods=['GET', 'POST'])
@login_required
@fiscal_year_required(["deliveryChallanDate", "invoiceDate"], redirect_endpoint="add_sale")
def add_sale():
    conn   = get_db_connection()
    cursor = conn.cursor()

    # ─── LOOKUPS FOR FORM DROPDOWNS ────────────────────────────────────
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='City' ORDER BY ParameterName")
    cities = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]
    
    cursor.execute("""
        SELECT EmployeeID, EmployeeName 
        FROM Employees 
        WHERE JobID = 1
        ORDER BY EmployeeName
    """)
    salesmen = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Product Type'")
    product_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Product Category'")
    product_categories = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Unit Of Measure'")
    uom_list = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Item Type'")
    item_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Status' ORDER BY ParameterName")
    statuses = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Account Type' ORDER BY ParameterName")
    account_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Partner Type' ORDER BY ParameterName")
    partner_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Product Egg Grade' ORDER BY ParameterName")
    egg_grades = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("""
        SELECT DISTINCT
            h.HatcheryID,
            h.HatchNo
        FROM Hatchery h
        JOIN Inventory i ON i.HatcheryID = h.HatcheryID
        WHERE i.RemainingQty > 0
        ORDER BY h.HatchNo DESC
    """)

    hatcheries = [
        dict(zip([c[0] for c in cursor.description], row))
        for row in cursor.fetchall()
    ]


    cursor.execute("""
        SELECT VicinityID, VicinityName 
        FROM Vicinity
        ORDER BY VicinityName
    """)
    vicinities = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    # ─── Tax Types ───────────────────────────────────────────────────────
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Taxes'
        ORDER BY ParameterName
    """)
    tax_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    # ─── Customers ───────────────────────────────────────────────────
    cursor.execute("""
        SELECT p.PartnerID, 
               p.PartnerName, 
               p.ShippingAddress, 
               ISNULL(city_param.ParameterName, '') AS CityName,
               p.City AS CityID,
               p.Country, 
               p.ContactNo
        FROM Partners p
        JOIN Parameter par 
            ON p.PartnerTypeID = par.ParameterID
        LEFT JOIN Parameter city_param 
            ON TRY_CAST(p.City AS INT) = city_param.ParameterID
        WHERE par.ParameterCategory='Partner Type'
          AND par.ParameterName='Customer';
    """)
    customers = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    # ─── Farms ────────────────────────────────────────────────────────
    farms = [{'FarmID': f[0], 'FarmName': f[1]} for f in load_farms()]

    # ─── Taxes ────────────────────────────────────────────────────────
    # ─── Taxes (Filtered for Sales / Output Accounts Only) ────────────
    cursor.execute("""
        SELECT 
            t.TaxID, 
            CONCAT(p.ParameterName, ' -- ', t.TaxRate, '%') AS TaxDescription, 
            t.TaxRate 
        FROM Taxes t
        LEFT JOIN Parameter p ON t.TaxTypeID = p.ParameterID
        WHERE t.IsActive = 1 
          AND t.OutputAccountID IN (20010, 20017, 20018, 20004)
    """)
    taxes = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    # ─── Products ─────────────────────────────────────────────────────
    cursor.execute("""
        SELECT 
            p.ProductID,
            p.ProductName,
            ISNULL(param.ParameterName,'') AS GradeName,
            p.ProductName AS ProductDisplayName,  
            p.Description,
            p.UnitPrice
        FROM Products p
        LEFT JOIN Parameter param 
            ON p.ProductGradeID = param.ParameterID
        WHERE LOWER(ISNULL(param.ParameterName, '')) <> 'cull'
          AND p.ProductItemTypeID = 3009
    """)
    products = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    # ─── Accounts ─────────────────────────────────────────────────────
    cursor.execute("""
        SELECT coa.AccountID, coa.AccountName
          FROM ChartOfAccounts coa
          JOIN Parameter par ON coa.AccountTypeID = par.ParameterID
         WHERE par.ParameterCategory='Account Type'
    """)
    accounts = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    if request.method == 'POST':
        def to_int(val):
            if val is None or val == "":
                return None
            try:
                return int(val)
            except:
                return None

       

        


        try:
            employee_id   = session['user_id']

            # 1) BASIC fields
            partner_id    = int(request.form['customer_id'])
            farm_id_raw   = request.form.get('farm_id')
            invoice_date  = request.form['invoiceDate']
            dc_no         = request.form.get('deliveryChallanNo')

            # Fetch tax rates for backend calculation
            # Fetch tax rates AND accounts for backend calculation
            cursor.execute("SELECT TaxID, TaxRate, COALESCE(OutputAccountID, InputAccountID) FROM Taxes")
            tax_dict = {row[0]: {'rate': float(row[1] or 0), 'account': int(row[2]) if row[2] else 20010} for row in cursor.fetchall()}
            
            # Variables to track totals for the Ledger credits
            total_sales_revenue = 0.0
            tax_totals = {} # Dynamic tax accounts tracking

            from datetime import datetime, date

            dc_date_raw = request.form.get('deliveryChallanDate')

            def parse_dc_date(date_str):
                if not date_str:
                    return None
                try:
                    return datetime.strptime(date_str, "%d/%m/%Y").date()
                except ValueError:
                    return None

            dc_date = parse_dc_date(dc_date_raw)

            # ✅ Validation
            if dc_date_raw and not dc_date:
                flash("Invalid Delivery Challan Date. Use DD/MM/YYYY format.", "danger")
                return redirect(url_for('add_sale'))

            # ✅ Optional: block future date
            if dc_date and dc_date > date.today():
                flash("Delivery Challan Date cannot be in the future.", "danger")
                return redirect(url_for('add_sale'))

            transport     = request.form.get('transportService')
            driver        = request.form.get('driverName')
            veh_no        = request.form.get('vehicalNo')
            notes         = request.form.get('notes')

            # 2) AUTO–GENERATE InvoiceNo (per-farm sequence)
            farm_id = to_int(farm_id_raw)

            if farm_id:
                farm = next((f for f in farms if f['FarmID'] == farm_id), None)
                prefix = farm['FarmName'][:3].upper() if farm else "SALE"
            else:
                prefix = "SALE"

            start_number = 1000000

            cursor.execute("""
                SELECT COALESCE(
                    MAX(TRY_CAST(SUBSTRING(InvoiceNo, CHARINDEX('-', InvoiceNo) + 1, LEN(InvoiceNo)) AS INT)),
                    0
                )
                FROM Sales
                WHERE InvoiceNo LIKE ?
                AND ISNUMERIC(SUBSTRING(InvoiceNo, CHARINDEX('-', InvoiceNo) + 1, LEN(InvoiceNo))) = 1
            """, (prefix + '-%',))

            last_used_number = cursor.fetchone()[0]
            last_seq = last_used_number - start_number if last_used_number >= start_number else 0
            invoice_no = f"{prefix}-{start_number + last_seq + 1}"

            # 3) Always Credit
            mop_name = 'Credit'
            mop_id   = 29

            # 4) Amounts
            total_invoice = Decimal(request.form.get('totalInvoiceAmount') or '0')
            paid_amount   = Decimal(request.form.get('paidAmount') or '0')

            # 5) Lookup accounts
            def acct_id(name):
                cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName=?", (name,))
                return cursor.fetchone()[0]

            ar_acct        = acct_id('Accounts Receivable')
            sales_rev_acct = acct_id('Sales Revenue')

            # 6) Auto-apply advance ONLY for Cash sales
            cursor.execute("SELECT CurrentBalance FROM Partners WHERE PartnerID=?", (partner_id,))
            curr_bal = Decimal(cursor.fetchone()[0] or '0')

            if mop_name == 'Cash':
                cursor.execute("SELECT CurrentBalance FROM Partners WHERE PartnerID=?", (partner_id,))
                curr_bal = Decimal(cursor.fetchone()[0] or '0')

                if curr_bal < 0:
                    advance = -curr_bal
                    apply_amt = min(advance, total_invoice)

                    if apply_amt > 0:
                        paid_amount += apply_amt

                        cursor.execute("""
                            UPDATE Partners
                            SET CurrentBalance = CurrentBalance + ?
                            WHERE PartnerID = ?
                        """, (float(apply_amt), partner_id))

                    cursor.execute("""
                      INSERT INTO Receivable (
                        ReferenceID, VoucherDate, Description, VoucherNo,
                        AccountID, DebitAmount, CreditAmount,
                        PartnerID, EmployeeID
                      ) VALUES (?,?,?,?,?,?,?,?,?)
                    """, (
                      0,
                      invoice_date,
                      f"Reverse advance for {invoice_no}",
                      invoice_no,
                      ar_acct,
                      0.0,
                      float(apply_amt),
                      partner_id,
                      employee_id
                    ))

            # 7) Compute remaining balance & status
            if mop_name == 'Cash':
                paid_amount = total_invoice

            balance_amount = total_invoice - paid_amount
            is_paid        = 1 if balance_amount == 0 else 0
            salesman_id    = safe_int(request.form.get('salesman_id'))
            sales_status_id = int(request.form.get('sales_status', 9101))

            # 8) INSERT Sales header
            cursor.execute("""
                INSERT INTO Sales (
                    PartnerID, VicinityID, SaleDate,
                    InvoiceNo, InvoiceDate,
                    DeliveryChallanNo, DeliveryChallanDate,
                    TransportationService, DriverName, VehicalNo,
                    SalesStatusID, AccountID, ModeOfPaymentID,
                    ChequeNo, BankName,
                    BalanceAmount, PaidAmount, IsPaid, Notes, TaxAmount, EmployeeID
                )
                OUTPUT INSERTED.SalesID
                VALUES (
                    ?, ?, GETDATE(),
                    ?, ?,
                    ?, ?,
                    ?, ?, ?,
                    ?, ?, ?,
                    ?, ?,
                    ?, ?, ?, ?, ?, ?
                )
            """, (
                partner_id,
                int(farm_id) if farm_id else None,
                invoice_no,
                invoice_date,
                dc_no,
                dc_date,
                transport,
                driver,
                veh_no,
                sales_status_id,
                ar_acct,
                mop_id,
                None,
                None,
                float(balance_amount),
                float(paid_amount),
                is_paid,
                notes,
                float(request.form.get('taxAmount') or '0'),
                salesman_id
            ))

            sale_id = cursor.fetchone()[0]

            # ✅ 8.1) MULTI attachments for this sale
            try:
                # HTML must be: <input type="file" name="attachments" multiple ...>
                files = request.files.getlist('attachments')
                save_attachments_for(
                    cursor,
                    ref_type='S',
                    ref_id=sale_id,
                    request_files=files,
                    doc_date=invoice_date,
                    ref_code=invoice_no,
                    attach_column_name='AttachID'  # legacy (optional)
                )
            except Exception as e:
                flash(f"Attachment save warning: {e}", "warning")

            # 9) SalesDetails + optional inventory
            pids      = request.form.getlist('product[]')
            acct_ids  = request.form.getlist('account_id[]')
            qtys      = request.form.getlist('quantity[]')
            rates     = request.form.getlist('rate[]')
            tax_ids   = request.form.getlist('tax_id[]')
            hatch_ids = request.form.getlist('hatchery_id[]')


            detail_lines = []

            

            row_count = len(pids)

            for i in range(row_count):
                pid = pids[i]
                if not pid:
                    continue

                acc = acct_ids[i] if i < len(acct_ids) else None
                q   = qtys[i]
                r   = rates[i]
                tax = tax_ids[i] if i < len(tax_ids) else None
                hid = hatch_ids[i] if i < len(hatch_ids) else None

                hatchery_id = int(hid) if hid else None

                # INSERT SALES DETAILS
                cursor.execute("""
                    INSERT INTO SalesDetails (
                        SalesID, ProductID, AccountID,
                        Quantity, UnitPrice, TaxID, HatcheryID
                    )
                    VALUES (?,?,?,?,?,?,?)
                """, (
                    sale_id,
                    int(pid),
                    int(acc) if acc else 10009,   # 🔥 FORCE CORRECT ACCOUNT
                    float(q or 0),
                    float(r or 0),
                    int(tax) if tax else None,
                    hatchery_id
                ))

                base_amount = float(q or 0) * float(r or 0)
                
                tax_id_val = int(tax) if tax else None
                tax_rate = tax_dict[tax_id_val]['rate'] if tax_id_val and tax_id_val in tax_dict else 0.0
                tax_acct = tax_dict[tax_id_val]['account'] if tax_id_val and tax_id_val in tax_dict else 20010
                
                line_tax = base_amount * (tax_rate / 100.0)
                gross_amount = base_amount + line_tax
                
                # Accumulate for the Ledger credit entries
                total_sales_revenue += base_amount
                
                if line_tax > 0:
                    tax_totals[tax_acct] = tax_totals.get(tax_acct, 0.0) + line_tax

                # 🔥 Debit account gets the FULL amount (Base + Tax)
                line_account = int(acc) if acc else 10009
                detail_lines.append((line_account, gross_amount))

                # ✅ Inventory check & update ONLY if hatchery selected
                # ✅ Inventory update ONLY if hatchery selected (Allow overselling)
                if hatchery_id:
                    line_qty = float(q or 0)   # 🔥 FIX HERE

                    # Update SoldQty directly and clamp RemainingQty to 0 if it goes negative
                    cursor.execute("""
                        UPDATE Inventory
                        SET 
                            SoldQty = ISNULL(SoldQty,0) + ?,
                            RemainingQty = CASE 
                                WHEN (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) + ?)) < 0 THEN 0 
                                ELSE (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) + ?)) 
                            END
                        WHERE HatcheryID=? AND ProductID=?
                    """, (line_qty, line_qty, line_qty, hatchery_id, int(pid)))


            # 10) LEDGER postings
            ledger_date   = invoice_date
            voucher_date  = dc_date if dc_date else invoice_date

            ar_lines = []
            other_sums = {}

            for acct_id_line, amt in detail_lines:
                if amt is None or abs(amt) < 0.00001:
                    continue
                if acct_id_line == ar_acct:
                    ar_lines.append((acct_id_line, amt))
                else:
                    other_sums[acct_id_line] = other_sums.get(acct_id_line, 0.0) + amt

            for acct_id_line, amt in ar_lines:
                cursor.execute("""
                    INSERT INTO Ledger (
                        ReferenceID, [Date], Description, VoucherNo,
                        ModeOfPayment, AccountID,
                        DebitAmount, CreditAmount,
                        PartnerID, EmployeeID, LedgerDate, VoucherDate
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    sale_id, ledger_date, f"Sale {invoice_no} – {mop_name}", invoice_no,
                    mop_id, acct_id_line, float(amt), 0.0,
                    partner_id, employee_id,
                    ledger_date, voucher_date
                ))

            for acct_id_line, total_amt in other_sums.items():
                cursor.execute("""
                    INSERT INTO Ledger (
                        ReferenceID, [Date], Description, VoucherNo,
                        ModeOfPayment, AccountID,
                        DebitAmount, CreditAmount,
                        PartnerID, EmployeeID, LedgerDate, VoucherDate
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    sale_id, ledger_date, f"Sale {invoice_no} – {mop_name}", invoice_no,
                    mop_id, acct_id_line, float(total_amt), 0.0,
                    partner_id, employee_id,
                    ledger_date, voucher_date
                ))

            # 1. Credit Sales Revenue (Base amount only)
            cursor.execute("""
                INSERT INTO Ledger (
                    ReferenceID, [Date], Description, VoucherNo,
                    ModeOfPayment, AccountID,
                    DebitAmount, CreditAmount,
                    PartnerID, EmployeeID, LedgerDate, VoucherDate
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                sale_id, ledger_date, f"Sales Revenue {invoice_no}", invoice_no,
                mop_id, sales_rev_acct, 0.0, total_sales_revenue,
                partner_id, employee_id,
                ledger_date, voucher_date
            ))
            
            # 2. Credit Sales Tax Accounts (Dynamic from Taxes table)
            for t_acct_id, t_amt in tax_totals.items():
                if t_amt > 0:
                    cursor.execute("""
                        INSERT INTO Ledger (
                            ReferenceID, [Date], Description, VoucherNo,
                            ModeOfPayment, AccountID,
                            DebitAmount, CreditAmount,
                            PartnerID, EmployeeID, LedgerDate, VoucherDate
                        ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        sale_id, ledger_date, f"Sales Tax {invoice_no}", invoice_no,
                        mop_id, t_acct_id, 0.0, t_amt,
                        partner_id, employee_id,
                        ledger_date, voucher_date
                    ))

            # 11) INSERT Receivable for the sale
            cursor.execute("""
              INSERT INTO Receivable (
                ReferenceID, VoucherDate, Description, VoucherNo,
                AccountID, DebitAmount, CreditAmount,
                PartnerID, EmployeeID
              ) VALUES (?,?,?,?,?,?,?,?,?)
            """, (
              sale_id, invoice_date,
              f"Receivable for Sale {invoice_no}", invoice_no,
              ar_acct, float(total_invoice), 0.0,
              partner_id, employee_id
            ))

            # 12) Update partner balance
            cursor.execute("""
              UPDATE Partners
                 SET CurrentBalance = ISNULL(CurrentBalance,0) + ?
               WHERE PartnerID = ?
            """, (float(balance_amount), partner_id))

            conn.commit()

            delete_active_form_draft(cursor, "add_sale")
            conn.commit()

            flash(f"Sale {invoice_no} generated successfully!", "sale_success")
            return redirect(url_for('add_sale', saved='1'))



        except Exception as exc:
            conn.rollback()
            flash(f"Error recording sale: {exc}", "danger")
            return redirect(url_for('add_sale'))
        finally:
            conn.close()

    # ─── GET: render the form ────────────────────────────────────────
    conn.close()
    return render_template(
        'add_sales.html',
        cities=cities,
        vicinities=vicinities,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        statuses=statuses,
        account_types=account_types,
        partner_types=partner_types,
        customers=customers,
        egg_grades=egg_grades,
        farms=farms,
        taxes=taxes,
        tax_types=tax_types,
        all_products=products,
        accounts=accounts,
        salesmen=salesmen,
        hatcheries=hatcheries,
        view_mode=False
    )





@sales_bp.route('/edit_sale/<int:sale_id>', methods=['GET', 'POST'])
@login_required
def edit_sale(sale_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT InvoiceNo, PaidAmount
        FROM Sales
        WHERE SalesID=?
    """, (sale_id,))

    row = cursor.fetchone()

    if not row:
        flash("Sale not found.", "danger")
        return redirect(url_for('sales_invoices'))

    invoice_no = row[0]
    old_paid_amount = float(row[1] or 0)
    if request.method == 'POST':
        try:
            employee_id = session['user_id']

            partner_id   = int(request.form['customer_id'])
            farm_id      = request.form.get('farm_id')
            invoice_date = request.form['invoiceDate']
            dc_no        = request.form.get('deliveryChallanNo')

            from datetime import datetime, date

            def parse_dc_date(date_str):
                if not date_str:
                    return None
                try:
                    return datetime.strptime(date_str, "%d/%m/%Y").date()
                except:
                    return None

            dc_date = parse_dc_date(request.form.get('deliveryChallanDate'))

            # ─── VALIDATION ───
            if dc_date and dc_date > date.today():
                flash("Future date not allowed.", "danger")
                return redirect(url_for('edit_sale', sale_id=sale_id))

            transport    = request.form.get('transportService')
            driver       = request.form.get('driverName')
            veh_no       = request.form.get('vehicalNo')
            notes        = request.form.get('notes')
            salesman_id  = request.form.get('salesman_id')
            sales_status = int(request.form.get('sales_status', 9101))

            total_invoice = Decimal(request.form.get('totalInvoiceAmount') or '0')
            paid_amount = Decimal(old_paid_amount)

            # ─── NEW BALANCE ───
            balance_amount = total_invoice - paid_amount
            is_paid = 1 if balance_amount == 0 else 0

            # ─── OLD BALANCE ───
            cursor.execute("SELECT BalanceAmount FROM Sales WHERE SalesID=?", (sale_id,))
            old_balance = float(cursor.fetchone()[0] or 0)

            # ─── UPDATE HEADER ───
            cursor.execute("""
                UPDATE Sales SET
                    PartnerID=?, VicinityID=?, InvoiceDate=?,
                    DeliveryChallanNo=?, DeliveryChallanDate=?,
                    TransportationService=?, DriverName=?, VehicalNo=?,
                    SalesStatusID=?, BalanceAmount=?, PaidAmount=?,
                    IsPaid=?, Notes=?, TaxAmount=?, EmployeeID=?
                WHERE SalesID=?
            """, (
                partner_id,
                int(farm_id) if farm_id else None,
                invoice_date,
                dc_no,
                dc_date,
                transport,
                driver,
                veh_no,
                sales_status,
                float(balance_amount),
                float(paid_amount),
                is_paid,
                notes,
                float(request.form.get('taxAmount') or '0'),
                salesman_id,
                sale_id
            ))

            # ─── LOAD OLD DETAILS ───
            cursor.execute("""
                SELECT SalesDetailID, ProductID, Quantity, HatcheryID
                FROM SalesDetails WHERE SalesID=?
            """, (sale_id,))
            old_details = {row.SalesDetailID: row for row in cursor.fetchall()}

            # ─── NEW DATA ───
            sd_ids   = request.form.getlist('sales_detail_id[]')
            pids     = request.form.getlist('product[]')
            acct_ids = request.form.getlist('account_id[]')
            qtys     = request.form.getlist('quantity[]')
            rates    = request.form.getlist('rate[]')
            tax_ids  = request.form.getlist('tax_id[]')
            hatch_ids= request.form.getlist('hatchery_id[]')

            row_count = len(pids)

            used_ids = set()

            for i in range(row_count):
                pid = pids[i]
                if not pid:
                    continue

                sd_id = sd_ids[i] if i < len(sd_ids) else None
                acc   = acct_ids[i] if i < len(acct_ids) else None
                q     = qtys[i]
                r     = rates[i]
                tax   = tax_ids[i] if i < len(tax_ids) else None
                hid   = hatch_ids[i] if i < len(hatch_ids) else None

                pid = int(pid)
                new_qty = float(q or 0)
                new_rate = float(r or 0)
                new_tax = int(tax) if tax else None
                new_hid = int(hid) if hid else None

                # ───────── UPDATE EXISTING ─────────
                # ───────── UPDATE EXISTING ─────────
                if sd_id and str(sd_id).strip() != "":
                    sd_id = int(sd_id)
                    used_ids.add(sd_id)

                    old = old_details.get(sd_id)
                    old_qty = float(old.Quantity or 0)
                    old_hid = old.HatcheryID

                    diff_qty = new_qty - old_qty

                    cursor.execute("""
                        UPDATE SalesDetails
                        SET ProductID=?, Quantity=?, UnitPrice=?, TaxID=?, HatcheryID=?
                        WHERE SalesDetailID=?
                    """, (pid, new_qty, new_rate, new_tax, new_hid, sd_id))

                    # INVENTORY DELTA
                    if old_hid != new_hid:
                        if old_hid:
                            cursor.execute("""
                                UPDATE Inventory
                                SET 
                                    SoldQty = ISNULL(SoldQty,0) - ?,
                                    RemainingQty = CASE 
                                        WHEN (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) - ?)) < 0 THEN 0
                                        ELSE (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) - ?))
                                    END
                                WHERE HatcheryID=? AND ProductID=?
                            """, (old_qty, old_qty, old_qty, old_hid, pid))

                        if new_hid:
                            cursor.execute("""
                                UPDATE Inventory
                                SET 
                                    SoldQty = ISNULL(SoldQty,0) + ?,
                                    RemainingQty = CASE 
                                        WHEN (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) + ?)) < 0 THEN 0
                                        ELSE (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) + ?))
                                    END
                                WHERE HatcheryID=? AND ProductID=?
                            """, (new_qty, new_qty, new_qty, new_hid, pid))

                    elif new_hid:
                        cursor.execute("""
                            UPDATE Inventory
                            SET 
                                SoldQty = ISNULL(SoldQty,0) + ?,
                                RemainingQty = CASE 
                                    WHEN (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) + ?)) < 0 THEN 0
                                    ELSE (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) + ?))
                                END
                            WHERE HatcheryID=? AND ProductID=?
                        """, (diff_qty, diff_qty, diff_qty, new_hid, pid))

                # ───────── INSERT NEW ─────────
                else:
                    cursor.execute("""
                        INSERT INTO SalesDetails
                        (SalesID, ProductID, AccountID, Quantity, UnitPrice, TaxID, HatcheryID)
                        VALUES (?,?,?,?,?,?,?)
                    """, (
                        sale_id, pid, int(acc) if acc else 60001,
                        new_qty, new_rate, new_tax, new_hid
                    ))

                    if new_hid:
                        cursor.execute("""
                            UPDATE Inventory
                            SET 
                                SoldQty = ISNULL(SoldQty,0) + ?,
                                RemainingQty = CASE 
                                    WHEN (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) + ?)) < 0 THEN 0
                                    ELSE (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) + ?))
                                END
                            WHERE HatcheryID=? AND ProductID=?
                        """, (new_qty, new_qty, new_qty, new_hid, pid))

            # ─── DELETE REMOVED ROWS ───
            for old_id, old in old_details.items():
                if old_id not in used_ids:
                    if old.HatcheryID:
                        cursor.execute("""
                            UPDATE Inventory
                            SET 
                                SoldQty = ISNULL(SoldQty,0) - ?,
                                RemainingQty = CASE 
                                    WHEN (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) - ?)) < 0 THEN 0
                                    ELSE (ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) - ?))
                                END
                            WHERE HatcheryID=? AND ProductID=?
                        """, (old.Quantity, old.Quantity, old.Quantity, old.HatcheryID, old.ProductID))

                    cursor.execute("DELETE FROM SalesDetails WHERE SalesDetailID=?", (old_id,))

            # ─── PARTNER BALANCE DELTA ───
            diff_balance = float(balance_amount) - old_balance
            cursor.execute("""
                UPDATE Partners
                SET CurrentBalance = CurrentBalance + ?
                WHERE PartnerID=?
            """, (diff_balance, partner_id))

            # ─── RECEIVABLE ───
            cursor.execute("""
                UPDATE Receivable
                SET DebitAmount=?, VoucherDate=?
                WHERE ReferenceID=?
            """, (float(total_invoice), invoice_date, sale_id))

            # ─── LEDGER (SAFE RESET + REBUILD) ───
            cursor.execute("DELETE FROM Ledger WHERE ReferenceID=?", (sale_id,))

            def acct_id(name):
                cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName=?", (name,))
                return cursor.fetchone()[0]

            ar_acct = acct_id('Accounts Receivable')
            sales_rev_acct = acct_id('Sales Revenue')

            ledger_date = invoice_date
            voucher_date = dc_date if dc_date else invoice_date

            total = 0
            # Fetch tax rates AND accounts for backend calculation
            cursor.execute("SELECT TaxID, TaxRate, COALESCE(OutputAccountID, InputAccountID) FROM Taxes")
            tax_dict = {row[0]: {'rate': float(row[1] or 0), 'account': int(row[2]) if row[2] else 20010} for row in cursor.fetchall()}

            total_sales_revenue = 0.0
            tax_totals = {} # Dynamic tax accounts tracking

            for i in range(row_count):
                if not pids[i]:
                    continue

                base_amt = float(qtys[i] or 0) * float(rates[i] or 0)
                
                # Safely get the tax rate and account for this specific row
                tax_id_val = int(tax_ids[i]) if (i < len(tax_ids) and tax_ids[i]) else None
                tax_rate = tax_dict[tax_id_val]['rate'] if tax_id_val and tax_id_val in tax_dict else 0.0
                tax_acct = tax_dict[tax_id_val]['account'] if tax_id_val and tax_id_val in tax_dict else 20010
                
                line_tax = base_amt * (tax_rate / 100.0)
                gross_amt = base_amt + line_tax
                
                total_sales_revenue += base_amt
                
                if line_tax > 0:
                    tax_totals[tax_acct] = tax_totals.get(tax_acct, 0.0) + line_tax

                # Debit the AR account with the GROSS amount (Base + Tax)
                cursor.execute("""
                    INSERT INTO Ledger
                    (ReferenceID, Date, Description, VoucherNo,
                     ModeOfPayment, AccountID,
                     DebitAmount, CreditAmount,
                     PartnerID, EmployeeID, LedgerDate, VoucherDate)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    sale_id, ledger_date, f"Sale {invoice_no}", invoice_no,
                    29, ar_acct,
                    gross_amt, 0,
                    partner_id, employee_id,
                    ledger_date, voucher_date
                ))

            # SALES CREDIT (Revenue only)
            cursor.execute("""
                INSERT INTO Ledger
                (ReferenceID, Date, Description, VoucherNo,
                 ModeOfPayment, AccountID,
                 DebitAmount, CreditAmount,
                 PartnerID, EmployeeID, LedgerDate, VoucherDate)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                sale_id, ledger_date, f"Sales Revenue {invoice_no}", invoice_no,
                29, sales_rev_acct,
                0, total_sales_revenue,
                partner_id, employee_id,
                ledger_date, voucher_date
            ))
            
            # TAX CREDIT (Dynamic from Taxes table)
            for t_acct_id, t_amt in tax_totals.items():
                if t_amt > 0:
                    cursor.execute("""
                        INSERT INTO Ledger
                        (ReferenceID, Date, Description, VoucherNo,
                         ModeOfPayment, AccountID,
                         DebitAmount, CreditAmount,
                         PartnerID, EmployeeID, LedgerDate, VoucherDate)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        sale_id, ledger_date, f"Sales Tax {invoice_no}", invoice_no,
                        29, t_acct_id,
                        0, t_amt,
                        partner_id, employee_id,
                        ledger_date, voucher_date
                    ))

            conn.commit()
            flash("Sale updated successfully!", "success")
            return redirect(url_for('sales_invoices'))

        except Exception as e:
            conn.rollback()
            flash(f"Error updating sale: {e}", "danger")
            return redirect(url_for('edit_sale', sale_id=sale_id))

        finally:
            conn.close()

    # ─────────────────────────────────────────
    # GET → LOAD EXISTING SALE FOR EDIT
    # ─────────────────────────────────────────
    # Load the sale
    cursor.execute("SELECT * FROM Sales WHERE SalesID=?", (sale_id,))
    sale = cursor.fetchone()

    # Load the customer for this sale
    cursor.execute("""
        SELECT 
            p.PartnerID,
            p.PartnerName,
            p.ShippingAddress,
            ISNULL(city_param.ParameterName, '') AS City,
            p.Country,
            p.ContactNo
        FROM Partners p
        LEFT JOIN Parameter city_param
            ON TRY_CAST(p.City AS INT) = city_param.ParameterID
        WHERE p.PartnerID = ?
    """, (sale.PartnerID,))
    customer = cursor.fetchone()

    # ─── Load all lookups same as add_sale ───
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='City' ORDER BY ParameterName")
    cities = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT EmployeeID, EmployeeName FROM Employees WHERE JobID = 1 ORDER BY EmployeeName")
    salesmen = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Product Type'")
    product_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Product Category'")
    product_categories = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Unit Of Measure'")
    uom_list = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Item Type'")
    item_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Status' ORDER BY ParameterName")
    statuses = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Account Type' ORDER BY ParameterName")
    account_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Partner Type' ORDER BY ParameterName")
    partner_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Product Egg Grade' ORDER BY ParameterName")
    egg_grades = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT HatcheryID, HatchNo FROM Hatchery ORDER BY HatchNo")
    hatcheries = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity ORDER BY VicinityName")
    vicinities = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory='Taxes' ORDER BY ParameterName")
    tax_types = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("""SELECT p.PartnerID, p.PartnerName, p.ShippingAddress,
                      ISNULL(city_param.ParameterName, '') AS CityName,
                      p.City AS CityID, p.Country, p.ContactNo
                      FROM Partners p
                      JOIN Parameter par ON p.PartnerTypeID = par.ParameterID
                      LEFT JOIN Parameter city_param ON TRY_CAST(p.City AS INT) = city_param.ParameterID
                      WHERE par.ParameterCategory='Partner Type' AND par.ParameterName='Customer'""")
    customers = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    farms = [{'FarmID': f[0], 'FarmName': f[1]} for f in load_farms()]

    # ─── Taxes (Filtered for Sales / Output Accounts Only) ────────────
    cursor.execute("""
        SELECT 
            t.TaxID, 
            CONCAT(p.ParameterName, ' -- ', t.TaxRate, '%') AS TaxDescription, 
            t.TaxRate 
        FROM Taxes t
        LEFT JOIN Parameter p ON t.TaxTypeID = p.ParameterID
        WHERE t.IsActive = 1 
          AND t.OutputAccountID IN (20010, 20017, 20018, 20004)
    """)
    taxes = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("""
        SELECT p.ProductID, p.ProductName, ISNULL(param.ParameterName,'') AS GradeName,
               p.ProductName AS ProductDisplayName, p.Description, p.UnitPrice
        FROM Products p
        LEFT JOIN Parameter param ON p.ProductGradeID = param.ParameterID
        WHERE LOWER(ISNULL(param.ParameterName, '')) <> 'cull'
        AND p.ProductItemTypeID = 3009
    """)
    all_products = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("""
        SELECT coa.AccountID, coa.AccountName
          FROM ChartOfAccounts coa
          JOIN Parameter par ON coa.AccountTypeID = par.ParameterID
         WHERE par.ParameterCategory='Account Type'
    """)
    accounts = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    cursor.execute("""
        SELECT sd.ProductID, sd.ItemDescriptions, sd.Quantity, sd.UnitPrice,
               sd.Discount, sd.TaxID, sd.HatcheryID, p.ProductName,
               (sd.Quantity * sd.UnitPrice - sd.Discount) AS Subtotal
        FROM SalesDetails sd
        JOIN Products p ON sd.ProductID = p.ProductID
        WHERE sd.SalesID=?
    """, (sale_id,))
    products = [dict(zip([c[0] for c in cursor.description], r)) for r in cursor.fetchall()]

    conn.close()

    return render_template(
        'add_sales.html',
        sale=sale,
        products=products,
        all_products=all_products,
        customer=customer,
        customers=customers,
        cities=cities,
        vicinities=vicinities,
        salesmen=salesmen,
        accounts=accounts,
        farms=farms,
        taxes=taxes,
        tax_types=tax_types,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        statuses=statuses,
        account_types=account_types,
        partner_types=partner_types,
        egg_grades=egg_grades,
        hatcheries=hatcheries,
        view_mode=False,
        edit_mode=True
    )




@sales_bp.route('/view_sale/<int:sale_id>', methods=['GET'])
@login_required
def view_sale(sale_id):
    conn   = get_db_connection()
    cursor = conn.cursor()

    # Hatcheries dropdown
    cursor.execute("SELECT HatcheryID, HatchNo FROM Hatchery ORDER BY HatchNo")
    hatcheries = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    try:
        # ── 1) SALE HEADER ─────────────────────────────────────────────
        cursor.execute("""
            SELECT  s.SalesID,
                    s.SalesStatusID,
                    s.InvoiceNo, s.InvoiceDate,
                    s.DeliveryChallanNo, s.DeliveryChallanDate,
                    s.TransportationService,
                    s.DriverName,
                    s.VehicalNo,
                    sts.ParameterName  AS Status,
                    mop.ParameterName  AS ModeOfPayment,
                    s.PartnerID,
                    s.VicinityID       AS FarmID,
                    s.TaxAmount,
                    s.PaidAmount, s.BalanceAmount,
                    s.ChequeNo, s.BankName,
                    s.Notes,
                    e.EmployeeName AS SalesmanName
            FROM    Sales s
            LEFT JOIN Parameter sts ON sts.ParameterID = s.SalesStatusID
            LEFT JOIN Parameter mop ON mop.ParameterID = s.ModeOfPaymentID
            LEFT JOIN Employees e   ON s.EmployeeID = e.EmployeeID
            WHERE   s.SalesID = ?
        """, (sale_id,))
        row = cursor.fetchone()

        if not row:
            flash("Sale not found.", "warning")
            return redirect(request.referrer or url_for('home'))

        sale = dict(zip([c[0] for c in cursor.description], row))

        paid    = Decimal(sale.get('PaidAmount') or 0)
        balance = Decimal(sale.get('BalanceAmount') or 0)
        tax     = Decimal(sale.get('TaxAmount') or 0)

        sale['PaidAmount']         = paid
        sale['BalanceAmount']      = balance
        sale['TaxAmount']          = tax
        sale['TotalInvoiceAmount'] = paid + balance

        # ── 2) CUSTOMER ────────────────────────────────────────────────
        customer = {}
        if sale.get('PartnerID'):
            cursor.execute("""
                SELECT  p.PartnerID, p.PartnerName,
                        p.ShippingAddress, p.City, p.Country, p.ContactNo
                FROM    Partners p
                JOIN    Parameter par ON p.PartnerTypeID = par.ParameterID
                WHERE   par.ParameterCategory = 'Partner Type'
                  AND   par.ParameterName     = 'Customer'
                  AND   p.PartnerID           = ?
            """, (sale['PartnerID'],))
            crow = cursor.fetchone()
            if crow:
                customer = dict(zip([c[0] for c in cursor.description], crow))

        # ── 3) FARM ───────────────────────────────────────────────────
        farm = {}
        if sale.get('FarmID'):
            cursor.execute("""
                SELECT VicinityID AS FarmID,
                       VicinityName AS FarmName
                FROM   Vicinity
                WHERE  VicinityID = ?
            """, (sale['FarmID'],))
            frow = cursor.fetchone()
            if frow:
                farm = dict(zip([c[0] for c in cursor.description], frow))

        # ── 4) LINE ITEMS ─────────────────────────────────────────────
        
        cursor.execute("""
            SELECT  sd.ProductID,
                    sd.ItemDescriptions,
                    sd.Quantity,
                    sd.UnitPrice,
                    sd.Discount,
                    sd.TaxID,
                    sd.HatcheryID,
                    p.ProductName,
                    ISNULL(t.TaxRate,0) AS TaxRate,
                    h.HatchNo
            FROM    SalesDetails sd
            JOIN    Products p ON p.ProductID = sd.ProductID
            LEFT JOIN Taxes t  ON t.TaxID = sd.TaxID
            LEFT JOIN Hatchery h ON h.HatcheryID = sd.HatcheryID
            WHERE   sd.SalesID = ?
        """, (sale_id,))
        cols = [c[0] for c in cursor.description]


        products = []
        for r in cursor.fetchall():
            itm = dict(zip(cols, r))
            quantity   = itm.get('Quantity') or 0
            unit_price = itm.get('UnitPrice') or 0
            discount   = itm.get('Discount') or 0

            base     = max(quantity * unit_price - discount, 0)
            tax_amt  = base * (itm.get('TaxRate') or 0) / 100
            subtotal = base + tax_amt

            products.append({
                'ProductID'        : itm['ProductID'],
                'ProductName'      : itm['ProductName'],
                'ItemDescriptions' : itm['ItemDescriptions'],
                'Quantity'         : quantity,
                'UnitPrice'        : unit_price,
                'Discount'         : discount,
                'SalesTax'         : round(float(itm.get('TaxRate') or 0), 2),
                'TaxAmount'        : round(float(tax_amt), 2),
                'Subtotal'         : round(float(subtotal), 2),
                'HatchNo'          : itm.get('HatchNo')  # ✅ Add this
            })

        # ── 5) ATTACHMENTS (ReferenceType='S') ─────────────────────────
        cursor.execute("""
            SELECT AttachmentID, FileName, MimeType, FilePath, SortOrder, CreatedAt
            FROM Attachment
            WHERE ReferenceType = 'S' AND ReferenceID = ?
            ORDER BY ISNULL(SortOrder, 999999), AttachmentID
        """, (sale_id,))
        att_cols = [c[0] for c in cursor.description]

        attachments = []
        for r in cursor.fetchall():
            a = dict(zip(att_cols, r))

            # If MimeType is missing, guess from filename
            mt = a.get('MimeType') or None
            if not mt and a.get('FileName'):
                guessed, _ = mimetypes.guess_type(a['FileName'])
                mt = guessed or 'application/octet-stream'

            a['MimeType'] = mt
            a['inline_url']   = url_for('attachment_inline', attachment_id=a['AttachmentID'])
            a['download_url'] = url_for('attachment_download', attachment_id=a['AttachmentID'])
            attachments.append(a)

        # ── 6) SUPPORT LISTS ──────────────────────────────────────────
        def q(sql):
            cursor.execute(sql)
            return [dict(zip([c[0] for c in cursor.description], r))
                    for r in cursor.fetchall()]

        taxes        = q("SELECT TaxID,[Description] AS TaxDescription,TaxRate FROM Taxes")
        customers_dd = q("""
            SELECT p.PartnerID, p.PartnerName
            FROM Partners p
            JOIN Parameter par ON p.PartnerTypeID = par.ParameterID
            WHERE par.ParameterCategory='Partner Type'
              AND par.ParameterName='Customer'
        """)
        farms_dd     = [{'FarmID': fid, 'FarmName': fname} for fid, fname in load_farms()]
        all_products = q("SELECT ProductID, ProductName, [Description] FROM Products")
        accounts     = q("""
            SELECT coa.AccountID, coa.AccountName,
                   par.ParameterName AS AccountType
            FROM ChartOfAccounts coa
            JOIN Parameter par ON coa.AccountTypeID = par.ParameterID
            WHERE par.ParameterCategory = 'Account Type'
        """)

        selected_salesman_name = sale.get('SalesmanName') or ''

        return render_template(
            'add_sales.html',
            sale=sale,
            customer=customer,
            hatcheries=hatcheries,
            farm=farm,
            products=products,
            customers=customers_dd,
            farms=farms_dd,
            all_products=all_products,
            taxes=taxes,
            accounts=accounts,
            selected_salesman_name=selected_salesman_name,
            attachments=attachments,     # ✅ IMPORTANT
            view_mode=True
        )

    except Exception as exc:
        flash(f"Database error: {exc}", "danger")
        return redirect(request.referrer or url_for('home'))

    finally:
        conn.close()


@sales_bp.route('/add_sale/api/add_farm', methods=['POST'])
@login_required
@role_required(['admin','management'])
def add_farm_modal():
    data = request.get_json()
    name    = data.get('farm_name', '').strip()
    city    = data.get('farm_city', '').strip()
    manager = data.get('manager_name', '').strip() or None
    contact = data.get('contact_number', '').strip() or None

    if not name or not city:
        return jsonify(error="Name and City are required"), 400

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # 1) find or create City parameter
        cursor.execute("""
          SELECT ParameterID 
            FROM Parameter 
           WHERE ParameterCategory='City' 
             AND ParameterName = ?
        """, (city,))
        row = cursor.fetchone()
        if row:
            city_id = row[0]
        else:
            cursor.execute("""
              INSERT INTO Parameter(ParameterName,ParameterCategory,Description)
              VALUES (?,?,?)
            """, (city, 'City', city))
            city_id = cursor.lastrowid or cursor.fetchone()[0]

        # 2) farm-type id
        cursor.execute("""
          SELECT ParameterID
            FROM Parameter
           WHERE ParameterCategory='Vicinity Type'
             AND ParameterName='Farm House'
        """)
        farm_type_id = cursor.fetchone()[0]

        # 3) insert Vicinity
        cursor.execute("""
          INSERT INTO Vicinity
            (VicinityName, VicinityTypeID, CityID, ContactPersonName, ContactNumber)
          VALUES (?, ?, ?, ?, ?)
        """, (name, farm_type_id, city_id, manager, contact))

        new_id = cursor.lastrowid or cursor.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify(error=str(e)), 500
    finally:
        conn.close()

    return jsonify(FarmID=new_id, FarmName=name)


@sales_bp.route('/sales_invoices')
@login_required
def sales_invoices():
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        # ─── Pagination ───────────────────────────────────────────────
        page = request.args.get('page', default=1, type=int)
        per_page = 20
        offset = (page - 1) * per_page

        # ─── Filters ─────────────────────────────────────────────────
        date_from   = request.args.get('dateFrom')
        date_to     = request.args.get('dateTo')
        customer_id = request.args.get('customer_id')
        status_id   = request.args.get('status_id')
        dc_no = request.args.get('dc_no')

        filters = []
        params = []

        if date_from:
            filters.append("s.DeliveryChallanDate >= ?")
            params.append(date_from)

        if date_to:
            filters.append("s.DeliveryChallanDate <= ?")
            params.append(date_to)

        if customer_id:
            filters.append("s.PartnerID = ?")
            params.append(customer_id)

        if status_id:
            filters.append("s.SalesStatusID = ?")
            params.append(status_id)

        if dc_no:
            filters.append("s.DeliveryChallanNo LIKE ?")
            params.append(f"%{dc_no}%")

        where_clause = "WHERE " + " AND ".join(filters) if filters else ""

        # ─── Total count ──────────────────────────────────────────────
        cursor.execute(
            f"SELECT COUNT(*) FROM Sales s {where_clause}",
            params
        )
        total_records = cursor.fetchone()[0]
        total_pages = (total_records + per_page - 1) // per_page

        # ─── Fetch invoices ───────────────────────────────────────────
        cursor.execute(f"""
            SELECT
            s.SalesID,
            s.InvoiceNo,
            s.DeliveryChallanDate AS InvoiceDate,
            s.DeliveryChallanNo,
            c.PartnerName AS Customer,
            STUFF(
                (
                    SELECT ', ' + pr.ProductName
                    FROM SalesDetails sd
                    JOIN Products pr ON pr.ProductID = sd.ProductID
                    WHERE sd.SalesID = s.SalesID
                    FOR XML PATH(''), TYPE
                ).value('.', 'varchar(max)'),
            1, 2, '') AS ProductNames,
            (ISNULL(s.PaidAmount,0) + ISNULL(s.BalanceAmount,0)) AS Total,
            ISNULL(s.BalanceAmount, 0) AS BalanceAmount,
            st.ParameterName AS Status
        FROM Sales s
        JOIN Partners c ON c.PartnerID = s.PartnerID
        JOIN Parameter st ON st.ParameterID = s.SalesStatusID
        {where_clause}
        ORDER BY s.SalesID DESC
        OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, params + [offset, per_page])

        cols = [d[0] for d in cursor.description]
        invoices = [dict(zip(cols, row)) for row in cursor.fetchall()]

        # ─── Customers dropdown (UPDATED: Filtered by PartnerTypeID 14) ───
        cursor.execute("""
            SELECT PartnerID, PartnerName
            FROM Partners
            WHERE PartnerTypeID = 14
            ORDER BY PartnerName
        """)
        customers = cursor.fetchall()

        # ─── DC Numbers for filter ────────────────────────────────────
        cursor.execute("""
            SELECT DISTINCT DeliveryChallanNo
            FROM Sales
            WHERE DeliveryChallanNo IS NOT NULL
            AND LTRIM(RTRIM(DeliveryChallanNo)) <> ''
            ORDER BY DeliveryChallanNo
        """)
        dc_nos = [row[0] for row in cursor.fetchall()]

        # ─── Status filter dropdown (UI mapping) ──────────────────────
        cursor.execute("""
            SELECT ParameterID, ParameterName
            FROM Parameter
            WHERE ParameterID IN (9100, 9101, 1008)
            ORDER BY ParameterName
        """)
        raw_statuses = cursor.fetchall()

        statuses = []
        for s in raw_statuses:
            statuses.append({
                "ParameterID": s.ParameterID,
                "ParameterName": "Hold" if s.ParameterName == "Not Approved" else s.ParameterName
            })

    except Exception as e:
        flash(f"Database error: {e}", "error")
        invoices = []
        total_pages = 1
        page = 1
        total_records = 0
        customers = []
        statuses = []
        dc_nos = []

    finally:
        conn.close()

    # ─── Pagination info ─────────────────────────────────────────────
    start_index = offset + 1 if total_records > 0 else 0
    end_index = min(offset + per_page, total_records)

    return render_template(
        'sales_invoices.html',
        invoices=invoices,
        page=page,
        total_pages=total_pages,
        start_index=start_index,
        end_index=end_index,
        total_records=total_records,
        dateFrom=date_from,
        dateTo=date_to,
        customer_id=customer_id,
        status_id=status_id,
        dc_no=dc_no,
        dc_nos=dc_nos,
        customers=customers,
        statuses=statuses
    )


