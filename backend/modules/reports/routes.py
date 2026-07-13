"""
modules/reports/routes.py
Reports blueprint containing all reporting routes.
"""
import pyodbc
import os
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from extensions import get_db_connection, login_required, role_required, paginate_query, format_currency
from datetime import datetime, timedelta, date
from decimal import Decimal
import calendar
import math
from itertools import zip_longest
from collections import OrderedDict
reports_bp = Blueprint('reports', __name__)

@reports_bp.route('/reports')
@login_required
def reports():
    return render_template('reports.html')


@reports_bp.route('/reports/sale_invoices_by_date', methods=['GET', 'POST'])
@login_required
def sale_invoices_by_date():

    conn = get_db_connection()

    if not conn:
        flash('Database connection failed.', 'error')
        return render_template(
            'reports/sale_invoices_by_date.html',
            customers=[],
            delivery_challans=[],
            selected_filters={},
            totals={}
        )

    cursor = conn.cursor()

    # ---------------------------------------------------
    # Customers Dropdown
    # ---------------------------------------------------
    cursor.execute("""
        SELECT PartnerID, PartnerName
        FROM Partners
        WHERE PartnerTypeID = (
            SELECT ParameterID
            FROM Parameter
            WHERE ParameterCategory='Partner Type'
              AND ParameterName='Customer'
        )
    """)
    customers = cursor.fetchall()

    # ---------------------------------------------------
    # Delivery Challan Dropdown
    # ---------------------------------------------------
    cursor.execute("""
        SELECT DISTINCT DeliveryChallanNo
        FROM Sales
        WHERE DeliveryChallanNo IS NOT NULL
          AND DeliveryChallanNo <> ''
        ORDER BY DeliveryChallanNo DESC
    """)
    delivery_challans = cursor.fetchall()

    # ---------------------------------------------------
    # Default Values
    # ---------------------------------------------------
    default_filters = {
        'transactionType': 'All',
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'customers': 'All',
        'customer_name': 'All',
        'deliveryChallanNo': 'All',
        'dateRange': 'allDates',
        'invoiceFrom': '',
        'invoiceTo': ''
    }
    default_totals = {'Qty': 0.00, 'Amount': 0.00, 'GSTAmount': 0.00}

    filters = request.form if request.method == 'POST' else request.args

    # ---------------------------------------------------
    # Filters Extraction
    # ---------------------------------------------------
    customer_id = filters.get('customers', '').strip()
    delivery_challan_no = filters.get('deliveryChallanNo', '').strip()
    date_range = filters.get('dateRange', '').strip()
    date_from_str = filters.get('dateFrom', '').strip()
    date_to_str = filters.get('dateTo', '').strip()
    invoice_from = filters.get('invoiceFrom', '').strip()
    invoice_to = filters.get('invoiceTo', '').strip()

    # ---------------------------------------------------
    # Main Query
    # ---------------------------------------------------
    # ---------------------------------------------------
    # Main Query
    # ---------------------------------------------------
    query = """
        SELECT
            s.InvoiceNo AS [Inv. No.],
            s.DeliveryChallanNo AS [DC No.],
            FORMAT(s.DeliveryChallanDate, 'dd-MMM-yyyy') AS Date,
            p.PartnerName AS Customer,
            prod.ProductName AS Products,
            ISNULL(sd.Quantity, 0) AS Qty,
            ISNULL(sd.UnitPrice, 0) AS Rate,
            
            -- Calculate GST based on (Qty * Rate)
            ((ISNULL(sd.Quantity, 0) * ISNULL(sd.UnitPrice, 0)) * (ISNULL(t.TaxRate, 0) / 100.0)) AS GSTAmount,
            
            -- Amount is now (Qty * Rate) + GSTAmount
            ((ISNULL(sd.Quantity, 0) * ISNULL(sd.UnitPrice, 0)) + 
             ((ISNULL(sd.Quantity, 0) * ISNULL(sd.UnitPrice, 0)) * (ISNULL(t.TaxRate, 0) / 100.0))) AS Amount
             
        FROM Sales s
        JOIN Partners p ON s.PartnerID = p.PartnerID
        LEFT JOIN SalesDetails sd ON s.SalesID = sd.SalesID
        LEFT JOIN Products prod ON sd.ProductID = prod.ProductID
        LEFT JOIN Taxes t ON sd.TaxID = t.TaxID
        WHERE 1=1
        AND ISNULL(s.SalesStatusID, 0) <> 9101  -- ✅ NEW: Exclude status 9101
    """

    params = []

    # Filter Applications
    if customer_id and customer_id != 'All':
        query += " AND s.PartnerID = ?"
        params.append(customer_id)

    if delivery_challan_no and delivery_challan_no != 'All':
        query += " AND s.DeliveryChallanNo = ?"
        params.append(delivery_challan_no)

    today = date.today()
    def parse_date_safe(date_str):
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    df = parse_date_safe(date_from_str)
    dt = parse_date_safe(date_to_str)

    if date_range not in (None, '', 'na', 'allDates'):
        if date_range == 'today':
            query += " AND CAST(s.DeliveryChallanDate AS DATE) = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([year_start, today])
        elif date_range == 'lastMonth':
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            last_day_last_month = (today.replace(day=1) - timedelta(days=1))
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([first_day_last_month, last_day_last_month])
        elif date_range == 'lastMonthToDate':
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([first_day_last_month, today])
    elif df or dt:
        if df and dt:
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND CAST(s.DeliveryChallanDate AS DATE) >= ?"
            params.append(df)
        elif dt:
            query += " AND CAST(s.DeliveryChallanDate AS DATE) <= ?"
            params.append(dt)

    if invoice_from and invoice_to:
        query += " AND s.InvoiceNo BETWEEN ? AND ?"
        params.extend([invoice_from, invoice_to])

    # Ordering
    query += """
        ORDER BY
            s.DeliveryChallanDate DESC,
            sd.SalesDetailID DESC
    """

    # ---------------------------------------------------
    # Show / Print Report Logic
    # ---------------------------------------------------
    is_print = request.args.get('print', 'false').lower() == 'true'
    show_report = request.method == 'POST' or is_print or any([
        request.args.get('page'), request.args.get('dateFrom'),
        request.args.get('dateTo'), request.args.get('customers'),
        request.args.get('deliveryChallanNo'), request.args.get('transactionType'),
        request.args.get('invoiceFrom'), request.args.get('invoiceTo'),
        request.args.get('dateRange')
    ])

    if show_report:
        try:
            page = int(request.args.get('page', 1))

            if is_print:
                # PRINT MODE: Fetch all rows, bypass pagination
                cursor.execute(query, params)
                columns = [column[0] for column in cursor.description]
                raw_rows = cursor.fetchall()
                report_data = [dict(zip(columns, row)) for row in raw_rows]
                
                pagination_result = {
                    'total_pages': 1,
                    'total_records': len(report_data),
                    'start_index': 1 if report_data else 0,
                    'end_index': len(report_data)
                }
            else:
                # NORMAL MODE: Use Pagination (50 per page)
                count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
                pagination_result = paginate_query(
                    cursor, query, count_query, params, page, per_page=50
                )
                report_data = pagination_result['results']

            # GRAND TOTAL CALCULATION (Accurate across all pages)
            total_query = f"""
                SELECT 
                    ISNULL(SUM(Qty), 0), 
                    ISNULL(SUM(Amount), 0),
                    ISNULL(SUM(GSTAmount), 0)
                FROM (
                    {query.rsplit('ORDER BY', 1)[0]}
                ) AS GrandTotalsSubquery
            """
            cursor.execute(total_query, params)
            grand_totals = cursor.fetchone()

            totals = {
                'Qty': float(grand_totals[0] if grand_totals else 0),
                'Amount': float(grand_totals[1] if grand_totals else 0),
                'GSTAmount': float(grand_totals[2] if grand_totals else 0)
            }

            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All')

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'customers': customer_id or 'All',
                'customer_name': customer_name,
                'deliveryChallanNo': delivery_challan_no or 'All',
                'dateRange': date_range or 'allDates',
                'invoiceFrom': invoice_from or '',
                'invoiceTo': invoice_to or ''
            }

            conn.close()

            return render_template(
                'reports/sale_invoices_by_date.html',
                customers=customers,
                delivery_challans=delivery_challans,
                report_data=report_data,
                totals=totals,
                selected_filters=selected_filters,
                show_report=True,
                page=page,
                total_pages=pagination_result['total_pages'],
                total_records=pagination_result['total_records'],
                start_index=pagination_result['start_index'],
                end_index=pagination_result['end_index']
            )

        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    # ---------------------------------------------------
    # Default Render
    # ---------------------------------------------------
    return render_template(
        'reports/sale_invoices_by_date.html',
        customers=customers,
        delivery_challans=delivery_challans,
        report_data=[],
        totals=default_totals,
        selected_filters=default_filters,
        show_report=False,
        page=1, total_pages=1, total_records=0, start_index=0, end_index=0
    )


@reports_bp.route('/reports/sale-invoices-by-customer', methods=['GET', 'POST'])
@login_required
def sale_invoices_by_customer():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT PartnerID, PartnerName FROM Partners "
                   "WHERE PartnerTypeID = (SELECT ParameterID FROM Parameter "
                   "WHERE ParameterCategory='Partner Type' AND ParameterName='Customer')")
    customers = cursor.fetchall()

    default_filters = {'dateFrom': 'N/A', 'dateTo': 'N/A', 'customers': 'All'}
    default_totals = {'SubTotal': 0, 'GST': 0, 'Total': 0, 'Balance': 0}

    filters = request.args  # always GET now

    cust_id = filters.get('customers', '').strip()
    date_rng = filters.get('dateRange', '').strip()
    date_from = filters.get('dateFrom', '').strip()
    date_to = filters.get('dateTo', '').strip()
    page = int(filters.get('page', 1))


   ## Only declare the query once
    query = """
        SELECT
            s.SalesID,
            s.InvoiceNo AS [Invoice No.],
            s.DeliveryChallanDate AS [Sale Date],
            s.DeliveryChallanNo AS [D.C.No.],
            p.PartnerName AS Party,
            s.Notes AS Remarks
        FROM Sales s
        JOIN Partners p ON s.PartnerID = p.PartnerID
        WHERE 1=1
        AND ISNULL(s.SalesStatusID, 0) <> 9101  -- ✅ NEW: Exclude status 9101
    """

    params = []

    if cust_id and cust_id != 'All':
        query += " AND s.PartnerID = ?"
        params.append(cust_id)

    today = date.today()

    try:
        if date_rng and date_rng not in ['allDates', 'na', '']:

            if date_rng == 'today':
                query += " AND CAST(s.DeliveryChallanDate AS DATE) = ?"
                params.append(today)

            elif date_rng in ['thisWeek', 'weekToDate']:
                start = today - timedelta(days=today.weekday())  # Monday
                query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
                params.extend([start, today])

            elif date_rng in ['thisMonth', 'monthToDate']:
                start = today.replace(day=1)
                query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
                params.extend([start, today])

            elif date_rng in ['thisYear', 'yearToDate']:
                start = today.replace(month=1, day=1)
                query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
                params.extend([start, today])

        elif date_from and date_to:
            df = datetime.strptime(date_from, '%Y-%m-%d').date()
            dt = datetime.strptime(date_to, '%Y-%m-%d').date()

            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])

    except ValueError:
        flash("Invalid date format. Use YYYY-MM-DD.", "error")

    query += " ORDER BY s.DeliveryChallanDate DESC, s.InvoiceNo DESC"

    show_report = request.method == 'POST' or any([
        request.args.get('page'),
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('customers'),
        request.args.get('dateRange'),
    ])

    if show_report:
        try:
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)

            report_data = pagination_result['results']

            # Fetch SalesDetails for the paginated master records
            if report_data:
                sales_ids = [str(r['SalesID']) for r in report_data]
                
                if sales_ids:
                    placeholders = ','.join('?' for _ in sales_ids)
                    # Added JOIN with Products table to get ProductName
                    detail_query = f"""
                        SELECT 
                            sd.SalesID, 
                            pr.ProductName AS ItemDescriptions, 
                            sd.Quantity, 
                            sd.UnitPrice, 
                            (sd.Quantity * sd.UnitPrice) AS Amount
                        FROM SalesDetails sd
                        LEFT JOIN Products pr ON sd.ProductID = pr.ProductID
                        WHERE sd.SalesID IN ({placeholders})
                    """
                    cursor.execute(detail_query, sales_ids)
                    
                    columns = [column[0] for column in cursor.description]
                    details_flat = [dict(zip(columns, row)) for row in cursor.fetchall()]
                    
                    details_by_sale = {}
                    for d in details_flat:
                        sid = d['SalesID']
                        if sid not in details_by_sale:
                            details_by_sale[sid] = []
                        details_by_sale[sid].append(d)
                        
                    for row in report_data:
                        row['Details'] = details_by_sale.get(row['SalesID'], [])
                        row['TotalQty'] = sum(d['Quantity'] for d in row['Details'])
                        row['TotalAmount'] = sum(d['Amount'] for d in row['Details'])

            # FIX: Removed the old totals calculation because those keys no longer exist.
            # Grand totals are no longer required in the new HTML layout anyway.
            totals = {}

            cust_name = next((c[1] for c in customers if str(c[0]) == cust_id), 'All')

            selected_filters = {
                'dateFrom': date_from or '',
                'dateTo': date_to or '',
                'customers': cust_id or 'All',
                'customer_name': cust_name,
                'dateRange': date_rng or ''
            }

            conn.close()
            # FIX: Ensure we return immediately so we don't hit the bottom block
            return render_template('reports/sale_invoices_by_customer.html',
                                   customers=customers,
                                   report_data=report_data,
                                   totals=totals,
                                   selected_filters=selected_filters,
                                   show_report=True,
                                   page=page,
                                   total_pages=pagination_result['total_pages'],
                                   total_records=pagination_result['total_records'],
                                   start_index=pagination_result['start_index'],
                                   end_index=pagination_result['end_index'])
                                   
        except Exception as e:
            flash(f"Database error: {e}", "error")
            # FIX: Removed conn.close() from here to prevent the "closed connection" crash
            # It will now safely fall through to the final return statement.

    # This handles the initial GET request (show_report = False) OR if the try/except block fails
    conn.close()
    return render_template('reports/sale_invoices_by_customer.html',
                           customers=customers,
                           totals=default_totals,
                           selected_filters=default_filters,
                           show_report=False,
                           page=1,
                           total_pages=1,
                           total_records=0,
                           start_index=0,
                           end_index=0)


@reports_bp.route('/reports/sale-invoices-detail-date', methods=['GET', 'POST'])
@login_required
def sale_invoices_detail_date():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get customer list
    cursor.execute("""
        SELECT PartnerID, PartnerName FROM Partners
        WHERE PartnerTypeID = (SELECT ParameterID FROM Parameter 
        WHERE ParameterCategory='Partner Type' AND ParameterName='Customer')
    """)
    customers = cursor.fetchall()

    default_filters = {
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'customers': 'All',
        'dateRange': 'allDates'
    }
    totals = {'SubTotal': 0, 'GST': 0, 'Total': 0, 'Balance': 0}

    # Get filters (POST from form or GET for pagination)
    filters = request.form if request.method == 'POST' else request.args
    cid = filters.get('customers', '').strip()
    drg = filters.get('dateRange', '').strip()
    dfrom = filters.get('dateFrom', '').strip()
    dto   = filters.get('dateTo', '').strip()

    query = """
        SELECT 
            s.SalesID,
            s.InvoiceDate AS Date,
            c.AccountID AS [A/C No.],
            p.PartnerName AS Customer,
            s.SalesID AS [Doc No.],
            s.InvoiceNo AS [Inv. No.],
            ISNULL(s.PaidAmount,0) AS SubTotal,
            ISNULL(s.TaxAmount,0) AS GST,
            (ISNULL(s.PaidAmount,0)+ISNULL(s.TaxAmount,0)) AS Total,
            DATEADD(day,30,s.InvoiceDate) AS DueDate,
            s.BalanceAmount AS Balance
        FROM Sales s
        JOIN Partners p ON s.PartnerID = p.PartnerID
        LEFT JOIN ChartOfAccounts c ON s.AccountID = c.AccountID
        WHERE 1=1
    """
    params = []

    # customer filter
    if cid and cid != 'All':
        query += " AND s.PartnerID = ?"
        params.append(cid)

    today = date.today()

    # predefined date ranges
    if drg and drg not in ('allDates', 'na'):
        if drg == 'today':
            query += " AND s.InvoiceDate = ?"
            params.append(today)
        elif drg == 'thisWeek':
            ws = today - timedelta(days=today.weekday())
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([ws, today])
        elif drg == 'weekToDate':
            # Monday up to today
            start = today - timedelta(days=today.weekday())
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([start, today])
        
        elif drg == 'thisMonth':
            start = today.replace(day=1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([start, today])
        
        elif drg == 'monthToDate':
            # first day of this month → today
            start = today.replace(day=1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([start, today])
        elif drg == 'thisYear':
            start = date(today.year, 1, 1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([start, today])
        elif drg == 'yearToDate':
            start = date(today.year, 1, 1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([start, today])
        # add other ranges as needed

    
    if dfrom and dto:
        try:
            from_date = datetime.strptime(dfrom, "%Y-%m-%d").date()
            to_date = datetime.strptime(dto, "%Y-%m-%d").date()
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([from_date, to_date])
        except ValueError:
            flash('Invalid date format. Use YYYY-MM-DD.', 'error')
            return redirect(request.url)

    query += " ORDER BY s.InvoiceDate DESC"

    # show report if filters or page param
    show_report = request.method == 'POST' or any([
        request.args.get('page'),
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('customers'),
        request.args.get('dateRange'),
    ])

    if show_report:
        try:
            page = int(request.args.get('page', 1))
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)

            data = pagination_result['results']
            totals = {
                'SubTotal': sum(r['SubTotal'] for r in data),
                'GST':      sum(r['GST']      for r in data),
                'Total':    sum(r['Total']    for r in data),
                'Balance':  sum(r['Balance']  for r in data),
            }

            cname = next((c[1] for c in customers if str(c[0]) == cid), 'All')
            filters = {
                'dateFrom': dfrom or 'N/A',
                'dateTo': dto or 'N/A',
                'customers': cname,            # display name
                'customers_raw': cid,          # raw PartnerID
                'dateRange': drg or 'allDates'
            }

            conn.close()
            return render_template('reports/sale_invoices_detail_date.html',
                                   customers=customers,
                                   report_data=data,
                                   totals=totals,
                                   selected_filters=filters,
                                   show_report=True,
                                   page=page,
                                   total_pages=pagination_result['total_pages'],
                                   total_records=pagination_result['total_records'],
                                   start_index=pagination_result['start_index'],
                                   end_index=pagination_result['end_index'])
        except Exception as e:
            flash(f"DB error: {e}", "error")
            conn.close()

    conn.close()
    return render_template('reports/sale_invoices_detail_date.html',
                           customers=customers,
                           selected_filters=default_filters,
                           report_data=[],
                           totals=totals,
                           show_report=False,
                           page=1,
                           total_pages=1,
                           total_records=0,
                           start_index=0,
                           end_index=0)


@reports_bp.route('/reports/sale-invoices-detail-customer', methods=['GET', 'POST'])
@login_required
def sale_invoices_detail_customer():
    if request.method == 'POST':
        # Extract form data
        transaction_type = request.form.get('transactionType')
        customer = request.form.get('customers')
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # You can add database queries here to fetch the relevant data
        # Example: sales_data = fetch_sales_data_by_customer(transaction_type, customer, date_from, date_to)

        return render_template('reports/sale_invoices_detail_customer.html', 
                               transaction_type=transaction_type, 
                               customer=customer, 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/sale_invoices_detail_customer.html')


@reports_bp.route('/reports/sale_summary_by_date', methods=['GET', 'POST'])
@login_required
def sale_summary_by_date():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/sale_summary_by_date.html',
                               customers=[], selected_filters={}, totals={}, show_report=False)

    cursor = conn.cursor()

    # Fetch customers for dropdown
    cursor.execute("""
        SELECT PartnerID, PartnerName FROM Partners 
        WHERE PartnerTypeID = (
            SELECT ParameterID FROM Parameter 
            WHERE ParameterCategory='Partner Type' AND ParameterName='Customer'
        )
    """)
    customers = cursor.fetchall()

    filters = request.form if request.method == 'POST' else request.args

    customer_id    = filters.get('customers', '').strip()
    date_range     = filters.get('dateRange', '').strip()
    date_from_str  = filters.get('dateFrom', '').strip()
    date_to_str    = filters.get('dateTo', '').strip()
    page           = int(request.args.get('page', 1))

    # --- UPDATED QUERY FOR DATE FORMATTING ---
    query = """
        SELECT 
            UPPER(FORMAT(CAST(s.InvoiceDate AS DATE), 'dd-MMM-yyyy')) AS Date,
            SUM(ISNULL(s.PaidAmount, 0)) AS Net,
            SUM(ISNULL(s.TaxAmount, 0)) AS GST,
            SUM(ISNULL(s.PaidAmount, 0) + ISNULL(s.TaxAmount, 0)) AS Total
        FROM Sales s
        JOIN Partners p ON s.PartnerID = p.PartnerID
        WHERE 1=1
    """
    params = []

    # Date filters
    today = date.today()
    if date_range and date_range != 'allDates':
        if date_range == 'today':
            query += " AND CAST(s.InvoiceDate AS DATE) = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif date_from_str or date_to_str:
        try:
            # Note: Input dates usually come as YYYY-MM-DD from HTML date pickers
            df = datetime.strptime(date_from_str, '%Y-%m-%d').date() if date_from_str else None
            dt = datetime.strptime(date_to_str, '%Y-%m-%d').date() if date_to_str else None
            if df and dt:
                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([df, dt])
            elif df:
                query += " AND s.InvoiceDate >= ?"
                params.append(df)
            elif dt:
                query += " AND s.InvoiceDate <= ?"
                params.append(dt)
        except ValueError:
            flash("Invalid date format. Use YYYY-MM-DD.", "error")

    # Customer filter
    if customer_id.isdigit():
        query += " AND s.PartnerID = ?"
        params.append(int(customer_id))

    # We group by the raw date to keep data accurate, but sort by it chronologically
    query += " GROUP BY CAST(s.InvoiceDate AS DATE) ORDER BY CAST(s.InvoiceDate AS DATE) DESC"

    show_report = request.method == 'POST' or bool(filters)

    if show_report:
        try:
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)

            report_data = pagination_result['results']
            totals = {
                'netTotal': sum(r['Net'] for r in report_data),
                'gstTotal': sum(r['GST'] for r in report_data),
                'grandTotal': sum(r['Total'] for r in report_data)
            }

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'customers': customer_id or 'All'
            }

            conn.close()
            return render_template('reports/sale_summary_by_date.html',
                                   customers=customers,
                                   report_data=report_data,
                                   totals=totals,
                                   selected_filters=selected_filters,
                                   show_report=True,
                                   page=page,
                                   total_pages=pagination_result['total_pages'],
                                   total_records=pagination_result['total_records'],
                                   start_index=pagination_result['start_index'],
                                   end_index=pagination_result['end_index'])

        except Exception as e:
            flash(f"Database error: {e}", "error")
            if conn: conn.close()

    # Default (no report)
    return render_template('reports/sale_summary_by_date.html',
                           customers=customers,
                           report_data=[],
                           totals={'netTotal': 0, 'gstTotal': 0, 'grandTotal': 0},
                           selected_filters={},
                           show_report=False,
                           page=1,
                           total_pages=1,
                           total_records=0,
                           start_index=0,
                           end_index=0)


@reports_bp.route('/reports/sales_man_sales', methods=['GET', 'POST'])
@login_required
def sales_man_sales():
    conn = get_db_connection()

    if not conn:
        flash('Database connection failed.', 'error')
        return render_template(
            'reports/sales_man_sales.html',
            salesmen=[],
            selected_filters={},
            totals={}
        )

    cursor = conn.cursor()

    # ---------------------------------------------------
    # Sales Men (Employees) Dropdown
    # ---------------------------------------------------
    cursor.execute("""
        SELECT EmployeeID, EmployeeName 
        FROM Employees
        WHERE Position IS NOT NULL 
          AND Position <> ''
        ORDER BY EmployeeName ASC
    """)
    salesmen = cursor.fetchall()

    # ---------------------------------------------------
    # Default Values
    # ---------------------------------------------------
    default_filters = {
        'salesman': 'All',
        'salesman_name': 'All',
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'dateRange': 'allDates',
        'invoiceFrom': '',
        'invoiceTo': ''
    }
    default_totals = {'Qty': 0.00, 'Amount': 0.00, 'GSTAmount': 0.00}

    filters = request.form if request.method == 'POST' else request.args

    # ---------------------------------------------------
    # Filters Extraction
    # ---------------------------------------------------
    salesman_id = filters.get('salesman', '').strip()
    date_range = filters.get('dateRange', '').strip()
    date_from_str = filters.get('dateFrom', '').strip()
    date_to_str = filters.get('dateTo', '').strip()
    invoice_from = filters.get('invoiceFrom', '').strip()
    invoice_to = filters.get('invoiceTo', '').strip()

    # ---------------------------------------------------
    # Main Query
    # ---------------------------------------------------
    query = """
        SELECT
            s.InvoiceNo AS [Inv. No.],
            FORMAT(s.DeliveryChallanDate, 'dd-MMM-yyyy') AS Date,
            p.PartnerName AS Customer,
            e.EmployeeName AS [Sales Man],
            prod.ProductName AS Products,
            ISNULL(sd.Quantity, 0) AS Qty,
            ISNULL(sd.UnitPrice, 0) AS Rate,
            
            -- Calculate GST based on (Qty * Rate)
            ((ISNULL(sd.Quantity, 0) * ISNULL(sd.UnitPrice, 0)) * (ISNULL(t.TaxRate, 0) / 100.0)) AS GSTAmount,
            
            -- Amount is now (Qty * Rate) + GSTAmount
            ((ISNULL(sd.Quantity, 0) * ISNULL(sd.UnitPrice, 0)) + 
             ((ISNULL(sd.Quantity, 0) * ISNULL(sd.UnitPrice, 0)) * (ISNULL(t.TaxRate, 0) / 100.0))) AS Amount
             
        FROM Sales s
        JOIN Partners p ON s.PartnerID = p.PartnerID
        JOIN Employees e ON p.CategoryCode = e.Position
        LEFT JOIN SalesDetails sd ON s.SalesID = sd.SalesID
        LEFT JOIN Products prod ON sd.ProductID = prod.ProductID
        LEFT JOIN Taxes t ON sd.TaxID = t.TaxID
        WHERE 1=1
        AND ISNULL(s.SalesStatusID, 0) <> 9101  -- ✅ NEW: Exclude status 9101
    """

    params = []

    # Filter Applications
    if salesman_id and salesman_id != 'All':
        query += " AND e.EmployeeID = ?"
        params.append(salesman_id)

    today = date.today()
    def parse_date_safe(date_str):
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    df = parse_date_safe(date_from_str)
    dt = parse_date_safe(date_to_str)

    if date_range not in (None, '', 'na', 'allDates'):
        if date_range == 'today':
            query += " AND CAST(s.DeliveryChallanDate AS DATE) = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([year_start, today])
        elif date_range == 'lastMonth':
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            last_day_last_month = (today.replace(day=1) - timedelta(days=1))
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([first_day_last_month, last_day_last_month])
        elif date_range == 'lastMonthToDate':
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([first_day_last_month, today])
    elif df or dt:
        if df and dt:
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND CAST(s.DeliveryChallanDate AS DATE) >= ?"
            params.append(df)
        elif dt:
            query += " AND CAST(s.DeliveryChallanDate AS DATE) <= ?"
            params.append(dt)

    if invoice_from and invoice_to:
        query += " AND s.InvoiceNo BETWEEN ? AND ?"
        params.extend([invoice_from, invoice_to])

    # Ordering
    query += """
        ORDER BY
            s.DeliveryChallanDate DESC,
            sd.SalesDetailID DESC
    """

    # ---------------------------------------------------
    # Show / Print Report Logic
    # ---------------------------------------------------
    is_print = request.args.get('print', 'false').lower() == 'true'
    show_report = request.method == 'POST' or is_print or any([
        request.args.get('page'), request.args.get('dateFrom'),
        request.args.get('dateTo'), request.args.get('salesman'),
        request.args.get('invoiceFrom'), request.args.get('invoiceTo'),
        request.args.get('dateRange')
    ])

    if show_report:
        try:
            page = int(request.args.get('page', 1))

            if is_print:
                # PRINT MODE: Fetch all rows, bypass pagination
                cursor.execute(query, params)
                columns = [column[0] for column in cursor.description]
                raw_rows = cursor.fetchall()
                report_data = [dict(zip(columns, row)) for row in raw_rows]
                
                pagination_result = {
                    'total_pages': 1,
                    'total_records': len(report_data),
                    'start_index': 1 if report_data else 0,
                    'end_index': len(report_data)
                }
            else:
                # NORMAL MODE: Use Pagination (50 per page)
                count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
                pagination_result = paginate_query(
                    cursor, query, count_query, params, page, per_page=50
                )
                report_data = pagination_result['results']

            # GRAND TOTAL CALCULATION (Accurate across all pages)
            total_query = f"""
                SELECT 
                    ISNULL(SUM(Qty), 0), 
                    ISNULL(SUM(Amount), 0),
                    ISNULL(SUM(GSTAmount), 0)
                FROM (
                    {query.rsplit('ORDER BY', 1)[0]}
                ) AS GrandTotalsSubquery
            """
            cursor.execute(total_query, params)
            grand_totals = cursor.fetchone()

            totals = {
                'Qty': float(grand_totals[0] if grand_totals else 0),
                'Amount': float(grand_totals[1] if grand_totals else 0),
                'GSTAmount': float(grand_totals[2] if grand_totals else 0)
            }

            salesman_name = next((s[1] for s in salesmen if str(s[0]) == salesman_id), 'All')

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'salesman': salesman_id or 'All',
                'salesman_name': salesman_name,
                'dateRange': date_range or 'allDates',
                'invoiceFrom': invoice_from or '',
                'invoiceTo': invoice_to or ''
            }

            conn.close()

            return render_template(
                'reports/sales_man_sales.html',
                salesmen=salesmen,
                report_data=report_data,
                totals=totals,
                selected_filters=selected_filters,
                show_report=True,
                page=page,
                total_pages=pagination_result['total_pages'],
                total_records=pagination_result['total_records'],
                start_index=pagination_result['start_index'],
                end_index=pagination_result['end_index']
            )

        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    # ---------------------------------------------------
    # Default Render
    # ---------------------------------------------------
    return render_template(
        'reports/sales_man_sales.html',
        salesmen=salesmen,
        report_data=[],
        totals=default_totals,
        selected_filters=default_filters,
        show_report=False,
        page=1, total_pages=1, total_records=0, start_index=0, end_index=0
    )


@reports_bp.route('/reports/sale_inv_recovery_detail_date', methods=['GET', 'POST'])
@login_required
def sale_inv_recovery_detail_date():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch customers for the dropdown
    cursor.execute("""
      SELECT PartnerID, PartnerName
      FROM Partners
      WHERE PartnerTypeID = (
        SELECT ParameterID
        FROM Parameter
        WHERE ParameterCategory='Partner Type'
          AND ParameterName='Customer'
      )
      ORDER BY PartnerName
    """)
    customers = cursor.fetchall()

    # Fetch products for the dropdown
    cursor.execute("""
        SELECT ProductID, ProductName
        FROM Products
        ORDER BY ProductName
    """)
    products = cursor.fetchall()


    report_data = []
    totals = {'amountTotal': 0.00, 'grandTotal': 0.00, 'balanceTotal': 0.00}
    show_report = False

    today = date.today()

    # Handle filters
    filters = request.form if request.method == 'POST' else request.args
    customer   = filters.get('customers')
    product = filters.get('products')

    date_range = filters.get('dateRange')
    date_from  = filters.get('dateFrom')
    date_to    = filters.get('dateTo')
    page       = int(request.args.get('page', 1))  # default page = 1

    query = """
    SELECT 
        s.InvoiceNo,
        s.InvoiceDate,
        p.PartnerName AS Customer,
        prod.ProductName AS Product,
        SUM(sd.UnitPrice * sd.Quantity + ISNULL(sd.Discount,0)) AS Total,
        s.PaidAmount AS Amount,
        s.BalanceAmount AS Balance
    FROM Sales s
    JOIN Partners p 
        ON s.PartnerID = p.PartnerID
    JOIN SalesDetails sd
        ON s.SalesID = sd.SalesID
    JOIN Products prod
        ON sd.ProductID = prod.ProductID
    WHERE 1=1
    """
    params = []

    # Customer filter
    if customer:
        query += " AND s.PartnerID = ?"
        params.append(customer)

    # Product filter
    if product:
        query += " AND sd.ProductID = ?"
        params.append(product)


    # Date range filters
    if date_range and date_range not in ('allDates', 'selectDate'):
        if date_range == 'today':
            query += " AND CAST(s.InvoiceDate AS DATE) = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            ws = today - timedelta(days=today.weekday())
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([ws, today])
        elif date_range == 'thisMonth':
            ms = today.replace(day=1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([ms, today])
        elif date_range == 'thisYear':
            ys = today.replace(month=1, day=1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([ys, today])
    # Handle custom date range
    elif date_from and date_to:
        try:
            df = datetime.strptime(date_from, '%Y-%m-%d').date()
            dt = datetime.strptime(date_to, '%Y-%m-%d').date()
            query += " AND CAST(s.InvoiceDate AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])
        except ValueError:
            flash("Invalid date format. Use YYYY-MM-DD.", "error")

    query += """
        GROUP BY s.InvoiceNo, s.InvoiceDate, p.PartnerName, prod.ProductName, s.PaidAmount, s.BalanceAmount
        ORDER BY s.InvoiceDate DESC
    """

    show_report = (
        request.method == 'POST' or
        any([
            request.args.get('page'),
            date_from, date_to,
            customer, date_range
        ])
    )

    if show_report:
        try:
            # Pagination logic
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)

            report_data = pagination_result['results']

            for row in report_data:
                totals['amountTotal']  += float(row['Amount']  or 0)
                totals['grandTotal']   += float(row['Total']   or 0)
                totals['balanceTotal'] += float(row['Balance'] or 0)

            conn.close()
            return render_template(
                'reports/sale_inv_recovery_detail_date.html',
                customers=customers,
                products=products,
                report_data=report_data,
                totals=totals,
                show_report=True,
                customer=customer,
                product=product,
                date_range=date_range,
                date_from=date_from,
                date_to=date_to,
                page=page,
                total_pages=pagination_result['total_pages'],
                total_records=pagination_result['total_records'],
                start_index=pagination_result['start_index'],
                end_index=pagination_result['end_index']
            )
        except Exception as e:
            flash(f"Database error: {e}", "error")

    conn.close()
    return render_template(
        'reports/sale_inv_recovery_detail_date.html',
        customers=customers,
        products=products,
        report_data=[],
        totals=totals,
        show_report=False,
        customer=customer,
        product=product,
        date_range=date_range,
        date_from=date_from,
        date_to=date_to,
        page=1,
        total_pages=1,
        total_records=0,
        start_index=0,
        end_index=0
    )


@reports_bp.route('/reports/sale_inv_recovery_detail_customer', methods=['GET', 'POST'])
@login_required
def sale_inv_recovery_detail_customer():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
      SELECT PartnerID, PartnerName
      FROM Partners
      WHERE PartnerTypeID = (
        SELECT ParameterID
        FROM Parameter
        WHERE ParameterCategory='Partner Type'
          AND ParameterName='Customer'
      )
      ORDER BY PartnerName
    """)
    customers = cursor.fetchall()

    cursor.execute("""
    SELECT ProductID, ProductName
    FROM Products
    ORDER BY ProductName
    """)
    products = cursor.fetchall()

    report_data = []
    totals = {'amountTotal': 0.00, 'totalTotal': 0.00, 'balanceTotal': 0.00}
    show_report = False
    today = date.today()

    filters = request.form if request.method == 'POST' else request.args

    customer   = filters.get('customers')
    product    = filters.get('products')
    date_range = filters.get('dateRange')
    date_from  = filters.get('dateFrom')
    date_to    = filters.get('dateTo')

    query = """
        SELECT 
            s.InvoiceNo,
            s.InvoiceDate,
            p.PartnerName AS Customer,
            prod.ProductName AS Product,
            SUM(sd.UnitPrice * sd.Quantity + ISNULL(sd.Discount,0)) AS Total,
            s.PaidAmount AS Amount,
            s.BalanceAmount AS Balance
        FROM Sales s
        JOIN Partners p ON s.PartnerID = p.PartnerID
        JOIN SalesDetails sd ON s.SalesID = sd.SalesID
        JOIN Products prod ON sd.ProductID = prod.ProductID
        WHERE 1=1
    """
    params = []

    if customer:
        query += " AND s.PartnerID = ?"
        params.append(customer)

    if product:
        query += " AND sd.ProductID = ?"
        params.append(product)

    # Date range filters
    if date_range and date_range not in ('allDates', 'selectDate'):
        if date_range == 'today':
            query += " AND CAST(s.InvoiceDate AS DATE) = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            ws = today - timedelta(days=today.weekday())
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([ws, today])
        elif date_range == 'thisMonth':
            ms = today.replace(day=1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([ms, today])
        elif date_range == 'thisYear':
            ys = today.replace(month=1, day=1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([ys, today])

    # Handle custom date range (either when "selectDate" chosen OR no date_range but from/to given)
    elif date_from and date_to:
        try:
            df = datetime.strptime(date_from, '%Y-%m-%d').date()
            dt = datetime.strptime(date_to, '%Y-%m-%d').date()
            query += " AND CAST(s.InvoiceDate AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])
        except ValueError:
            flash("Invalid date format. Use YYYY-MM-DD.", "error")

    query += """
        GROUP BY s.InvoiceNo, s.InvoiceDate, p.PartnerName, prod.ProductName, s.PaidAmount, s.BalanceAmount
        ORDER BY s.InvoiceDate DESC
    """

    show_report = request.method == 'POST' or request.args.get('page')

    if show_report:
        try:
            page = int(request.args.get('page', 1))
            per_page = 50
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"

            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page)

            report_data = pagination_result['results']

            for row in report_data:
                totals['amountTotal']  += float(row['Amount']  or 0)
                totals['totalTotal']   += float(row['Total']   or 0)
                totals['balanceTotal'] += float(row['Balance'] or 0)

            show_report = True

            return render_template(
                'reports/sale_inv_recovery_detail_customer.html',
                customers=customers,
                products=products,
                report_data=report_data,
                totals=totals,
                show_report=show_report,
                customer=customer,
                product=product,
                date_from=date_from,
                date_to=date_to,
                page=page,
                total_pages=pagination_result['total_pages'],
                total_records=pagination_result['total_records'],
                start_index=pagination_result['start_index'],
                end_index=pagination_result['end_index']
            )

        except Exception as e:
            flash(f"Database error: {e}", "error")

    conn.close()
    return render_template(
        'reports/sale_inv_recovery_detail_customer.html',
        customers=customers,
        products=products,
        report_data=report_data,
        totals=totals,
        show_report=show_report,
        customer=customer,
        product=product,
        date_from=date_from,
        date_to=date_to,
        page=1,
        total_pages=1,
        total_records=0,
        start_index=0,
        end_index=0
    )


@reports_bp.route('/reports/customer_statement', methods=['GET', 'POST'])
@login_required
def customer_statement():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/customer_statement.html',
                               customers=[],
                               report_data=[],
                               selected_filters={},
                               show_report=False,
                               totals={'DR': 0.00, 'CR': 0.00, 'Balance': 0.00})

    cursor = conn.cursor()

    # Fetch customers
    try:
        cursor.execute("""
            SELECT PartnerID, PartnerName
            FROM Partners
            WHERE PartnerTypeID = (
              SELECT ParameterID
              FROM Parameter
              WHERE ParameterCategory='Partner Type'
                AND ParameterName='Customer'
            )
            ORDER BY PartnerName
        """)
        customers = cursor.fetchall()
    except Exception as e:
        flash(f"Database error fetching customers: {e}", 'error')
        customers = []

    default_filters = {
        'customers': 'All',
        'dateRange': 'allDates',
        'dateFrom': 'N/A',
        'dateTo': 'N/A'
    }

    report_data = []
    totals = {'DR': 0.00, 'CR': 0.00, 'Balance': 0.00}
    show_report = False

    if request.method == 'POST':
        cust_id    = request.form.get('customers','').strip()
        date_range = request.form.get('dateRange','').strip()
        df_text    = request.form.get('dateFrom','').strip()
        dt_text    = request.form.get('dateTo','').strip()

        # Build base query: DR from Sales.TotalInvoiceAmount, CR from Ledger.CreditAmount
        query = """
        SELECT
          p.PartnerName AS Customer,
          ISNULL(SUM(s.TotalInvoiceAmount),0)       AS DR,
          ISNULL(SUM(l.CreditAmount),0)             AS CR
        FROM Partners p
        LEFT JOIN Sales s   ON p.PartnerID = s.PartnerID
        LEFT JOIN Ledger l  ON s.SalesID   = l.ReferenceID
        WHERE p.PartnerTypeID = (
          SELECT ParameterID
          FROM Parameter
          WHERE ParameterCategory='Partner Type'
            AND ParameterName='Customer'
        )
        """
        params = []
        today = date.today()

        # Customer filter
        if cust_id != 'all' and cust_id.isdigit():
            sql += "  AND p.PartnerID = ?\n"
            params.append(int(cust_id))

        # Date filters apply to s.InvoiceDate
        if date_range and date_range!='allDates':
            if date_range=='today':
                query += " AND CAST(s.InvoiceDate AS DATE)=?"
                params.append(today)
            elif date_range=='thisWeek':
                ws = today - timedelta(days=today.weekday())
                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([ws,today])
            elif date_range=='thisMonth':
                ms = today.replace(day=1)
                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([ms,today])
            elif date_range=='thisYear':
                ys = today.replace(month=1,day=1)
                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([ys,today])
        elif df_text and dt_text:
            try:
                df = datetime.strptime(df_text,'%Y-%m-%d').date()
                dt = datetime.strptime(dt_text,'%Y-%m-%d').date()
                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([df,dt])
            except ValueError:
                flash("Invalid date format. Use YYYY-MM-DD.", "error")

        # Group & compute balance as DR–CR
        query += " GROUP BY p.PartnerName"

        try:
            cursor.execute(query, params)
            cols = [c[0] for c in cursor.description]
            rows = cursor.fetchall()
            report_data = []
            for row in rows:
                d = dict(zip(cols, row))
                d['Balance'] = float(d['DR']) - float(d['CR'])
                report_data.append(d)

            if not report_data:
                flash("No data found for the selected filters.", "warning")

            # Totals
            totals['DR']      = sum(d['DR']      for d in report_data)
            totals['CR']      = sum(d['CR']      for d in report_data)
            totals['Balance'] = sum(d['Balance'] for d in report_data)
            show_report = True

            # Selected filters for template
            cust_name = next((c[1] for c in customers if str(c[0])==cust_id), 'All')
            selected_filters = {
                'customers': cust_name,
                'dateRange': date_range or 'allDates',
                'dateFrom': df_text or 'N/A',
                'dateTo': dt_text or 'N/A'
            }

        except Exception as e:
            flash(f"Database error: {e}", "error")
            selected_filters = default_filters

        conn.close()
        return render_template('reports/customer_statement.html',
                               customers=customers,
                               report_data=report_data,
                               selected_filters=selected_filters,
                               show_report=show_report,
                               totals=totals)

    # GET
    conn.close()
    return render_template('reports/customer_statement.html',
                           customers=customers,
                           report_data=[],
                           selected_filters=default_filters,
                           show_report=False,
                           totals=totals)


@reports_bp.route('/reports/customer_statement_inv_detail', methods=['GET', 'POST'])
@login_required
def customer_statement_inv_detail():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/customer_statement_inv_detail.html',
                               customers=[], report_data=[], selected_filters={},
                               show_report=False,
                               totals={'Debit Amount': 0.00, 'Credit Amount': 0.00, 'Balance': 0.00})
    cursor = conn.cursor()

    # Fetch customers
    cursor.execute("""
      SELECT p.PartnerID, p.PartnerName
      FROM Partners p
      JOIN Parameter par ON p.PartnerTypeID = par.ParameterID
      WHERE par.ParameterCategory='Partner Type'
        AND par.ParameterName='Customer'
      ORDER BY p.PartnerName
    """)
    customers = cursor.fetchall()

    default_filters = {
        'customers': 'All',
        'dateRange': 'allDates',
        'dateFrom': 'N/A',
        'dateTo': 'N/A'
    }
    report_data = []
    totals      = {'Debit Amount': 0.00, 'Credit Amount': 0.00, 'Balance': 0.00}
    show_report = False

    if request.method == 'POST':
        cust_id    = request.form.get('customers','').strip()
        date_range = request.form.get('dateRange','').strip()
        df_text    = request.form.get('dateFrom','').strip()
        dt_text    = request.form.get('dateTo','').strip()

        # --- Invoice subquery: include p.PartnerName AS Customer ---
        inv_sql = """
          SELECT
            s.InvoiceDate          AS [Date],
            CAST(s.InvoiceNo AS VARCHAR(50)) AS [Inv No.],
            'Invoice'              AS Description,
            p.PartnerName          AS Customer,
            (s.BalanceAmount + s.PaidAmount) AS [Debit Amount],
            0                       AS [Credit Amount]
          FROM Sales s
          JOIN Partners p ON s.PartnerID = p.PartnerID
          WHERE 1=1
        """
        inv_params = []
        if cust_id and cust_id != 'All':
            inv_sql += " AND s.PartnerID = ?"
            inv_params.append(int(cust_id))

        # --- Payment subquery already has Customer ---
        pay_sql = """
          SELECT
            l.[Date]               AS [Date],
            CAST(l.ReferenceID AS VARCHAR(50)) AS [Inv No.],
            'Payment'              AS Description,
            p.PartnerName          AS Customer,
            0                       AS [Debit Amount],
            l.CreditAmount         AS [Credit Amount]
          FROM Ledger l
          JOIN Sales s ON l.ReferenceID = s.SalesID
          JOIN Partners p ON s.PartnerID = p.PartnerID
          WHERE l.CreditAmount > 0
        """
        pay_params = []
        if cust_id and cust_id != 'All':
            pay_sql += " AND s.PartnerID = ?"
            pay_params.append(int(cust_id))

        def apply_date_filters(sql, params, date_col):
            today = date.today()
            # preset ranges…
            if date_range and date_range != 'allDates':
                if date_range == 'today':
                    sql += f" AND CAST({date_col} AS DATE) = ?"; params.append(today)
                elif date_range == 'thisWeek':
                    ws = today - timedelta(days=today.weekday())
                    sql += f" AND {date_col} BETWEEN ? AND ?"; params.extend([ws, today])
                elif date_range == 'thisMonth':
                    ms = today.replace(day=1)
                    sql += f" AND {date_col} BETWEEN ? AND ?"; params.extend([ms, today])
                elif date_range == 'thisYear':
                    ys = today.replace(month=1, day=1)
                    sql += f" AND {date_col} BETWEEN ? AND ?"; params.extend([ys, today])
            elif df_text and dt_text:
                try:
                    df = datetime.strptime(df_text, '%Y-%m-%d').date()
                    dt = datetime.strptime(dt_text, '%Y-%m-%d').date()
                    sql += f" AND {date_col} BETWEEN ? AND ?"; params.extend([df, dt])
                except ValueError:
                    flash("Invalid date format. Use YYYY-MM-DD.", "error")
            return sql

        inv_sql = apply_date_filters(inv_sql, inv_params, "s.InvoiceDate")
        pay_sql = apply_date_filters(pay_sql, pay_params, "l.[Date]")

        final_sql    = f"{inv_sql} UNION ALL {pay_sql} ORDER BY [Date] ASC"
        final_params = inv_params + pay_params

        try:
            cursor.execute(final_sql, final_params)
            rows = cursor.fetchall()

            running = 0
            for row in rows:
                d = dict(zip([col[0] for col in cursor.description], row))
                running += float(d['Debit Amount']) - float(d['Credit Amount'])
                d['Balance'] = running
                report_data.append(d)

            if not report_data:
                flash("No data found for the selected filters.", "warning")

            totals['Debit Amount']  = sum(r['Debit Amount']  for r in report_data)
            totals['Credit Amount'] = sum(r['Credit Amount'] for r in report_data)
            totals['Balance']       = report_data[-1]['Balance'] if report_data else 0.00
            show_report = True

            cust_name = next((c[1] for c in customers if str(c[0])==cust_id), 'All')
            selected_filters = {
                'customers': cust_name,
                'dateRange': date_range or 'allDates',
                'dateFrom': df_text or 'N/A',
                'dateTo': dt_text or 'N/A'
            }

        except Exception as e:
            flash(f"Database error: {e}", "error")
            selected_filters = default_filters

        conn.close()
        return render_template('reports/customer_statement_inv_detail.html',
                               customers=customers,
                               report_data=report_data,
                               selected_filters=selected_filters,
                               show_report=show_report,
                               totals=totals)

    conn.close()
    return render_template('reports/customer_statement_inv_detail.html',
                           customers=customers,
                           report_data=[],
                           selected_filters=default_filters,
                           show_report=False,
                           totals=totals)


@reports_bp.route('/reports/customer_list_reports', methods=['GET', 'POST'])
@login_required
def customer_list_reports():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/customer_list_reports.html',
                               customers=[], selected_filters={}, show_report=False)

    cursor = conn.cursor()
    default_filters = {'statusOptions': 'All'}
    selected_filters = default_filters.copy()
    show_report = False
    customers = []
    page = int(request.args.get('page', 1))
    per_page = 50
    total_pages = total_records = start_index = end_index = 0

    if request.method == 'POST' or request.args.get('statusOptions'):

        status_map = {'active': 'Active', 'archive': 'Archive', 'deleted': 'Deleted', 'blocked': 'Blocked'}

        # Try POST first, fallback to GET
        st_opt = request.form.get('statusOptions') if request.method == 'POST' else request.args.get('statusOptions', '')
        st_opt = (st_opt or '').strip().lower()
        mapped = status_map.get(st_opt)

        # --- UPDATED QUERY WITH JOIN ---
        base_query = """
            SELECT
                p.PartnerID AS [Account Code],
                p.PartyOldCode AS [Old Party Code],
                p.PartnerName AS Name,
                p.PartyOldCode AS [Category Code],
                p.ContactNo AS [Contact Number],
                pCity.ParameterName AS City, -- Fetches the Name from Parameter table
                p.Address AS Address,
                p.Email AS Email
            FROM Partners p
            LEFT JOIN Parameter pCity ON CAST(p.City AS INT) = pCity.ParameterID 
            WHERE p.PartnerTypeID = (
                SELECT ParameterID FROM Parameter
                WHERE ParameterCategory='Partner Type' AND ParameterName='Customer'
            )
        """
        params = []
        if mapped:
            base_query += " AND p.StatusID = (SELECT ParameterID FROM Parameter WHERE ParameterCategory='Status' AND ParameterName=?)"
            params.append(mapped)

        base_query += " ORDER BY p.PartnerName"
        
        # Calculate count for pagination
        count_query = f"SELECT COUNT(*) FROM ({base_query.rsplit('ORDER BY', 1)[0]}) AS subquery"

        try:
            pagination_result = paginate_query(cursor, base_query, count_query, params, page, per_page)
            customers = pagination_result['results']
            total_pages = pagination_result['total_pages']
            total_records = pagination_result['total_records']
            start_index = pagination_result['start_index']
            end_index = pagination_result['end_index']
            show_report = True
        except Exception as e:
            flash(f"Database error: {e}", 'error')

        selected_filters = {'statusOptions': st_opt.capitalize() if mapped else 'All'}

    conn.close()

    return render_template('reports/customer_list_reports.html',
                           customers=customers,
                           selected_filters=selected_filters,
                           show_report=show_report,
                           page=page,
                           total_pages=total_pages,
                           total_records=total_records,
                           start_index=start_index,
                           end_index=end_index)


@reports_bp.route('/reports/customer-performance', methods=['GET', 'POST'])
@login_required
def customer_performance():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/customer_performance.html', 
                               customers=[], 
                               products=[], 
                               selected_filters={}, 
                               report_data=[], 
                               totals={}, 
                               show_report=False)

    cursor = conn.cursor()

    # Fetch customers for dropdown
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
        customers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching customers: {str(e)}", 'error')
        customers = []

    # Fetch products for dropdown
    try:
        cursor.execute("SELECT ProductID, ProductName FROM Products")
        products = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching products: {str(e)}", 'error')
        products = []

    # Default values
    default_filters = {
        'categoryOptions': 'All',
        'productOptions': 'All',
        'customers': 'All',
        'dateRange': 'allDates',
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'search': ''
    }
    default_totals = {
        'netSaleTotal': 0.00,
        'costOfSaleTotal': 0.00,
        'percentageTotal': 0.00
    }

    if request.method == 'POST':
        # Extract form data
        category = request.form.get('categoryOptions', '').strip()
        product_id = request.form.get('productOptions', '').strip()
        customer_id = request.form.get('customers', '').strip()
        date_range = request.form.get('dateRange', '').strip()
        date_from = request.form.get('dateFrom', '').strip()
        date_to = request.form.get('dateTo', '').strip()
        search_term = request.form.get('search', '').strip().lower()

        # Define base query based on category
        if category == 'expenses':
            query = """
                SELECT 
                    e.ExpenseID AS [Inv No.],
                    e.ExpenseDate AS [Date],
                    p.PartnerID AS Code,
                    p.City AS Location,
                    e.TotalAmount AS [Net Sale],
                    ISNULL(SUM(ed.UnitPrice * ed.Quantity), 0) AS [Cost of Sale]
                FROM dbo.Expense e
                LEFT JOIN dbo.ExpenseDetail ed ON e.ExpenseID = ed.ExpenseID
                LEFT JOIN dbo.Partners p ON e.PartnerID = p.PartnerID
                WHERE 1=1
            """
        elif category == 'purchases':
            query = """
                SELECT 
                    p.InvoiceNO AS [Inv No.],
                    p.InvoiceDate AS [Date],
                    p2.PartnerID AS Code,
                    p2.City AS Location,
                    p.TotalAmount AS [Net Sale],
                    ISNULL(SUM(pd.UnitPrice * pd.Quantity), 0) AS [Cost of Sale]
                FROM dbo.Purchase p
                LEFT JOIN dbo.PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
                LEFT JOIN dbo.Partners p2 ON p.PartnerID = p2.PartnerID
                WHERE 1=1
            """
        else:
            query = """
                SELECT 
                    s.InvoiceNo AS [Inv No.],
                    s.InvoiceDate AS [Date],
                    p.PartnerID AS Code,
                    p.City AS Location,
                    s.TotalInvoiceAmount AS [Net Sale],
                    SUM((sd.UnitPrice - ISNULL(sd.Discount, 0)) * sd.Quantity) AS [Cost of Sale]
                FROM dbo.Sales s
                JOIN dbo.SalesDetails sd ON s.SalesID = sd.SalesID
                JOIN dbo.Partners p ON s.PartnerID = p.PartnerID
                WHERE p.PartnerType = 'Customer'
            """
        params = []

        # Apply category-specific filters
        if category and category not in ['expenses', 'purchases']:
            if category == 'sales':
                query += " AND s.ModeOfPayment != 'Credit'"
            elif category == 'returns':
                query += " AND s.IsPaid = 0"

        # Apply product filter (only for sales-related categories)
        if product_id and product_id != "" and category not in ['expenses', 'purchases']:
            query += " AND sd.ProductID = ?"
            params.append(product_id)

        # Apply customer filter
        if customer_id and customer_id != "":
            query += " AND p.PartnerID = ?" if category not in ['expenses', 'purchases'] else " AND p2.PartnerID = ?"
            params.append(customer_id)

        # Apply date filters
        today = datetime.now().date()

        date_field = "e.ExpenseDate" if category == 'expenses' else "p.InvoiceDate" if category == 'purchases' else "s.InvoiceDate"
        if date_range and date_range != 'allDates':
            if date_range == 'today':
                query += f" AND CAST({date_field} AS DATE) = ?"
                params.append(today)
            elif date_range == 'thisWeek':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += f" AND {date_field} >= ? AND {date_field} <= ?"
                params.extend([week_start, today])
            elif date_range == 'weekToDate':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += f" AND {date_field} >= ?"
                params.append(week_start)
            elif date_range == 'thisMonth':
                month_start = today.replace(day=1)
                query += f" AND {date_field} >= ? AND {date_field} <= ?"
                params.extend([month_start, today])
            elif date_range == 'monthToDate':
                month_start = today.replace(day=1)
                query += f" AND {date_field} >= ?"
                params.append(month_start)
            elif date_range == 'thisYear':
                year_start = today.replace(month=1, day=1)
                query += f" AND {date_field} >= ? AND {date_field} <= ?"
                params.extend([year_start, today])
            elif date_range == 'yearToDate':
                year_start = today.replace(month=1, day=1)
                query += f" AND {date_field} >= ?"
                params.append(year_start)
        elif date_from and date_to:
            try:
                date_from = datetime.datetime.strptime(date_from, '%Y-%m-%d').date()
                date_to = datetime.datetime.strptime(date_to, '%Y-%m-%d').date()
                query += f" AND {date_field} BETWEEN ? AND ?"
                params.extend([date_from, date_to])
            except ValueError:
                flash("Invalid date format. Use YYYY-MM-DD.", "error")

        # Group and order
        if category == 'expenses':
            query += """
                GROUP BY e.ExpenseID, e.ExpenseDate, p.PartnerID, p.City, e.TotalAmount
                ORDER BY e.ExpenseDate ASC
            """
        elif category == 'purchases':
            query += """
                GROUP BY p.InvoiceNO, p.InvoiceDate, p2.PartnerID, p2.City, p.TotalAmount
                ORDER BY p.InvoiceDate ASC
            """
        else:
            query += """
                GROUP BY s.InvoiceNo, s.InvoiceDate, p.PartnerID, p.City, s.TotalInvoiceAmount
                ORDER BY s.InvoiceDate ASC
            """

        try:
            cursor.execute(query, params)
            report_data = [dict(zip([col[0] for col in cursor.description], row)) for row in cursor.fetchall()]

            # Debug: Check if data is fetched
            if not report_data:
                flash(f"No data found for category '{category}' with given filters.", "warning")

            # Apply search filter
            if search_term:
                report_data = [row for row in report_data if (
                    search_term in str(row['Inv No.']).lower() or
                    search_term in str(row['Code']).lower() or
                    (row['Location'] and search_term in row['Location'].lower())
                )]

            # Calculate totals and percentage
            net_sale_total = sum(row['Net Sale'] for row in report_data) if report_data else 0.00
            cost_of_sale_total = sum(row['Cost of Sale'] for row in report_data) if report_data else 0.00
            percentage_total = (net_sale_total - cost_of_sale_total) / net_sale_total * 100 if net_sale_total > 0 else 0.00

            totals = {
                'netSaleTotal': net_sale_total,
                'costOfSaleTotal': cost_of_sale_total,
                'percentageTotal': percentage_total
            }

            # Selected filters for display
            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All'
            product_name = next((p[1] for p in products if str(p[0]) == product_id), 'All') if product_id else 'All'
            selected_filters = {
                'categoryOptions': category.capitalize() if category else 'All',
                'productOptions': product_name if category not in ['expenses', 'purchases'] else 'N/A',
                'customers': customer_name,
                'dateRange': date_range if date_range else 'allDates',
                'dateFrom': date_from or 'N/A',
                'dateTo': date_to or 'N/A',
                'search': search_term
            }

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')
            report_data = []
            totals = default_totals
            selected_filters = default_filters

        conn.close()
        return render_template(
            'reports/customer_performance.html',
            customers=customers,
            products=products,
            report_data=report_data,
            selected_filters=selected_filters,
            totals=totals,
            show_report=True
        )

    conn.close()
    return render_template(
        'reports/customer_performance.html',
        customers=customers,
        products=products,
        selected_filters=default_filters,
        report_data=[],
        totals=default_totals,
        show_report=False
    )


@reports_bp.route('/reports/customer-opening-balance', methods=['GET', 'POST'])
@login_required
def customer_opening_balance():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/customer_opening_balance.html', 
                               customers=[], 
                               selected_filters={}, 
                               report_data=[], 
                               totals={}, 
                               show_report=False)

    cursor = conn.cursor()

    # Fetch customers for dropdown
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
        customers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching customers: {str(e)}", 'error')
        customers = []

    # Default values
    default_filters = {
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'customers': 'All',
        'dateRange': 'allDates'
    }
    default_totals = {
        'SubTotal': 0.00,
        'Balance': 0.00
    }

    if request.method == 'POST':
        # Extract form data
        customer_id = request.form.get('customers', '').strip()
        date_range = request.form.get('dateRange', '').strip()
        date_from = request.form.get('dateFrom', '').strip()
        date_to = request.form.get('dateTo', '').strip()

        # Base query to fetch opening balance data
        query = """
            SELECT 
                s.InvoiceNo AS [Inv No.],
                s.InvoiceDate AS [Date],
                c.AccountID AS [A/C Number],
                p.PartnerName AS Customer,
                (s.TotalInvoiceAmount - ISNULL(s.TaxAmount, 0)) AS [Sub Total],
                s.BalanceAmount AS Balance
            FROM dbo.Sales s
            JOIN dbo.Partners p ON s.PartnerID = p.PartnerID
            LEFT JOIN dbo.ChartOfAccounts c ON s.AccountID = c.AccountID
            WHERE 1=1
        """
        params = []

        # Apply customer filter
        if customer_id and customer_id != "":
            query += " AND s.PartnerID = ?"
            params.append(customer_id)

        # Apply date filters
        today = datetime.now().date()

        if date_range and date_range != 'allDates':
            if date_range == 'today':
                query += " AND CAST(s.InvoiceDate AS DATE) = ?"
                params.append(today)
            elif date_range == 'thisWeek':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND s.InvoiceDate >= ? AND s.InvoiceDate <= ?"
                params.extend([week_start, today])
            elif date_range == 'weekToDate':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND s.InvoiceDate >= ?"
                params.append(week_start)
            elif date_range == 'thisMonth':
                month_start = today.replace(day=1)
                query += " AND s.InvoiceDate >= ? AND s.InvoiceDate <= ?"
                params.extend([month_start, today])
            elif date_range == 'monthToDate':
                month_start = today.replace(day=1)
                query += " AND s.InvoiceDate >= ?"
                params.append(month_start)
            elif date_range == 'thisYear':
                year_start = today.replace(month=1, day=1)
                query += " AND s.InvoiceDate >= ? AND s.InvoiceDate <= ?"
                params.extend([year_start, today])
            elif date_range == 'yearToDate':
                year_start = today.replace(month=1, day=1)
                query += " AND s.InvoiceDate >= ?"
                params.append(year_start)
        elif date_from and date_to:
            try:
                date_from = datetime.datetime.strptime(date_from, '%Y-%m-%d').date()
                date_to = datetime.datetime.strptime(date_to, '%Y-%m-%d').date()
                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([date_from, date_to])
            except ValueError:
                flash("Invalid date format. Use YYYY-MM-DD.", "error")

        query += " ORDER BY s.InvoiceDate DESC"


        try:
            cursor.execute(query, params)
            report_data = [dict(zip([col[0] for col in cursor.description], row)) for row in cursor.fetchall()]

            # Calculate totals
            totals = {
                'SubTotal': sum(row['Sub Total'] for row in report_data) if report_data else 0.00,
                'Balance': sum(row['Balance'] for row in report_data) if report_data else 0.00
            }

            # Selected filters for display
            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All'
            selected_filters = {
                'dateFrom': date_from or 'N/A',
                'dateTo': date_to or 'N/A',
                'customers': customer_name,
                'dateRange': date_range if date_range else 'allDates'
            }

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')
            report_data = []
            totals = default_totals
            selected_filters = default_filters

        conn.close()
        return render_template(
            'reports/customer_opening_balance.html',
            customers=customers,
            report_data=report_data,
            selected_filters=selected_filters,
            totals=totals,
            show_report=True
        )

    conn.close()
    return render_template(
        'reports/customer_opening_balance.html',
        customers=customers,
        selected_filters=default_filters,
        report_data=[],
        totals=default_totals,
        show_report=False
    )


@reports_bp.route('/reports/purchase-order-by-date', methods=['GET'])
@login_required
def purchase_order_date():

    conn = get_db_connection()

    if not conn:
        flash('Database connection failed.', 'error')
        return render_template(
            'reports/purchase_order_date.html',
            suppliers=[], rrnos=[], report_data=[],
            selected_filters={}, 
            totals={'Quantity': 0.00, 'Discount': 0.00, 'Sub Total': 0.00}, 
            show_report=False,
            page=1, total_pages=1, total_records=0, start_index=0, end_index=0
        )

    # 1. Initialize Default Variables
    suppliers = []
    rrnos = []
    report_data = []
    
    default_filters = {
        'supplier': 'All', 'rrno': 'All', 'dateRange': 'selectDate',
        'dateFrom': '', 'dateTo': ''
    }
    
    selected_filters = default_filters.copy()
    totals = {'Quantity': 0.00, 'Discount': 0.00, 'Sub Total': 0.00}
    page = 1
    total_pages = 1
    total_records = 0
    start_index = 0
    end_index = 0

    filters = request.args
    is_print = request.args.get('print', 'false').lower() == 'true'

    show_report = (
        is_print
        or any([
            request.args.get('page'),
            request.args.get('supplier'),
            request.args.get('rrno'),
            request.args.get('dateFrom'),
            request.args.get('dateTo'),
            request.args.get('dateRange'),
        ])
    )

    try:
        cursor = conn.cursor()

        # =========================
        # SUPPLIER & RRNO LISTS
        # =========================
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerTypeID = 15 ORDER BY PartnerName")
        suppliers = cursor.fetchall()

        cursor.execute("SELECT DISTINCT RRNo FROM Purchase WHERE RRNo IS NOT NULL AND LTRIM(RTRIM(RRNo)) != '' ORDER BY RRNo DESC")
        rrnos = cursor.fetchall()

        # =========================
        # FILTERS
        # =========================
        supplier_id = filters.get('supplier', 'All').strip()
        rrno = filters.get('rrno', 'All').strip()
        date_range = filters.get('dateRange', '').strip()
        date_from = filters.get('dateFrom', '').strip()
        date_to = filters.get('dateTo', '').strip()
        page = int(request.args.get('page', 1))

        if show_report:
            # =========================
            # BASE QUERY
            # =========================
            query = """
                SELECT 
                    p.InvoiceNo AS [Bill No.],
                    CONVERT(VARCHAR, p.InvoiceDate, 23) AS [Date],
                    partner.PartnerName AS [Supplier],
                    prod.ProductName AS [Item],
                    pd.Quantity,
                    pd.UnitPrice,
                    ISNULL(pd.DiscountAmount, 0) AS [Discount],
                    (ISNULL(pd.Quantity, 0) * ISNULL(pd.UnitPrice, 0)) - ISNULL(pd.DiscountAmount, 0) AS [SubTotal],
                    p.RRNo AS [RR No]
                FROM Purchase p
                LEFT JOIN PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
                LEFT JOIN Partners partner ON p.PartnerID = partner.PartnerID
                LEFT JOIN Products prod ON pd.ProductID = prod.ProductID
                WHERE 1 = 1
                AND ISNULL(p.PurchaseStatusID, 0) <> 9101  -- ✅ NEW: Exclude status 9101
            """

            params = []
            today = datetime.now().date()

            if supplier_id and supplier_id != 'All':
                query += " AND p.PartnerID = ?"
                params.append(supplier_id)

            if rrno and rrno != 'All':
                query += " AND p.RRNo = ?"
                params.append(rrno)

            # =========================
            # DATE RANGE LOGIC
            # =========================
            if date_range and date_range not in ['selectDate', 'allDates']:
                if date_range == 'today':
                    query += " AND CAST(p.InvoiceDate AS DATE) = ?"
                    params.append(today)
                    date_from, date_to = today.strftime('%Y-%m-%d'), today.strftime('%Y-%m-%d')
                elif date_range in ['thisWeek', 'weekToDate']:
                    week_start = today - timedelta(days=today.weekday())
                    query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                    params.extend([week_start, today])
                    date_from, date_to = week_start.strftime('%Y-%m-%d'), today.strftime('%Y-%m-%d')
                elif date_range in ['thisMonth', 'monthToDate']:
                    month_start = today.replace(day=1)
                    query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                    params.extend([month_start, today])
                    date_from, date_to = month_start.strftime('%Y-%m-%d'), today.strftime('%Y-%m-%d')
                elif date_range in ['thisYear', 'yearToDate']:
                    year_start = today.replace(month=1, day=1)
                    query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                    params.extend([year_start, today])
                    date_from, date_to = year_start.strftime('%Y-%m-%d'), today.strftime('%Y-%m-%d')
                elif date_range == 'lastMonth':
                    first_of_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
                    last_of_last_month = (today.replace(day=1) - timedelta(days=1))
                    query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                    params.extend([first_of_last_month, last_of_last_month])
                    date_from, date_to = first_of_last_month.strftime('%Y-%m-%d'), last_of_last_month.strftime('%Y-%m-%d')
                elif date_range == 'lastMonthToDate':
                    first_of_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
                    same_day_last_month = first_of_last_month + timedelta(days=today.day - 1)
                    last_of_last_month = today.replace(day=1) - timedelta(days=1)
                    if same_day_last_month > last_of_last_month:
                        same_day_last_month = last_of_last_month
                    query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                    params.extend([first_of_last_month, same_day_last_month])
                    date_from, date_to = first_of_last_month.strftime('%Y-%m-%d'), same_day_last_month.strftime('%Y-%m-%d')

            elif date_range == 'selectDate' and date_from and date_to:
                try:
                    date_from_dt = datetime.strptime(date_from, '%Y-%m-%d').date()
                    date_to_dt = datetime.strptime(date_to, '%Y-%m-%d').date()
                    query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                    params.extend([date_from_dt, date_to_dt])
                except ValueError:
                    flash("Invalid date format. Use YYYY-MM-DD.", "error")
                    date_from, date_to = '', ''

            query += " ORDER BY p.InvoiceDate DESC, p.PurchaseID DESC"
            base_query = query.rsplit('ORDER BY', 1)[0]

            # =========================
            # REPORT GENERATION
            # =========================
            if is_print:
                cursor.execute(query, params)
                columns = [column[0] for column in cursor.description]
                raw_rows = cursor.fetchall()
                report_data = [dict(zip(columns, row)) for row in raw_rows]
                
                total_pages = 1
                total_records = len(report_data)
                start_index = 1 if report_data else 0
                end_index = len(report_data)
                page = 1
            else:
                count_query = f"SELECT COUNT(*) FROM ({base_query}) AS subquery"
                pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)
                
                report_data = pagination_result['results']
                total_pages = pagination_result['total_pages']
                total_records = pagination_result['total_records']
                start_index = pagination_result['start_index']
                end_index = pagination_result['end_index']

            total_query = f"""
                SELECT 
                    ISNULL(SUM(Quantity), 0), 
                    ISNULL(SUM([Discount]), 0), -- NEW DISCOUNT TOTAL
                    ISNULL(SUM([SubTotal]), 0) 
                FROM ({base_query}) AS GrandTotalsSubquery
            """
            cursor.execute(total_query, params)
            grand_totals = cursor.fetchone()

            totals = {
                'Quantity': float(grand_totals[0] if grand_totals else 0.0),
                'Discount': float(grand_totals[1] if grand_totals else 0.0), # MAP NEW TOTAL
                'Sub Total': float(grand_totals[2] if grand_totals else 0.0)
            }

            selected_filters = {
                'supplier': supplier_id or 'All',
                'rrno': rrno or 'All',
                'dateRange': date_range or 'selectDate',
                'dateFrom': date_from or '',
                'dateTo': date_to or ''
            }

    except Exception as e:
        flash(f"Database error: {e}", "error")
        show_report = False  # Revert to base template on crash

    finally:
        # SECURE CONNECTION CLOSE (Executes ONCE regardless of crashes)
        try:
            conn.close()
        except Exception:
            pass

    # =========================
    # SINGLE RETURN
    # =========================
    return render_template(
        'reports/purchase_order_date.html',
        suppliers=suppliers,
        rrnos=rrnos,
        report_data=report_data,
        selected_filters=selected_filters,
        totals=totals,
        show_report=show_report,
        page=page,
        total_pages=total_pages,
        total_records=total_records,
        start_index=start_index,
        end_index=end_index
    )


@reports_bp.route('/reports/purchase-order-by-supplier', methods=['GET', 'POST'])
@login_required
def purchase_order_supplier():

    conn = get_db_connection()
    cursor = conn.cursor()

    # =========================
    # SUPPLIERS LIST
    # =========================
    cursor.execute("""
        SELECT PartnerID, PartnerName 
        FROM Partners 
        WHERE PartnerTypeID = 15
    """)
    suppliers = cursor.fetchall()

    # =========================
    # DEFAULT FILTERS
    # =========================
    default_filters = {
        'dateRange': 'na',
        'dateFrom': '',
        'dateTo': '',
        'supplier': 'All'
    }

    filters = request.values

    supplier_id = filters.get('supplier', '').strip()
    date_rng = filters.get('dateRange', '').strip()
    date_from = filters.get('dateFrom', '').strip()
    date_to = filters.get('dateTo', '').strip()
    page = int(filters.get('page', 1))

    # =========================
    # MASTER QUERY
    # =========================
    # =========================
    # MASTER QUERY
    # =========================
    query = """
        SELECT
            p.PurchaseID,
            p.InvoiceNo AS [Bill No.],
            p.InvoiceDate AS [Purchase Date],
            p.Notes AS Remarks,
            partner.PartnerName AS Supplier
        FROM Purchase p
        LEFT JOIN Partners partner ON p.PartnerID = partner.PartnerID
        WHERE 1=1
        AND ISNULL(p.PurchaseStatusID, 0) <> 9101  -- ✅ NEW: Exclude status 9101
    """

    params = []

    # =========================
    # SUPPLIER FILTER
    # =========================
    if supplier_id and supplier_id != 'All':
        query += " AND p.PartnerID = ?"
        params.append(supplier_id)

    today = date.today()

    # =========================
    # DATE FILTER LOGIC (FIXED)
    # =========================
    try:
        # ✔ ALWAYS PRIORITIZE MANUAL RANGE FIRST
        if date_from and date_to:
            df = datetime.strptime(date_from, '%Y-%m-%d').date()
            dt = datetime.strptime(date_to, '%Y-%m-%d').date()

            query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])

        # ✔ ONLY IF NO MANUAL RANGE
        elif date_rng and date_rng not in ['na', 'allDates', '']:

            if date_rng == 'today':
                query += " AND CAST(p.InvoiceDate AS DATE) = ?"
                params.append(today)

            elif date_rng in ['thisWeek', 'weekToDate']:
                start = today - timedelta(days=today.weekday())
                query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                params.extend([start, today])

            elif date_rng in ['thisMonth', 'monthToDate']:
                start = today.replace(day=1)
                query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                params.extend([start, today])

            elif date_rng in ['thisYear', 'yearToDate']:
                start = today.replace(month=1, day=1)
                query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                params.extend([start, today])

            elif date_rng == 'lastMonth':
                first_this_month = today.replace(day=1)
                last_month_end = first_this_month - timedelta(days=1)
                last_month_start = last_month_end.replace(day=1)

                query += " AND CAST(p.InvoiceDate AS DATE) BETWEEN ? AND ?"
                params.extend([last_month_start, last_month_end])

    except ValueError:
        flash("Invalid date format", "error")

    # =========================
    # FINAL ORDERING
    # =========================
    query += " ORDER BY p.InvoiceDate DESC, p.InvoiceNo DESC"

    # =========================
    # SHOW REPORT LOGIC
    # =========================
    show_report = any([
        supplier_id,
        date_rng,
        date_from,
        date_to,
        filters.get('page')
    ])

    # =========================
    # EXECUTE REPORT
    # =========================
    if show_report:
        try:

            count_query = f"""
                SELECT COUNT(*) FROM ({query.rsplit('ORDER BY',1)[0]}) AS sub
            """

            pagination = paginate_query(
                cursor,
                query,
                count_query,
                params,
                page,
                per_page=50
            )

            report_data = pagination['results']

            # =========================
            # DETAIL LINES
            # =========================
            if report_data:

                purchase_ids = [str(r['PurchaseID']) for r in report_data]
                placeholders = ",".join("?" for _ in purchase_ids)

                detail_query = f"""
                    SELECT 
                        pd.PurchaseID,
                        pr.ProductName AS ItemDescription,
                        pd.Quantity,
                        pd.UnitPrice,
                        pd.DiscountAmount,
                        (pd.Quantity * pd.UnitPrice - ISNULL(pd.DiscountAmount,0)) AS Amount
                    FROM PurchaseDetails pd
                    LEFT JOIN Products pr ON pd.ProductID = pr.ProductID
                    WHERE pd.PurchaseID IN ({placeholders})
                """

                cursor.execute(detail_query, purchase_ids)

                columns = [c[0] for c in cursor.description]
                details = [dict(zip(columns, row)) for row in cursor.fetchall()]

                grouped = {}
                for d in details:
                    grouped.setdefault(d['PurchaseID'], []).append(d)

                for row in report_data:
                    row['Details'] = grouped.get(row['PurchaseID'], [])
                    row['TotalQty'] = sum(d['Quantity'] or 0 for d in row['Details'])
                    row['TotalAmount'] = sum(d['Amount'] or 0 for d in row['Details'])

            # =========================
            # FILTER STATE BACK TO UI
            # =========================
            selected_filters = {
                'dateFrom': date_from,
                'dateTo': date_to,
                'supplier': supplier_id or 'All',
                'dateRange': date_rng
            }

            conn.close()

            return render_template(
                'reports/purchase_order_supplier.html',
                suppliers=suppliers,
                report_data=report_data,
                selected_filters=selected_filters,
                show_report=True,
                page=page,
                total_pages=pagination['total_pages'],
                total_records=pagination['total_records'],
                start_index=pagination['start_index'],
                end_index=pagination['end_index']
            )

        except Exception as e:
            flash(f"Database error: {e}", "error")

    conn.close()

    # =========================
    # DEFAULT RENDER
    # =========================
    return render_template(
        'reports/purchase_order_supplier.html',
        suppliers=suppliers,
        report_data=[],
        selected_filters=default_filters,
        show_report=False,
        page=1,
        total_pages=1,
        total_records=0,
        start_index=0,
        end_index=0
    )


@reports_bp.route('/reports/purchase-order-summary-by-product', methods=['GET', 'POST'])
@login_required
def purchase_order_summary_product():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/purchase_order_summary_product.html', 
                              customers=[], 
                              report_data=[], 
                              selected_filters={}, 
                              totals={}, 
                              show_report=False)

    cursor = conn.cursor()

    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerTypeID = 15")
        suppliers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching suppliers: {str(e)}", 'error')
        suppliers = []

    default_filters = {
        'supplier': 'All',
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }

    default_totals = {
        'QtyOrdered': 0,
        'QtyInvoiced': 0,
        'GST': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    filters = request.args

    supplier_id = filters.get('supplier', '').strip()
    date_range = filters.get('dateRange', '').strip()
    date_from = filters.get('dateFrom', '').strip()
    date_to = filters.get('dateTo', '').strip()

    show_report = 'supplier' in filters or 'dateRange' in filters or 'dateFrom' in filters or 'dateTo' in filters or 'page' in filters


    if show_report:
        today = datetime.now().date()
        query = """
            SELECT 
                p.PurchaseID AS [Bill No.],
                pr.PartnerName AS [Supplier],
                prod.ProductName AS [Product],
                pd.UnitPrice AS [Unit Price],
                p.TotalAmount AS [Total],
                p.TaxAmount AS GST,
                SUM(pd.Quantity) AS [Qty Ordered],
                p.BalanceAmount AS [Balance]
            FROM dbo.Purchase p
            JOIN dbo.Partners pr ON p.PartnerID = pr.PartnerID
            LEFT JOIN dbo.PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
            LEFT JOIN Products prod ON pd.ProductID = prod.ProductID
            WHERE 1=1
        """
        params = []

        if supplier_id and supplier_id.lower() != 'all' and supplier_id.isdigit():
            query += " AND p.PartnerID = ?"
            params.append(int(supplier_id))

        if date_range and date_range != 'selectDate' and date_range != 'allDates':
            if date_range == 'today':
                query += " AND CAST(p.Date AS DATE) = ?"
                params.append(today)
                date_from = date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisWeek':
                week_start = today - timedelta(days=today.weekday())
                query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([week_start, today])
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'weekToDate':
                week_start = today - timedelta(days=today.weekday())
                query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(week_start)
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisMonth':
                month_start = today.replace(day=1)
                query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([month_start, today])
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'monthToDate':
                month_start = today.replace(day=1)
                query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(month_start)
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisYear':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([year_start, today])
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'yearToDate':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(year_start)
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'selectDate' and date_from and date_to:
            try:
                date_from_dt = datetime.strptime(date_from, '%Y-%m-%d').date()
                date_to_dt = datetime.strptime(date_to, '%Y-%m-%d').date()
                query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([date_from_dt, date_to_dt])
            except ValueError:
                flash("Invalid date format. Use YYYY-MM-DD.", "error")
                date_from = date_to = ''

        query += """
            GROUP BY p.PurchaseID, p.InvoiceNO, p.Date, p.TotalAmount, 
                     p.TaxAmount, p.BalanceAmount, pr.PartnerName, 
                     prod.ProductName, pd.UnitPrice
            ORDER BY p.Date DESC
        """

        try:
            page = int(request.args.get('page', 1))
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"

            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)
            report_data = pagination_result['results']

            for row in report_data:
                row['Qty Invoiced'] = row['Qty Ordered'] or 0

            totals = {
                'QtyOrdered': sum(int(row['Qty Ordered']) for row in report_data if row['Qty Ordered'] is not None),
                'QtyInvoiced': sum(int(row['Qty Invoiced']) for row in report_data if row['Qty Invoiced'] is not None),
                'GST': sum(float(row['GST'] or 0.0) for row in report_data),
                'Total': sum(float(row['Total'] or 0.0) for row in report_data),
                'Balance': sum(float(row['Balance'] or 0.0) for row in report_data)
            }

            supplier_name = "All Suppliers"
            if supplier_id and supplier_id.lower() != "all":
                try:
                    cursor.execute("SELECT PartnerName FROM Partners WHERE PartnerID = ?", supplier_id)
                    result = cursor.fetchone()
                    if result:
                        supplier_name = result[0]
                except pyodbc.Error:
                    supplier_name = "Unknown Supplier"

            selected_filters = {
                'supplier': supplier_id,
                'supplier_name': supplier_name,
                'dateRange': date_range,
                'dateFrom': date_from,
                'dateTo': date_to
            }

            return render_template('reports/purchase_order_summary_product.html',
                                   suppliers=suppliers,
                                   report_data=report_data,
                                   selected_filters=selected_filters,
                                   totals=totals,
                                   show_report=True,
                                   page=page,
                                   total_pages=pagination_result['total_pages'],
                                   total_records=pagination_result['total_records'],
                                   start_index=pagination_result['start_index'],
                                   end_index=pagination_result['end_index'])

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')

    conn.close()
    return render_template('reports/purchase_order_summary_product.html',
                           suppliers=suppliers,
                           report_data=[],
                           selected_filters=default_filters,
                           totals=default_totals,
                           show_report=False,
                           page=1,
                           total_pages=1,
                           total_records=0,
                           start_index=0,
                           end_index=0)


@reports_bp.route('/reports/purchase-order-summary-by-supplier', methods=['GET', 'POST'])
@login_required
def purchase_order_summary_supplier():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/purchase_order_summary_supplier.html', 
                              suppliers=[], 
                              report_data=[], 
                              selected_filters={}, 
                              totals={}, 
                              show_report=False)

    cursor = conn.cursor()

    # Fetch suppliers for dropdown
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerTypeID = 15")
        suppliers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching suppliers: {str(e)}", 'error')
        suppliers = []

    default_filters = {
        'suppliers': 'all',
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }

    default_totals = {
        'QtyOrdered': 0,
        'QtyInvoiced': 0,
        'GST': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    filters = request.form if request.method == 'POST' else request.args
    supplier_id = filters.get('supplier', 'all').strip()

    date_range = filters.get('dateRange', '').strip()
    date_from = filters.get('dateFrom', '').strip()
    date_to = filters.get('dateTo', '').strip()

    # Base query
    base_query = """
        SELECT 
            p.PurchaseID AS [Bill No.],
            p.InvoiceNO AS [A/C No.],
            p.Date AS [Date],
            p.TotalAmount AS [Total],
            p.TaxAmount AS GST,
            SUM(pd.Quantity) AS [Qty Ordered],
            p.BalanceAmount AS [Balance]
        FROM dbo.Purchase p
        JOIN dbo.Partners pr ON p.PartnerID = pr.PartnerID
        LEFT JOIN dbo.PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
        WHERE 1=1
    """
    params = []

    if supplier_id.isdigit():
        base_query += " AND p.PartnerID = ?"
        params.append(int(supplier_id))

    today = datetime.now().date()

    if date_range and date_range != 'allDates':
        try:
            if date_range == 'today':
                base_query += " AND CAST(p.Date AS DATE) = ?"
                params.append(today)
                date_from = date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisWeek':
                week_start = today - timedelta(days=today.weekday())
                base_query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([week_start, today])
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'weekToDate':
                week_start = today - timedelta(days=today.weekday())
                base_query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(week_start)
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisMonth':
                month_start = today.replace(day=1)
                base_query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([month_start, today])
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'monthToDate':
                month_start = today.replace(day=1)
                base_query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(month_start)
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisYear':
                year_start = today.replace(month=1, day=1)
                base_query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([year_start, today])
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'yearToDate':
                year_start = today.replace(month=1, day=1)
                base_query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(year_start)
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'lastMonth':
                first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
                last_day_last_month = today.replace(day=1) - timedelta(days=1)
                base_query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([first_day_last_month, last_day_last_month])
                date_from = first_day_last_month.strftime('%Y-%m-%d')
                date_to = last_day_last_month.strftime('%Y-%m-%d')

            elif date_range == 'lastMonthToDate':
                first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
                base_query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([first_day_last_month, today])
                date_from = first_day_last_month.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')

        except Exception:
            pass
    elif date_range == 'selectDate' and date_from and date_to:
        try:
            df = datetime.strptime(date_from, '%Y-%m-%d').date()
            dt = datetime.strptime(date_to, '%Y-%m-%d').date()
            base_query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])
        except ValueError:
            flash("Invalid date format", "error")

    base_query += " GROUP BY p.PurchaseID, p.InvoiceNO, p.Date, p.TotalAmount, p.TaxAmount, p.BalanceAmount"
    base_query += " ORDER BY p.Date DESC"

    count_query = f"SELECT COUNT(*) FROM ({base_query.rsplit('ORDER BY', 1)[0]}) AS subquery"

    page = int(request.args.get('page', 1))

    show_report = request.method == 'POST' or request.args.get('page')

    if show_report:
        try:
            pagination_result = paginate_query(cursor, base_query, count_query, params, page, per_page=50)
            report_data = pagination_result['results']
            for row in report_data:
                row['Qty Invoiced'] = row['Qty Ordered'] if row['Qty Ordered'] else 0

            totals = {
                'QtyOrdered': sum(int(r['Qty Ordered']) for r in report_data if r['Qty Ordered']),
                'QtyInvoiced': sum(int(r['Qty Invoiced']) for r in report_data),
                'GST': sum(float(r['GST'] or 0.0) for r in report_data),
                'Total': sum(float(r['Total'] or 0.0) for r in report_data),
                'Balance': sum(float(r['Balance'] or 0.0) for r in report_data)
            }

            supplier_name = "All Suppliers"
            if supplier_id and supplier_id.lower() != 'all':
                cursor.execute("SELECT PartnerName FROM Partners WHERE PartnerID = ?", supplier_id)
                result = cursor.fetchone()
                if result:
                    supplier_name = result[0]

            selected_filters = {
                'supplier': supplier_id,
                'supplier_name': supplier_name,
                'dateRange': date_range,
                'dateFrom': date_from,
                'dateTo': date_to
            }


            conn.close()
            return render_template('reports/purchase_order_summary_supplier.html',
                                   suppliers=suppliers,
                                   report_data=report_data,
                                   selected_filters=selected_filters,
                                   totals=totals,
                                   show_report=True,
                                   page=page,
                                   total_pages=pagination_result['total_pages'],
                                   total_records=pagination_result['total_records'],
                                   start_index=pagination_result['start_index'],
                                   end_index=pagination_result['end_index'])
        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    conn.close()
    return render_template('reports/purchase_order_summary_supplier.html',
                           suppliers=suppliers,
                           report_data=[],
                           selected_filters=default_filters,
                           totals=default_totals,
                           show_report=False,
                           page=1,
                           total_pages=1,
                           total_records=0,
                           start_index=0,
                           end_index=0)


@reports_bp.route('/reports/supplier-list', methods=['GET', 'POST'])
@login_required
def supplier_list_reports():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/supplier_list_reports.html',
                               customers=[],
                               selected_filters={},
                               show_report=False,
                               page=1,
                               total_pages=1,
                               total_records=0,
                               start_index=0,
                               end_index=0)

    cursor = conn.cursor()
    default_filters = {
        'statusOptions': 'All'
    }

    filters = request.form if request.method == 'POST' else request.args
    status = filters.get('statusOptions', '').strip()
    page = int(request.args.get('page', 1))

    base_query = """
        SELECT 
            PartyOldCode AS [Party Old Code],
            PartnerName AS [Name],
            ContactNo AS [Contact Number],
            City AS [City],
            Address AS [Address],
            Email AS [Email],
            StatusID AS [Status]
        FROM dbo.Partners
        WHERE PartnerTypeID = 15
    """
    count_query = """
        SELECT COUNT(*) 
        FROM dbo.Partners
        WHERE PartnerTypeID = 15
    """
    params = []

    if status and status != '':
        status_lower = status.lower()
        if status_lower in ['active', 'archive', 'deleted', 'blocked']:
            base_query += f" AND Status = ?"
            count_query += f" AND Status = ?"
            params.append(status.capitalize())

    base_query += " ORDER BY PartnerName"

    try:
        pagination_result = paginate_query(cursor, base_query, count_query, params, page, per_page=50)
        customers = pagination_result['results']
        selected_filters = {
            'statusOptions': 'All' if not status else status.capitalize()
        }

        if not customers:
            flash("No data found for the selected filters.", "warning")

        conn.close()
        return render_template('reports/supplier_list_reports.html',
                               customers=customers,
                               selected_filters=selected_filters,
                               show_report=True,
                               page=page,
                               total_pages=pagination_result['total_pages'],
                               total_records=pagination_result['total_records'],
                               start_index=pagination_result['start_index'],
                               end_index=pagination_result['end_index'])
    except pyodbc.Error as e:
        flash(f"Database error: {str(e)}", 'error')
        conn.close()
        return render_template('reports/supplier_list_reports.html',
                               customers=[],
                               selected_filters=default_filters,
                               show_report=False,
                               page=1,
                               total_pages=1,
                               total_records=0,
                               start_index=0,
                               end_index=0)


@reports_bp.route('/reports/supplier-opening-balance', methods=['GET', 'POST'])
@login_required
def supplier_opening_balance():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/supplier_opening_balance.html', 
                              customers=[],
                              report_data=[],
                              selected_filters={},
                              totals={},
                              show_report=False)

    cursor = conn.cursor()

    # Fetch suppliers for dropdown
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Supplier'")
        customers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching suppliers: {str(e)}", 'error')
        customers = []

    # Default values
    default_filters = {
        'customers': 'All',
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }
    default_totals = {
        'OpeningBalance': 0.00
    }

    if request.method == 'POST':
        customer_id = request.form.get('customers', '').strip()
        date_range = request.form.get('dateRange', '').strip()
        date_from = request.form.get('dateFrom', '').strip()
        date_to = request.form.get('dateTo', '').strip()

        if not customer_id:
            flash("Please select a supplier.", "error")
            conn.close()
            return render_template('reports/supplier_opening_balance.html',
                                  customers=customers,
                                  report_data=[],
                                  selected_filters=default_filters,
                                  totals=default_totals,
                                  show_report=False)

        # Query to fetch the opening balance for the selected supplier
        # Note: The OpeningBalance in Partners is a cumulative field and does not account for date range.
        # To apply date range, we would need a Transactions table to calculate the balance before date_from.
        query = """
            SELECT 
                PartnerName AS [Supplier],
                COALESCE(OpeningBalance, 0) AS [Opening Balance]
            FROM dbo.Partners
            WHERE PartnerType = 'Supplier' AND PartnerID = ?
        """
        params = [customer_id]

        try:
            cursor.execute(query, params)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(columns, row)) for row in rows]

            if not report_data:
                flash("No data found for the selected supplier.", "warning")

            # Calculate totals (in this case, it's just one row, but we sum for consistency)
            totals = {
                'OpeningBalance': sum(float(row['Opening Balance']) for row in report_data) if report_data else 0.00
            }

            # Selected filters for display
            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All'
            selected_filters = {
                'customers': customer_name,
                'dateRange': date_range if date_range else 'selectDate',
                'dateFrom': date_from or 'N/A',
                'dateTo': date_to or 'N/A'
            }

            # Apply date range filter (placeholder for future transaction-level query)
            today = datetime.now().date()

            if date_range and date_range != 'selectDate' and date_range != 'allDates':
                if date_range == 'today':
                    date_from = today.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')
                elif date_range == 'thisWeek':
                    week_start = today - datetime.timedelta(days=today.weekday())
                    date_from = week_start.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')
                elif date_range == 'weekToDate':
                    week_start = today - datetime.timedelta(days=today.weekday())
                    date_from = week_start.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')
                elif date_range == 'thisMonth':
                    month_start = today.replace(day=1)
                    date_from = month_start.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')
                elif date_range == 'monthToDate':
                    month_start = today.replace(day=1)
                    date_from = month_start.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')
                elif date_range == 'thisYear':
                    year_start = today.replace(month=1, day=1)
                    date_from = year_start.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')
                elif date_range == 'yearToDate':
                    year_start = today.replace(month=1, day=1)
                    date_from = year_start.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')
                # Update selected_filters with the calculated date range
                selected_filters['dateFrom'] = date_from
                selected_filters['dateTo'] = date_to

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')
            report_data = []
            totals = default_totals
            selected_filters = default_filters

        conn.close()
        return render_template('reports/supplier_opening_balance.html',
                              customers=customers,
                              report_data=report_data,
                              selected_filters=selected_filters,
                              totals=totals,
                              show_report=True)

    conn.close()
    return render_template('reports/supplier_opening_balance.html',
                          customers=customers,
                          report_data=[],
                          selected_filters=default_filters,
                          totals=default_totals,
                          show_report=False)


@reports_bp.route('/reports/supplier-statement-bill-detail', methods=['GET', 'POST'])
@login_required
def supplier_statement_bill_detail():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/supplier_statement_bill_detail.html', 
                              customers=[],
                              report_data=[],
                              selected_filters={},
                              totals={},
                              show_report=False)

    cursor = conn.cursor()

    # Default values
    default_filters = {
        'customers': 'All',
        'statusOptions': 'All',
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }
    default_totals = {
        'Debit Amount': 0.00,
        'Credit Amount': 0.00,
        'Balance': 0.00
    }

    # Initialize customers list
    customers = []

    if request.method == 'POST':
        customer_id = request.form.get('customers', '').strip()
        status = request.form.get('statusOptions', '').strip()
        date_range = request.form.get('dateRange', '').strip()
        date_from = request.form.get('dateFrom', '').strip()
        date_to = request.form.get('dateTo', '').strip()

        # Fetch suppliers for dropdown, filtered by status
        try:
            supplier_query = "SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Supplier'"
            if status and status != '':
                if status == 'active':
                    supplier_query += " AND Status = 'Active'"
                elif status == 'archive':
                    supplier_query += " AND Status = 'Archive'"
                elif status == 'deleted':
                    supplier_query += " AND Status = 'Deleted'"
                elif status == 'blocked':
                    supplier_query += " AND Status = 'Blocked'"
            supplier_query += " ORDER BY PartnerName"
            cursor.execute(supplier_query)
            customers = cursor.fetchall()
        except pyodbc.Error as e:
            flash(f"Database error fetching suppliers: {str(e)}", 'error')
            customers = []

        if not customer_id:
            flash("Please select a supplier.", "error")
            conn.close()
            return render_template('reports/supplier_statement_bill_detail.html',
                                  customers=customers,
                                  report_data=[],
                                  selected_filters={
                                      'customers': 'All',
                                      'statusOptions': 'All' if not status else status.capitalize(),
                                      'dateRange': date_range if date_range else 'selectDate',
                                      'dateFrom': date_from or 'N/A',
                                      'dateTo': date_to or 'N/A'
                                  },
                                  totals=default_totals,
                                  show_report=False)

        # Base query to fetch purchase transactions for the selected supplier
        query = """
            SELECT 
                p.PurchaseID AS [Inv No.],
                p.Date AS [Date],
                'Purchase Invoice' AS [Description],
                pr.PartnerName AS [Customer],
                p.TotalAmount AS [Debit Amount],
                0.00 AS [Credit Amount],  -- Placeholder; update with Payments table if available
                p.BalanceAmount AS [Balance]
            FROM dbo.Purchase p
            JOIN dbo.Partners pr ON p.PartnerID = pr.PartnerID
            WHERE pr.PartnerType = 'Supplier' AND p.PartnerID = ?
        """
        params = [customer_id]

        # Apply status filter to the report data
        if status and status != '':
            if status == 'active':
                query += " AND pr.Status = 'Active'"
            elif status == 'archive':
                query += " AND pr.Status = 'Archive'"
            elif status == 'deleted':
                query += " AND pr.Status = 'Deleted'"
            elif status == 'blocked':
                query += " AND pr.Status = 'Blocked'"

        # Apply date filters
        today = datetime.datetime.now().date()
        if date_range and date_range != 'selectDate' and date_range != 'allDates':
            if date_range == 'today':
                query += " AND CAST(p.Date AS DATE) = ?"
                params.append(today)
                date_from = today.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisWeek':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND CAST(p.Date AS DATE) >= ? AND CAST(p.Date AS DATE) <= ?"
                params.extend([week_start, today])
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'weekToDate':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(week_start)
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisMonth':
                month_start = today.replace(day=1)
                query += " AND CAST(p.Date AS DATE) >= ? AND CAST(p.Date AS DATE) <= ?"
                params.extend([month_start, today])
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'monthToDate':
                month_start = today.replace(day=1)
                query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(month_start)
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisYear':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST(p.Date AS DATE) >= ? AND CAST(p.Date AS DATE) <= ?"
                params.extend([year_start, today])
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'yearToDate':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(year_start)
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'selectDate' and date_from and date_to:
            try:
                date_from_dt = datetime.datetime.strptime(date_from, '%Y-%m-%d').date()
                date_to_dt = datetime.datetime.strptime(date_to, '%Y-%m-%d').date()
                query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([date_from_dt, date_to_dt])
            except ValueError:
                flash("Invalid date format. Use YYYY-MM-DD.", "error")
                date_from = ''
                date_to = ''

        # Sort by Date descending
        query += " ORDER BY p.Date DESC"

        try:
            cursor.execute(query, params)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(columns, row)) for row in rows]

            if not report_data:
                flash("No data found for the selected filters.", "warning")

            # Calculate totals
            totals = {
                'Debit Amount': sum(float(row['Debit Amount']) for row in report_data) if report_data else 0.00,
                'Credit Amount': sum(float(row['Credit Amount']) for row in report_data) if report_data else 0.00,
                'Balance': sum(float(row['Balance']) for row in report_data) if report_data else 0.00
            }

            # Selected filters for display
            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All'
            selected_filters = {
                'customers': customer_name,
                'statusOptions': 'All' if not status else status.capitalize(),
                'dateRange': date_range if date_range else 'selectDate',
                'dateFrom': date_from or 'N/A',
                'dateTo': date_to or 'N/A'
            }

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')
            report_data = []
            totals = default_totals
            selected_filters = default_filters

        conn.close()
        return render_template('reports/supplier_statement_bill_detail.html',
                              customers=customers,
                              report_data=report_data,
                              selected_filters=selected_filters,
                              totals=totals,
                              show_report=True)

    # For GET request, fetch all suppliers (no status filter applied initially)
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Supplier' ORDER BY PartnerName")
        customers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching suppliers: {str(e)}", 'error')
        customers = []

    conn.close()
    return render_template('reports/supplier_statement_bill_detail.html',
                          customers=customers,
                          report_data=[],
                          selected_filters=default_filters,
                          totals=default_totals,
                          show_report=False)


@reports_bp.route('/reports/supplier-statement', methods=['GET', 'POST'])
@login_required
def supplier_statement():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/supplier_statement.html',
                               customers=[],
                               report_data=[],
                               selected_filters={},
                               totals={},
                               show_report=False)

    cursor = conn.cursor()

    # Fetch suppliers from the new schema using PartnerTypeID = 15
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerTypeID = 15")
        customers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching suppliers: {str(e)}", 'error')
        customers = []

    # Default filter and total values
    default_filters = {
        'customers': 'All',
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }
    default_totals = {
        'DR': 0.00,
        'CR': 0.00,
        'Balance': 0.00
    }

    if request.method == 'POST':
        customer_id = request.form.get('customers', '').strip()
        date_range = request.form.get('dateRange', '').strip()
        date_from = request.form.get('dateFrom', '').strip()
        date_to = request.form.get('dateTo', '').strip()

        if not customer_id:
            flash("Please select a supplier.", "error")
            conn.close()
            return render_template('reports/supplier_statement.html',
                                   customers=customers,
                                   report_data=[],
                                   selected_filters=default_filters,
                                   totals=default_totals,
                                   show_report=False)

        if customer_id == "All":
            query = """
                SELECT 
                    PartnerName AS [Customer],
                    COALESCE(DebitAmount, 0) AS [DR],
                    COALESCE(CreditAmount, 0) AS [CR],
                    COALESCE(CurrentBalance, 0) AS [Balance]
                FROM dbo.Partners
                WHERE PartnerTypeID = 15
            """
            params = []
        else:
            query = """
                SELECT 
                    PartnerName AS [Customer],
                    COALESCE(DebitAmount, 0) AS [DR],
                    COALESCE(CreditAmount, 0) AS [CR],
                    COALESCE(CurrentBalance, 0) AS [Balance]
                FROM dbo.Partners
                WHERE PartnerTypeID = 15 AND PartnerID = ?
            """
            params = [customer_id]


        try:
            cursor.execute(query, params)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(columns, row)) for row in rows]

            if not report_data:
                flash("No data found for the selected supplier.", "warning")

            totals = {
                'DR': sum(float(row['DR']) for row in report_data),
                'CR': sum(float(row['CR']) for row in report_data),
                'Balance': sum(float(row['Balance']) for row in report_data)
            }

            # Before selected_filters assignment
            customer_name = 'All' if customer_id == 'All' else next((c[1] for c in customers if str(c[0]) == customer_id), 'Unknown')

            selected_filters = {
                'customers': customer_name,
                'dateRange': date_range if date_range else 'selectDate',
                'dateFrom': date_from if date_range == '' else date_from or 'N/A',
                'dateTo': date_to if date_range == '' else date_to or 'N/A'
            }



            # Apply date filter logic (placeholder)
            today = datetime.datetime.now().date()
            if date_range and date_range != 'selectDate' and date_range != 'allDates':
                if date_range == 'today':
                    date_from = date_to = today.strftime('%Y-%m-%d')
                elif date_range in ['thisWeek', 'weekToDate']:
                    week_start = today - datetime.timedelta(days=today.weekday())
                    date_from = week_start.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')
                elif date_range in ['thisMonth', 'monthToDate']:
                    month_start = today.replace(day=1)
                    date_from = month_start.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')
                elif date_range in ['thisYear', 'yearToDate']:
                    year_start = today.replace(month=1, day=1)
                    date_from = year_start.strftime('%Y-%m-%d')
                    date_to = today.strftime('%Y-%m-%d')

                selected_filters['dateFrom'] = date_from
                selected_filters['dateTo'] = date_to

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')
            report_data = []
            totals = default_totals
            selected_filters = default_filters

        conn.close()
        return render_template('reports/supplier_statement.html',
                            customers=customers,
                            report_data=report_data,
                            selected_filters=selected_filters,
                            totals=totals,
                            show_report=bool(report_data and customer_id))


    conn.close()
    return render_template('reports/supplier_statement.html',
                           customers=customers,
                           report_data=[],
                           selected_filters=default_filters,
                           totals=default_totals,
                           show_report=False)


@reports_bp.route('/reports/purchase-bill-by-date', methods=['GET'])
@login_required
def purchase_bill_date():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/purchase_bill_date.html',
                               report_data=[],
                               selected_filters={},
                               totals={},
                               show_report=False,
                               page=1,
                               total_pages=1,
                               total_records=0,
                               start_index=0,
                               end_index=0)

    cursor = conn.cursor()

    # Default filters and totals
    default_filters = {
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }
    default_totals = {
        'SubTotal': 0.00,
        'GST': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    # Extract filters from GET parameters
    date_range = request.args.get('dateRange', '').strip()
    date_from = request.args.get('dateFrom', '').strip()
    date_to = request.args.get('dateTo', '').strip()
    page = int(request.args.get('page', 1))

    # Base SQL query
    query = """
        SELECT 
            p.PurchaseID AS [Bill No.],
            p.Date AS [Date],
            COALESCE(ca.AccountName, 'N/A') AS [A/C No.],
            pr.PartnerName AS Supplier,
            (p.TotalAmount - p.TaxAmount) AS [Sub Total],
            p.TaxAmount AS GST,
            p.TotalAmount AS [Total],
            p.BalanceAmount AS [Balance]
        FROM dbo.Purchase p
        JOIN dbo.Partners pr ON p.PartnerID = pr.PartnerID
        LEFT JOIN dbo.PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
        LEFT JOIN dbo.ChartOfAccounts ca ON pd.AccountID = ca.AccountID
        WHERE 1=1
    """
    params = []

    # Apply date filters
    today = datetime.now().date()
    if date_range and date_range != 'selectDate' and date_range != 'allDates':
        if date_range == 'today':
            query += " AND CAST(p.Date AS DATE) = ?"
            params.append(today)
            date_from = today.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([week_start, today])
            date_from = week_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'weekToDate':
            week_start = today - timedelta(days=today.weekday())
            query += " AND CAST(p.Date AS DATE) >= ?"
            params.append(week_start)
            date_from = week_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([month_start, today])
            date_from = month_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'monthToDate':
            month_start = today.replace(day=1)
            query += " AND CAST(p.Date AS DATE) >= ?"
            params.append(month_start)
            date_from = month_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([year_start, today])
            date_from = year_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'yearToDate':
            year_start = today.replace(month=1, day=1)
            query += " AND CAST(p.Date AS DATE) >= ?"
            params.append(year_start)
            date_from = year_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'lastMonth':
            # First day of last month
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            # Last day of last month
            last_day_last_month = today.replace(day=1) - timedelta(days=1)
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([first_day_last_month, last_day_last_month])
            date_from = first_day_last_month.strftime('%Y-%m-%d')
            date_to = last_day_last_month.strftime('%Y-%m-%d')

        elif date_range == 'lastMonthToDate':
            # First day of last month
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            # Same day last month as today (or last day if today exceeds month length)
            try:
                same_day_last_month = today.replace(month=today.month-1)
            except ValueError:
                # For January -> month=0
                prev_month_last_day = today.replace(day=1) - timedelta(days=1)
                same_day_last_month = prev_month_last_day
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([first_day_last_month, same_day_last_month])
            date_from = first_day_last_month.strftime('%Y-%m-%d')
            date_to = same_day_last_month.strftime('%Y-%m-%d')

    elif date_range == 'selectDate' and date_from and date_to:
        try:
            date_from_dt = datetime.strptime(date_from, '%Y-%m-%d').date()
            date_to_dt = datetime.strptime(date_to, '%Y-%m-%d').date()
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([date_from_dt, date_to_dt])
        except ValueError:
            flash("Invalid date format. Use YYYY-MM-DD.", "error")
            date_from = ''
            date_to = ''

    query += " ORDER BY p.Date DESC"

    # Decide whether to show report based on presence of filters
    show_report = any([date_range, date_from, date_to])

    if show_report:
        try:
            # Prepare count query for pagination
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"

            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)
            report_data = pagination_result['results']

            totals = {
                'SubTotal': sum(float(row['Sub Total'] or 0) for row in report_data),
                'GST': sum(float(row['GST'] or 0) for row in report_data),
                'Total': sum(float(row['Total'] or 0) for row in report_data),
                'Balance': sum(float(row['Balance'] or 0) for row in report_data)
            }

            selected_filters = {
                'dateRange': date_range if date_range else 'selectDate',
                'dateFrom': date_from or '',
                'dateTo': date_to or ''
            }

            conn.close()
            return render_template('reports/purchase_bill_date.html',
                                   report_data=report_data,
                                   selected_filters=selected_filters,
                                   totals=totals,
                                   show_report=True,
                                   page=page,
                                   total_pages=pagination_result['total_pages'],
                                   total_records=pagination_result['total_records'],
                                   start_index=pagination_result['start_index'],
                                   end_index=pagination_result['end_index'])

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')

    # Default fallback: no report
    conn.close()
    return render_template('reports/purchase_bill_date.html',
                           report_data=[],
                           selected_filters=default_filters,
                           totals=default_totals,
                           show_report=False,
                           page=1,
                           total_pages=1,
                           total_records=0,
                           start_index=0,
                           end_index=0)


@reports_bp.route('/reports/purchase-bill-by-supplier', methods=['GET', 'POST'])
@login_required
def purchase_bill_supplier():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/purchase_bill_supplier.html',
                               customers=[],
                               report_data=[],
                               selected_filters={},
                               totals={},
                               show_report=False,
                               page=1,
                               total_pages=1,
                               total_records=0,
                               start_index=0,
                               end_index=0)

    cursor = conn.cursor()

    # Fetch suppliers for dropdown
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerTypeID = 15")
        customers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching suppliers: {str(e)}", 'error')
        customers = []

    default_filters = {
        'customers': 'All',
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }
    default_totals = {
        'SubTotal': 0.00,
        'GST': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    # Handle both POST (filter form) and GET (pagination)
    customer_id = request.form.get('customers') if request.method == 'POST' else request.args.get('customers')
    date_range = request.form.get('dateRange') if request.method == 'POST' else request.args.get('dateRange')
    date_from = request.form.get('dateFrom') if request.method == 'POST' else request.args.get('dateFrom')
    date_to = request.form.get('dateTo') if request.method == 'POST' else request.args.get('dateTo')
    page = int(request.args.get('page', 1))

    # Base query
    query = """
        SELECT 
            p.PurchaseID AS [Bill No.],
            p.Date AS [Date],
            COALESCE(ca.AccountName, 'N/A') AS [A/C No.],
            (p.TotalAmount - p.TaxAmount) AS [Sub Total],
            p.TaxAmount AS GST,
            p.TotalAmount AS [Total],
            p.BalanceAmount AS [Balance]
        FROM dbo.Purchase p
        JOIN dbo.Partners pr ON p.PartnerID = pr.PartnerID
        LEFT JOIN dbo.PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
        LEFT JOIN dbo.ChartOfAccounts ca ON pd.AccountID = ca.AccountID
        WHERE 1=1
    """
    params = []

    today = datetime.now().date()

    # Supplier filter
    if customer_id and customer_id != '':
        query += " AND p.PartnerID = ?"
        params.append(customer_id)

    # Date filters
    if date_range and date_range != 'selectDate' and date_range != 'allDates':
        if date_range == 'today':
            query += " AND CAST(p.Date AS DATE) = ?"
            params.append(today)
            date_from = date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([week_start, today])
            date_from = week_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'weekToDate':
            week_start = today - timedelta(days=today.weekday())
            query += " AND CAST(p.Date AS DATE) >= ?"
            params.append(week_start)
            date_from = week_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([month_start, today])
            date_from = month_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'monthToDate':
            month_start = today.replace(day=1)
            query += " AND CAST(p.Date AS DATE) >= ?"
            params.append(month_start)
            date_from = month_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([year_start, today])
            date_from = year_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'yearToDate':
            year_start = today.replace(month=1, day=1)
            query += " AND CAST(p.Date AS DATE) >= ?"
            params.append(year_start)
            date_from = year_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'lastMonth':
            first_day_this_month = today.replace(day=1)
            last_month_end = first_day_this_month - timedelta(days=1)
            last_month_start = last_month_end.replace(day=1)
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([last_month_start, last_month_end])
            date_from = last_month_start.strftime('%Y-%m-%d')
            date_to = last_month_end.strftime('%Y-%m-%d')

        # Last Month-to-Date
        elif date_range == 'lastMonthToDate':
            first_day_this_month = today.replace(day=1)
            last_month_end = first_day_this_month - timedelta(days=1)
            last_month_start = last_month_end.replace(day=1)
            day_of_month = min(today.day, calendar.monthrange(last_month_start.year, last_month_start.month)[1])
            last_month_to_date = last_month_start + timedelta(days=day_of_month - 1)
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([last_month_start, last_month_to_date])
            date_from = last_month_start.strftime('%Y-%m-%d')
            date_to = last_month_to_date.strftime('%Y-%m-%d')
    elif date_range == 'selectDate' and date_from and date_to:
        try:
            date_from_dt = datetime.strptime(date_from, '%Y-%m-%d').date()
            date_to_dt = datetime.strptime(date_to, '%Y-%m-%d').date()
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([date_from_dt, date_to_dt])
        except ValueError:
            flash("Invalid date format. Use YYYY-MM-DD.", "error")
            date_from = ''
            date_to = ''

    query += " ORDER BY p.Date DESC"

    show_report = any([date_range, date_from, date_to, customer_id])

    if show_report:
        try:
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)
            report_data = pagination_result['results']

            totals = {
                'SubTotal': sum(float(row['Sub Total'] or 0) for row in report_data),
                'GST': sum(float(row['GST'] or 0) for row in report_data),
                'Total': sum(float(row['Total'] or 0) for row in report_data),
                'Balance': sum(float(row['Balance'] or 0) for row in report_data)
            }

            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All'
            selected_filters = {
            'customers': customer_name,
            'customer_id': customer_id or '',  # <- new addition
            'dateRange': date_range or 'selectDate',
            'dateFrom': date_from or '',
            'dateTo': date_to or ''
        }


            conn.close()
            return render_template('reports/purchase_bill_supplier.html',
                                   customers=customers,
                                   report_data=report_data,
                                   selected_filters=selected_filters,
                                   totals=totals,
                                   show_report=True,
                                   page=page,
                                   total_pages=pagination_result['total_pages'],
                                   total_records=pagination_result['total_records'],
                                   start_index=pagination_result['start_index'],
                                   end_index=pagination_result['end_index'])
        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')

    conn.close()
    return render_template('reports/purchase_bill_supplier.html',
                           customers=customers,
                           report_data=[],
                           selected_filters=default_filters,
                           totals=default_totals,
                           show_report=False,
                           page=1,
                           total_pages=1,
                           total_records=0,
                           start_index=0,
                           end_index=0)


@reports_bp.route('/reports/supplier-performance', methods=['GET', 'POST'])
@login_required
def supplier_performance():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/supplier_performance.html', 
                              customers=[],
                              report_data=[],
                              selected_filters={},
                              totals={},
                              show_report=False)

    cursor = conn.cursor()

    # Default values
    default_filters = {
        'customers': 'All',
        'statusOptions': 'All',
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }
    default_totals = {
        'SubTotal': 0.00,
        'GST': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    # Initialize customers list
    customers = []

    if request.method == 'POST':
        customer_id = request.form.get('customers', '').strip()
        status = request.form.get('statusOptions', '').strip()
        date_range = request.form.get('dateRange', '').strip()
        date_from = request.form.get('dateFrom', '').strip()
        date_to = request.form.get('dateTo', '').strip()

        # Fetch suppliers for dropdown, filtered by status
        try:
            supplier_query = "SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Supplier'"
            if status and status != '':
                if status == 'active':
                    supplier_query += " AND Status = 'Active'"
                elif status == 'archive':
                    supplier_query += " AND Status = 'Archive'"
                elif status == 'deleted':
                    supplier_query += " AND Status = 'Deleted'"
                elif status == 'blocked':
                    supplier_query += " AND Status = 'Blocked'"
            supplier_query += " ORDER BY PartnerName"
            cursor.execute(supplier_query)
            customers = cursor.fetchall()
        except pyodbc.Error as e:
            flash(f"Database error fetching suppliers: {str(e)}", 'error')
            customers = []

        if not customer_id:
            flash("Please select a supplier.", "error")
            conn.close()
            return render_template('reports/supplier_performance.html',
                                  customers=customers,
                                  report_data=[],
                                  selected_filters={
                                      'customers': 'All',
                                      'statusOptions': 'All' if not status else status.capitalize(),
                                      'dateRange': date_range if date_range else 'selectDate',
                                      'dateFrom': date_from or 'N/A',
                                      'dateTo': date_to or 'N/A'
                                  },
                                  totals=default_totals,
                                  show_report=False)

        # Base query to fetch purchase transactions for the selected supplier
        # Assume a GST rate of 5% for calculation
        GST_RATE = 0.05
        query = f"""
            SELECT 
                p.PurchaseID AS [Bill No.],
                pr.PartnerName AS [Supplier],
                p.Date AS [Date],
                pr.PartyAccountCode AS [A/C No.],
                (p.TotalAmount / (1 + {GST_RATE})) AS [Sub Total],
                (p.TotalAmount * ({GST_RATE} / (1 + {GST_RATE}))) AS [GST],
                p.TotalAmount AS [Total],
                p.BalanceAmount AS [Balance]
            FROM dbo.Purchase p
            JOIN dbo.Partners pr ON p.PartnerID = pr.PartnerID
            WHERE pr.PartnerType = 'Supplier' AND p.PartnerID = ?
        """
        params = [customer_id]

        # Apply status filter to the report data
        if status and status != '':
            if status == 'active':
                query += " AND pr.Status = 'Active'"
            elif status == 'archive':
                query += " AND pr.Status = 'Archive'"
            elif status == 'deleted':
                query += " AND pr.Status = 'Deleted'"
            elif status == 'blocked':
                query += " AND pr.Status = 'Blocked'"

        # Apply date filters
        today = today = datetime.now().date()  # ✅ CORRECT

        if date_range and date_range != 'selectDate' and date_range != 'allDates':
            if date_range == 'today':
                query += " AND CAST(p.Date AS DATE) = ?"
                params.append(today)
                date_from = today.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisWeek':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND CAST(p.Date AS DATE) >= ? AND CAST(p.Date AS DATE) <= ?"
                params.extend([week_start, today])
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'weekToDate':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(week_start)
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisMonth':
                month_start = today.replace(day=1)
                query += " AND CAST(p.Date AS DATE) >= ? AND CAST(p.Date AS DATE) <= ?"
                params.extend([month_start, today])
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'monthToDate':
                month_start = today.replace(day=1)
                query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(month_start)
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisYear':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST(p.Date AS DATE) >= ? AND CAST(p.Date AS DATE) <= ?"
                params.extend([year_start, today])
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'yearToDate':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST(p.Date AS DATE) >= ?"
                params.append(year_start)
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'selectDate' and date_from and date_to:
            try:
                date_from_dt = datetime.strptime(date_from, '%Y-%m-%d').date()
                date_to_dt = datetime.strptime(date_to, '%Y-%m-%d').date()

                query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
                params.extend([date_from_dt, date_to_dt])

            except ValueError:
                flash("Invalid date format. Use YYYY-MM-DD.", "error")
                date_from = ''
                date_to = ''

        # Sort by Date descending
        query += " ORDER BY p.Date DESC"

        try:
            cursor.execute(query, params)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(columns, row)) for row in rows]

            if not report_data:
                flash("No data found for the selected filters.", "warning")

            # Calculate totals
            totals = {
                'SubTotal': sum(float(row['Sub Total']) for row in report_data) if report_data else 0.00,
                'GST': sum(float(row['GST']) for row in report_data) if report_data else 0.00,
                'Total': sum(float(row['Total']) for row in report_data) if report_data else 0.00,
                'Balance': sum(float(row['Balance']) for row in report_data) if report_data else 0.00
            }

            # Selected filters for display
            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All'
            selected_filters = {
                'customers': customer_name,
                'statusOptions': 'All' if not status else status.capitalize(),
                'dateRange': date_range if date_range else 'selectDate',
                'dateFrom': date_from or 'N/A',
                'dateTo': date_to or 'N/A'
            }

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')
            report_data = []
            totals = default_totals
            selected_filters = default_filters

        conn.close()
        return render_template('reports/supplier_performance.html',
                              customers=customers,
                              report_data=report_data,
                              selected_filters=selected_filters,
                              totals=totals,
                              show_report=True)

    # For GET request, fetch all suppliers (no status filter applied initially)
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Supplier' ORDER BY PartnerName")
        customers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching suppliers: {str(e)}", 'error')
        customers = []

    conn.close()
    return render_template('reports/supplier_performance.html',
                          customers=customers,
                          report_data=[],
                          selected_filters=default_filters,
                          totals=default_totals,
                          show_report=False)


@reports_bp.route('/reports/bill-payment-date', methods=['GET', 'POST'])
@login_required
def bill_payment_date():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/bill_payment_detail.html', 
                              customers=[],
                              report_data=[],
                              selected_filters={},
                              totals={},
                              show_report=False)

    cursor = conn.cursor()

    # Default values
    default_filters = {
        'transactionType': 'All',
        'customers': 'All',
        'statusOptions': 'All',
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }
    default_totals = {
        'SubTotal': 0.00,
        'GST': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    # Initialize customers list
    customers = []

    if request.method == 'POST':
        transaction_type = request.form.get('transactionType', '').strip()
        customer_id = request.form.get('customers', '').strip()
        status = request.form.get('statusOptions', '').strip()
        date_range = request.form.get('dateRange', '').strip()
        date_from = request.form.get('dateFrom', '').strip()
        date_to = request.form.get('dateTo', '').strip()

        # Fetch suppliers for dropdown, filtered by status
        try:
            supplier_query = "SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Supplier'"
            if status and status != '':
                if status == 'active':
                    supplier_query += " AND Status = 'Active'"
                elif status == 'archive':
                    supplier_query += " AND Status = 'Archive'"
                elif status == 'deleted':
                    supplier_query += " AND Status = 'Deleted'"
                elif status == 'blocked':
                    supplier_query += " AND Status = 'Blocked'"
            supplier_query += " ORDER BY PartnerName"
            cursor.execute(supplier_query)
            customers = cursor.fetchall()
        except pyodbc.Error as e:
            flash(f"Database error fetching suppliers: {str(e)}", 'error')
            customers = []

        if not customer_id:
            flash("Please select a supplier.", "error")
            conn.close()
            return render_template('reports/bill_payment_detail.html',
                                  customers=customers,
                                  report_data=[],
                                  selected_filters={
                                      'transactionType': 'All' if not transaction_type else transaction_type,
                                      'customers': 'All',
                                      'statusOptions': 'All' if not status else status.capitalize(),
                                      'dateRange': date_range if date_range else 'selectDate',
                                      'dateFrom': date_from or 'N/A',
                                      'dateTo': date_to or 'N/A'
                                  },
                                  totals=default_totals,
                                  show_report=False)

        if not transaction_type:
            flash("Please select a transaction type.", "error")
            conn.close()
            return render_template('reports/bill_payment_detail.html',
                                  customers=customers,
                                  report_data=[],
                                  selected_filters={
                                      'transactionType': 'All',
                                      'customers': next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All',
                                      'statusOptions': 'All' if not status else status.capitalize(),
                                      'dateRange': date_range if date_range else 'selectDate',
                                      'dateFrom': date_from or 'N/A',
                                      'dateTo': date_to or 'N/A'
                                  },
                                  totals=default_totals,
                                  show_report=False)

        # Base query based on transaction type
        GST_RATE = 0.05  # Assume 5% GST rate for purchases
        if transaction_type == 'SI':  # Purchase Billed
            query = f"""
                SELECT 
                    p.PurchaseID AS [Bill No.],
                    '' AS [RR No.],
                    p.Date AS [Date],
                    pr.PartyAccountCode AS [A/C No.],
                    pr.PartnerName AS [Supplier],
                    (p.TotalAmount / (1 + {GST_RATE})) AS [Sub Total],
                    (p.TotalAmount * ({GST_RATE} / (1 + {GST_RATE}))) AS [GST],
                    p.TotalAmount AS [Total],
                    p.BalanceAmount AS [Balance]
                FROM dbo.Purchase p
                JOIN dbo.Partners pr ON p.PartnerID = pr.PartnerID
                WHERE pr.PartnerType = 'Supplier' AND p.PartnerID = ?
            """
        else:  # Purchase Credit (SC)
            query = """
                SELECT 
                    pm.PaymentID AS [Bill No.],
                    pm.ReceiptNo AS [RR No.],
                    pm.Date AS [Date],
                    pr.PartyAccountCode AS [A/C No.],
                    pr.PartnerName AS [Supplier],
                    pm.Amount AS [Sub Total],
                    0.00 AS [GST],
                    pm.Amount AS [Total],
                    0.00 AS [Balance]
                FROM dbo.Payments pm
                JOIN dbo.Partners pr ON pm.PartnerID = pr.PartnerID
                WHERE pr.PartnerType = 'Supplier' AND pm.PartnerID = ?
            """
        params = [customer_id]

        # Apply status filter to the report data
        if status and status != '':
            if status == 'active':
                query += " AND pr.Status = 'Active'"
            elif status == 'archive':
                query += " AND pr.Status = 'Archive'"
            elif status == 'deleted':
                query += " AND pr.Status = 'Deleted'"
            elif status == 'blocked':
                query += " AND pr.Status = 'Blocked'"

        # Apply date filters
        today = datetime.datetime.now().date()
        if date_range and date_range != 'selectDate' and date_range != 'allDates':
            if date_range == 'today':
                query += " AND CAST({}.Date AS DATE) = ?".format('p' if transaction_type == 'SI' else 'pm')
                params.append(today)
                date_from = today.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisWeek':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND CAST({}.Date AS DATE) >= ? AND CAST({}.Date AS DATE) <= ?".format('p' if transaction_type == 'SI' else 'pm', 'p' if transaction_type == 'SI' else 'pm')
                params.extend([week_start, today])
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'weekToDate':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND CAST({}.Date AS DATE) >= ?".format('p' if transaction_type == 'SI' else 'pm')
                params.append(week_start)
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisMonth':
                month_start = today.replace(day=1)
                query += " AND CAST({}.Date AS DATE) >= ? AND CAST({}.Date AS DATE) <= ?".format('p' if transaction_type == 'SI' else 'pm', 'p' if transaction_type == 'SI' else 'pm')
                params.extend([month_start, today])
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'monthToDate':
                month_start = today.replace(day=1)
                query += " AND CAST({}.Date AS DATE) >= ?".format('p' if transaction_type == 'SI' else 'pm')
                params.append(month_start)
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisYear':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST({}.Date AS DATE) >= ? AND CAST({}.Date AS DATE) <= ?".format('p' if transaction_type == 'SI' else 'pm', 'p' if transaction_type == 'SI' else 'pm')
                params.extend([year_start, today])
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'yearToDate':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST({}.Date AS DATE) >= ?".format('p' if transaction_type == 'SI' else 'pm')
                params.append(year_start)
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'selectDate' and date_from and date_to:
            try:
                date_from_dt = datetime.datetime.strptime(date_from, '%Y-%m-%d').date()
                date_to_dt = datetime.datetime.strptime(date_to, '%Y-%m-%d').date()
                query += " AND CAST({}.Date AS DATE) BETWEEN ? AND ?".format('p' if transaction_type == 'SI' else 'pm')
                params.extend([date_from_dt, date_to_dt])
            except ValueError:
                flash("Invalid date format. Use YYYY-MM-DD.", "error")
                date_from = ''
                date_to = ''

        # Sort by Date descending
        query += " ORDER BY {}.Date DESC".format('p' if transaction_type == 'SI' else 'pm')

        try:
            cursor.execute(query, params)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(columns, row)) for row in rows]

            if not report_data:
                flash("No data found for the selected filters.", "warning")

            # Calculate totals
            totals = {
                'SubTotal': sum(float(row['Sub Total']) for row in report_data) if report_data else 0.00,
                'GST': sum(float(row['GST']) for row in report_data) if report_data else 0.00,
                'Total': sum(float(row['Total']) for row in report_data) if report_data else 0.00,
                'Balance': sum(float(row['Balance']) for row in report_data) if report_data else 0.00
            }

            # Selected filters for display
            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All'
            selected_filters = {
                'transactionType': 'Purchase Billed (PB)' if transaction_type == 'SI' else 'Purchase Credit (SC)',
                'customers': customer_name,
                'statusOptions': 'All' if not status else status.capitalize(),
                'dateRange': date_range if date_range else 'selectDate',
                'dateFrom': date_from or 'N/A',
                'dateTo': date_to or 'N/A'
            }

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')
            report_data = []
            totals = default_totals
            selected_filters = default_filters

        conn.close()
        return render_template('reports/bill_payment_detail.html',
                              customers=customers,
                              report_data=report_data,
                              selected_filters=selected_filters,
                              totals=totals,
                              show_report=True)

    # For GET request, fetch all suppliers (no status filter applied initially)
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Supplier' ORDER BY PartnerName")
        customers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching suppliers: {str(e)}", 'error')
        customers = []

    conn.close()
    return render_template('reports/bill_payment_detail.html',
                          customers=customers,
                          report_data=[],
                          selected_filters=default_filters,
                          totals=default_totals,
                          show_report=False)


@reports_bp.route('/reports/bill-payment-supplier', methods=['GET', 'POST'])
@login_required
def bill_payment_supplier():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/bill_payment_supplier.html', 
                              customers=[],
                              report_data=[],
                              selected_filters={},
                              totals={},
                              show_report=False)

    cursor = conn.cursor()

    # Default values
    default_filters = {
        'transactionType': 'All',
        'customers': 'All',
        'statusOptions': 'All',
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }
    default_totals = {
        'SubTotal': 0.00,
        'GST': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    # Initialize customers list
    customers = []

    if request.method == 'POST':
        transaction_type = request.form.get('transactionType', '').strip()
        customer_id = request.form.get('customers', '').strip()
        status = request.form.get('statusOptions', '').strip()
        date_range = request.form.get('dateRange', '').strip()
        date_from = request.form.get('dateFrom', '').strip()
        date_to = request.form.get('dateTo', '').strip()

        # Fetch suppliers for dropdown, filtered by status
        try:
            supplier_query = "SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Supplier'"
            if status and status != '':
                if status == 'active':
                    supplier_query += " AND Status = 'Active'"
                elif status == 'archive':
                    supplier_query += " AND Status = 'Archive'"
                elif status == 'deleted':
                    supplier_query += " AND Status = 'Deleted'"
                elif status == 'blocked':
                    supplier_query += " AND Status = 'Blocked'"
            supplier_query += " ORDER BY PartnerName"
            cursor.execute(supplier_query)
            customers = cursor.fetchall()
        except pyodbc.Error as e:
            flash(f"Database error fetching suppliers: {str(e)}", 'error')
            customers = []

        if not transaction_type:
            flash("Please select a transaction type.", "error")
            conn.close()
            return render_template('reports/bill_payment_supplier.html',
                                  customers=customers,
                                  report_data=[],
                                  selected_filters={
                                      'transactionType': 'All',
                                      'customers': next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All',
                                      'statusOptions': 'All' if not status else status.capitalize(),
                                      'dateRange': date_range if date_range else 'selectDate',
                                      'dateFrom': date_from or 'N/A',
                                      'dateTo': date_to or 'N/A'
                                  },
                                  totals=default_totals,
                                  show_report=False)

        # Base query based on transaction type
        GST_RATE = 0.05  # Assume 5% GST rate for purchases
        if transaction_type == 'SI':  # Purchase Billed
            query = f"""
                SELECT 
                    pr.PartnerName AS [Supplier],
                    p.PurchaseID AS [Bill No.],
                    '' AS [RR No.],
                    p.Date AS [Date],
                    pr.PartyAccountCode AS [A/C No.],
                    (p.TotalAmount / (1 + {GST_RATE})) AS [Sub Total],
                    (p.TotalAmount * ({GST_RATE} / (1 + {GST_RATE}))) AS [GST],
                    p.TotalAmount AS [Total],
                    p.BalanceAmount AS [Balance]
                FROM dbo.Purchase p
                JOIN dbo.Partners pr ON p.PartnerID = pr.PartnerID
                WHERE pr.PartnerType = 'Supplier'
            """
            params = []
        else:  # Purchase Credit (SC)
            query = """
                SELECT 
                    pr.PartnerName AS [Supplier],
                    pm.PaymentID AS [Bill No.],
                    pm.ReceiptNo AS [RR No.],
                    pm.Date AS [Date],
                    pr.PartyAccountCode AS [A/C No.],
                    pm.Amount AS [Sub Total],
                    0.00 AS [GST],
                    pm.Amount AS [Total],
                    0.00 AS [Balance]
                FROM dbo.Payments pm
                JOIN dbo.Partners pr ON pm.PartnerID = pr.PartnerID
                WHERE pr.PartnerType = 'Supplier'
            """
            params = []

        # Apply supplier filter if a specific supplier is selected
        if customer_id:
            query += " AND pr.PartnerID = ?"
            params.append(customer_id)

        # Apply status filter to the report data
        if status and status != '':
            if status == 'active':
                query += " AND pr.Status = 'Active'"
            elif status == 'archive':
                query += " AND pr.Status = 'Archive'"
            elif status == 'deleted':
                query += " AND pr.Status = 'Deleted'"
            elif status == 'blocked':
                query += " AND pr.Status = 'Blocked'"

        # Apply date filters
        today = datetime.datetime.now().date()
        if date_range and date_range != 'selectDate' and date_range != 'allDates':
            if date_range == 'today':
                query += " AND CAST({}.Date AS DATE) = ?".format('p' if transaction_type == 'SI' else 'pm')
                params.append(today)
                date_from = today.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisWeek':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND CAST({}.Date AS DATE) >= ? AND CAST({}.Date AS DATE) <= ?".format('p' if transaction_type == 'SI' else 'pm', 'p' if transaction_type == 'SI' else 'pm')
                params.extend([week_start, today])
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'weekToDate':
                week_start = today - datetime.timedelta(days=today.weekday())
                query += " AND CAST({}.Date AS DATE) >= ?".format('p' if transaction_type == 'SI' else 'pm')
                params.append(week_start)
                date_from = week_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisMonth':
                month_start = today.replace(day=1)
                query += " AND CAST({}.Date AS DATE) >= ? AND CAST({}.Date AS DATE) <= ?".format('p' if transaction_type == 'SI' else 'pm', 'p' if transaction_type == 'SI' else 'pm')
                params.extend([month_start, today])
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'monthToDate':
                month_start = today.replace(day=1)
                query += " AND CAST({}.Date AS DATE) >= ?".format('p' if transaction_type == 'SI' else 'pm')
                params.append(month_start)
                date_from = month_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'thisYear':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST({}.Date AS DATE) >= ? AND CAST({}.Date AS DATE) <= ?".format('p' if transaction_type == 'SI' else 'pm', 'p' if transaction_type == 'SI' else 'pm')
                params.extend([year_start, today])
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
            elif date_range == 'yearToDate':
                year_start = today.replace(month=1, day=1)
                query += " AND CAST({}.Date AS DATE) >= ?".format('p' if transaction_type == 'SI' else 'pm')
                params.append(year_start)
                date_from = year_start.strftime('%Y-%m-%d')
                date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'selectDate' and date_from and date_to:
            try:
                date_from_dt = datetime.datetime.strptime(date_from, '%Y-%m-%d').date()
                date_to_dt = datetime.datetime.strptime(date_to, '%Y-%m-%d').date()
                query += " AND CAST({}.Date AS DATE) BETWEEN ? AND ?".format('p' if transaction_type == 'SI' else 'pm')
                params.extend([date_from_dt, date_to_dt])
            except ValueError:
                flash("Invalid date format. Use YYYY-MM-DD.", "error")
                date_from = ''
                date_to = ''

        # Sort by Supplier, then by Date descending
        query += " ORDER BY pr.PartnerName, {}.Date DESC".format('p' if transaction_type == 'SI' else 'pm')

        try:
            cursor.execute(query, params)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(columns, row)) for row in rows]

            if not report_data:
                flash("No data found for the selected filters.", "warning")

            # Calculate totals
            totals = {
                'SubTotal': sum(float(row['Sub Total']) for row in report_data) if report_data else 0.00,
                'GST': sum(float(row['GST']) for row in report_data) if report_data else 0.00,
                'Total': sum(float(row['Total']) for row in report_data) if report_data else 0.00,
                'Balance': sum(float(row['Balance']) for row in report_data) if report_data else 0.00
            }

            # Selected filters for display
            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All') if customer_id else 'All'
            selected_filters = {
                'transactionType': 'Purchase Billed (PB)' if transaction_type == 'SI' else 'Purchase Credit (SC)',
                'customers': customer_name,
                'statusOptions': 'All' if not status else status.capitalize(),
                'dateRange': date_range if date_range else 'selectDate',
                'dateFrom': date_from or 'N/A',
                'dateTo': date_to or 'N/A'
            }

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')
            report_data = []
            totals = default_totals
            selected_filters = default_filters

        conn.close()
        return render_template('reports/bill_payment_supplier.html',
                              customers=customers,
                              report_data=report_data,
                              selected_filters=selected_filters,
                              totals=totals,
                              show_report=True)

    # For GET request, fetch all suppliers (no status filter applied initially)
    try:
        cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Supplier' ORDER BY PartnerName")
        customers = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f"Database error fetching suppliers: {str(e)}", 'error')
        customers = []

    conn.close()
    return render_template('reports/bill_payment_supplier.html',
                          customers=customers,
                          report_data=[],
                          selected_filters=default_filters,
                          totals=default_totals,
                          show_report=False)


@reports_bp.route('/reports/unpaid-sale-inv-customer', methods=['GET', 'POST'])
@login_required
def unpaid_sale_inv_customer():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Always load customers for the dropdown
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
    customers = cursor.fetchall()
    conn.close()

    show_report = False
    report_data = []
    totals = {'Sub Total': 0, 'GST': 0, 'Total': 0, 'Balance': 0}

    # Default filters
    selected_filters = {
        'transactionType': 'all',   # all, SI, SC
        'customers':        'all',   # all or PartnerID
        'dateRange':        'allDates',  # allDates, today, thisWeek, thisMonth, thisYear, custom
        'dateFrom':         '',
        'dateTo':           ''
    }

    if request.method == 'POST':
        show_report = True

        # 1) Read form inputs (use 'all' or 'allDates' defaults)
        tx_type   = request.form.get('transactionType', 'all')
        cust_id   = request.form.get('customers', 'all')
        preset    = request.form.get('dateRange', 'allDates')
        date_from = request.form.get('dateFrom', '').strip()
        date_to   = request.form.get('dateTo',   '').strip()

        # 2) Update selected_filters for the template
        selected_filters.update({
            'transactionType': tx_type,
            'customers':        cust_id,
            'dateRange':        preset,
            'dateFrom':         date_from,
            'dateTo':           date_to
        })

        # 3) Compute date_from/date_to for presets (except custom/allDates)
        today = datetime.date.today()
        if preset == 'today':
            date_from = date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - datetime.timedelta(days=today.weekday())
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            # no date filter
            date_from = date_to = None
        # else preset == 'custom', use whatever the user entered

        # Reflect any computed dates back into the filters
        if date_from and date_to:
            selected_filters['dateFrom'] = date_from
            selected_filters['dateTo']   = date_to

        # 4) Build the SQL
        query = """
            SELECT 
              s.InvoiceNo       AS [Inv. No.],
              CONVERT(varchar(10), s.InvoiceDate, 23) AS [Date],
              c.AccountID       AS [A/C No.],
              (s.TotalInvoiceAmount - ISNULL(s.TaxAmount,0)) AS [Sub Total],
              ISNULL(s.TaxAmount,0)                   AS [GST],
              s.TotalInvoiceAmount                   AS [Total],
              s.BalanceAmount                        AS [Balance]
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            LEFT JOIN ChartOfAccounts c ON s.AccountID = c.AccountID
            WHERE s.IsPaid = 0
        """
        params = []

        # 5) Transaction type filter
        if tx_type == 'SI':
            query += " AND s.ModeOfPayment != 'Credit'"
        elif tx_type == 'SC':
            query += " AND s.ModeOfPayment = 'Credit'"
        # if 'all', skip

        # 6) Customer filter
        if cust_id != 'all':
            query += " AND s.PartnerID = ?"
            params.append(int(cust_id))

        # 7) Date filter
        if date_from and date_to:
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])

        # 8) Execute and fetch
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        cols = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(cols, row)) for row in rows]

        # 9) Compute totals
        totals = {
            'Sub Total': sum(r['Sub Total'] for r in report_data),
            'GST':       sum(r['GST']       for r in report_data),
            'Total':     sum(r['Total']     for r in report_data),
            'Balance':   sum(r['Balance']   for r in report_data),
        }

    # 10) Render template
    return render_template(
        'reports/unpaid_sale_inv_customer.html',
        customers=customers,
        show_report=show_report,
        selected_filters=selected_filters,
        report_data=report_data,
        totals=totals
    )


@reports_bp.route('/reports/part-paid-sale-inv-customer', methods=['GET', 'POST'])
@login_required
def part_paid_sale_inv_customer():
    # 1) Fetch customers for dropdown
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
    customers = cursor.fetchall()
    conn.close()

    # 2) Defaults
    show_report = False
    report_data = []
    totals = {'GST': 0, 'Total': 0, 'Balance': 0}

    selected_filters = {
        'transactionType': 'all',    # all, SI, SC
        'customers':        'all',   # all or PartnerID
        'dateRange':        'allDates',  # allDates, today, thisWeek, thisMonth, thisYear, custom
        'dateFrom':         '',
        'dateTo':           ''
    }

    if request.method == 'POST':
        show_report = True

        # 3) Read form
        tx_type   = request.form.get('transactionType', 'all')
        cust_id   = request.form.get('customers', 'all')
        preset    = request.form.get('dateRange', 'allDates')
        date_from = request.form.get('dateFrom', '').strip()
        date_to   = request.form.get('dateTo',   '').strip()

        selected_filters.update({
            'transactionType': tx_type,
            'customers':        cust_id,
            'dateRange':        preset,
            'dateFrom':         date_from,
            'dateTo':           date_to
        })

        # 4) Compute date range for presets
        today = datetime.date.today()
        if preset == 'today':
            date_from = date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - datetime.timedelta(days=today.weekday())
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            date_from = date_to = None
        # else 'custom' => keep user‑entered

        if date_from and date_to:
            selected_filters['dateFrom'] = date_from
            selected_filters['dateTo']   = date_to

        # 5) Build query: part‑paid = paid > 0 but not fully paid
        query = """
            SELECT
              s.InvoiceNo       AS [Inv. No.],
              CONVERT(varchar(10), s.InvoiceDate, 23) AS [Date],
              c.AccountID       AS [A/C No.],
              ISNULL(s.TaxAmount,0)                   AS [GST],
              s.TotalInvoiceAmount                   AS [Total],
              s.BalanceAmount                        AS [Balance]
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            LEFT JOIN ChartOfAccounts c ON s.AccountID = c.AccountID
            WHERE s.PaidAmount > 0 AND s.BalanceAmount > 0
        """
        params = []

        # 6) Transaction Type filter
        if tx_type == 'SI':
            query += " AND s.ModeOfPayment != 'Credit'"
        elif tx_type == 'SC':
            query += " AND s.ModeOfPayment = 'Credit'"

        # 7) Customer filter
        if cust_id != 'all':
            query += " AND s.PartnerID = ?"
            params.append(int(cust_id))

        # 8) Date filter
        if date_from and date_to:
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])

        # 9) Execute
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        cols = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(cols, row)) for row in rows]

        # 10) Totals
        totals = {
            'GST':     sum(r['GST']     for r in report_data),
            'Total':   sum(r['Total']   for r in report_data),
            'Balance': sum(r['Balance'] for r in report_data),
        }

    return render_template(
        'reports/part_paid_sale_inv_customer.html',
        customers=customers,
        show_report=show_report,
        selected_filters=selected_filters,
        report_data=report_data,
        totals=totals
    )


@reports_bp.route('/reports/sale_recovery_date', methods=['GET', 'POST'])
@login_required
def sale_recovery_date():
    # 1) Fetch customers for the dropdown
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
    customers = cursor.fetchall()
    conn.close()

    # 2) Initialize
    show_report = False
    report_data = []
    totals = {'Amount': 0, 'Discount': 0, 'Total': 0, 'Balance': 0}

    selected_filters = {
        'transactionType': 'all',    # all, SI, SC
        'customers':        'all',   # all or PartnerID
        'dateRange':        'allDates',  # allDates, today, thisWeek, thisMonth, thisYear, custom
        'dateFrom':         '',
        'dateTo':           ''
    }

    if request.method == 'POST':
        show_report = True

        # 3) Read form inputs
        tx_type   = request.form.get('transactionType', 'all')
        cust_id   = request.form.get('customers', 'all')
        preset    = request.form.get('dateRange', 'allDates')
        date_from = request.form.get('dateFrom', '').strip()
        date_to   = request.form.get('dateTo',   '').strip()

        selected_filters.update({
            'transactionType': tx_type,
            'customers':        cust_id,
            'dateRange':        preset,
            'dateFrom':         date_from,
            'dateTo':           date_to
        })

        # 4) Compute date range for presets
        today = datetime.date.today()
        if preset == 'today':
            date_from = date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - datetime.timedelta(days=today.weekday())
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            date_from = date_to = None
        # else preset == 'custom' → use user‑entered date_from/date_to

        if date_from and date_to:
            selected_filters['dateFrom'] = date_from
            selected_filters['dateTo']   = date_to

        # 5) Build SQL for sale recovery (paid > 0, balance > 0)
        query = """
            SELECT
              s.InvoiceNo       AS [Inv. No.],
              p.PartnerName     AS Customer,
              c.AccountID       AS [A/C No.],
              CONVERT(varchar(10), s.SaleDate, 23) AS Date,
              (sd.Quantity * sd.UnitPrice)      AS Amount,
              sd.Discount                       AS Discount,
              (sd.Quantity * sd.UnitPrice - sd.Discount) AS Total,
              s.BalanceAmount                   AS Balance
            FROM Sales s
            JOIN Partners p      ON s.PartnerID    = p.PartnerID
            JOIN SalesDetails sd ON s.SalesID      = sd.SalesID
            LEFT JOIN ChartOfAccounts c ON s.AccountID = c.AccountID
            WHERE s.PaidAmount > 0 AND s.BalanceAmount > 0
        """
        params = []

        # 6) Transaction Type filter
        if tx_type == 'SI':
            query += " AND s.ModeOfPayment != 'Credit'"
        elif tx_type == 'SC':
            query += " AND s.ModeOfPayment = 'Credit'"

        # 7) Customer filter
        if cust_id != 'all':
            query += " AND s.PartnerID = ?"
            params.append(int(cust_id))

        # 8) Date filter
        if date_from and date_to:
            query += " AND s.SaleDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])

        # 9) Execute
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        cols = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(cols, row)) for row in rows]

        # 10) Compute totals
        totals = {
            'Amount':   sum(r['Amount']   for r in report_data),
            'Discount': sum(r['Discount'] for r in report_data),
            'Total':    sum(r['Total']    for r in report_data),
            'Balance':  sum(r['Balance']  for r in report_data),
        }

    # 11) Render
    return render_template(
        'reports/sale_recovery_date.html',
        customers=customers,
        show_report=show_report,
        selected_filters=selected_filters,
        report_data=report_data,
        totals=totals
    )


@reports_bp.route('/reports/sale_recovery_customer', methods=['GET', 'POST'])
@login_required
def sale_recovery_customer():
    # 1) Fetch customers for dropdown
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
    customers = cursor.fetchall()
    conn.close()

    # 2) Initialize
    show_report = False
    report_data = []
    totals = {'Total': 0, 'Balance': 0}

    selected_filters = {
        'transactionType': 'all',    # all, SI, SC
        'customers':        'all',   # all or PartnerID
        'dateRange':        'allDates',  # allDates, today, thisWeek, thisMonth, thisYear, custom
        'dateFrom':         '',
        'dateTo':           ''
    }

    if request.method == 'POST':
        show_report = True

        # 3) Read form inputs
        tx_type   = request.form.get('transactionType', 'all')
        cust_id   = request.form.get('customers', 'all')
        preset    = request.form.get('dateRange', 'allDates')
        date_from = request.form.get('dateFrom', '').strip()
        date_to   = request.form.get('dateTo',   '').strip()

        selected_filters.update({
            'transactionType': tx_type,
            'customers':        cust_id,
            'dateRange':        preset,
            'dateFrom':         date_from,
            'dateTo':           date_to
        })

        # 4) Compute date range for presets
        today = datetime.date.today()
        if preset == 'today':
            date_from = date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - datetime.timedelta(days=today.weekday())
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            date_from = date_to = None
        # else 'custom' → keep user‑entered

        if date_from and date_to:
            selected_filters['dateFrom'] = date_from
            selected_filters['dateTo']   = date_to

        # 5) Build SQL: sale recovery = paid > 0 & balance > 0
        query = """
            SELECT
              s.InvoiceNo       AS [Inv. No.],
              c.AccountID       AS [A/C No.],
              CONVERT(varchar(10), s.SaleDate, 23) AS [Date],
              s.TotalInvoiceAmount                AS [Total],
              s.BalanceAmount                     AS [Balance]
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            LEFT JOIN ChartOfAccounts c ON s.AccountID = c.AccountID
            WHERE s.PaidAmount > 0 AND s.BalanceAmount > 0
        """
        params = []

        # 6) Transaction Type filter
        if tx_type == 'SI':
            query += " AND s.ModeOfPayment != 'Credit'"
        elif tx_type == 'SC':
            query += " AND s.ModeOfPayment = 'Credit'"

        # 7) Customer filter
        if cust_id != 'all':
            query += " AND s.PartnerID = ?"
            params.append(int(cust_id))

        # 8) Date filter
        if date_from and date_to:
            query += " AND s.SaleDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])

        # 9) Execute
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        cols = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(cols, row)) for row in rows]

        # 10) Compute totals
        totals = {
            'Total':   sum(r['Total']   for r in report_data),
            'Balance': sum(r['Balance'] for r in report_data),
        }

    # 11) Render
    return render_template(
        'reports/sale_recovery_customer.html',
        customers=customers,
        show_report=show_report,
        selected_filters=selected_filters,
        report_data=report_data,
        totals=totals
    )


@reports_bp.route('/reports/sale_recovery_inv_detail_date', methods=['GET', 'POST'])
@login_required
def sale_recovery_inv_detail_date():
    # 1) Fetch customers for dropdown
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
    customers = cursor.fetchall()
    conn.close()

    # 2) Initialize
    show_report = False
    report_data = []
    totals = {'Sub Total': 0, 'GST': 0, 'Total': 0, 'Balance': 0}

    selected_filters = {
        'transactionType': 'all',    # all, SI, SC
        'customers':        'all',   # all or PartnerID
        'dateRange':        'allDates',  # allDates, today, thisWeek, thisMonth, thisYear, custom
        'dateFrom':         '',
        'dateTo':           ''
    }

    if request.method == 'POST':
        show_report = True

        # 3) Read form inputs
        tx_type   = request.form.get('transactionType', 'all')
        cust_id   = request.form.get('customers',        'all')
        preset    = request.form.get('dateRange',        'allDates')
        date_from = request.form.get('dateFrom',         '').strip()
        date_to   = request.form.get('dateTo',           '').strip()

        selected_filters.update({
            'transactionType': tx_type,
            'customers':        cust_id,
            'dateRange':        preset,
            'dateFrom':         date_from,
            'dateTo':           date_to
        })

        # 4) Compute date range for presets
        today = datetime.date.today()
        if preset == 'today':
            date_from = date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - datetime.timedelta(days=today.weekday())
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            date_from = date_to = None
        # else preset == 'custom' → keep user inputs

        if date_from and date_to:
            selected_filters['dateFrom'] = date_from
            selected_filters['dateTo']   = date_to

        # 5) Build SQL with bracketed aliases
        query = """
            SELECT
              s.InvoiceNo                             AS [Inv. No.],
              p.PartnerName                           AS [Customer],
              CONVERT(varchar(10), s.InvoiceDate, 23) AS [Date],
              c.AccountID                             AS [A/C No.],
              s.DeliveryChallanNo                     AS [Delivery Challan No.],
              s.VehicalNo                             AS [Vehicle No.],
              (s.TotalInvoiceAmount - ISNULL(s.TaxAmount,0)) AS [Sub Total],
              ISNULL(s.TaxAmount,0)                   AS [GST],
              s.TotalInvoiceAmount                    AS [Total],
              s.BalanceAmount                         AS [Balance]
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            LEFT JOIN ChartOfAccounts c ON s.AccountID = c.AccountID
            WHERE s.PaidAmount > 0
        """
        params = []

        # 6) Transaction Type filter
        if tx_type == 'SI':
            query += " AND s.ModeOfPayment != 'Credit'"
        elif tx_type == 'SC':
            query += " AND s.ModeOfPayment = 'Credit'"

        # 7) Customer filter
        if cust_id != 'all':
            query += " AND s.PartnerID = ?"
            params.append(int(cust_id))

        # 8) Date filter
        if date_from and date_to:
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])

        # 9) Execute and fetch
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        cols = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(cols, row)) for row in rows]

        # 10) Compute totals
        totals = {
            'Sub Total': sum(r['Sub Total'] for r in report_data),
            'GST':       sum(r['GST']       for r in report_data),
            'Total':     sum(r['Total']     for r in report_data),
            'Balance':   sum(r['Balance']   for r in report_data),
        }

    # 11) Render template
    return render_template(
        'reports/sale_recovery_inv_detail_date.html',
        customers=customers,
        show_report=show_report,
        selected_filters=selected_filters,
        report_data=report_data,
        totals=totals
    )


@reports_bp.route('/reports/aged-debtors-detail-date', methods=['GET', 'POST'])
@login_required
def aged_debtors_detail_date():
    # 1) Load customers for the dropdown.
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
    customers = cursor.fetchall()
    conn.close()

    # 2) Initialize report variables.
    show_report = False
    report_data = []
    totals = {
        'Total':     0,
        'Balance':   0,
        'Current':   0,
        '1-30':      0,
        '31-60':     0,
        '61-90':     0,
        '90+':       0
    }

    # 3) Default filter values.
    selected_filters = {
        'transactionType': 'all',      # all, SI, SC
        'customers':        'all',      # all or a specific PartnerID
        'dateRange':        'allDates', # allDates, today, thisWeek, thisMonth, thisYear, custom
        'dateFrom':         '',
        'dateTo':           ''
    }

    if request.method == 'POST':
        show_report = True

        # 4) Read form inputs.
        tx_type   = request.form.get('transactionType', 'all')
        cust_id   = request.form.get('customers', 'all')
        preset    = request.form.get('dateRange', 'allDates')
        date_from = request.form.get('dateFrom', '').strip()
        date_to   = request.form.get('dateTo', '').strip()

        selected_filters.update({
            'transactionType': tx_type,
            'customers':        cust_id,
            'dateRange':        preset,
            'dateFrom':         date_from,
            'dateTo':           date_to
        })

        # 5) Compute date range for presets.
        today = datetime.date.today()
        if preset == 'today':
            date_from = date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - datetime.timedelta(days=today.weekday())
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            date_from = date_to = None
        # else, if preset == 'custom', use the user-entered dates.

        if date_from and date_to:
            selected_filters['dateFrom'] = date_from
            selected_filters['dateTo']   = date_to

        # 6) Build the aging SQL with bracketed aliases.
        query = """
            SELECT
              s.InvoiceNo                             AS [Inv. No.],
              p.PartnerName                           AS [Customer],
              CONVERT(varchar(10), s.InvoiceDate, 23) AS [Date],
              c.AccountID                             AS [A/C No.],
              s.TotalInvoiceAmount                    AS [Total],
              s.BalanceAmount                         AS [Balance],
              CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) <= 0 THEN s.BalanceAmount ELSE 0 END        AS [Current],
              CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 1  AND 30 THEN s.BalanceAmount ELSE 0 END AS [1-30],
              CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 31 AND 60 THEN s.BalanceAmount ELSE 0 END AS [31-60],
              CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 61 AND 90 THEN s.BalanceAmount ELSE 0 END AS [61-90],
              CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) > 90 THEN s.BalanceAmount ELSE 0 END         AS [90+]
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            LEFT JOIN ChartOfAccounts c ON s.AccountID = c.AccountID
            WHERE s.PaidAmount > 0 AND s.BalanceAmount > 0
        """
        params = []

        # 7) Apply transaction type filter.
        if tx_type == 'SI':
            query += " AND s.ModeOfPayment != 'Credit'"
        elif tx_type == 'SC':
            query += " AND s.ModeOfPayment = 'Credit'"

        # 8) Apply customer filter.
        if cust_id != 'all' and cust_id.isdigit():
            sql += "  AND p.PartnerID = ?\n"
            params.append(int(cust_id))

        # 9) Apply date filter.
        if date_from and date_to:
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])

        # 10) Execute the query and fetch data.
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        cols = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(cols, row)) for row in rows]

        # 11) Compute totals for each column.
        totals = {
            'Total':     sum(r['Total'] for r in report_data),
            'Balance':   sum(r['Balance'] for r in report_data),
            'Current':   sum(r['Current'] for r in report_data),
            '1-30':      sum(r['1-30'] for r in report_data),
            '31-60':     sum(r['31-60'] for r in report_data),
            '61-90':     sum(r['61-90'] for r in report_data),
            '90+':       sum(r['90+'] for r in report_data)
        }

    # 12) Render the template.
    return render_template(
        'reports/aged_debtors_detail_date.html',
        customers=customers,
        show_report=show_report,
        selected_filters=selected_filters,
        report_data=report_data,
        totals=totals
    )


@reports_bp.route('/reports/aged-debtors-detail-customer', methods=['GET', 'POST'])
@login_required
def aged_debtors_detail_customer():
    # ─── 1) Load dropdowns ───────────────────────────
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT PartnerID, PartnerName, City, CategoryCode
        FROM Partners
        WHERE PartnerTypeID = 14
        ORDER BY PartnerName
    """)
    customers = cursor.fetchall()

    cursor.execute("""
        SELECT EmployeeID, EmployeeName, Position
        FROM Employees
        WHERE JobID = 1
        ORDER BY EmployeeName
    """)
    salesmen = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    cursor.execute("""
        SELECT VicinityID, VicinityName
        FROM Vicinity
        ORDER BY VicinityName
    """)
    locations = cursor.fetchall()
    conn.close()

    # ─── defaults ────────────────────────────────────
    show_report = False
    report_data = []
    totals = {k: 0 for k in ('Balance', '4 Days', '10 Days', '20 Days', '30 Days', '60 Days', '90 Days', 'Above 90')}

    selected_filters = {
        'customerId': 'all', 'locationId': 'all', 'salesmanId': 'all', 'cityId': 'all',
        'dateRange': 'allDates', 'dateFrom': '', 'dateTo': '',
        'customerName': 'All Customers', 'locationName': 'All Locations',
        'salesmanName': 'All Salesmen', 'cityName': 'All Cities',
        'dateFromDisplay': '', 'dateToDisplay': ''
    }

    if request.method == 'POST':
        show_report = True

        cust_id = request.form.get('customerId', 'all')
        loc_id = request.form.get('locationId', 'all')
        salesman_id = request.form.get('salesmanId', 'all')
        city_id = request.form.get('cityId', 'all')
        preset = request.form.get('dateRange', 'allDates')
        df = request.form.get('dateFrom', '').strip() or None
        dt = request.form.get('dateTo', '').strip() or None

        # ─── Handle date presets ─────────────────────
        today = date.today()
        if preset == 'today':
            df = dt = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - timedelta(days=today.weekday())
            df, dt = start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            df, dt = start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            df, dt = start.strftime("%Y-%m-%d"), today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            df = dt = None

        selected_filters.update(
            customerId=cust_id, locationId=loc_id, salesmanId=salesman_id, 
            cityId=city_id, dateRange=preset
        )

        if df and dt:
            selected_filters.update(dateFrom=df, dateTo=dt)
            selected_filters['dateFromDisplay'] = datetime.strptime(df, '%Y-%m-%d').strftime('%d/%m/%Y')
            selected_filters['dateToDisplay'] = datetime.strptime(dt, '%Y-%m-%d').strftime('%d/%m/%Y')

        if cust_id != 'all':
            sel = next((n for (pid, n, _, _) in customers if str(pid) == str(cust_id)), None)
            selected_filters['customerName'] = sel or selected_filters['customerName']

        if loc_id != 'all':
            sel = next((n for (vid, n) in locations if str(vid) == str(loc_id)), None)
            selected_filters['locationName'] = sel or selected_filters['locationName']

        if salesman_id != 'all':
            sel = next((n for (eid, n, _) in salesmen if str(eid) == str(salesman_id)), None)
            selected_filters['salesmanName'] = sel or selected_filters['salesmanName']

        if city_id != 'all':
            sel = next((n for (cid, n) in cities if str(cid) == str(city_id)), None)
            selected_filters['cityName'] = sel or selected_filters['cityName']

        # ─── Build Query ─────────────────────────────
        # SQL calculates Total Balance, but pulls GROSS DEBITS for the aging buckets.
        sql = """
            SELECT
                p.PartnerName AS Customer,
                p.PartyOldCode AS Code,
                CAST(ISNULL(p.OpeningBalance, 0) AS decimal(18,2)) AS OpeningBalance,

                CAST(
                    ISNULL(p.OpeningBalance, 0) + 
                    ISNULL(SUM(ISNULL(l.DebitAmount, 0) - ISNULL(l.CreditAmount, 0)), 0)
                AS decimal(18,2)) AS Balance,

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, l.VoucherDate, GETDATE()) <= 4
                          THEN ISNULL(l.DebitAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS Debit_4,

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 5 AND 10
                          THEN ISNULL(l.DebitAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS Debit_10,

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 11 AND 20
                          THEN ISNULL(l.DebitAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS Debit_20,

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 21 AND 30
                          THEN ISNULL(l.DebitAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS Debit_30,

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 31 AND 60
                          THEN ISNULL(l.DebitAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS Debit_60,

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 61 AND 90
                          THEN ISNULL(l.DebitAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS Debit_90,

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, l.VoucherDate, GETDATE()) > 90
                          THEN ISNULL(l.DebitAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS Debit_90Plus

            FROM Partners p
            LEFT JOIN Ledger l
                ON p.PartnerID = l.PartnerID
                AND l.AccountID = 10009
        """

        params = []

        if df and dt:
            sql += " AND l.VoucherDate BETWEEN ? AND ?\n"
            params += [df, dt]

        sql += " WHERE p.PartnerTypeID = 14\n"

        if cust_id != 'all' and str(cust_id).isdigit():
            sql += " AND p.PartnerID = ?\n"
            params.append(int(cust_id))

        if city_id != 'all' and str(city_id).isdigit():
            sql += " AND TRY_CONVERT(int, p.City) = ?\n"
            params.append(int(city_id))

        if salesman_id != 'all' and str(salesman_id).isdigit():
            sql += """
                AND EXISTS (
                    SELECT 1
                    FROM Employees e
                    WHERE e.EmployeeID = ?
                      AND LTRIM(RTRIM(ISNULL(e.Position,''))) = LTRIM(RTRIM(ISNULL(p.CategoryCode,'')))
                )
            """
            params.append(int(salesman_id))

        sql += """
            GROUP BY p.PartnerName, p.PartyOldCode, p.OpeningBalance
            ORDER BY p.PartnerName
        """

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(sql, params)
        cols = [c[0] for c in cursor.description]
        raw_rows = cursor.fetchall()
        conn.close()

        # ─── FIFO Aging Allocation Logic ─────────────────
        report_data = []
        for row in raw_rows:
            r = dict(zip(cols, row))
            bal = float(r['Balance'])
            
            # Skip customers who have a 0 balance or an advance
            if bal <= 0:
                continue

            op = float(r['OpeningBalance'])

            # Initialize buckets
            b4 = b10 = b20 = b30 = b60 = b90 = b90plus = 0.0

            # Customer owes money. We allocate the unpaid balance to the NEWEST invoices first.
            rem = bal
            
            b4 = min(rem, float(r['Debit_4']))
            rem -= b4
            
            b10 = min(rem, float(r['Debit_10']))
            rem -= b10
            
            b20 = min(rem, float(r['Debit_20']))
            rem -= b20
            
            b30 = min(rem, float(r['Debit_30']))
            rem -= b30
            
            b60 = min(rem, float(r['Debit_60']))
            rem -= b60
            
            b90 = min(rem, float(r['Debit_90']))
            rem -= b90
            
            # Any remaining unpaid balance (including OP) drops into the oldest bucket
            b90plus = rem

            report_data.append({
                'Customer': r['Customer'],
                'Code': r['Code'],
                'OpeningBalance': op,
                'Balance': bal,
                '4 Days': b4,
                '10 Days': b10,
                '20 Days': b20,
                '30 Days': b30,
                '60 Days': b60,
                '90 Days': b90,
                'Above 90': b90plus
            })

        # Calculate totals for footer
        for b in totals:
            totals[b] = sum((r.get(b) or 0) for r in report_data)


        if salesman_id != 'all' and str(salesman_id).isdigit():
            emp_pos = next((pos for (eid, _, pos) in salesmen if str(eid) == str(salesman_id)), None)
            if emp_pos is not None:
                emp_pos_norm = (emp_pos or '').strip()
                customers = [c for c in customers if (str(c[3] or '').strip() == emp_pos_norm)]

    return render_template(
        'reports/aged_debtors_detail_customer.html',
        customers=customers,
        locations=locations,
        show_report=show_report,
        selected_filters=selected_filters,
        salesmen=salesmen,
        cities=cities,
        report_data=report_data,
        totals=totals
    )


@reports_bp.route('/reports/aged-debtors-summary', methods=['GET', 'POST'])
@login_required
def aged_debtors_summary():
    # 1. Fetch customers for the dropdown.
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
    customers = cursor.fetchall()
    conn.close()

    # 2. Initialize report variables.
    show_report = False
    report_data = []
    # Totals for overall sums and each aging bucket.
    totals = {
        'Total':     0,
        'Balance':   0,
        'Current':   0,
        '1-30':      0,
        '31-60':     0,
        '61-90':     0,
        '90+':       0
    }
    
    # Default filter values.
    selected_filters = {
        'transactionType': 'all',     # Options: 'all', 'SI' (sales invoice), 'SC' (sales credit)
        'customers':        'all',     # 'all' or a specific PartnerID as string.
        'dateRange':        'allDates',# Options: 'allDates', 'today', 'thisWeek', 'thisMonth', 'thisYear', 'custom'
        'dateFrom':         '',
        'dateTo':           ''
    }
    
    if request.method == 'POST':
        show_report = True
        
        # 3. Read form inputs.
        tx_type   = request.form.get('transactionType', 'all')
        cust_id   = request.form.get('customers', 'all')  # Name attribute "customers" holds the customer ID.
        preset    = request.form.get('dateRange', 'allDates')
        date_from = request.form.get('dateFrom', '').strip()
        date_to   = request.form.get('dateTo', '').strip()
        
        selected_filters.update({
            'transactionType': tx_type,
            'customers':        cust_id,
            'dateRange':        preset,
            'dateFrom':         date_from,
            'dateTo':           date_to
        })
        
        # 4. Compute date range if a preset (other than custom) is selected.
        today = datetime.date.today()
        if preset == 'today':
            date_from = date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - datetime.timedelta(days=today.weekday())
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to   = today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            date_from = date_to = None
        # Else if preset is 'custom', use the user‑entered dates.
        if date_from and date_to:
            selected_filters['dateFrom'] = date_from
            selected_filters['dateTo']   = date_to
        
        # 5. Build the SQL query to aggregate aged debtor data.
        # This query groups by customer name and sums totals and aging buckets.
        query = """
            SELECT
              p.PartnerName AS Customer,
              SUM(s.TotalInvoiceAmount) AS Total,
              SUM(s.BalanceAmount) AS Balance,
              SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) <= 0 THEN s.BalanceAmount ELSE 0 END) AS [Current],
              SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 1 AND 30 THEN s.BalanceAmount ELSE 0 END) AS [1-30],
              SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 31 AND 60 THEN s.BalanceAmount ELSE 0 END) AS [31-60],
              SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 61 AND 90 THEN s.BalanceAmount ELSE 0 END) AS [61-90],
              SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) > 90 THEN s.BalanceAmount ELSE 0 END) AS [90+]
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            WHERE s.PaidAmount > 0 AND s.BalanceAmount > 0
        """
        params = []
        
        # 6. Apply transaction type filter.
        if tx_type == 'SI':
            query += " AND s.ModeOfPayment != 'Credit'"
        elif tx_type == 'SC':
            query += " AND s.ModeOfPayment = 'Credit'"
        
        # 7. Apply customer filter.
        if cust_id != 'all':
            query += " AND s.PartnerID = ?"
            params.append(int(cust_id))
        
        # 8. Apply date filter.
        if date_from and date_to:
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])
        
        # Group by customer name.
        query += " GROUP BY p.PartnerName"
        
        # 9. Execute the query.
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()
        
        report_data = [dict(zip(columns, row)) for row in rows]
        
        # 10. Compute overall totals.
        for row in report_data:
            for key in totals:
                totals[key] += row.get(key, 0)
        
    return render_template(
        'reports/aged_debtors_summary.html',
        customers=customers,
        report_data=report_data,
        totals=totals,
        selected_filters=selected_filters,
        show_report=show_report
    )


@reports_bp.route('/reports/customers-balances-summary', methods=['GET', 'POST'])
@login_required
def customers_balances_summary():
    # Fetch customers for the dropdown – here we assume you want a list even if not used in the query.
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
    customers = cursor.fetchall()

    show_report = False
    report_data = []
    # Totals for the summary.
    totals = {'Total': 0, 'Balance': 0}
    
    # Default filter values.
    selected_filters = {
        'customers': 'all',           # 'all' or a specific PartnerID
        'dateRange': 'allDates',       # Options: allDates, today, thisWeek, thisMonth, thisYear, custom
        'dateFrom': '',
        'dateTo': ''
    }
    
    if request.method == 'POST':
        show_report = True
        
        # Get the form inputs.
        # In this example we assume a dropdown for customer (if left blank then "all")
        customer_filter = request.form.get('customers', 'all')
        preset = request.form.get('dateRange', 'allDates')
        date_from = request.form.get('dateFrom', '').strip()
        date_to = request.form.get('dateTo', '').strip()

        # Update the selected filter dictionary.
        selected_filters.update({
            'customers': customer_filter,
            'dateRange': preset,
            'dateFrom': date_from,
            'dateTo': date_to
        })
        
        # Compute date range if a preset is chosen.
        today = datetime.date.today()
        if preset == 'today':
            date_from = date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - datetime.timedelta(days=today.weekday())
            date_from = start.strftime("%Y-%m-%d")
            date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            date_from = start.strftime("%Y-%m-%d")
            date_to = today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            date_from = date_to = None
        # If preset is 'custom', user-entered dates are used.
        if date_from and date_to:
            selected_filters['dateFrom'] = date_from
            selected_filters['dateTo'] = date_to
        
        # Build the SQL query.
        # This query groups sales data by customer and sums up the totals.
        query = """
            SELECT
              ca.AccountID AS [A/C No.],
              p.PartnerName AS Customer,
              p.City AS City,
              p.Address AS Address,
              p.ContactNo AS Phone,
              SUM(s.TotalInvoiceAmount) AS Total,
              SUM(s.BalanceAmount) AS Balance
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            LEFT JOIN ChartOfAccounts ca ON s.AccountID = ca.AccountID
            WHERE p.PartnerType = 'Customer'
              AND s.PaidAmount > 0 
              AND s.BalanceAmount > 0
        """
        params = []
        
        # Apply customer filter if a specific customer is selected.
        if customer_filter != 'all' and customer_filter:
            query += " AND s.PartnerID = ?"
            params.append(int(customer_filter))
        
        # Apply date filter if provided.
        if date_from and date_to:
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])
        
        # Group by customer details.
        query += " GROUP BY ca.AccountID, p.PartnerName, p.City, p.Address, p.ContactNo"
        
        # Execute the query.
        cursor = conn.cursor()
        cursor.execute(query, params)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        report_data = [dict(zip(columns, row)) for row in rows]
        conn.close()
        
        # Compute overall totals.
        for row in report_data:
            totals['Total']   += row.get('Total', 0)
            totals['Balance'] += row.get('Balance', 0)
    
    return render_template(
        'reports/customers_balances_summary.html',
        customers=customers,
        report_data=report_data,
        totals=totals,
        selected_filters=selected_filters,
        show_report=show_report
    )


@reports_bp.route('/reports/customers-activity-summary', methods=['GET', 'POST'])
@login_required
def customers_activity_summary():
    # Initialize the variables
    report_data = []
    totals = {
        'Net Sales': 0.00,
        'Net Receipts': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    if request.method == 'POST':
        # Extract form data (if any filters are applied)
        customer_id = request.form.get('customers')
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Query to fetch customer activity summary
        query = """
            SELECT
                ca.AccountID AS [A/C No.],
                p.PartnerName AS Customer,
                SUM(s.TotalInvoiceAmount) AS Total,
                SUM(s.BalanceAmount) AS Balance,
                SUM(s.TotalInvoiceAmount - ISNULL(s.PaidAmount, 0)) AS [Net Sales],
                SUM(s.PaidAmount) AS [Net Receipts]
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            LEFT JOIN ChartOfAccounts ca ON s.AccountID = ca.AccountID
            WHERE s.PaidAmount > 0 AND s.BalanceAmount > 0
        """
        
        params = []

        # Apply filters for customer and date range
        if customer_id and customer_id != "all":
            query += " AND s.PartnerID = ?"
            params.append(int(customer_id))

        if date_from and date_to:
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])
        
        # Grouping results by customer
        query += " GROUP BY ca.AccountID, p.PartnerName"
        
        # Execute the query
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(columns, row)) for row in rows]

        # Compute totals
        totals = {
            'Total': sum(r['Total'] for r in report_data),
            'Balance': sum(r['Balance'] for r in report_data),
            'Net Sales': sum(r['Net Sales'] for r in report_data),
            'Net Receipts': sum(r['Net Receipts'] for r in report_data),
        }

        # Render template with data
        return render_template('reports/customers_activity_summary.html', 
                               report_data=report_data, 
                               totals=totals, 
                               date_from=date_from, 
                               date_to=date_to)

    # If no form is submitted, render an empty report
    return render_template('reports/customers_activity_summary.html')


@reports_bp.route('/reports/sale_recovery_inv_data', methods=['GET', 'POST'])
@login_required
def sale_recovery_inv_data():
    # 1) Fetch customers and products for dropdowns
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerType = 'Customer'")
    customers = cursor.fetchall()
    cursor.execute("SELECT ProductID, ProductName FROM Products")
    products = cursor.fetchall()
    conn.close()

    show_report = False
    report_data = []
    totals = {'Sub Total': 0, 'GST': 0, 'Inv Total': 0, 'Inv Balance': 0}

    selected_filters = {
        'transactionType': 'all',    # all, SI, SC
        'customers':        'all',   # all or PartnerID
        'products':         'all',   # all or ProductID
        'dateRange':        'allDates',  # allDates, today, thisWeek, thisMonth, thisYear, custom
        'dateFrom':         '',
        'dateTo':           ''
    }

    if request.method == 'POST':
        show_report = True

        # 2) Read form
        tx_type   = request.form.get('transactionType', 'all')
        cust_id   = request.form.get('customers', 'all')
        prod_id   = request.form.get('products',  'all')
        preset    = request.form.get('dateRange', 'allDates')
        date_from = request.form.get('dateFrom', '').strip()
        date_to   = request.form.get('dateTo',   '').strip()

        selected_filters.update({
            'transactionType': tx_type,
            'customers':        cust_id,
            'products':         prod_id,
            'dateRange':        preset,
            'dateFrom':         date_from,
            'dateTo':           date_to
        })

        # 3) Compute date range for presets
        today = datetime.date.today()
        if preset == 'today':
            date_from = date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisWeek':
            start = today - datetime.timedelta(days=today.weekday())
            date_from = start.strftime("%Y-%m-%d"); date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisMonth':
            start = today.replace(day=1)
            date_from = start.strftime("%Y-%m-%d"); date_to = today.strftime("%Y-%m-%d")
        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            date_from = start.strftime("%Y-%m-%d"); date_to = today.strftime("%Y-%m-%d")
        elif preset == 'allDates':
            date_from = date_to = None
        # else custom → keep user inputs

        if date_from and date_to:
            selected_filters['dateFrom'] = date_from
            selected_filters['dateTo']   = date_to

        # 4) Build SQL
        query = """
            SELECT DISTINCT
              s.InvoiceNo                             AS [Inv. No.],
              CONVERT(varchar(10), s.SaleDate, 23)     AS [Inv. Date],
              p.PartnerName                           AS Customer,
              c.AccountID                             AS [A/C No.],
              (s.TotalInvoiceAmount - ISNULL(s.TaxAmount,0)) AS [Sub Total],
              ISNULL(s.TaxAmount,0)                   AS [GST],
              s.TotalInvoiceAmount                    AS [Inv Total],
              s.BalanceAmount                         AS [Inv Balance]
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            LEFT JOIN ChartOfAccounts c ON s.AccountID = c.AccountID
            LEFT JOIN SalesDetails sd ON s.SalesID = sd.SalesID
            WHERE s.PaidAmount > 0 AND s.BalanceAmount > 0
        """
        params = []

        # 5) Filters
        if tx_type == 'SI':
            query += " AND s.ModeOfPayment != 'Credit'"
        elif tx_type == 'SC':
            query += " AND s.ModeOfPayment = 'Credit'"

        if cust_id != 'all':
            query += " AND s.PartnerID = ?"
            params.append(int(cust_id))

        if prod_id != 'all':
            query += " AND sd.ProductID = ?"
            params.append(int(prod_id))

        if date_from and date_to:
            query += " AND s.SaleDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])

        # 6) Execute
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        cols = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(cols, row)) for row in rows]

        # 7) Totals
        totals = {
            'Sub Total': sum(r['Sub Total'] for r in report_data),
            'GST':       sum(r['GST']       for r in report_data),
            'Inv Total': sum(r['Inv Total'] for r in report_data),
            'Inv Balance': sum(r['Inv Balance'] for r in report_data),
        }

    # 8) Render
    return render_template(
        'reports/sale_recovery_inv_data.html',
        customers=customers,
        products=products,
        show_report=show_report,
        selected_filters=selected_filters,
        report_data=report_data,
        totals=totals
    )


@reports_bp.route('/reports/combine-acc-balance-summary', methods=['GET', 'POST'])
@login_required
def combine_acc_balance_summary():
    if request.method == 'POST':
        # Extract form data (if any filters are applied)
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # You can add database queries here to fetch the relevant data
        # Example: combined_balance_data = fetch_combined_acc_balance_summary(date_from, date_to)

        return render_template('reports/combine_acc_balance_summary.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/combine_acc_balance_summary.html')


@reports_bp.route('/reports/combine-acc-activity-summary', methods=['GET', 'POST'])
@login_required
def combine_acc_activity_summary():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # You can add database queries here to fetch the relevant data
        # Example: account_activity_data = fetch_account_activity_data(date_from, date_to)

        return render_template('reports/combine_acc_activity_summary.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/combine_acc_activity_summary.html')


@reports_bp.route('/reports/unpaid-supplier-bill-date', methods=['GET', 'POST'])
@login_required
def unpaid_supplier_bill_date():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # You can add database queries here to fetch the relevant data
        # Example: unpaid_bills = fetch_unpaid_supplier_bills(date_from, date_to)

        return render_template('reports/unpaid_supplier_bill_date.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/unpaid_supplier_bill_date.html')


@reports_bp.route('/reports/part-paid-supplier-bill-date', methods=['GET', 'POST'])
@login_required
def part_paid_supplier_bill_date():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # You can add database queries here to fetch the relevant data
        # Example: part_paid_bills = fetch_part_paid_supplier_bills(date_from, date_to)

        return render_template('reports/part_paid_supplier_bill_date.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/part_paid_supplier_bill_date.html')


@reports_bp.route('/reports/part-paid-supplier-bill-supplier', methods=['GET', 'POST'])
@login_required
def part_paid_supplier_bill_supplier():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # You can add database queries here to fetch the relevant data
        # Example: part_paid_bills = fetch_part_paid_supplier_bills_by_supplier(date_from, date_to)

        return render_template('reports/part_paid_supplier_bill_supplier.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/part_paid_supplier_bill_supplier.html')


@reports_bp.route('/reports/supplier-payments-date', methods=['GET', 'POST'])
@login_required
def supplier_payments_date():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Add database queries here to fetch the relevant data
        # Example: payments = fetch_supplier_payments_by_date(date_from, date_to)

        return render_template('reports/supplier_payments_date.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/supplier_payments_date.html')


@reports_bp.route('/reports/supplier-payments-supplier', methods=['GET', 'POST'])
@login_required
def supplier_payments_supplier():
    if request.method == 'POST':
        # Extract form data
        supplier_id = request.form.get('supplier')

        # Add database queries here to fetch the relevant data
        # Example: payments = fetch_supplier_payments_by_supplier(supplier_id)

        return render_template('reports/supplier_payments_supplier.html', 
                               supplier_id=supplier_id)

    return render_template('reports/supplier_payments_supplier.html')


@reports_bp.route('/reports/unallocated-supplier-payments-date', methods=['GET', 'POST'])
@login_required
def unallocated_supplier_payments_date():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Add database queries to fetch unallocated payments by date
        # Example: payments = fetch_unallocated_payments_by_date(date_from, date_to)

        return render_template('reports/unallocated_supplier_payments_date.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/unallocated_supplier_payments_date.html')


@reports_bp.route('/reports/unallocated-supplier-payments-supplier', methods=['GET', 'POST'])
@login_required
def unallocated_supplier_payments_supplier():
    if request.method == 'POST':
        # Extract form data
        supplier_id = request.form.get('supplier')

        # Add database queries to fetch unallocated payments by supplier
        # Example: payments = fetch_unallocated_payments_by_supplier(supplier_id)

        return render_template('reports/unallocated_supplier_payments_supplier.html', 
                               supplier_id=supplier_id)

    return render_template('reports/unallocated_supplier_payments_supplier.html')


@reports_bp.route('/reports/aged-creditors-detail-date', methods=['GET', 'POST'])
@login_required
def aged_creditors_detail_date():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Add database queries to fetch aged creditors details by date
        # Example: creditors = fetch_aged_creditors_by_date(date_from, date_to)

        return render_template('reports/aged_creditors_detail_date.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/aged_creditors_detail_date.html')


@reports_bp.route('/reports/aged-creditors-detail-supplier', methods=['GET', 'POST'])
@login_required
def aged_creditors_detail_supplier():
    # ─── 1) Load dropdowns ───────────────────────────
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT PartnerID, PartnerName, City
        FROM Partners
        WHERE PartnerTypeID = 15
        ORDER BY PartnerName
    """)
    suppliers = cursor.fetchall()

    cursor.execute("""
        SELECT VicinityID, VicinityName
        FROM Vicinity
        ORDER BY VicinityName
    """)
    locations = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    conn.close()

    # ─── Defaults ────────────────────────────────────
    show_report = False
    report_data = []

    totals = {
        k: 0 for k in (
            'OpeningBalance',
            'Balance',
            '4 Days',
            '10 Days',
            '20 Days',
            '30 Days',
            '60 Days',
            '90 Days',
            'Above 90'
        )
    }

    selected_filters = {
        'supplierId': 'all',
        'locationId': 'all',
        'cityId': 'all',
        'dateRange': 'allDates',
        'dateFrom': '',
        'dateTo': '',
        'supplierName': 'All Suppliers',
        'locationName': 'All Locations',
        'cityName': 'All Cities',
        'dateFromDisplay': '',
        'dateToDisplay': ''
    }

    if request.method == 'POST':
        show_report = True

        supp_id = request.form.get('supplierId', 'all')
        loc_id = request.form.get('locationId', 'all')
        city_id = request.form.get('cityId', 'all')
        preset = request.form.get('dateRange', 'allDates')

        df = request.form.get('dateFrom', '').strip() or None
        dt = request.form.get('dateTo', '').strip() or None

        # ─── Handle date presets ─────────────────────
        today = date.today()

        if preset == 'today':
            df = dt = today.strftime("%Y-%m-%d")

        elif preset == 'thisWeek':
            start = today - timedelta(days=today.weekday())
            df = start.strftime("%Y-%m-%d")
            dt = today.strftime("%Y-%m-%d")

        elif preset == 'thisMonth':
            start = today.replace(day=1)
            df = start.strftime("%Y-%m-%d")
            dt = today.strftime("%Y-%m-%d")

        elif preset == 'thisYear':
            start = today.replace(month=1, day=1)
            df = start.strftime("%Y-%m-%d")
            dt = today.strftime("%Y-%m-%d")

        elif preset == 'allDates':
            df = None
            dt = None

        # ─── Update selected filters ─────────────────
        selected_filters.update(
            supplierId=supp_id,
            locationId=loc_id,
            cityId=city_id,
            dateRange=preset
        )

        if df and dt:
            selected_filters.update(dateFrom=df, dateTo=dt)
            selected_filters['dateFromDisplay'] = datetime.strptime(df, '%Y-%m-%d').strftime('%d/%m/%Y')
            selected_filters['dateToDisplay'] = datetime.strptime(dt, '%Y-%m-%d').strftime('%d/%m/%Y')

        if supp_id != 'all':
            selected_filters['supplierName'] = next(
                (n for (pid, n, _) in suppliers if str(pid) == supp_id),
                "Selected Supplier"
            )

        if loc_id != 'all':
            selected_filters['locationName'] = next(
                (n for (vid, n) in locations if str(vid) == loc_id),
                "Selected Location"
            )

        if city_id != 'all':
            selected_filters['cityName'] = next(
                (n for (cid, n) in cities if str(cid) == city_id),
                "Selected City"
            )

        # ─── Build query ──────────────────────────────
        # IMPORTANT LOGIC:
        # Supplier OpeningBalance is treated as DR when positive.
        # Therefore:
        #   Payable Balance = Ledger Credits - Ledger Debits - Positive OpeningBalance
        #
        # If OpeningBalance is negative, it is treated as CR opening and increases payable.
        sql = """
            WITH SupplierData AS (
                SELECT
                    p.PartnerID,
                    p.PartnerName AS Supplier,
                    p.PartyOldCode AS Code,
                    p.City,

                    ISNULL(p.OpeningBalance, 0) AS OpeningBalance,

                    CASE
                        WHEN ISNULL(p.OpeningBalance, 0) > 0
                        THEN ISNULL(p.OpeningBalance, 0)
                        ELSE 0
                    END AS OpeningDebit,

                    CASE
                        WHEN ISNULL(p.OpeningBalance, 0) < 0
                        THEN ABS(ISNULL(p.OpeningBalance, 0))
                        ELSE 0
                    END AS OpeningCredit,

                    ISNULL(SUM(
                        ISNULL(l.CreditAmount, 0) - ISNULL(l.DebitAmount, 0)
                    ), 0) AS LedgerBalance,

                    ISNULL(SUM(
                        CASE
                            WHEN l.VoucherDate IS NOT NULL
                             AND DATEDIFF(day, l.VoucherDate, GETDATE()) <= 4
                            THEN ISNULL(l.CreditAmount, 0)
                            ELSE 0
                        END
                    ), 0) AS B1,

                    ISNULL(SUM(
                        CASE
                            WHEN l.VoucherDate IS NOT NULL
                             AND DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 5 AND 10
                            THEN ISNULL(l.CreditAmount, 0)
                            ELSE 0
                        END
                    ), 0) AS B2,

                    ISNULL(SUM(
                        CASE
                            WHEN l.VoucherDate IS NOT NULL
                             AND DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 11 AND 20
                            THEN ISNULL(l.CreditAmount, 0)
                            ELSE 0
                        END
                    ), 0) AS B3,

                    ISNULL(SUM(
                        CASE
                            WHEN l.VoucherDate IS NOT NULL
                             AND DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 21 AND 30
                            THEN ISNULL(l.CreditAmount, 0)
                            ELSE 0
                        END
                    ), 0) AS B4,

                    ISNULL(SUM(
                        CASE
                            WHEN l.VoucherDate IS NOT NULL
                             AND DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 31 AND 60
                            THEN ISNULL(l.CreditAmount, 0)
                            ELSE 0
                        END
                    ), 0) AS B5,

                    ISNULL(SUM(
                        CASE
                            WHEN l.VoucherDate IS NOT NULL
                             AND DATEDIFF(day, l.VoucherDate, GETDATE()) BETWEEN 61 AND 90
                            THEN ISNULL(l.CreditAmount, 0)
                            ELSE 0
                        END
                    ), 0) AS B6,

                    ISNULL(SUM(
                        CASE
                            WHEN l.VoucherDate IS NOT NULL
                             AND DATEDIFF(day, l.VoucherDate, GETDATE()) > 90
                            THEN ISNULL(l.CreditAmount, 0)
                            ELSE 0
                        END
                    ), 0) AS B7

                FROM Partners p

                LEFT JOIN Ledger l
                    ON l.PartnerID = p.PartnerID
                    AND l.AccountID IN (
                        SELECT AccountID
                        FROM ChartOfAccounts
                        WHERE AccountName = 'Accounts Payable'
                    )
        """

        params = []

        if df and dt:
            sql += """
                    AND CAST(l.VoucherDate AS DATE) BETWEEN ? AND ?
            """
            params += [df, dt]

        sql += """
                WHERE p.PartnerTypeID = 15

                GROUP BY
                    p.PartnerID,
                    p.PartnerName,
                    p.PartyOldCode,
                    p.City,
                    p.OpeningBalance

                HAVING
                    ISNULL(p.OpeningBalance, 0) <> 0
                    OR ISNULL(SUM(
                        ISNULL(l.CreditAmount, 0) - ISNULL(l.DebitAmount, 0)
                    ), 0) <> 0
            ),

            PreparedAging AS (
                SELECT
                    PartnerID,
                    Supplier,
                    Code,
                    City,
                    OpeningBalance,

                    -- Correct payable balance:
                    -- ledger payable + credit opening - debit opening
                    (LedgerBalance + OpeningCredit - OpeningDebit) AS TotalPayable,

                    -- Credit opening is old payable, so it belongs to Above 90.
                    -- Debit opening is advance/recoverable, so it reduces TotalPayable only.
                    B1,
                    B2,
                    B3,
                    B4,
                    B5,
                    B6,
                    (B7 + OpeningCredit) AS B7

                FROM SupplierData
            ),

            AgingResult AS (
                SELECT
                    PartnerID,
                    Supplier,
                    Code,
                    City,
                    OpeningBalance,

                    TotalPayable AS Balance,

                    CASE
                        WHEN TotalPayable <= 0 THEN 0
                        WHEN TotalPayable >= B1 THEN B1
                        ELSE TotalPayable
                    END AS [4 Days],

                    CASE
                        WHEN TotalPayable <= 0 THEN 0
                        WHEN (TotalPayable - B1) >= B2 THEN B2
                        ELSE CASE
                            WHEN (TotalPayable - B1) > 0
                            THEN (TotalPayable - B1)
                            ELSE 0
                        END
                    END AS [10 Days],

                    CASE
                        WHEN TotalPayable <= 0 THEN 0
                        WHEN (TotalPayable - B1 - B2) >= B3 THEN B3
                        ELSE CASE
                            WHEN (TotalPayable - B1 - B2) > 0
                            THEN (TotalPayable - B1 - B2)
                            ELSE 0
                        END
                    END AS [20 Days],

                    CASE
                        WHEN TotalPayable <= 0 THEN 0
                        WHEN (TotalPayable - B1 - B2 - B3) >= B4 THEN B4
                        ELSE CASE
                            WHEN (TotalPayable - B1 - B2 - B3) > 0
                            THEN (TotalPayable - B1 - B2 - B3)
                            ELSE 0
                        END
                    END AS [30 Days],

                    CASE
                        WHEN TotalPayable <= 0 THEN 0
                        WHEN (TotalPayable - B1 - B2 - B3 - B4) >= B5 THEN B5
                        ELSE CASE
                            WHEN (TotalPayable - B1 - B2 - B3 - B4) > 0
                            THEN (TotalPayable - B1 - B2 - B3 - B4)
                            ELSE 0
                        END
                    END AS [60 Days],

                    CASE
                        WHEN TotalPayable <= 0 THEN 0
                        WHEN (TotalPayable - B1 - B2 - B3 - B4 - B5) >= B6 THEN B6
                        ELSE CASE
                            WHEN (TotalPayable - B1 - B2 - B3 - B4 - B5) > 0
                            THEN (TotalPayable - B1 - B2 - B3 - B4 - B5)
                            ELSE 0
                        END
                    END AS [90 Days],

                    CASE
                        WHEN TotalPayable <= 0 THEN 0
                        WHEN (TotalPayable - B1 - B2 - B3 - B4 - B5 - B6) > 0
                        THEN (TotalPayable - B1 - B2 - B3 - B4 - B5 - B6)
                        ELSE 0
                    END AS [Above 90]

                FROM PreparedAging
            )

            SELECT
                PartnerID,
                Supplier,
                Code,
                City,
                OpeningBalance,
                Balance,
                [4 Days],
                [10 Days],
                [20 Days],
                [30 Days],
                [60 Days],
                [90 Days],
                [Above 90]

            FROM AgingResult

            WHERE 1 = 1
        """

        # ─── Dropdown filters ─────────────────────────
        if supp_id != 'all':
            sql += " AND PartnerID = ?"
            params.append(int(supp_id))

        if loc_id != 'all':
            sql += """
                AND PartnerID IN (
                    SELECT DISTINCT PartnerID
                    FROM Purchase
                    WHERE VicinityID = ?
                )
            """
            params.append(int(loc_id))

        if city_id != 'all':
            sql += " AND City = ?"
            params.append(int(city_id))

        sql += " ORDER BY Supplier"

        # ─── Execute query ────────────────────────────
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(sql, params)

        cols = [c[0] for c in cursor.description]
        rows = cursor.fetchall()

        conn.close()

        report_data = [dict(zip(cols, r)) for r in rows]

        for k in totals:
            totals[k] = sum((r.get(k) or 0) for r in report_data)

    return render_template(
        'reports/aged_creditors_detail_supplier.html',
        suppliers=suppliers,
        locations=locations,
        cities=cities,
        show_report=show_report,
        selected_filters=selected_filters,
        report_data=report_data,
        totals=totals
    )


@reports_bp.route('/reports/supplier-balance-summary', methods=['GET', 'POST'])
@login_required
def supplier_balance_summary():
    if request.method == 'POST':
        # Extract form data (if any)
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Add database queries to fetch supplier balance summary data
        # Example: supplier_balances = fetch_supplier_balance_summary(date_from, date_to)

        return render_template('reports/supplier_balance_summary.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/supplier_balance_summary.html')


@reports_bp.route('/reports/product-list', methods=['GET', 'POST'])
@login_required
def product_list_reports():
    if request.method == 'POST':
        # Process any form data if needed
        category = request.form.get('category')

        # Fetch product list data from the database
        # Example: products = fetch_product_list(category)

        return render_template('reports/product_list_reports.html', category=category)

    return render_template('reports/product_list_reports.html')


@reports_bp.route('/reports/product-list', methods=['GET', 'POST'])
@login_required
def product_list_reports_view():  # ✅ Unique function name
    if request.method == 'POST':
        category = request.form.get('category')
        return render_template('reports/product_list_reports.html', category=category)
    return render_template('reports/product_list_reports.html')


@reports_bp.route('/reports/product-sale-detail-date', methods=['GET'])
@login_required
def product_sale_detail_date():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch products for dropdown
    cursor.execute("""
        SELECT ProductID, ProductName
        FROM Products
        ORDER BY ProductName
    """)
    products = cursor.fetchall()

    # Get filters from URL args (changed to GET to support pagination & printing)
    filters = request.args
    product_id = filters.get('products')
    date_from = filters.get('dateFrom')
    date_to = filters.get('dateTo')
    date_range = filters.get('dateRange', 'na')
    page = int(filters.get('page', 1))
    is_print = filters.get('print', 'false').lower() == 'true'

    report_data = []
    show_report = False
    
    # Default pagination and offset logic
    pagination_result = {
        'total_pages': 1,
        'total_records': 0,
        'start_index': 0,
        'end_index': 0
    }
    
    offset_qty = 0.0
    offset_unit_price = 0.0
    offset_total = 0.0

    if product_id:
        show_report = True

        query = """
            SELECT 
                s.DeliveryChallanNo,
                s.DeliveryChallanDate,
                p.PartnerName AS Customer,
                sd.Quantity,
                sd.UnitPrice,
                (sd.Quantity * sd.UnitPrice) AS Total
            FROM Sales s
            JOIN SalesDetails sd ON s.SalesID = sd.SalesID
            JOIN Products pr ON sd.ProductID = pr.ProductID
            JOIN Partners p ON s.PartnerID = p.PartnerID
            WHERE pr.ProductID = ?
            AND ISNULL(s.SalesStatusID, 0) <> 9101  -- ✅ NEW: Exclude status 9101
        """

        params = [product_id]

        if date_from and date_to and date_from != 'N/A' and date_to != 'N/A':
            query += " AND CAST(s.DeliveryChallanDate AS DATE) BETWEEN ? AND ?"
            params.extend([date_from, date_to])
        elif date_from and date_from != 'N/A':
            query += " AND CAST(s.DeliveryChallanDate AS DATE) = ?"
            params.append(date_from)
        elif date_to and date_to != 'N/A':
            query += " AND CAST(s.DeliveryChallanDate AS DATE) = ?"
            params.append(date_to)

        query += " ORDER BY s.DeliveryChallanDate DESC"

        if is_print:
            # 🖨️ PRINT MODE: Fetch all records, bypass pagination
            cursor.execute(query, params)
            columns = [column[0] for column in cursor.description]
            raw_rows = cursor.fetchall()
            report_data = [dict(zip(columns, row)) for row in raw_rows]
            
            pagination_result = {
                'total_pages': 1,
                'total_records': len(report_data),
                'start_index': 1 if report_data else 0,
                'end_index': len(report_data)
            }
        else:
            # 📄 NORMAL MODE: Apply Pagination
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)
            report_data = pagination_result['results'] or []

            # ==============================================================
            # ✅ Calculate "Brought Forward" Balance for Paginated UI
            # ==============================================================
            if page > 1:
                per_page = 50
                offset = (page - 1) * per_page
                offset_query = f"""
                    SELECT ISNULL(SUM(Quantity), 0), ISNULL(SUM(UnitPrice), 0), ISNULL(SUM(Total), 0)
                    FROM (
                        {query}
                        OFFSET 0 ROWS FETCH NEXT {offset} ROWS ONLY
                    ) AS OffsetData
                """
                try:
                    cursor.execute(offset_query, params)
                    res = cursor.fetchone()
                    if res:
                        offset_qty = float(res[0])
                        offset_unit_price = float(res[1])
                        offset_total = float(res[2])
                except Exception as e:
                    print(f"Error calculating offset: {e}")

    conn.close()

    selected_filters = {
        'products': product_id,
        'dateFrom': date_from or 'N/A',
        'dateTo': date_to or 'N/A',
        'dateRange': date_range
    }

    return render_template(
        'reports/product_sale_detail_date.html',
        products=products,
        report_data=report_data,
        show_report=show_report,
        selected_filters=selected_filters,
        page=page,
        total_pages=pagination_result['total_pages'],
        total_records=pagination_result['total_records'],
        start_index=pagination_result['start_index'],
        end_index=pagination_result['end_index'],
        offset_qty=offset_qty,
        offset_unit_price=offset_unit_price,
        offset_total=offset_total
    )


@reports_bp.route('/reports/product-purchase-detail-date', methods=['GET', 'POST'])
@login_required
def product_purchase_detail_date():

    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch products for dropdown
    cursor.execute("""
        SELECT ProductID, ProductName
        FROM Products
        ORDER BY ProductName
    """)
    products = cursor.fetchall()

    report_data = []
    show_report = False
    selected_product = None
    date_from = None
    date_to = None

    if request.method == 'POST':

        product_id = request.form.get('products')
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        if not product_id:
            flash("Please select a product to run the report.", "error")
            conn.close()
            return render_template(
                'reports/product_purchase_detail_date.html',
                products=products,
                report_data=[],
                show_report=False
            )

        selected_product = product_id

        query = """
            SELECT
                p.RRNo,
                p.InvoiceDate,
                prt.PartnerName AS Supplier,
                pd.Quantity,
                pd.UnitPrice,
                ISNULL(pd.DiscountAmount, 0) AS DiscountAmount, -- NEW COLUMN
                (ISNULL(pd.Quantity, 0) * ISNULL(pd.UnitPrice, 0)) - ISNULL(pd.DiscountAmount, 0) AS Total
            FROM Purchase p
            JOIN PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
            JOIN Products pr ON pd.ProductID = pr.ProductID
            JOIN Partners prt ON p.PartnerID = prt.PartnerID
            WHERE pr.ProductID = ?
            AND ISNULL(p.PurchaseStatusID, 0) <> 9101  -- ✅ NEW: Exclude status 9101
        """

        params = [product_id]

        if date_from and date_to:
            query += " AND p.InvoiceDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])

        query += " ORDER BY p.InvoiceDate DESC"

        cursor.execute(query, params)
        report_data = cursor.fetchall()

        show_report = True

    conn.close()

    return render_template(
        'reports/product_purchase_detail_date.html',
        products=products,
        report_data=report_data,
        show_report=show_report,
        selected_product=selected_product,
        date_from=date_from,
        date_to=date_to
    )


@reports_bp.route('/reports/product-sale-purchase-summary', methods=['GET', 'POST'])
@login_required
def product_sale_purchase_summary():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch sale and purchase summary data (replace with actual query)
        # Example: summary_data = fetch_sale_purchase_summary(date_from, date_to)

        return render_template('reports/product_sale_purchase_summary.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/product_sale_purchase_summary.html')


@reports_bp.route('/reports/bank-sales-receipt', methods=['GET', 'POST'])
@login_required
def bank_sales_receipt():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch bank sales receipt data (replace with actual query)
        # Example: receipt_data = fetch_bank_sales_receipt(date_from, date_to)

        return render_template('reports/bank_sales_receipt.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/bank_sales_receipt.html')


@reports_bp.route('/reports/supplier-payments', methods=['GET', 'POST'])
@login_required
def supplier_payments():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch supplier payments data (replace with actual query)
        # Example: payments_data = fetch_supplier_payments(date_from, date_to)

        return render_template('reports/supplier_payments.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/supplier_payments.html')


@reports_bp.route('/reports/bank-receipts', methods=['GET', 'POST'])
@login_required
def bank_receipts():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch bank receipts data (replace with actual query)
        # Example: receipts_data = fetch_bank_receipts(date_from, date_to)

        return render_template('reports/bank_receipts.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/bank_receipts.html')


@reports_bp.route('/reports/bank-payments', methods=['GET', 'POST'])
@login_required
def bank_payments():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch bank payments data (replace with actual query)
        # Example: payments_data = fetch_bank_payments(date_from, date_to)

        return render_template('reports/bank_payments.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/bank_payments.html')


@reports_bp.route('/reports/bank-balances', methods=['GET', 'POST'])
@login_required
def bank_balances():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch bank balances data (replace with actual query)
        # Example: balances_data = fetch_bank_balances(date_from, date_to)

        return render_template('reports/bank_balances.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/bank_balances.html')


@reports_bp.route('/reports/bank-transfers', methods=['GET', 'POST'])
@login_required
def bank_transfers():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch bank transfers data (replace with actual query)
        # Example: transfers_data = fetch_bank_transfers(date_from, date_to)

        return render_template('reports/bank_transfers.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/bank_transfers.html')


@reports_bp.route('/reports/bank-activity', methods=['GET', 'POST'])
@login_required
def bank_activity():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch bank activity data (replace with actual query)
        # Example: activity_data = fetch_bank_activity(date_from, date_to)

        return render_template('reports/bank_activity.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/bank_activity.html')


@reports_bp.route('/reports/bank-activity-summary', methods=['GET', 'POST'])
@login_required
def bank_activity_summary():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch bank activity summary data (replace with actual query)
        # Example: summary_data = fetch_bank_activity_summary(date_from, date_to)

        return render_template('reports/bank_activity_summary.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/bank_activity_summary.html')


@reports_bp.route('/reports/bank-reconciled-items', methods=['GET', 'POST'])
@login_required
def bank_reconciled_items():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch reconciled items data (replace with actual query)
        # Example: reconciled_data = fetch_bank_reconciled_items(date_from, date_to)

        return render_template('reports/bank_reconciled_items.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/bank_reconciled_items.html')


@reports_bp.route('/reports/bank-ledger', methods=['GET', 'POST'])
@login_required
def bank_ledger():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template(
            'reports/bank_ledger.html',
            banks=[], report_data=[],
            totals={'DR': 0, 'CR': 0, 'Balance': 0},
            show_report=False, selected_filters={}
        )

    cursor = conn.cursor()

    # Load banks
    cursor.execute("SELECT BankID, BankName FROM Banks")
    banks = cursor.fetchall()

    report_data = []
    totals = {"DR": 0, "CR": 0, "Balance": 0}
    show_report = False

    selected_filters = {
        "bank": "", "bankName": "All",
        "dateFrom": "", "dateTo": "",
    }

    if request.method == 'POST':
        bank_id = request.form.get('bank')
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        selected_filters["bank"] = bank_id
        selected_filters["dateFrom"] = date_from
        selected_filters["dateTo"] = date_to

        if bank_id:
            # Get bank info (IMPORTANT: CurrentBalance)
            cursor.execute(
                "SELECT BankName, CurrentBalance FROM Banks WHERE BankID = ?",
                (bank_id,)
            )
            bank_row = cursor.fetchone()

            if not bank_row:
                conn.close()
                return render_template(
                    'reports/bank_ledger.html',
                    banks=banks, report_data=[], totals=totals,
                    show_report=False, selected_filters=selected_filters
                )

            bank_name, opening_balance = bank_row
            opening_balance = float(opening_balance or 0)
            selected_filters["bankName"] = bank_name

            # UPDATED QUERY: Fixed JOIN logic & Added CAST to prevent Integer Overflow DataErrors
            query = """
                SELECT 
                    bt.BankTransaction,
                    bt.ReferenceID,
                    ISNULL(bt.DRAmount,0),
                    ISNULL(bt.CRAmount,0),

                    r.VoucherDate,
                    r.VoucherNo,

                    p.VoucherDate,
                    p.VoucherNo,

                    -- Expense Columns
                    ed.InvoiceDate,
                    e.LegacyVoucherNo,

                    pr.PartnerName

                FROM BankTransaction bt
                
                -- CAST integer IDs to NVARCHAR(50) so SQL compares them as strings safely
                LEFT JOIN Receivable r ON bt.ReferenceID = CAST(r.ReceivableID AS NVARCHAR(50))
                LEFT JOIN Payable p ON bt.ReferenceID = CAST(p.PayableID AS NVARCHAR(50))
                LEFT JOIN ExpenseDetail ed ON bt.ReferenceID = CAST(ed.ExpenseDetailID AS NVARCHAR(50))
                
                -- Join Expense to get LegacyVoucherNo
                LEFT JOIN Expense e ON ed.ExpenseID = e.ExpenseID
                
                -- Added ed.PartnerID to COALESCE to grab the PartnerName for expenses
                LEFT JOIN Partners pr 
                    ON pr.PartnerID = COALESCE(r.PartnerID, p.PartnerID, ed.PartnerID)

                WHERE bt.BankID = ?
            """

            params = [bank_id]

            if date_from and date_to:
                query += """
                AND (
                    (r.VoucherDate BETWEEN ? AND ?)
                    OR
                    (p.VoucherDate BETWEEN ? AND ?)
                    OR
                    (ed.InvoiceDate BETWEEN ? AND ?)
                )
                """
                params.extend([date_from, date_to, date_from, date_to, date_from, date_to])

            # Sort by whichever date is populated
            query += " ORDER BY COALESCE(r.VoucherDate, p.VoucherDate, ed.InvoiceDate)"

            cursor.execute(query, tuple(params))
            rows = cursor.fetchall()

            # ✅ START FROM BANK BALANCE
            running_balance = opening_balance

            for row in rows:
                (
                    bt_id,
                    ref_id,
                    dr,
                    cr,
                    r_date,
                    r_voucher,
                    p_date,
                    p_voucher,
                    e_date,        
                    e_voucher,     
                    partner_name
                ) = row

                dr = float(dr or 0)
                cr = float(cr or 0)

                # Apply movement
                running_balance += dr - cr

                # Determine the correct Date and Voucher/RefNo to show
                transaction_date = r_date or p_date or e_date
                transaction_ref = r_voucher or p_voucher or e_voucher

                report_data.append({
                    "Date": transaction_date.strftime("%d/%m/%Y") if transaction_date else "",
                    "RefNo": transaction_ref or "",
                    "Detail": partner_name or "Expense Payment", 
                    "DR": dr,
                    "CR": cr,
                    "Balance": running_balance
                })

                totals["DR"] += dr
                totals["CR"] += cr

            totals["Balance"] = running_balance
            show_report = True

    conn.close()

    return render_template(
        'reports/bank_ledger.html',
        banks=banks,
        report_data=report_data,
        totals=totals,
        show_report=show_report,
        selected_filters=selected_filters
    )


@reports_bp.route('/reports/hatch-sale-detail', methods=['GET', 'POST'])
@login_required
def hatch_sale_detail():
    hatch_nos = []
    date_from = ''
    date_to = ''
    hatch_report_data = []
    sales_data_by_hatch = {}
    sales_summary = {}
    sales_data = []
    hatch_from = ''  # Prevent UnboundLocalError
    hatch_to = ''    # Prevent UnboundLocalError

    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch hatch numbers
    cursor.execute("""
        SELECT DISTINCT H.HatcheryID, H.HatchNo
        FROM SalesDetails SD
        JOIN Hatchery H ON SD.HatcheryID = H.HatcheryID
        WHERE SD.HatcheryID IS NOT NULL
        ORDER BY H.HatchNo
    """)
    hatch_nos = [{'HatcheryID': row[0], 'HatchNo': row[1]} for row in cursor.fetchall()]

    if request.method == 'POST':
        # Filters
        date_range = request.form.get('dateRange')
        date_from_str = request.form.get('dateFrom')
        date_to_str = request.form.get('dateTo')
        hatch_from = request.form.get('hatchFrom')
        hatch_to = request.form.get('hatchTo')

        today = datetime.today().date()

        # Date handling logic
        if date_range and date_range != 'na':
            if date_range == "today":
                date_from = date_to = today
            elif date_range == "thisWeek":
                date_from = today - timedelta(days=today.weekday())
                date_to = date_from + timedelta(days=6)
            elif date_range == "weekToDate":
                date_from = today - timedelta(days=today.weekday())
                date_to = today
            elif date_range == "thisMonth":
                date_from = today.replace(day=1)
                date_to = today.replace(day=calendar.monthrange(today.year, today.month)[1])
            elif date_range == "monthToDate":
                date_from = today.replace(day=1)
                date_to = today
            elif date_range == "thisYear":
                date_from = date(today.year, 1, 1)
                date_to = date(today.year, 12, 31)
            elif date_range == "yearToDate":
                date_from = date(today.year, 1, 1)
                date_to = today
            elif date_range == "allDates":
                date_from = date(1900, 1, 1)
                date_to = date(2100, 12, 31)
        else:
            date_from = datetime.strptime(date_from_str, "%Y-%m-%d").date() if date_from_str else today
            date_to = datetime.strptime(date_to_str, "%Y-%m-%d").date() if date_to_str else today

        if hatch_from and not hatch_to:
            # If hatch_to is empty, treat it as the same as hatch_from
            hatch_to = hatch_from
        elif not hatch_from:
            flash("Please select the Hatch From", "warning")
            return redirect(url_for('hatch_sale_detail'))


       # --- Hatch Report query as before ---
        hatch_query = """
            WITH HatchCapacity AS (
    SELECT HatchNo, SUM(Capacity) AS EggsSet, MIN(HatchDate) AS HatchDate
    FROM Hatchery
    GROUP BY HatchNo
)
SELECT 
    hc.HatchNo,
    hc.HatchDate,
    hc.EggsSet,   -- already summed correctly, no duplicates
    SUM(CASE WHEN p.ParameterName = 'Grade A' THEN hd.GradeQTY ELSE 0 END) AS GradeA,
    SUM(CASE WHEN p.ParameterName = 'Grade B' THEN hd.GradeQTY ELSE 0 END) AS GradeB,
    SUM(CASE WHEN p.ParameterName = 'Grade S' THEN hd.GradeQTY ELSE 0 END) AS GradeS,
    SUM(CASE WHEN p.ParameterName = 'Cull'    THEN hd.GradeQTY ELSE 0 END) AS Cull
FROM HatchCapacity hc
LEFT JOIN Hatchery h ON hc.HatchNo = h.HatchNo
LEFT JOIN HatcheryDetails hd ON h.HatcheryID = hd.HatcheryID
LEFT JOIN Products pr ON hd.ProductID = pr.ProductID
LEFT JOIN Parameter p ON pr.ProductGradeID = p.ParameterID
WHERE hc.HatchDate BETWEEN ? AND ?
  AND hc.HatchNo BETWEEN ? AND ?
GROUP BY hc.HatchNo, hc.HatchDate, hc.EggsSet
ORDER BY hc.HatchNo;

        """
        cursor.execute(hatch_query, [date_from, date_to, hatch_from, hatch_to])
        hatch_report_data = cursor.fetchall()

        # --- Hatch Sales Summary by hatch no ---
        sales_query = """
        SELECT 
            SD.HatcheryID,
            H.HatchNo,
            S.SaleDate,
            S.DeliveryChallanNo,
            P.PartnerName,
            P.PartyOldCode,
            PRM.ParameterName AS Grade,
            SD.UnitPrice,
            SD.Quantity,
            E.EmployeeName
        FROM Sales S
        JOIN SalesDetails SD ON S.SalesID = SD.SalesID
        JOIN Partners P ON S.PartnerID = P.PartnerID
        JOIN Products PR ON SD.ProductID = PR.ProductID
        JOIN Parameter PRM ON PR.ProductGradeID = PRM.ParameterID
        JOIN Hatchery H ON SD.HatcheryID = H.HatcheryID
        LEFT JOIN Employees E ON P.CategoryCode = E.Position
        WHERE S.SaleDate BETWEEN ? AND ?
        AND H.HatchNo BETWEEN ? AND ?

        ORDER BY SD.HatcheryID, S.SaleDate DESC, S.DeliveryChallanNo DESC
        """
        cursor.execute(sales_query, [date_from, date_to, hatch_from, hatch_to])
        sales_records = cursor.fetchall()

        # Group sales data by hatch no
        sales_data_by_hatch = {}
        for r in sales_records:
            hatchery_id = r[0]
            hatch_no = r[1]
            sale_entry = {
                'SaleDate': r[2],
                'DeliveryChallanNo': r[3],
                'PartnerName': r[4],
                'PartyOldCode': r[5],
                'Grade': r[6],
                'Rate': r[7],
                'Quantity': r[8],
                'Amount': float(r[7]) * float(r[8]),
                'SalesMan': r[9] or "N/A"
            }
            if hatch_no not in sales_data_by_hatch:
                sales_data_by_hatch[hatch_no] = []
            sales_data_by_hatch[hatch_no].append(sale_entry)

        # --- Sales Summary by SalesMan ---
        sales_summary = {}
        for r in sales_records:
            employee_name = r[9] or "N/A"
            quantity = r[8] or 0

            if employee_name not in sales_summary:
                sales_summary[employee_name] = 0
            sales_summary[employee_name] += quantity


    conn.close()

    return render_template(
        'reports/hatch_sale_detail.html',
        hatch_nos=hatch_nos,
        hatch_from=hatch_from,
        hatch_to=hatch_to,
        date_from=date_from,
        date_to=date_to,
        hatch_report_data=hatch_report_data,
        sales_data_by_hatch=sales_data_by_hatch,
        sales_summary=sales_summary,
        Decimal=Decimal
    )


@reports_bp.route('/reports/balance-sheet', methods=['GET', 'POST'])
@login_required
def balance_sheet():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch balance sheet data
        # Example: sheet_data = fetch_balance_sheet(date_from, date_to)

        return render_template('reports/balance_sheet.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/balance_sheet.html')


@reports_bp.route('/reports/income-statement', methods=['GET', 'POST'])
@login_required
def income_statement():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch income statement data
        # Example: income_data = fetch_income_statement(date_from, date_to)

        return render_template('reports/income_statement.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/income_statement.html')


@reports_bp.route('/reports/nominal-activities', methods=['GET', 'POST'])
@login_required
def nominal_activities():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch nominal activities data
        # Example: activities_data = fetch_nominal_activities(date_from, date_to)

        return render_template('reports/nominal_activities.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/nominal_activities.html')


@reports_bp.route('/reports/journal-day-book', methods=['GET', 'POST'])
@login_required
def journal_day_book():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch journal day book data
        # Example: journal_data = fetch_journal_day_book(date_from, date_to)

        return render_template('reports/journal_day_book.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/journal_day_book.html')


@reports_bp.route('/reports/nominal-acc-list', methods=['GET', 'POST'])
@login_required
def nominal_acc_list():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch nominal account list data
        # Example: acc_list_data = fetch_nominal_acc_list(date_from, date_to)

        return render_template('reports/nominal_acc_list.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/nominal_acc_list.html')


@reports_bp.route('/reports/user-list', methods=['GET', 'POST'])
@login_required
def user_list():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch user list data
        # Example: user_data = fetch_user_list(date_from, date_to)

        return render_template('reports/user_list.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/user_list.html')


@reports_bp.route('/reports/trial-balance', methods=['GET', 'POST'])
@login_required
def trial_balance():
    as_on = request.form.get('asOnDate')
    data = OrderedDict()
    grand_dr = grand_cr = 0

    if as_on:
        conn = get_db_connection()
        cursor = conn.cursor()

        sql = """
        SELECT
          p.AccountID     AS parent_id,
          p.AccountName   AS parent_name,
          c.AccountID     AS child_id,
          c.AccountName   AS child_name,
          COALESCE(SUM(l.DebitAmount),0)  AS Debit,
          COALESCE(SUM(l.CreditAmount),0) AS Credit
        FROM ChartOfAccounts p
        LEFT JOIN ChartOfAccounts c ON c.ParentAccountID = p.AccountID
        LEFT JOIN Ledger l ON l.AccountID = c.AccountID AND l.LedgerDate <= ?
        WHERE p.ParentAccountID IS NULL
        GROUP BY p.AccountID, p.AccountName, c.AccountID, c.AccountName
        ORDER BY p.AccountName, c.AccountName
        """
        rows = cursor.execute(sql, (as_on,)).fetchall()
        conn.close()

        for parent_id, parent_name, child_id, child_name, dr, cr in rows:
            if parent_id not in data:
                data[parent_id] = {
                    'name': parent_name,
                    'children': [],
                    'subtotal_dr': 0,
                    'subtotal_cr': 0
                }
            if dr != 0 or cr != 0:
                data[parent_id]['children'].append({
                    'id': child_id,
                    'name': child_name or '(no sub-account)',
                    'dr': dr,
                    'cr': cr
                })
                data[parent_id]['subtotal_dr'] += dr
                data[parent_id]['subtotal_cr'] += cr

        # Filter empty parents
        data = OrderedDict((pid, p) for pid, p in data.items() if p['children'])
        grand_dr = sum(p['subtotal_dr'] for p in data.values())
        grand_cr = sum(p['subtotal_cr'] for p in data.values())

    return render_template(
        'reports/trial_balance.html',
        as_on=as_on,
        data=data,
        grand_dr=grand_dr,
        grand_cr=grand_cr
    )


@reports_bp.route('/reports/trial-balance-detail')
@login_required
def trial_balance_detail():
    """
    Given an account_id, date_from, date_to as query params, fetch all
    ledger entries for that account in the period and render them in a
    read-only table with a running balance.
    """
    account_id = request.args.get('account_id')
    date_from  = request.args.get('date_from')
    date_to    = request.args.get('date_to')

    # Basic validation
    if not account_id or not date_from or not date_to:
        flash("Missing account or date parameters.", "error")
        return redirect(url_for('trial_balance_report'))

    conn   = get_db_connection()
    cursor = conn.cursor()

    # 1) Fetch account’s name/description for header
    cursor.execute("""
        SELECT AccountName, Description
        FROM ChartOfAccounts
        WHERE AccountID = ?
    """, account_id)
    row = cursor.fetchone()
    if not row:
        flash("Account not found.", "error")
        conn.close()
        return redirect(url_for('trial_balance_report'))

    account_name, account_desc = row

    # 2) Fetch all Ledger rows for this account in the date range,
    #    without VoucherNo
    cursor.execute("""
        SELECT 
            LedgerDate,
            VoucherDate,
            Description,
            COALESCE(DebitAmount, 0)  AS Dr,
            COALESCE(CreditAmount, 0) AS Cr
        FROM Ledger
        WHERE AccountID = ?
          AND LedgerDate BETWEEN ? AND ?
        ORDER BY LedgerDate, LedgerID
    """, account_id, date_from, date_to)
    rows = cursor.fetchall()
    conn.close()

    # 3) Build a list of dicts and compute running balance
    ledger_entries = []
    running_balance = 0
    for ld_date, voucher_date, ld_desc, dr_amt, cr_amt in rows:
        # Increase running balance by Debit, decrease by Credit
        running_balance += dr_amt
        running_balance -= cr_amt

        ledger_entries.append({
            'date':            ld_date,
            'voucher_date':    voucher_date,
            'description':     ld_desc,
            'dr':              dr_amt,
            'cr':              cr_amt,
            'running_balance': running_balance
        })

    return render_template(
        'reports/trial_balance_detail.html',
        account_id     = account_id,
        account_name   = account_name,
        account_desc   = account_desc,
        date_from      = date_from,
        date_to        = date_to,
        ledger_entries = ledger_entries
    )


@reports_bp.route('/reports/main-acc-report', methods=['GET', 'POST'])
@login_required
def main_acc_report():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch main account report data
        return render_template('reports/main_acc_report.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/main_acc_report.html')


@reports_bp.route('/reports/main-acc-list', methods=['GET', 'POST'])
@login_required
def main_acc_list():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch main account list data
        return render_template('reports/main_acc_list.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/main_acc_list.html')


@reports_bp.route('/reports/party-code-list', methods=['GET', 'POST'])
@login_required
def party_code_list():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch party code list data
        return render_template('reports/party_code_list.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/party_code_list.html')


@reports_bp.route('/reports/party-opening', methods=['GET', 'POST'])
@login_required
def party_opening():
    data = []

    if request.method == 'POST':
        as_of_date = request.form.get('as_of_date')
        partner_type = request.form.get('partner_type')  # 'customer', 'supplier', or 'all'

        conn = get_db_connection()
        if conn:
            cursor = conn.cursor()
            try:
                # Adjust the WHERE clause based on partner type
                if partner_type == 'customer':
                    partner_type_condition = "p.PartnerTypeID = 14"
                    params = (as_of_date,)
                elif partner_type == 'supplier':
                    partner_type_condition = "p.PartnerTypeID = 15"
                    params = (as_of_date,)
                else:  # 'all'
                    partner_type_condition = "p.PartnerTypeID IN (14, 15)"
                    params = (as_of_date,)

                query = f"""
                        SELECT 
                            p.PartnerName,
                            p.PartyOldCode,
                            CASE 
                                WHEN (p.OpeningBalance + (COALESCE(SUM(l.DebitAmount),0) - COALESCE(SUM(l.CreditAmount),0))) > 0 
                                THEN (p.OpeningBalance + (COALESCE(SUM(l.DebitAmount),0) - COALESCE(SUM(l.CreditAmount),0))) 
                                ELSE 0 
                            END AS DebitAmount,
                            CASE 
                                WHEN (p.OpeningBalance + (COALESCE(SUM(l.DebitAmount),0) - COALESCE(SUM(l.CreditAmount),0))) < 0 
                                THEN ABS(p.OpeningBalance + (COALESCE(SUM(l.DebitAmount),0) - COALESCE(SUM(l.CreditAmount),0))) 
                                ELSE 0 
                            END AS CreditAmount
                        FROM Partners p
                        LEFT JOIN Ledger l 
                            ON p.PartnerID = l.PartnerID 
                            AND CAST(l.VoucherDate AS date) <= CAST(? AS date)

                        WHERE 
                            {partner_type_condition}
                        GROUP BY p.PartnerName, p.PartyOldCode, p.OpeningBalance
                        HAVING 
                            (p.OpeningBalance + (COALESCE(SUM(l.DebitAmount),0) - COALESCE(SUM(l.CreditAmount),0))) <> 0
                        ORDER BY LOWER(p.PartnerName)
                    """



                cursor.execute(query, params)
                rows = cursor.fetchall()
                columns = [column[0] for column in cursor.description]
                data = [dict(zip(columns, row)) for row in rows]

            except Exception as e:
                print(f"❌ Error fetching opening balances: {e}")
            finally:
                conn.close()

        return render_template(
            'reports/party_opening.html',
            as_of_date=as_of_date,
            partner_type=partner_type,
            opening_balances=data,
            report_run=True
        )

    # Default (GET) – show "All" selected
    return render_template(
        'reports/party_opening.html',
        as_of_date=None,
        partner_type='all',
        opening_balances=[],
        report_run=False
    )


@reports_bp.route('/reports/party-closing', methods=['GET', 'POST'])
@login_required
def party_closing():
    data = []
    report_run = False
    date_from = None
    date_to = None
    selected_salesman_id = 'all'
    salesman_position = ''
    salesman_name = 'All Salesmen'

    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch Salesmen (JobID = 1)
    cursor.execute("""
        SELECT EmployeeID, EmployeeName, ISNULL(Position, '') as Position
        FROM Employees
        WHERE JobID = 1
        ORDER BY EmployeeName
    """)
    salesmen = cursor.fetchall()

    def salesman_meta(emp_id):
        for (eid, ename, pos) in salesmen:
            if str(eid) == str(emp_id):
                return (ename or '', (pos or '').strip())
        return ('', '')

    if request.method == 'POST':
        report_run = True
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')
        selected_salesman_id = request.form.get('salesmanId', 'all')

        if selected_salesman_id != 'all' and str(selected_salesman_id).isdigit():
            salesman_name, salesman_position = salesman_meta(selected_salesman_id)
        else:
            selected_salesman_id = 'all'
            salesman_name = 'All Salesmen'
            salesman_position = ''

        try:
            query = """
                WITH PartyNet AS (
                    SELECT
                        p.PartnerName, p.PartyOldCode, p.ContactNo, p.CategoryCode,
                        ISNULL(p.OpeningBalance, 0) AS OpeningBalance,
                        SUM(
                            CASE
                                WHEN COALESCE(l.VoucherDate, l.LedgerDate, l.[Date]) <= ?
                                THEN ISNULL(l.DebitAmount, 0) - ISNULL(l.CreditAmount, 0)
                                ELSE 0
                            END
                        ) AS LedgerNet
                    FROM Partners p
                    LEFT JOIN Ledger l ON l.PartnerID = p.PartnerID
                    WHERE p.PartnerTypeID IN (14,15)
                      AND (
                            ? = 'all'
                            OR EXISTS (
                                SELECT 1 FROM Employees e 
                                WHERE e.EmployeeID = ? 
                                AND LTRIM(RTRIM(ISNULL(e.Position,''))) = LTRIM(RTRIM(ISNULL(p.CategoryCode,'')))
                            )
                      )
                    GROUP BY p.PartnerName, p.PartyOldCode, p.ContactNo, p.OpeningBalance, p.CategoryCode
                )
                SELECT
                    pn.*,
                    ISNULL(emp.EmployeeName, 'Unassigned / Other') AS SalesmanGroup,
                    CASE WHEN (pn.OpeningBalance + pn.LedgerNet) > 0 THEN (pn.OpeningBalance + pn.LedgerNet) ELSE 0 END AS DebitBalance,
                    CASE WHEN (pn.OpeningBalance + pn.LedgerNet) < 0 THEN ABS(pn.OpeningBalance + pn.LedgerNet) ELSE 0 END AS CreditBalance
                FROM PartyNet pn
                LEFT JOIN Employees emp ON LTRIM(RTRIM(pn.CategoryCode)) = LTRIM(RTRIM(emp.Position)) AND emp.JobID = 1
                ORDER BY SalesmanGroup, PartnerName;
            """
            emp_id_int = int(selected_salesman_id) if str(selected_salesman_id).isdigit() else 0
            params = [date_to, str(selected_salesman_id), emp_id_int]

            cursor.execute(query, params)
            rows = cursor.fetchall()
            cols = [c[0] for c in cursor.description]
            data = [dict(zip(cols, r)) for r in rows]

            # Filter out zero-balance accounts
            data = [r for r in data if any([r['OpeningBalance'], r['DebitBalance'], r['CreditBalance']])]

        except Exception as e:
            print(f"❌ Error: {e}")
        finally:
            conn.close()

        return render_template('reports/party_closing.html', salesmen=salesmen, 
                               selected_salesman_id=selected_salesman_id, salesman_name=salesman_name, 
                               salesman_position=salesman_position, date_from=date_from, 
                               date_to=date_to, data=data, report_run=True)

    conn.close()
    return render_template('reports/party_closing.html', salesmen=salesmen, 
                           selected_salesman_id='all', salesman_name='All Salesmen', 
                           salesman_position='', data=[], report_run=False)


@reports_bp.route('/reports/payment-detail', methods=['GET', 'POST'])
@login_required
def paymanet_detail():

    conn = get_db_connection()

    if not conn:
        flash('Database connection failed.', 'error')

        return render_template(
            'reports/payment_detail.html',
            suppliers=[],
            report_data=[],
            show_report=False,
            selected_filters={}
        )

    cursor = conn.cursor()

    # =========================
    # SUPPLIER LIST
    # =========================
    cursor.execute("""
        SELECT
            PartnerID,
            PartnerName
        FROM Partners
        WHERE PartnerTypeID = 15
        ORDER BY PartnerName
    """)

    suppliers = cursor.fetchall()

    # =========================
    # FILTERS
    # =========================
    filters = request.values

    supplier_id = filters.get('supplier', 'All').strip()

    date_from = filters.get('dateFrom', '').strip()

    date_to = filters.get('dateTo', '').strip()

    page = int(filters.get('page', 1))

    # =========================
    # BASE QUERY
    # =========================
    # 🟢 NEW: Replaced ap.VoucherDate with ISNULL(ap.LineItemDate, ap.VoucherDate) AS VoucherDate
    query = """
        SELECT
            ap.VoucherNo,
            ISNULL(ap.LineItemDate, ap.VoucherDate) AS VoucherDate,
            p.PartnerName AS Supplier,
            ap.Description,
            ap.DebitAmount,
            ap.CreditAmount

        FROM Payable ap

        LEFT JOIN Partners p
            ON ap.PartnerID = p.PartnerID

        WHERE 1 = 1
        AND ISNULL(ap.StatusID, 0) <> 9101  -- ✅ NEW: Exclude status 9101
    """

    params = []

    # =========================
    # SUPPLIER FILTER
    # =========================
    if supplier_id and supplier_id != 'All':

        query += " AND ap.PartnerID = ?"

        params.append(supplier_id)

    # =========================
    # DATE FILTER
    # =========================
    try:

        if date_from and date_to:

            df = datetime.strptime(
                date_from,
                '%Y-%m-%d'
            ).date()

            dt = datetime.strptime(
                date_to,
                '%Y-%m-%d'
            ).date()

            # 🟢 NEW: Filtering is now applied to LineItemDate
            query += """
                AND CAST(ISNULL(ap.LineItemDate, ap.VoucherDate) AS DATE)
                BETWEEN ? AND ?
            """

            params.extend([df, dt])

    except ValueError:

        flash("Invalid date format.", "error")

    # =========================
    # ORDERING
    # =========================
    # 🟢 NEW: Ordering is now based on LineItemDate
    query += """
        ORDER BY
            ISNULL(ap.LineItemDate, ap.VoucherDate) DESC,
            ap.PayableID DESC
    """

    # =========================
    # SHOW REPORT
    # =========================
    
    show_report = (
        request.method == 'POST'
        or any([
            filters.get('page'),
            supplier_id != 'All',
            date_from,
            date_to
        ])
    )

    # =========================
    # REPORT GENERATION
    # =========================
    if show_report:

        try:

            base_query = query.rsplit("ORDER BY", 1)[0]

            count_query = f"""
                SELECT COUNT(*)
                FROM ({base_query}) AS x
            """

            pagination = paginate_query(
                cursor,
                query,
                count_query,
                params,
                page,
                per_page=50
            )

            report_data = pagination['results']

            totals = {
                'Debit': sum(
                    float(row['DebitAmount'] or 0)
                    for row in report_data
                ),

                'Credit': sum(
                    float(row['CreditAmount'] or 0)
                    for row in report_data
                )
            }

            conn.close()

            return render_template(
                'reports/payment_detail.html',

                suppliers=suppliers,

                report_data=report_data,

                totals=totals,

                show_report=True,

                selected_filters={
                    'supplier': supplier_id or 'All',
                    'dateFrom': date_from,
                    'dateTo': date_to
                },

                page=page,

                total_pages=pagination['total_pages'],

                total_records=pagination['total_records'],

                start_index=pagination['start_index'],

                end_index=pagination['end_index']
            )

        except Exception as e:

            flash(f"Database error: {e}", "error")

    conn.close()

    # =========================
    # DEFAULT RETURN
    # =========================
    return render_template(
        'reports/payment_detail.html',

        suppliers=suppliers,

        report_data=[],

        totals={
            'Debit': 0,
            'Credit': 0
        },

        show_report=False,

        selected_filters={
            'supplier': 'All',
            'dateFrom': '',
            'dateTo': ''
        },

        page=1,

        total_pages=1,

        total_records=0,

        start_index=0,

        end_index=0
    )


@reports_bp.route('/reports/payment-voucher-detail', methods=['GET', 'POST'])
@login_required
def payment_voucher_detail():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch payment voucher sub detail data
        return render_template('reports/payment_voucher_detail.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/payment_voucher_detail.html')


@reports_bp.route('/reports/payment-voucher', methods=['GET', 'POST'])
@login_required
def payment_voucher():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch parties voucher data
        return render_template('reports/payment_voucher.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/payment_voucher.html')


@reports_bp.route('/reports/trial-balance-report', methods=['GET', 'POST'])
@login_required
def trial_balance_report():
    date_from = request.form.get('dateFrom', '')
    date_to   = request.form.get('dateTo', '')
    
    report    = []
    total_dr  = 0.0
    total_cr  = 0.0

    if request.method == 'POST' and date_from and date_to:
        # Calls the cached function. If the dates match a previous search within 5 mins, 
        # it skips the massive SQL query entirely and returns instantly!
        report, total_dr, total_cr = get_trial_balance_data(date_from, date_to)

    return render_template(
        'reports/trial_balance_report.html',
        date_from=date_from,
        date_to=date_to,
        report=report,
        total_dr=f"{total_dr:,.2f}",
        total_cr=f"{total_cr:,.2f}"
    )


@reports_bp.route('/reports/expense-nominal-summary', methods=['GET', 'POST'])
@login_required
def expense_nominal_summary():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        return render_template(
            'reports/expense_nominal_summary.html',
            date_from=date_from,
            date_to=date_to
        )

    return render_template('reports/expense_nominal_summary.html')


@reports_bp.route('/reports/general-expense', methods=['GET', 'POST'])
@login_required
def general_expense():

    conn = get_db_connection()
    cursor = conn.cursor()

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

    default_filters = {
        'accountID': 'N/A',
        'accountName': 'N/A',
        'dateFrom': 'N/A',
        'dateTo': 'N/A'
    }

    default_totals = {
        'Quantity': '',
        'Amount': 0.0,
        'Total': 0.0
    }

    def safe_date(d):
        if not d:
            return None

        d = d.strip()

        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
            try:
                return datetime.strptime(d, fmt).date()
            except ValueError:
                continue

        return None

    if request.method == "POST":
        accountID = request.form.get('accountID')
        date_range = request.form.get('dateRange')
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        if not accountID:
            flash("Please select an expense account.", "error")
            conn.close()
            return render_template(
                "reports/general_expense.html",
                accounts=accounts,
                report_data=[],
                totals=default_totals,
                selected_filters=default_filters,
                show_report=False
            )

        # ✅ Swapped to only use ed.InvoiceDate
        date_expr = "CAST(ed.InvoiceDate AS DATE)"

        query = f"""
            SELECT 
                e.LegacyVoucherNo AS VoucherNo,

                CONVERT(VARCHAR(10), ed.InvoiceDate, 23) AS [Date],

                STRING_AGG(ISNULL(ed.ItemDescription, ''), ', ') AS Description,

                CASE 
                    WHEN SUM(CASE WHEN ed.Quantity IS NOT NULL THEN 1 ELSE 0 END) = 0 
                        THEN 'N/A'
                    ELSE CAST(SUM(ISNULL(ed.Quantity, 0)) AS NVARCHAR(20))
                END AS Quantity,

                SUM(ISNULL(ed.DebitAmount, 0)) AS Amount,

                SUM(ISNULL(ed.Quantity, 0) * ISNULL(ed.DebitAmount, 0)) AS Total

            FROM Expense e

            INNER JOIN ExpenseDetail ed
                ON e.ExpenseID = ed.ExpenseID

            WHERE ed.AccountID = ?
        """

        params = [accountID]

        today = date.today()
        df = safe_date(date_from)
        dt = safe_date(date_to)

        if date_range and date_range != "allDates":

            if date_range == "today":
                query += f" AND {date_expr} = ?"
                params.append(today)
                date_from = today.strftime("%Y-%m-%d")
                date_to = today.strftime("%Y-%m-%d")

            elif date_range == "thisWeek":
                start = today - timedelta(days=today.weekday())
                query += f" AND {date_expr} BETWEEN ? AND ?"
                params.extend([start, today])
                date_from = start.strftime("%Y-%m-%d")
                date_to = today.strftime("%Y-%m-%d")

            elif date_range == "thisMonth":
                start = today.replace(day=1)
                query += f" AND {date_expr} BETWEEN ? AND ?"
                params.extend([start, today])
                date_from = start.strftime("%Y-%m-%d")
                date_to = today.strftime("%Y-%m-%d")

            elif date_range == "thisYear":
                start = today.replace(month=1, day=1)
                query += f" AND {date_expr} BETWEEN ? AND ?"
                params.extend([start, today])
                date_from = start.strftime("%Y-%m-%d")
                date_to = today.strftime("%Y-%m-%d")

        else:
            if df:
                query += f" AND {date_expr} >= ?"
                params.append(df)

            if dt:
                query += f" AND {date_expr} <= ?"
                params.append(dt)

        query += """
            GROUP BY
                e.LegacyVoucherNo,
                ed.InvoiceDate
            ORDER BY
                ed.InvoiceDate DESC,
                e.LegacyVoucherNo DESC
        """

        cursor.execute(query, params)

        cols = [c[0] for c in cursor.description]
        rows = cursor.fetchall()
        report_data = [dict(zip(cols, row)) for row in rows]

        totals = {
            "Quantity": "",
            "Amount": sum(float(r["Amount"] or 0) for r in report_data),
            "Total": sum(float(r["Total"] or 0) for r in report_data)
        }

        account_name = ""
        for a in accounts:
            if str(a.AccountID) == str(accountID):
                account_name = a.AccountName
                break

        selected_filters = {
            "accountID": accountID,
            "accountName": account_name,
            "dateFrom": date_from or '',
            "dateTo": date_to or ''
        }

        conn.close()

        return render_template(
            "reports/general_expense.html",
            accounts=accounts,
            report_data=report_data,
            totals=totals,
            selected_filters=selected_filters,
            show_report=True
        )

    conn.close()

    return render_template(
        "reports/general_expense.html",
        accounts=accounts,
        report_data=[],
        totals=default_totals,
        selected_filters=default_filters,
        show_report=False
    )


@reports_bp.route('/reports/electricity-expense', methods=['GET', 'POST'])
@login_required
def electricity_expense():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/electricity_expense.html',
                               report_data=[],
                               selected_filters={},
                               totals={},
                               show_report=False)

    cursor = conn.cursor()

    default_filters = {
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'dateRange': 'allDates'
    }
    default_totals = {'Amount': 0.00}

    filters = request.form if request.method == 'POST' else request.args
    date_range       = filters.get('dateRange', '').strip()
    date_from_str    = filters.get('dateFrom', '').strip()
    date_to_str      = filters.get('dateTo', '').strip()

    # ✅ Swapped to ed.InvoiceDate
    query = """
        SELECT 
            e.LegacyVoucherNo AS VoucherNo,
            ed.InvoiceDate    AS [Date],
            STRING_AGG(ed.ItemDescription, ', ') AS Description,
            v.VicinityName    AS Location,
            SUM(ISNULL(ed.DebitAmount, 0)) AS Amount
        FROM Expense e
        LEFT JOIN ExpenseDetail ed ON e.ExpenseID = ed.ExpenseID
        LEFT JOIN Vicinity v       ON e.VicinityID = v.VicinityID
        WHERE ed.AccountID = 80024
    """

    params = []
    today = date.today()

    def parse_date_safe(date_str):
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    df = parse_date_safe(date_from_str)
    dt = parse_date_safe(date_to_str)

    # Apply date range filters
    if date_range and date_range != 'allDates':
        if date_range == 'today':
            query += " AND ed.InvoiceDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND ed.InvoiceDate >= ?"
            params.append(df)
        elif dt:
            query += " AND ed.InvoiceDate <= ?"
            params.append(dt)

    query += """
       GROUP BY e.LegacyVoucherNo, ed.InvoiceDate, v.VicinityName
       ORDER BY ed.InvoiceDate DESC
    """

    show_report = request.method == 'POST' or any([
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('dateRange'),
    ])

    report_data, totals = [], default_totals

    if show_report:
        try:
            cursor.execute(query, params)
            cols = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(cols, row)) for row in rows]

            totals = {'Amount': sum(r['Amount'] for r in report_data)}

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'dateRange': date_range or 'allDates',
            }

            conn.close()
            return render_template('reports/electricity_expense.html',
                                   report_data=report_data,
                                   totals=totals,
                                   selected_filters=selected_filters,
                                   show_report=True)
        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    return render_template('reports/electricity_expense.html',
                           report_data=[],
                           totals=default_totals,
                           selected_filters=default_filters,
                           show_report=False)


@reports_bp.route('/reports/rent-expense', methods=['GET', 'POST'])
@login_required
def rent_expense():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/rent_expense.html',
                               report_data=[],
                               selected_filters={},
                               totals={},
                               show_report=False)

    cursor = conn.cursor()

    default_filters = {
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'dateRange': 'allDates'
    }
    default_totals = {'Amount': 0.00}

    filters = request.form if request.method == 'POST' else request.args
    date_range    = filters.get('dateRange', '').strip()
    date_from_str = filters.get('dateFrom', '').strip()
    date_to_str   = filters.get('dateTo', '').strip()

    # ✅ Swapped to ed.InvoiceDate
    query = """
        SELECT 
            e.LegacyVoucherNo AS VoucherNo,
            ed.InvoiceDate    AS [Date],
            STRING_AGG(ed.ItemDescription, ', ') AS Description,
            SUM(ISNULL(ed.DebitAmount, 0)) AS Amount
        FROM Expense e
        LEFT JOIN ExpenseDetail ed ON e.ExpenseID = ed.ExpenseID
        WHERE ed.AccountID = 80013
    """

    params = []
    today = date.today()

    def parse_date_safe(date_str):
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    df = parse_date_safe(date_from_str)
    dt = parse_date_safe(date_to_str)

    # Apply Date Range filters
    if date_range and date_range != 'allDates':
        if date_range == 'today':
            query += " AND ed.InvoiceDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND ed.InvoiceDate >= ?"
            params.append(df)
        elif dt:
            query += " AND ed.InvoiceDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, ed.InvoiceDate
        ORDER BY ed.InvoiceDate DESC
    """

    show_report = request.method == 'POST' or any([
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('dateRange'),
    ])

    report_data, totals = [], default_totals

    if show_report:
        try:
            cursor.execute(query, params)
            cols = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(cols, row)) for row in rows]

            totals = {'Amount': sum(r['Amount'] for r in report_data)}

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'dateRange': date_range or 'allDates',
            }

            conn.close()
            return render_template('reports/rent_expense.html',
                                   report_data=report_data,
                                   totals=totals,
                                   selected_filters=selected_filters,
                                   show_report=True)
        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    return render_template('reports/rent_expense.html',
                           report_data=[],
                           totals=default_totals,
                           selected_filters=default_filters,
                           show_report=False)


@reports_bp.route('/reports/admin-expense', methods=['GET', 'POST'])
@login_required
def admin_expense():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template(
            'reports/admin_expense.html',
            report_data=[],
            selected_filters={},
            totals={},
            show_report=False
        )

    cursor = conn.cursor()

    default_filters = {
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'dateRange': 'allDates'
    }

    default_totals = {
        'TotalQuantity': 0.00,
        'TotalAmount': 0.00,
        'LineTotal': 0.00
    }

    filters = request.form if request.method == 'POST' else request.args
    date_range = filters.get('dateRange', '').strip()
    date_from_str = filters.get('dateFrom', '').strip()
    date_to_str = filters.get('dateTo', '').strip()

    query = """
    SELECT 
        e.LegacyVoucherNo AS VoucherNo,
        ed.InvoiceDate    AS [Date],
        STRING_AGG(ISNULL(ed.ItemDescription, 'N/A'), ', ') AS Description,

        STRING_AGG(
            CASE 
                WHEN ed.Quantity IS NULL THEN 'N/A'
                ELSE CAST(CAST(ed.Quantity AS DECIMAL(18,2)) AS NVARCHAR(30))
            END,
            ', '
        ) AS Quantity,

        STRING_AGG(
            CASE 
                WHEN ed.DebitAmount IS NULL THEN 'N/A'
                ELSE CAST(CAST(ed.DebitAmount AS DECIMAL(18,2)) AS NVARCHAR(30))
            END,
            ', '
        ) AS Amount,

        SUM(ISNULL(ed.Quantity, 0)) AS TotalQuantity,
        SUM(ISNULL(ed.DebitAmount, 0)) AS TotalAmount,
        SUM(ISNULL(ed.Quantity, 0) * ISNULL(ed.DebitAmount, 0)) AS LineTotal

    FROM Expense e
    LEFT JOIN ExpenseDetail ed ON e.ExpenseID = ed.ExpenseID
    WHERE ed.AccountID = 80023
    """

    params = []
    today = date.today()

    def parse_date_safe(date_str):
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    df = parse_date_safe(date_from_str)
    dt = parse_date_safe(date_to_str)

    if date_range and date_range != 'allDates':
        if date_range == 'today':
            query += " AND ed.InvoiceDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'weekToDate':
            week_start = today - timedelta(days=today.weekday())
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            month_end = today.replace(day=calendar.monthrange(today.year, today.month)[1])
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([month_start, month_end])
        elif date_range == 'monthToDate':
            month_start = today.replace(day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            year_end = today.replace(month=12, day=31)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([year_start, year_end])
        elif date_range == 'yearToDate':
            year_start = today.replace(month=1, day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND ed.InvoiceDate >= ?"
            params.append(df)
        elif dt:
            query += " AND ed.InvoiceDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, ed.InvoiceDate
        ORDER BY ed.InvoiceDate DESC, e.LegacyVoucherNo DESC
    """

    show_report = request.method == 'POST' or any([
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('dateRange'),
    ])

    report_data = []
    totals = default_totals

    if show_report:
        try:
            cursor.execute(query, params)
            cols = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(cols, row)) for row in rows]

            totals = {
                'TotalQuantity': sum(float(r['TotalQuantity'] or 0) for r in report_data),
                'TotalAmount': sum(float(r['TotalAmount'] or 0) for r in report_data),
                'LineTotal': sum(float(r['LineTotal'] or 0) for r in report_data),
            }

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'dateRange': date_range or 'allDates',
            }

            conn.close()
            return render_template(
                'reports/admin_expense.html',
                report_data=report_data,
                totals=totals,
                selected_filters=selected_filters,
                show_report=True
            )

        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    return render_template(
        'reports/admin_expense.html',
        report_data=[],
        totals=default_totals,
        selected_filters=default_filters,
        show_report=False
    )


@reports_bp.route('/reports/production-expense', methods=['GET', 'POST'])
@login_required
def production_expense():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/production_expense.html',
                               report_data=[],
                               selected_filters={},
                               totals={},
                               show_report=False)

    cursor = conn.cursor()

    default_filters = {
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'dateRange': 'allDates'
    }
    default_totals = {
        'Amount': 0.00
    }

    filters = request.form if request.method == 'POST' else request.args
    date_range    = filters.get('dateRange', '').strip()
    date_from_str = filters.get('dateFrom', '').strip()
    date_to_str   = filters.get('dateTo', '').strip()

    # ✅ Use AccountID = 80004 for Production Expense
    query = """
        SELECT 
            e.LegacyVoucherNo AS VoucherNo,
            ed.InvoiceDate    AS [Date],
            STRING_AGG(ed.ItemDescription, ', ') AS Description,
            SUM(ISNULL(ed.DebitAmount, 0)) AS Amount,
            STRING_AGG(CAST(ed.Quantity AS NVARCHAR), ', ') AS Quantity
        FROM Expense e
        LEFT JOIN ExpenseDetail ed ON e.ExpenseID = ed.ExpenseID
        WHERE ed.AccountID = 80004
        """

    params = []
    today = date.today()

    def parse_date_safe(date_str):
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    df = parse_date_safe(date_from_str)
    dt = parse_date_safe(date_to_str)

    # Apply Date Range filters
    if date_range and date_range != 'allDates':
        if date_range == 'today':
            query += " AND ed.InvoiceDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND ed.InvoiceDate >= ?"
            params.append(df)
        elif dt:
            query += " AND ed.InvoiceDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, ed.InvoiceDate
        ORDER BY ed.InvoiceDate DESC
    """

    show_report = request.method == 'POST' or any([
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('dateRange'),
    ])

    report_data = []
    totals = default_totals

    if show_report:
        try:
            cursor.execute(query, params)
            cols = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(cols, row)) for row in rows]

            totals = {
                'Amount': sum(r['Amount'] for r in report_data),
            }

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'dateRange': date_range or 'allDates',
            }

            conn.close()
            return render_template('reports/production_expense.html',
                                   report_data=report_data,
                                   totals=totals,
                                   selected_filters=selected_filters,
                                   show_report=True)
        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    # Default render without report
    return render_template('reports/production_expense.html',
                           report_data=[],
                           totals=default_totals,
                           selected_filters=default_filters,
                           show_report=False)


@reports_bp.route('/reports/marketing-expense', methods=['GET', 'POST'])
@login_required
def marketing_expense():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/marketing_expense.html',
                               report_data=[],
                               selected_filters={},
                               totals={},
                               show_report=False)

    cursor = conn.cursor()

    default_filters = {
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'dateRange': 'allDates'
    }
    default_totals = {
        'Amount': 0.00
    }

    filters = request.form if request.method == 'POST' else request.args
    date_range    = filters.get('dateRange', '').strip()
    date_from_str = filters.get('dateFrom', '').strip()
    date_to_str   = filters.get('dateTo', '').strip()

    # ✅ Use AccountID = 80011 for Marketing Expense
    query = """
        SELECT 
            e.LegacyVoucherNo AS VoucherNo,
            ed.InvoiceDate    AS [Date],
            STRING_AGG(ed.ItemDescription, ', ') AS Description,
            SUM(ISNULL(ed.DebitAmount, 0)) AS Amount,
            STRING_AGG(CAST(ed.Quantity AS NVARCHAR), ', ') AS Quantity
        FROM Expense e
        LEFT JOIN ExpenseDetail ed ON e.ExpenseID = ed.ExpenseID
        WHERE ed.AccountID = 80011
        """

    params = []
    today = date.today()

    def parse_date_safe(date_str):
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    df = parse_date_safe(date_from_str)
    dt = parse_date_safe(date_to_str)

    # Apply Date Range filters
    if date_range and date_range != 'allDates':
        if date_range == 'today':
            query += " AND ed.InvoiceDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND ed.InvoiceDate >= ?"
            params.append(df)
        elif dt:
            query += " AND ed.InvoiceDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, ed.InvoiceDate
        ORDER BY ed.InvoiceDate DESC
    """

    show_report = request.method == 'POST' or any([
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('dateRange'),
    ])

    report_data = []
    totals = default_totals

    if show_report:
        try:
            cursor.execute(query, params)
            cols = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(cols, row)) for row in rows]

            totals = {
                'Amount': sum(r['Amount'] for r in report_data),
            }

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'dateRange': date_range or 'allDates',
            }

            conn.close()
            return render_template('reports/marketing_expense.html',
                                   report_data=report_data,
                                   totals=totals,
                                   selected_filters=selected_filters,
                                   show_report=True)
        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    # Default render without report
    return render_template('reports/marketing_expense.html',
                           report_data=[],
                           totals=default_totals,
                           selected_filters=default_filters,
                           show_report=False)


@reports_bp.route('/reports/utility-expense', methods=['GET', 'POST'])
@login_required
def utility_expense():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/utility_expense.html',
                               report_data=[],
                               selected_filters={},
                               totals={},
                               show_report=False)

    cursor = conn.cursor()

    default_filters = {
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'dateRange': 'allDates'
    }
    default_totals = {
        'Amount': 0.00
    }

    filters = request.form if request.method == 'POST' else request.args
    date_range       = filters.get('dateRange', '').strip()
    date_from_str    = filters.get('dateFrom', '').strip()
    date_to_str      = filters.get('dateTo', '').strip()

    # ✅ Use AccountID = 80008 for Utility Expense
    query = """
    SELECT 
        e.LegacyVoucherNo AS VoucherNo,
        ed.InvoiceDate    AS [Date],
        STRING_AGG(ed.ItemDescription, ', ') AS Description,
        SUM(ISNULL(ed.DebitAmount, 0)) AS Amount
    FROM Expense e
    LEFT JOIN ExpenseDetail ed ON e.ExpenseID = ed.ExpenseID
    WHERE ed.AccountID = 80008
    """

    params = []
    today = date.today()

    def parse_date_safe(date_str):
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    df = parse_date_safe(date_from_str)
    dt = parse_date_safe(date_to_str)

    # Apply Date Range filters
    if date_range and date_range != 'allDates':
        if date_range == 'today':
            query += " AND ed.InvoiceDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND ed.InvoiceDate >= ?"
            params.append(df)
        elif dt:
            query += " AND ed.InvoiceDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, ed.InvoiceDate
        ORDER BY ed.InvoiceDate DESC
    """

    show_report = request.method == 'POST' or any([
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('dateRange'),
    ])

    report_data = []
    totals = default_totals

    if show_report:
        try:
            cursor.execute(query, params)
            cols = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(cols, row)) for row in rows]

            totals = {
                'Amount': sum(r['Amount'] for r in report_data),
            }

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'dateRange': date_range or 'allDates',
            }

            conn.close()
            return render_template('reports/utility_expense.html',
                                   report_data=report_data,
                                   totals=totals,
                                   selected_filters=selected_filters,
                                   show_report=True)
        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    # Default render without report
    return render_template('reports/utility_expense.html',
                           report_data=[],
                           totals=default_totals,
                           selected_filters=default_filters,
                           show_report=False)


@reports_bp.route('/reports/transportation-expense', methods=['GET', 'POST'])
@login_required
def transportation_expense():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/transportation_expense.html',
                               report_data=[],
                               selected_filters={},
                               totals={},
                               show_report=False)

    cursor = conn.cursor()

    default_filters = {
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'dateRange': 'allDates'
    }
    default_totals = {'Amount': 0.00}

    filters = request.form if request.method == 'POST' else request.args
    date_range    = filters.get('dateRange', '').strip()
    date_from_str = filters.get('dateFrom', '').strip()
    date_to_str   = filters.get('dateTo', '').strip()

    # ✅ AccountID = 80010 for Transportation Expense
    query = """
        SELECT 
            e.LegacyVoucherNo AS VoucherNo,
            ed.InvoiceDate    AS [Date],
            STRING_AGG(ed.ItemDescription, ', ') AS Description,
            SUM(ISNULL(ed.DebitAmount, 0)) AS Amount
        FROM Expense e
        LEFT JOIN ExpenseDetail ed ON e.ExpenseID = ed.ExpenseID
        WHERE ed.AccountID = 80010
    """

    params = []
    today = date.today()

    def parse_date_safe(date_str):
        try:
            return datetime.strptime(date_str.strip(), '%Y-%m-%d').date()
        except (ValueError, AttributeError):
            return None

    df = parse_date_safe(date_from_str)
    dt = parse_date_safe(date_to_str)

    # Apply Date Range filters
    if date_range and date_range != 'allDates':
        if date_range == 'today':
            query += " AND ed.InvoiceDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND ed.InvoiceDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND ed.InvoiceDate >= ?"
            params.append(df)
        elif dt:
            query += " AND ed.InvoiceDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, ed.InvoiceDate
        ORDER BY ed.InvoiceDate DESC
    """

    show_report = request.method == 'POST' or any([
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('dateRange'),
    ])

    report_data, totals = [], default_totals

    if show_report:
        try:
            cursor.execute(query, params)
            cols = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(cols, row)) for row in rows]

            totals = {'Amount': sum(r['Amount'] for r in report_data)}

            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'dateRange': date_range or 'allDates',
            }

            conn.close()
            return render_template('reports/transportation_expense.html',
                                   report_data=report_data,
                                   totals=totals,
                                   selected_filters=selected_filters,
                                   show_report=True)
        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    return render_template('reports/transportation_expense.html',
                           report_data=[],
                           totals=default_totals,
                           selected_filters=default_filters,
                           show_report=False)


@reports_bp.route('/reports/product-ledger', methods=['GET', 'POST'])
@login_required
def product_ledger():
    conn = get_db_connection()
    cursor = conn.cursor()

    # 🔹 Load products
    cursor.execute("SELECT ProductID, ProductName FROM Products ORDER BY ProductName")
    products = cursor.fetchall()

    report_data = []
    show_report = False

    selected_filters = {
        'product': '',
        'productName': '',
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'openingBalance': 0
    }

    if request.method == 'POST':
        product_id = request.form.get('product')
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        if not product_id:
            flash("Product is required", "error")
            return render_template('reports/product_ledger.html', products=products)

        # 🔹 Get product info
        cursor.execute(
            "SELECT ProductName, OpeningBalance FROM Products WHERE ProductID = ?",
            (product_id,)
        )
        prod = cursor.fetchone()
        product_name = prod[0]
        opening_balance = float(prod[1] or 0)

        # 🔹 SALES (Credit)
        sales_query = """
            SELECT 
                s.SaleDate AS TxnDate,
                s.InvoiceNo AS VoucherNo,
                sd.Quantity,
                sd.UnitPrice,
                (sd.Quantity * sd.UnitPrice) AS Amount,
                'SALE' AS Type
            FROM SalesDetails sd
            INNER JOIN Sales s ON sd.SalesID = s.SalesID
            WHERE sd.ProductID = ?
        """

        # 🔹 PURCHASE (Debit)
        purchase_query = """
            SELECT 
                p.Date AS TxnDate,
                p.InvoiceNo AS VoucherNo,
                pd.Quantity,
                pd.UnitPrice,
                (pd.Quantity * pd.UnitPrice) AS Amount,
                'PURCHASE' AS Type
            FROM PurchaseDetails pd
            INNER JOIN Purchase p ON pd.PurchaseID = p.PurchaseID
            WHERE pd.ProductID = ?
        """

        # 🔹 Build params
        if date_from and date_to:
            sales_query += " AND CAST(s.Date AS DATE) BETWEEN ? AND ?"
            purchase_query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"

            final_params = [
                product_id, date_from, date_to,
                product_id, date_from, date_to
            ]
        else:
            final_params = [product_id, product_id]

        # 🔹 Final query (SAFE)
        final_query = f"""
            SELECT *
            FROM (
                {sales_query}
                UNION ALL
                {purchase_query}
            ) AS combined
            ORDER BY TxnDate
        """

        cursor.execute(final_query, final_params)
        rows = cursor.fetchall()

        # 🔹 Running balance
        running_balance = opening_balance

        for r in rows:
            txn_date = r[0]
            voucher = r[1]
            qty = float(r[2])
            rate = float(r[3])
            amount = float(r[4])
            typ = r[5]

            debit = 0.0
            credit = 0.0

            if typ == 'SALE':
                credit = amount
                running_balance += credit
            else:
                debit = amount
                running_balance += debit

            report_data.append({
                'Date': txn_date.strftime('%d-%b-%y') if txn_date else '',
                'VoucherNo': voucher,
                'Detail': f"{int(qty)}x{int(rate)}",
                'Debit': debit,
                'Credit': credit,
                'Balance': running_balance
            })

        selected_filters = {
            'product': product_id,
            'productName': product_name,
            'dateFrom': date_from if date_from else 'N/A',
            'dateTo': date_to if date_to else 'N/A',
            'openingBalance': opening_balance
        }

        show_report = True

    return render_template(
        'reports/product_ledger.html',
        products=products,
        report_data=report_data,
        selected_filters=selected_filters,
        show_report=show_report
    )


@reports_bp.route('/reports/income-statement-cash-acc', methods=['GET', 'POST'])
@login_required
def income_statement_cash_acc():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch income statement (cash accounting) data
        # Example: income_data = fetch_income_statement_cash_acc(date_from, date_to)

        return render_template('reports/income_statement_cash_acc.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/income_statement_cash_acc.html')


@reports_bp.route('/reports/balance-sheet-cash-acc', methods=['GET', 'POST'])
@login_required
def balance_sheet_cash_acc():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch balance sheet (cash accounting) data
        # Example: data = fetch_balance_sheet_cash_acc(date_from, date_to)

        return render_template('reports/balance_sheet_cash_acc.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/balance_sheet_cash_acc.html')


@reports_bp.route('/reports/periodic-balance-sheet-cash-acc', methods=['GET', 'POST'])
@login_required
def periodic_balance_sheet_cash_acc():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch periodic balance sheet (cash accounting) data
        # Example: data = fetch_periodic_balance_sheet_cash_acc(date_from, date_to)

        return render_template('reports/periodic_balance_sheet_cash_acc.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/periodic_balance_sheet_cash_acc.html')


@reports_bp.route('/reports/trial-balance-cash-acc', methods=['GET', 'POST'])
@login_required
def trial_balance_cash_acc():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch trial balance (cash accounting) data
        # Example: data = fetch_trial_balance_cash_acc(date_from, date_to)

        return render_template('reports/trial_balance_cash_acc.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/trial_balance_cash_acc.html')


@reports_bp.route('/reports/nominal-activities-cash-acc', methods=['GET', 'POST'])
@login_required
def nominal_activities_cash_acc():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch nominal activities (cash accounting) data
        # Example: data = fetch_nominal_activities_cash_acc(date_from, date_to)

        return render_template('reports/nominal_activities_cash_acc.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/nominal_activities_cash_acc.html')


@reports_bp.route('/reports/journal-day-book-cash-acc', methods=['GET', 'POST'])
@login_required
def journal_day_book_cash_acc():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get voucher numbers for the dropdown
    cursor.execute("SELECT DISTINCT JVNumber FROM JournalVouchers ORDER BY JVNumber")
    voucher_numbers = [row.JVNumber for row in cursor.fetchall()]

    report_data = []
    total_debit = 0
    total_credit = 0
    rupees_in_words = ""
    selected_voucher = None
    cheque_no = ""
    cheque_date = ""
    voucher_from = None
    voucher_to = None
    voucher_map = {}



    if request.method == 'POST':
        voucher_from = request.form.get('voucherNo')
        voucher_to = request.form.get('voucherTo')


        if voucher_from and voucher_to:
            query = """
                SELECT 
                    JV.JVNumber,
                    JV.JVDate,
                    JV.ChequeNo,
                    JV.ChequeDate,
                    JVDetail.LineDescription,
                    JVDetail.DebitAmount,
                    JVDetail.CreditAmount,
                    COA.AccountName
                FROM JournalVouchers AS JV
                JOIN JournalVoucherDetail AS JVDetail ON JV.JVId = JVDetail.JVId
                JOIN ChartOfAccounts AS COA ON JVDetail.AccountID = COA.AccountID
                WHERE JV.JVNumber BETWEEN ? AND ?
                ORDER BY JV.JVNumber ASC, JV.JVDate ASC
            """
            cursor.execute(query, (voucher_from, voucher_to))
            records = cursor.fetchall()

            voucher_map = {}
            for row in records:
                voucher_no = row.JVNumber
                if voucher_no not in voucher_map:
                    voucher_map[voucher_no] = {
                        "entries": [],
                        "total_debit": 0,
                        "total_credit": 0,
                        "cheque_no": row.ChequeNo,
                        "cheque_date": row.ChequeDate.strftime("%d-%m-%Y") if row.ChequeDate else ""
                    }
                entry = {
                    "account": row.AccountName,
                    "details": row.LineDescription,
                    "debit": float(row.DebitAmount or 0),
                    "credit": float(row.CreditAmount or 0),
                }
                voucher_map[voucher_no]["entries"].append(entry)
                voucher_map[voucher_no]["total_debit"] += entry["debit"]
                voucher_map[voucher_no]["total_credit"] += entry["credit"]

            # Add words
            for voucher in voucher_map.values():
                amount = voucher["total_debit"] or voucher["total_credit"]
                voucher["in_words"] = num2words(amount, lang='en').title() + " Rupees Only" if amount else ""


    conn.close()

    return render_template(
        'reports/journal_day_book_cash_acc.html',
        voucher_numbers=voucher_numbers,
        voucher_from=voucher_from,
        voucher_to=voucher_to,
        report_data=voucher_map
    )


@reports_bp.route('/reports/project-cash-flow', methods=['GET', 'POST'])
@login_required
def project_cash_flow():
    date_from = ''
    date_to = ''
    report_data = []
    selected_grade_name = '' 

    conn = get_db_connection()
    cursor = conn.cursor()

    # --- Fetch Grades for Dropdown ---
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Grade'
          AND ParameterName IN ('Grade A', 'Grade B', 'Grade S')
        ORDER BY ParameterName
    """)
    grades = [{'ParameterID': row[0], 'ParameterName': row[1]} for row in cursor.fetchall()]

    if request.method == 'POST':
        # Filters
        date_range = request.form.get('dateRange')
        date_from_str = request.form.get('dateFrom')
        date_to_str = request.form.get('dateTo')
        grade_filter = request.form.get('grade')

        today = datetime.today().date()

        # --- Date Handling ---
        if date_range and date_range != 'na':
            if date_range == "today":
                date_from = date_to = today
            elif date_range == "thisWeek":
                date_from = today - timedelta(days=today.weekday())
                date_to = date_from + timedelta(days=6)
            elif date_range == "weekToDate":
                date_from = today - timedelta(days=today.weekday())
                date_to = today
            elif date_range == "thisMonth":
                date_from = today.replace(day=1)
                date_to = today.replace(day=calendar.monthrange(today.year, today.month)[1])
            elif date_range == "monthToDate":
                date_from = today.replace(day=1)
                date_to = today
            elif date_range == "thisYear":
                date_from = date(today.year, 1, 1)
                date_to = date(today.year, 12, 31)
            elif date_range == "yearToDate":
                date_from = date(today.year, 1, 1)
                date_to = today
            elif date_range == "allDates":
                date_from = date(1900, 1, 1)
                date_to = date(2100, 12, 31)
        else:
            date_from = datetime.strptime(date_from_str, "%Y-%m-%d").date() if date_from_str else today
            date_to = datetime.strptime(date_to_str, "%Y-%m-%d").date() if date_to_str else today

        # --- Base Query ---
        query = """
        SELECT 
            S.SaleDate,
            E.EmployeeID,
            SUM(COALESCE(SD.Quantity, 0)) AS TotalQty,
            AVG(COALESCE(SD.UnitPrice, 0)) AS Rate
        FROM Sales S
        JOIN SalesDetails SD ON S.SalesID = SD.SalesID
        JOIN Products PR ON SD.ProductID = PR.ProductID
        
        -- This bridge maps the Sale -> Partner -> Employee Position
        JOIN Partners P ON S.PartnerID = P.PartnerID
        JOIN Employees E ON UPPER(LTRIM(RTRIM(E.Position))) = UPPER(LTRIM(RTRIM(P.CategoryCode)))
        
        WHERE S.SaleDate BETWEEN ? AND ?
          AND E.EmployeeID IN (5,6,7,8,9,10,12)
        """

        params = [date_from, date_to]

        # --- Apply Grade Filter ---
        if grade_filter:
            query += " AND PR.ProductGradeID = ? "
            params.append(grade_filter)
            cursor.execute("SELECT ParameterName FROM Parameter WHERE ParameterID = ?", (grade_filter,))
            row = cursor.fetchone()
            selected_grade_name = row[0] if row else ''

        query += """
        GROUP BY S.SaleDate, E.EmployeeID
        ORDER BY S.SaleDate;
        """

        cursor.execute(query, tuple(params))
        rows = cursor.fetchall()

        # --- Transform to Table Format ---
        data_by_date = {}
        for row in rows:
            sale_date = row[0]
            
            try:
                emp_id = int(row[1]) if row[1] is not None else 0
            except (ValueError, TypeError):
                emp_id = 0
                
            qty = row[2] or 0
            rate = row[3] or 0

            if sale_date not in data_by_date:
                data_by_date[sale_date] = {
                    "SaleDate": sale_date,
                    "GH_Qty": 0, "GH_Rate": 0,
                    "NZ_Qty": 0, "NZ_Rate": 0,
                    "MR_Qty": 0, "MR_Rate": 0,
                    "GR_Qty": 0, "GR_Rate": 0,
                    "IM_Qty": 0, "IM_Rate": 0,
                    "SH_Qty": 0, "SH_Rate": 0,
                    "TH_Qty": 0, "TH_Rate": 0,
                }

            if emp_id == 5:  # NZ (Dr. Niaz)
                data_by_date[sale_date]["NZ_Qty"] += qty
                data_by_date[sale_date]["NZ_Rate"] = rate
            elif emp_id == 6:  # MR (Dr. Mari)
                data_by_date[sale_date]["MR_Qty"] += qty
                data_by_date[sale_date]["MR_Rate"] = rate
            elif emp_id == 7:  # GR (Ghulam Rasool)
                data_by_date[sale_date]["GR_Qty"] += qty
                data_by_date[sale_date]["GR_Rate"] = rate
            elif emp_id == 8:  # GH (Dr. G. Hussain)
                data_by_date[sale_date]["GH_Qty"] += qty
                data_by_date[sale_date]["GH_Rate"] = rate
            elif emp_id == 9:  # IM (Dr. Imran)
                data_by_date[sale_date]["IM_Qty"] += qty
                data_by_date[sale_date]["IM_Rate"] = rate
            elif emp_id == 10:  # SH (Dr. Sohail)
                data_by_date[sale_date]["SH_Qty"] += qty
                data_by_date[sale_date]["SH_Rate"] = rate
            elif emp_id == 12:  # TH (Tassawar Hussain)
                data_by_date[sale_date]["TH_Qty"] += qty
                data_by_date[sale_date]["TH_Rate"] = rate

        report_data = list(data_by_date.values())

    conn.close()

    return render_template(
        'reports/project_cash_flow.html',
        date_from=date_from,
        date_to=date_to,
        grades=grades,
        report_data=report_data,
        selected_grade_name=selected_grade_name
    )


@reports_bp.route('/reports/project-listing', methods=['GET', 'POST'])
@login_required
def project_listing():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch project listing data
        return render_template('reports/project_listing.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/project_listing.html')


@reports_bp.route('/reports/project-norminal-activity', methods=['GET', 'POST'])
@login_required
def project_norminal_activity():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch project normal activity data
        return render_template('reports/project_norminal_activity.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/project_norminal_activity.html')


@reports_bp.route('/reports/project-profit-loss-acc', methods=['GET', 'POST'])
@login_required
def project_profit_loss_acc():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch project profit and loss account data
        return render_template('reports/project_profit_loss_acc.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/project_profit_loss_acc.html')


@reports_bp.route('/reports/project-payments', methods=['GET', 'POST'])
@login_required
def project_payments():

    conn = get_db_connection()
    cursor = conn.cursor()

    # =========================
    # CUSTOMER LIST
    # =========================
    cursor.execute("""
        SELECT PartnerID, PartnerName 
        FROM Partners 
        WHERE PartnerTypeID = 14
    """)
    customers = cursor.fetchall()

    filters = request.values

    customer_id = filters.get('customer', '').strip()
    date_from = filters.get('dateFrom', '').strip()
    date_to = filters.get('dateTo', '').strip()
    date_range = filters.get('dateRange', '').strip()
    page = int(filters.get('page', 1))

    today = date.today()

    # =========================
    # BASE QUERY
    # =========================
    query = """
        SELECT
            r.VoucherNo,
            r.VoucherDate,
            p.PartnerName AS Customer,
            r.Description,
            r.CreditAmount
        FROM Receivable r
        LEFT JOIN Partners p ON r.PartnerID = p.PartnerID
        WHERE r.VoucherNo LIKE '%REC%'
        AND ISNULL(r.StatusID, 0) <> 9101  -- ✅ NEW: Exclude status 9101
    """

    params = []

    # =========================
    # CUSTOMER FILTER
    # =========================
    if customer_id and customer_id != 'All':
        query += " AND r.PartnerID = ?"
        params.append(customer_id)

    # =========================
    # DATE FILTER (FIXED PRIORITY LOGIC)
    # =========================
    try:
        # ✔ Manual date range ALWAYS wins
        if date_from and date_to:
            df = datetime.strptime(date_from, '%Y-%m-%d').date()
            dt = datetime.strptime(date_to, '%Y-%m-%d').date()

            query += " AND r.VoucherDate BETWEEN ? AND ?"
            params.extend([df, dt])

        # ✔ fallback date range logic
        elif date_range and date_range not in ['na', 'allDates', '']:
            if date_range == 'today':
                query += " AND r.VoucherDate = ?"
                params.append(today)

            elif date_range in ['thisWeek', 'weekToDate']:
                start = today - timedelta(days=today.weekday())
                query += " AND r.VoucherDate BETWEEN ? AND ?"
                params.extend([start, today])

            elif date_range in ['thisMonth', 'monthToDate']:
                start = today.replace(day=1)
                query += " AND r.VoucherDate BETWEEN ? AND ?"
                params.extend([start, today])

            elif date_range in ['thisYear', 'yearToDate']:
                start = today.replace(month=1, day=1)
                query += " AND r.VoucherDate BETWEEN ? AND ?"
                params.extend([start, today])

    except ValueError:
        flash("Invalid date format", "error")

    # =========================
    # ORDERING
    # =========================
    query += " ORDER BY r.VoucherDate DESC, r.ReceivableID DESC"

    # =========================
    # SHOW REPORT / PRINT LOGIC
    # =========================
    is_print = request.args.get('print', 'false').lower() == 'true'
    show_report = any([
        customer_id, date_from, date_to, date_range, 
        filters.get('page'), is_print
    ])

    if show_report:
        try:
            base_query = query.rsplit("ORDER BY", 1)[0]

            if is_print:
                # 🖨️ PRINT MODE: Fetch all rows, bypass pagination
                cursor.execute(query, params)
                columns = [column[0] for column in cursor.description]
                raw_rows = cursor.fetchall()
                report_data = [dict(zip(columns, row)) for row in raw_rows]
                
                pagination = {
                    'total_pages': 1,
                    'total_records': len(report_data),
                    'start_index': 1 if report_data else 0,
                    'end_index': len(report_data)
                }
            else:
                # 📄 NORMAL MODE: Use Pagination (50 per page)
                count_query = f"SELECT COUNT(*) FROM ({base_query}) AS x"
                pagination = paginate_query(
                    cursor, query, count_query, params, page, per_page=50
                )
                report_data = pagination['results']

            # 📊 GRAND TOTAL CALCULATION (Accurate across all pages)
            total_query = f"""
                SELECT ISNULL(SUM(CreditAmount), 0)
                FROM ({base_query}) AS GrandTotalsSubquery
            """
            cursor.execute(total_query, params)
            grand_total_row = cursor.fetchone()
            grand_total = float(grand_total_row[0] if grand_total_row and grand_total_row[0] else 0)

            conn.close()

            return render_template(
                'reports/project_payments.html',
                customers=customers,
                report_data=report_data,
                grand_total=grand_total,
                show_report=True,
                selected_filters={
                    'customer': customer_id or 'All',
                    'dateFrom': date_from,
                    'dateTo': date_to,
                    'dateRange': date_range
                },
                page=page,
                total_pages=pagination['total_pages'],
                total_records=pagination['total_records'],
                start_index=pagination['start_index'],
                end_index=pagination['end_index']
            )

        except Exception as e:
            flash(f"Database error: {e}", "error")

    conn.close()

    return render_template(
        'reports/project_payments.html',
        customers=customers,
        report_data=[],
        grand_total=0.00,
        show_report=False,
        selected_filters={
            'customer': 'All',
            'dateFrom': '',
            'dateTo': '',
            'dateRange': 'na'
        },
        page=1, total_pages=1, total_records=0, start_index=0, end_index=0
    )


@reports_bp.route('/reports/project-reciepts', methods=['GET', 'POST'])
@login_required
def project_reciepts():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch project receipts data
        return render_template('reports/project_reciepts.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/project_reciepts.html')


@reports_bp.route('/reports/hatch-summary', methods=['GET', 'POST'])
@login_required
def hatch_summary():
    sales_data = []
    date_from = ''
    date_to = ''
    hatch_no = ''
    hatch_nos = []

    conn = get_db_connection()
    cursor = conn.cursor()

    # Get hatch list from SalesDetails > Hatchery
    cursor.execute("""
        SELECT DISTINCT H.HatcheryID, H.HatchNo
        FROM SalesDetails SD
        JOIN Hatchery H ON SD.HatcheryID = H.HatcheryID
        WHERE SD.HatcheryID IS NOT NULL
        ORDER BY H.HatchNo DESC
    """)
    hatch_nos = [{'HatcheryID': row[0], 'HatchNo': row[1]} for row in cursor.fetchall()]

    if request.method == 'POST':
        date_range = request.form.get('dateRange')
        if date_range == 'na':
            date_range = None

        date_from_str = request.form.get('dateFrom')
        date_to_str = request.form.get('dateTo')
        hatch_no = request.form.get('hatchNo')

        today = datetime.today().date()

        if date_range:
            if date_range == "today":
                date_from = date_to = today
            elif date_range == "thisWeek":
                date_from = today - timedelta(days=today.weekday())
                date_to = date_from + timedelta(days=6)
            elif date_range == "weekToDate":
                date_from = today - timedelta(days=today.weekday())
                date_to = today
            elif date_range == "thisMonth":
                date_from = today.replace(day=1)
                last_day = calendar.monthrange(today.year, today.month)[1]
                date_to = today.replace(day=last_day)
            elif date_range == "monthToDate":
                date_from = today.replace(day=1)
                date_to = today
            elif date_range == "thisYear":
                date_from = date(today.year, 1, 1)
                date_to = date(today.year, 12, 31)
            elif date_range == "yearToDate":
                date_from = date(today.year, 1, 1)
                date_to = today
            elif date_range == "allDates":
                date_from = date(1900, 1, 1)
                date_to = date(2100, 12, 31)
        else:
            date_from = datetime.strptime(date_from_str, "%Y-%m-%d").date() if date_from_str else today
            date_to = datetime.strptime(date_to_str, "%Y-%m-%d").date() if date_to_str else today

        if not hatch_no:
            flash("Please select the Hatch No", "warning")
            return redirect(url_for('hatch_summary'))

        query = """
            SELECT 
                S.SaleDate,
                S.DeliveryChallanNo,
                P.PartnerName,
                PRM.ParameterName AS Grade,
                SD.UnitPrice,
                SD.Quantity
            FROM Sales S
            JOIN SalesDetails SD ON S.SalesID = SD.SalesID
            JOIN Partners P ON S.PartnerID = P.PartnerID
            JOIN Products PR ON SD.ProductID = PR.ProductID
            JOIN Parameter PRM ON PR.ProductGradeID = PRM.ParameterID
            WHERE S.SaleDate BETWEEN ? AND ?
              AND SD.HatcheryID = ?
        """

        params = [date_from, date_to, hatch_no]

        cursor.execute(query, params)
        records = cursor.fetchall()

        sales_data = [{
            'SaleDate': r[0],
            'DeliveryChallanNo': r[1],
            'PartnerName': r[2],
            'Grade': r[3],
            'Rate': r[4],
            'Quantity': r[5],
            'Amount': float(r[4]) * float(r[5])
        } for r in records]

        if not sales_data:
            flash("No data found for the selected filters", "info")

    conn.close()

    return render_template('reports/hatch_summary.html',
                           date_from=date_from,
                           date_to=date_to,
                           hatch_no=hatch_no,
                           hatch_nos=hatch_nos,
                           sales_data=sales_data)


@reports_bp.route('/reports/hatch-detail', methods=['GET', 'POST'])
@login_required
def hatch_detail():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch and process data here if needed
        # hatch_detail_data = get_hatch_detail(date_from, date_to)

        return render_template('reports/hatch_detail.html',
                               date_from=date_from,
                               date_to=date_to
                               #, hatch_detail_data=hatch_detail_data
                              )

    return render_template('reports/hatch_detail.html')


@reports_bp.route('/reports/hatch-report', methods=['GET', 'POST'])
@login_required
def hatch_report():
    conn = get_db_connection()
    if not conn:
        flash("Database connection failed.", "error")
        return render_template(
            'reports/hatch_report.html',
            hatch_report_data=[],
            page=1,
            total_pages=1,
            total_records=0,
            start_index=0,
            end_index=0
        )

    cursor = conn.cursor()
    filters = request.form if request.method == 'POST' else request.args

    # --- NEW FILTERS ---
    hatch_from = filters.get("hatchFrom")
    hatch_to = filters.get("hatchTo")

    # Load hatch list for dropdowns
    cursor.execute("""
        SELECT h.HatchNo, MIN(h.HatchDate) AS HatchDate
        FROM Hatchery h
        GROUP BY h.HatchNo
        ORDER BY h.HatchNo ASC
    """)
    hatch_list = cursor.fetchall()

    date_range = filters.get('dateRange')
    if date_range == 'na':
        date_range = None

    date_from_str = filters.get('dateFrom')
    date_to_str = filters.get('dateTo')

    today = datetime.today().date()

    # --- DATE RANGE HANDLING ---
    if date_range:
        if date_range == "today":
            date_from = date_to = today
        elif date_range == "thisWeek":
            date_from = today - timedelta(days=today.weekday())
            date_to = date_from + timedelta(days=6)
        elif date_range == "weekToDate":
            date_from = today - timedelta(days=today.weekday())
            date_to = today
        elif date_range == "thisMonth":
            date_from = today.replace(day=1)
            last_day = (today.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
            date_to = last_day
        elif date_range == "monthToDate":
            date_from = today.replace(day=1)
            date_to = today
        elif date_range == "thisYear":
            date_from = today.replace(month=1, day=1)
            date_to = today.replace(month=12, day=31)
        elif date_range == "yearToDate":
            date_from = today.replace(month=1, day=1)
            date_to = today
        elif date_range == "allDates":
            date_from = datetime(1900, 1, 1).date()
            date_to = datetime(2100, 12, 31).date()
    else:
        date_from = datetime.strptime(date_from_str, "%Y-%m-%d").date() if date_from_str else today
        date_to = datetime.strptime(date_to_str, "%Y-%m-%d").date() if date_to_str else today

    # Base params for one use of the WHERE clause
    params = [date_from, date_to]

    hatch_condition = ""

    if hatch_from and hatch_to:
        # ✅ RANGE (from → to)
        hatch_condition = " AND h.HatchNo BETWEEN ? AND ? "
        params.extend([hatch_from, hatch_to])

    elif hatch_from:
        # ✅ ONLY FROM → exact match
        hatch_condition = " AND h.HatchNo = ? "
        params.append(hatch_from)

    elif hatch_to:
        # ✅ ONLY TO → exact match
        hatch_condition = " AND h.HatchNo = ? "
        params.append(hatch_to)

    # ✅ else: no hatch filter applied

    # We use the same date + hatch filters twice (capacity CTE + grades CTE)
    params_for_queries = params + params  # duplicate for second WHERE

    # CTE: separate capacity and grades, then join
    cte = f"""
        WITH hatch_capacity AS (
            SELECT 
                h.HatchNo,
                h.HatchDate,
                SUM(h.Capacity) AS EggsSet
            FROM Hatchery h
            WHERE h.HatchDate BETWEEN ? AND ? {hatch_condition}
            GROUP BY h.HatchNo, h.HatchDate
        ),
        hatch_grades AS (
            SELECT
                h.HatchNo,
                h.HatchDate,
                SUM(CASE WHEN p.ParameterName = 'Grade A' THEN hd.GradeQTY ELSE 0 END) AS GradeA,
                SUM(CASE WHEN p.ParameterName = 'Grade B' THEN hd.GradeQTY ELSE 0 END) AS GradeB,
                SUM(CASE WHEN p.ParameterName = 'Grade S' THEN hd.GradeQTY ELSE 0 END) AS GradeS,
                SUM(CASE WHEN p.ParameterName = 'Cull'    THEN hd.GradeQTY ELSE 0 END) AS Cull
            FROM Hatchery h
            LEFT JOIN HatcheryDetails hd ON h.HatcheryID = hd.HatcheryID
            LEFT JOIN Products pr ON hd.ProductID = pr.ProductID
            LEFT JOIN Parameter p ON pr.ProductGradeID = p.ParameterID
            WHERE h.HatchDate BETWEEN ? AND ? {hatch_condition}
            GROUP BY h.HatchNo, h.HatchDate
        ),
        hatch_data AS (
            SELECT
                c.HatchNo,
                c.HatchDate,
                c.EggsSet,
                COALESCE(g.GradeA, 0) AS GradeA,
                COALESCE(g.GradeB, 0) AS GradeB,
                COALESCE(g.GradeS, 0) AS GradeS,
                COALESCE(g.Cull,   0) AS Cull
            FROM hatch_capacity c
            LEFT JOIN hatch_grades g
                ON g.HatchNo   = c.HatchNo
               AND g.HatchDate = c.HatchDate
        )
    """

    base_query = f"""
        {cte}
        SELECT HatchNo, HatchDate, EggsSet,
               GradeA,
               GradeB,
               GradeS,
               Cull
        FROM hatch_data
        ORDER BY HatchDate DESC, HatchNo DESC
    """

    count_query = f"""
        {cte}
        SELECT COUNT(*) FROM hatch_data
    """

    # Build selected_filters using the actual computed dates
    selected_filters = {
        "dateFrom": date_from.strftime("%Y-%m-%d") if date_from else 'N/A',
        "dateTo": date_to.strftime("%Y-%m-%d") if date_to else 'N/A',
        "dateRange": (filters.get('dateRange') or "na"),
        "hatchFrom": hatch_from or "",
        "hatchTo": hatch_to or ""
    }

    page = int(request.args.get('page', 1))

    pagination_result = paginate_query(
        cursor,
        base_query,
        count_query,
        params_for_queries,
        page,
        per_page=50
    )

    # Only flash if user submitted the form (POST) or applied filters
    if request.method == 'POST' and not pagination_result['results']:
        flash("No data found for the selected filters.", "warning")

    conn.close()

    return render_template(
        'reports/hatch_report.html',
        date_from=date_from,
        date_to=date_to,
        hatch_list=hatch_list,
        hatch_report_data=pagination_result['results'],
        Decimal=Decimal,
        page=page,
        total_pages=pagination_result['total_pages'],
        total_records=pagination_result['total_records'],
        start_index=pagination_result['start_index'],
        end_index=pagination_result['end_index'],
        selected_filters=selected_filters,
        show_report=(request.method == 'POST')
    )


@reports_bp.route('/reports/flock-detail-report', methods=['GET', 'POST'])
@login_required
def flock_detail_report():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get distinct Flock No values for the dropdown
    cursor.execute("SELECT DISTINCT FlockNo FROM Flocks")
    flocks = cursor.fetchall()

    # Defaults
    flock_detail_data = []
    date_from = request.form.get('dateFrom') if request.method == 'POST' else ''
    date_to = request.form.get('dateTo') if request.method == 'POST' else ''
    flock_no = request.form.get('flockNo', '') if request.method == 'POST' else ''

    query = """
        SELECT 
            h.HatchNo,
            h.HatchDate,
            f.FlockNo,
            SUM(CASE WHEN p.ParameterName = 'Grade A' THEN hd.GradeQty ELSE 0 END) AS GradeA,
            SUM(CASE WHEN p.ParameterName = 'Grade S' THEN hd.GradeQty ELSE 0 END) AS GradeS,
            SUM(CASE WHEN p.ParameterName = 'Grade B' THEN hd.GradeQty ELSE 0 END) AS GradeB,
            SUM(CASE WHEN p.ParameterName = 'Cull' THEN hd.GradeQty ELSE 0 END) AS Cull,
            SUM(hd.GradeQty) AS TotalBirdsProduced,
            h.Capacity
        FROM HatcheryDetails hd
        JOIN Hatchery h ON hd.HatcheryID = h.HatcheryID
        JOIN Flocks f ON h.FlockID = f.FlockID
        JOIN Products pr ON hd.ProductID = pr.ProductID
        JOIN Parameter p ON pr.ProductGradeID = p.ParameterID
        WHERE 1=1
    """

    params = []

    if flock_no:
        query += " AND f.FlockNo = ?"
        params.append(flock_no)

    if date_from and date_to:
        query += " AND h.HatchDate BETWEEN ? AND ?"
        params.extend([date_from, date_to])

    query += """
        GROUP BY h.HatchNo, h.HatchDate, f.FlockNo, h.Capacity
        ORDER BY h.HatchDate
    """

    cursor.execute(query, params)
    results = cursor.fetchall()

    for row in results:
        hatch_no, hatch_date, flock_no_row, grade_a, grade_s, grade_b, cull, total_birds, capacity = row

        grade_a = grade_a or 0
        grade_s = grade_s or 0
        grade_b = grade_b or 0
        cull = cull or 0

        available = grade_a + grade_s + grade_b   # ✅ Avl for Sale
        two_percent = round(available * 0.02)     # ✅ 2%
        total = available + two_percent + cull    # ✅ Total

        hatch_percent = round((total / capacity) * 100, 2) if capacity else 0

        flock_detail_data.append({
            'hatch_no': hatch_no,
            'hatch_date': hatch_date,
            'flock_no': flock_no_row,
            'grade_a': grade_a,
            'grade_s': grade_s,
            'grade_b': grade_b,
            'cull': cull,
            'available': available,
            'two_percent': two_percent,
            'total': total,
            'hatch_percent': hatch_percent,
            'capacity': capacity
        })

    conn.close()

    return render_template('reports/flock_detail_report.html',
                           date_from=date_from,
                           date_to=date_to,
                           flock_no=flock_no,
                           flocks=flocks,
                           flock_detail_data=flock_detail_data)


@reports_bp.route('/reports/acc-code-list', methods=['GET', 'POST'])
@login_required
def acc_code_list():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/acc_code_list.html',
                              report_data=[],
                              selected_filters={},
                              show_report=False)

    cursor = conn.cursor()

    # Default values
    default_filters = {
        'partnerType': 'All',
        'statusOptions': 'All'
    }

    if request.method == 'POST':
        partner_type = request.form.get('partnerType', '').strip()
        status = request.form.get('statusOptions', '').strip()

        # Base query to fetch partner data
        query = """
            SELECT 
                ISNULL(CategoryID, 'N/A') AS [Category],
                PartnerName AS [Name],
                ISNULL(PartyAccountCode, 'N/A') AS [Code],
                ISNULL(Address, 'N/A') AS [Address],
                ISNULL(City, 'N/A') AS [City],
                ISNULL(ContactNo, 'N/A') AS [Phone No.],
                ISNULL(Email, 'N/A') AS [Email Address]
            FROM dbo.Partners
            WHERE 1=1
        """
        params = []

        # Apply Partner Type filter
        if partner_type and partner_type != '':
            query += " AND PartnerType = ?"
            params.append(partner_type)

        # Apply Status filter
        if status and status != '':
            if status == 'active':
                query += " AND Status = 'Active'"
            elif status == 'archive':
                query += " AND Status = 'Archive'"
            elif status == 'deleted':
                query += " AND Status = 'Deleted'"
            elif status == 'blocked':
                query += " AND Status = 'Blocked'"

        # Sort by PartnerName
        query += " ORDER BY PartnerName"

        try:
            cursor.execute(query, params)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(columns, row)) for row in rows]

            if not report_data:
                flash("No data found for the selected filters.", "warning")

            # Selected filters for display
            selected_filters = {
                'partnerType': partner_type if partner_type else 'All',
                'statusOptions': 'All' if not status else status.capitalize()
            }

        except pyodbc.Error as e:
            flash(f"Database error: {str(e)}", 'error')
            report_data = []
            selected_filters = default_filters

        conn.close()
        return render_template('reports/acc_code_list.html',
                              report_data=report_data,
                              selected_filters=selected_filters,
                              show_report=True)

    conn.close()
    return render_template('reports/acc_code_list.html',
                          report_data=[],
                          selected_filters=default_filters,
                          show_report=False)


@reports_bp.route('/reports/chart-of-acc-report', methods=['GET', 'POST'])
@login_required
def chart_of_acc_report():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/chart_of_acc_report.html',
                               report_data=[],
                               selected_filters={},
                               show_report=False)

    cursor = conn.cursor()

    # Constants
    ACCOUNT_TYPE_CATEGORY = 'Account Type'

    # Default filter value
    default_filters = {
        'accountType': 'All'
    }

    # Initial values
    account_type = None
    param_id = None

    if request.method == 'POST':
        account_type = request.form.get('accountType', '').strip()

        # Fetch corresponding ParameterID from Parameter table (if not "All")
        if account_type and account_type != 'All':
            cursor.execute("""
                SELECT ParameterID 
                FROM Parameter 
                WHERE ParameterCategory = ? AND ParameterName = ?
            """, (ACCOUNT_TYPE_CATEGORY, account_type))
            row = cursor.fetchone()
            if row:
                param_id = row[0]
            else:
                flash(f"No matching Account Type found for '{account_type}'", "error")

    # Base query
    # Base query
    query = """
        SELECT 
            c.AccountID AS [Account No],
            c.AccountName AS [Account Name],
            ISNULL(param.ParameterName, 'N/A') AS [Type of Account],
            ISNULL(c.Description, 'N/A') AS [Description],
            ISNULL(p.AccountName, 'N/A') AS [Parent Account Name]
        FROM ChartOfAccounts c
        LEFT JOIN ChartOfAccounts p ON c.ParentAccountID = p.AccountID
        LEFT JOIN Parameter param ON c.AccountTypeID = param.ParameterID
        WHERE 1=1
    """
    params = []

    # Add AccountTypeID filter if applicable
    if param_id:
        query += " AND c.AccountTypeID = ?"
        params.append(param_id)

    query += " ORDER BY c.AccountID"

    try:
        cursor.execute(query, params)
        columns = [col[0] for col in cursor.description]
        rows = cursor.fetchall()
        report_data = [dict(zip(columns, row)) for row in rows]

        if not report_data:
            flash("No data found for the selected filters.", "warning")

        selected_filters = {
            'accountType': account_type if account_type else 'All'
        }

    except pyodbc.Error as e:
        flash(f"Database error: {str(e)}", 'error')
        report_data = []
        selected_filters = default_filters

    conn.close()

    return render_template('reports/chart_of_acc_report.html',
                           report_data=report_data,
                           selected_filters=selected_filters,
                           show_report=True if request.method == 'POST' else False)


@reports_bp.route('/reports/chart-of-acc-detail', methods=['GET', 'POST'])
@login_required
def chart_of_acc_detail():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/chart_of_acc_detail.html',
                              report_data=[],
                              selected_filters={},
                              show_report=False)

    cursor = conn.cursor()

    # Default values
    default_filters = {
        'accountType': 'All'
    }

    # Fetch all accounts to build the hierarchy
    try:
        query = """
            SELECT 
                c.AccountID,
                c.AccountName,
                c.AccountType,
                c.[Description],
                c.ParentAccountID
            FROM ChartOfAccounts c
            WHERE 1=1
        """
        params = []

        if request.method == 'POST':
            account_type = request.form.get('accountType', '').strip()
            if account_type and account_type != '':
                query += " AND c.AccountType = ?"
                params.append(account_type)
        else:
            account_type = ''

        query += " ORDER BY c.AccountID"
        cursor.execute(query, params)
        rows = cursor.fetchall()
        accounts = [
            {
                'AccountID': row[0],
                'AccountName': row[1],
                'AccountType': row[2],
                'Description': row[3],
                'ParentAccountID': row[4]
            } for row in rows
        ]

        # Build a dictionary for quick lookup of accounts by AccountID
        account_dict = {acc['AccountID']: acc for acc in accounts}

        # Process the hierarchy to determine Main A/C Head and 2nd Level Description
        report_data = []
        for acc in accounts:
            # Find the Main A/C Head (top-level parent)
            current_acc = acc
            main_head = 'N/A'
            while current_acc['ParentAccountID'] is not None:
                parent = account_dict.get(current_acc['ParentAccountID'])
                if parent is None:
                    break
                current_acc = parent
                main_head = parent['Description']  # The top-most parent's description

            # Find the 2nd Level Description (immediate parent or the account itself if no parent)
            second_level = acc['Description'] if acc['ParentAccountID'] is None else 'N/A'
            if acc['ParentAccountID'] is not None:
                parent = account_dict.get(acc['ParentAccountID'])
                if parent:
                    second_level = parent['Description']

            report_data.append({
                'Main A/C Head': main_head,
                '2nd Level Description': second_level,
                'Code': acc['AccountID'],
                'Name': acc['AccountName']
            })

        if not report_data:
            flash("No data found for the selected filters.", "warning")

        # Selected filters for display
        selected_filters = {
            'accountType': account_type if account_type else 'All'
        }

    except pyodbc.Error as e:
        flash(f"Database error: {str(e)}", 'error')
        report_data = []
        selected_filters = default_filters

    conn.close()
    return render_template('reports/chart_of_acc_detail.html',
                          report_data=report_data,
                          selected_filters=selected_filters,
                          show_report=True if request.method == 'POST' else False)


