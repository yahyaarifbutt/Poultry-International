"""
modules/ledger/routes.py
Ledger blueprint for account and party statements.
"""
import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from extensions import get_db_connection, login_required, role_required, paginate_query
from datetime import datetime, date, timedelta
from decimal import Decimal
ledger_bp = Blueprint('ledger', __name__)

@ledger_bp.route('/reports/party_ledger', methods=['GET', 'POST'])
@login_required
def party_ledger():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template(
            'reports/party_ledger.html',
            partners=[],
            partner_type='Customer',
            report_data=[],
            selected_filters={},
            show_report=False,
            totals={'DR': 0.00, 'CR': 0.00, 'Balance': 0.00},
            page=1,
            total_pages=1,
            total_records=0,
            start_index=0,
            end_index=0,
            dc_rr_options=[]
        )

    cursor = conn.cursor()
    PARTNER_TYPE_MAP = {'Customer': 14, 'Supplier': 15}

    # =========================================================
    # ✅ UI-only helper: merge PAY-* debit lines (AP + Advance)
    # =========================================================
    def collapse_payment_rows_ui(rows):
        allowed_accounts = [20002, 10008, 10026]
        out = []
        i = 0

        while i < len(rows):
            r = rows[i]
            if r.get("AccountID") not in allowed_accounts:
                r["DR"] = float(r.get("DR") or 0)
                r["CR"] = float(r.get("CR") or 0)
                out.append(r)
                i += 1
                continue

            ref = str(r.get("ReferenceID") or "")
            dr = float(r.get("DR") or 0)
            cr = float(r.get("CR") or 0)

            is_pay_debit = (
                ref.upper().startswith("PAY-")
                and dr > 0
                and cr == 0
                and r.get("AccountID") in allowed_accounts
            )

            if not is_pay_debit:
                r["DR"] = dr
                r["CR"] = cr
                out.append(r)
                i += 1
                continue

            key_date = r.get("VoucherDate")
            key_ref = ref

            total_dr = dr
            total_cr = cr

            base_desc = (r.get("Description") or "").replace(" (Advance)", "").strip()
            advance_dr = dr if "advance" in (r.get("Description") or "").lower() else 0.0

            j = i + 1
            while j < len(rows):
                r2 = rows[j]
                ref2 = str(r2.get("ReferenceID") or "")
                dr2 = float(r2.get("DR") or 0)
                cr2 = float(r2.get("CR") or 0)

                same_group = (
                    ref2 == key_ref
                    and r2.get("VoucherDate") == key_date
                    and ref2.upper().startswith("PAY-")
                    and dr2 > 0
                    and cr2 == 0
                    and r2.get("AccountID") in allowed_accounts
                    and r.get("AccountID") in allowed_accounts
                    and r2.get("AccountID") != r.get("AccountID")
                )

                if not same_group:
                    break

                total_dr += dr2
                total_cr += cr2

                if "advance" in (r2.get("Description") or "").lower():
                    advance_dr += dr2

                if not base_desc:
                    base_desc = (r2.get("Description") or "").replace(" (Advance)", "").strip()

                j += 1

            merged = r.copy()
            merged["DR"] = float(total_dr)
            merged["CR"] = float(total_cr)

            merged_desc = base_desc or (r.get("Description") or "Payment")
            if advance_dr > 0:
                merged_desc = f"{merged_desc} (incl. Advance {advance_dr:.2f})"
            merged["Description"] = merged_desc

            out.append(merged)
            i = j

        return out

    # Get partner type (initial)
    partner_type = request.args.get('partnerType', 'Customer')

    # Load partners
    try:
        cursor.execute("""
            SELECT PartnerID, PartnerName, PartnerTypeID
            FROM Partners
            WHERE PartnerTypeID IN (14, 15)
            ORDER BY PartnerName
        """)
        partners = cursor.fetchall()
    except Exception as e:
        flash(f"Error loading partners: {e}", 'error')
        partners = []

    default_filters = {
        'partners': 'All',
        'dateRange': 'allDates',
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'openingBalance': 0
    }

    report_data = []
    totals = {'DR': 0.00, 'CR': 0.00, 'Balance': 0.00}
    show_report = False
    selected_filters = default_filters

    show_report = (request.method == 'POST')

    filters = request.args
    partner_type = filters.get('partnerType', 'Customer').strip()
    partner_id = filters.get('partners', '').strip()
    dc_rr_no = filters.get('dc_rr_no', 'All').strip()

    date_range = filters.get('dateRange', '').strip()
    df_text = filters.get('dateFrom', '').strip()
    dt_text = filters.get('dateTo', '').strip()
    page = int(request.args.get('page', 1))

    dc_rr_options = []
    try:
        if partner_id and partner_id != 'All':
            if partner_type == 'Customer':
                cursor.execute(
                    "SELECT DISTINCT DeliveryChallanNo FROM Sales WHERE PartnerID = ? AND DeliveryChallanNo IS NOT NULL",
                    (int(partner_id),)
                )
            else:  # Supplier
                cursor.execute(
                    "SELECT DISTINCT RRNo FROM Purchase WHERE PartnerID = ? AND RRNo IS NOT NULL",
                    (int(partner_id),)
                )
            dc_rr_options = [row[0] for row in cursor.fetchall()]
    except Exception as e:
        flash(f"Error fetching DC/RR numbers: {e}", 'error')

    partner_type_id = None
    partner_type = None

    if partner_id and partner_id != 'All':
        cursor.execute(
            "SELECT PartnerTypeID FROM Partners WHERE PartnerID = ?",
            (int(partner_id),)
        )
        row = cursor.fetchone()
        if row:
            partner_type_id = row[0]
            partner_type = 'Customer' if partner_type_id == 14 else 'Supplier'

    # --- Query construction ---
    params = []
    today = date.today()

    # 🟢 NEW: Define the column used for Date logic dynamically
    date_column = "l.VoucherDate"

    if partner_type_id == 14:
        query = """
            SELECT
                l.VoucherDate,
                FORMAT(l.VoucherDate, 'dd-MMM-yy') AS DisplayDate,

                -- Ref No Logic (JV first)
                CASE
                    WHEN jv.JVId IS NOT NULL THEN jv.JVNumber
                    ELSE ISNULL(s.InvoiceNo, ISNULL(r.VoucherNo, l.ReferenceID))
                END AS ReferenceID,

                -- Description Logic (JV first)
                CASE
                    WHEN jv.JVId IS NOT NULL THEN l.Description

                    WHEN ISNULL(l.DebitAmount, 0) = 0
                        AND ISNULL(l.CreditAmount, 0) > 0
                    THEN r.Description

                    ELSE
                        ISNULL(
                            (
                                SELECT CONCAT(
                                    CAST(CAST(sd.Quantity AS FLOAT) AS VARCHAR(20)), '@',
                                    CAST(CAST(sd.UnitPrice AS FLOAT) AS VARCHAR(20)),
                                    ' - ', pr.ProductName
                                )
                                FROM (
                                    SELECT *,
                                        ROW_NUMBER() OVER (ORDER BY SalesDetailID) AS rn
                                    FROM SalesDetails
                                    WHERE SalesID = s.SalesID
                                ) sd
                                INNER JOIN Products pr ON sd.ProductID = pr.ProductID
                                WHERE sd.rn =
                                    (
                                        SELECT COUNT(*)
                                        FROM Ledger l2
                                        WHERE l2.ReferenceID = l.ReferenceID
                                        AND l2.LedgerID <= l.LedgerID
                                    )
                            ), ''
                        )
                        + ' ; DC#' + ISNULL(s.DeliveryChallanNo, '')
                        + CASE
                            WHEN NULLIF(LTRIM(RTRIM(s.Notes)), '') IS NOT NULL
                            THEN ' ; ' + s.Notes
                            ELSE ''
                        END
                END AS Description,

                ISNULL(l.DebitAmount,0) AS DR,
                ISNULL(l.CreditAmount,0) AS CR,
                p.OpeningBalance

            FROM Ledger l
            INNER JOIN Partners p ON l.PartnerID = p.PartnerID
            LEFT JOIN Sales s ON l.ReferenceID = s.SalesID
            LEFT JOIN Receivable r ON r.ReceivableID = l.ReferenceID
            LEFT JOIN JournalVouchers jv ON jv.JVId = l.ReferenceID

            WHERE p.PartnerTypeID = ?
            AND ISNULL(s.SalesStatusID, 0) <> 9101
            AND ISNULL(r.StatusID, 0) <> 9101
            AND ISNULL(jv.StatusID, 0) <> 9101
        """
        params.extend([PARTNER_TYPE_MAP.get(partner_type, 10)])

        # AccountID filter
        query += " AND (l.AccountID = ? OR jv.JVId IS NOT NULL)"
        params.append(10009)

    else:  # Supplier
        # 🟢 NEW: Assign the supplier date column safely resolving LineItemDate vs VoucherDate
        date_column = "ISNULL(pyb.LineItemDate, l.VoucherDate)"

        query = """
            SELECT
                ISNULL(pyb.LineItemDate, l.VoucherDate) AS VoucherDate,
                FORMAT(ISNULL(pyb.LineItemDate, l.VoucherDate), 'dd-MMM-yy') AS DisplayDate,
                l.AccountID,
                -- Ref No Logic (JV first)
                CASE
                    WHEN jv.JVId IS NOT NULL THEN jv.JVNumber
                    ELSE l.VoucherNo
                END AS ReferenceID,

                -- Description Logic (JV first)
                CASE
                    WHEN jv.JVId IS NOT NULL THEN l.Description

                    -- ✅ FIX: PRESERVE 'GST' DESCRIPTION FOR ACCOUNT 20002
                    WHEN l.AccountID = 20002 AND l.Description = 'GST' THEN l.Description

                    WHEN ISNULL(l.CreditAmount,0) = 0
                        AND ISNULL(l.DebitAmount,0) > 0
                    THEN
                        ISNULL((
                            SELECT STRING_AGG(pyb_sub.Description, ', ')
                            FROM Payable pyb_sub
                            WHERE pyb_sub.PayableID = l.ReferenceID
                        ), '')

                    ELSE
                        ISNULL(
                            (
                                SELECT CONCAT(
                                    CAST(CAST(pd.Quantity AS FLOAT) AS VARCHAR(20)), '@',
                                    CAST(CAST(pd.UnitPrice AS FLOAT) AS VARCHAR(20)),
                                    ' - ', pr.ProductName
                                )
                                FROM (
                                    SELECT *,
                                        ROW_NUMBER() OVER (ORDER BY PurchaseDetailID) AS rn
                                    FROM PurchaseDetails
                                    WHERE PurchaseID = l.ReferenceID
                                ) pd
                                INNER JOIN Products pr ON pd.ProductID = pr.ProductID
                                WHERE pd.rn =
                                (
                                    SELECT COUNT(*)
                                    FROM Ledger l2
                                    WHERE l2.ReferenceID = l.ReferenceID
                                    AND l2.LedgerID <= l.LedgerID
                                    AND ISNULL(l2.CreditAmount,0) = 0
                                    AND ISNULL(l2.DebitAmount,0) > 0
                                )
                            ), ''
                        )
                        + ISNULL(
                            (
                                SELECT
                                    ' ; RR#' + CAST(pur.RRno AS VARCHAR(20))
                                    + CASE
                                        WHEN NULLIF(LTRIM(RTRIM(pur.Notes)), '') IS NOT NULL
                                        THEN ' ; ' + pur.Notes
                                        ELSE ''
                                    END
                                FROM Purchase pur
                                WHERE pur.PurchaseID = l.ReferenceID
                            ), ''
                        )
                END AS Description,

                ISNULL(l.DebitAmount,0) AS DR,
                ISNULL(l.CreditAmount,0) AS CR,
                p.OpeningBalance

            FROM Ledger l
            INNER JOIN Partners p ON l.PartnerID = p.PartnerID
            LEFT JOIN JournalVouchers jv ON jv.JVId = l.ReferenceID
            -- 🟢 NEW: Join Payable to extract LineItemDate for Debit (Payment) Entries
            LEFT JOIN Payable pyb ON pyb.PayableID = l.ReferenceID
                                  AND ISNULL(l.CreditAmount,0) = 0
                                  AND ISNULL(l.DebitAmount,0) > 0
            LEFT JOIN Purchase pu ON pu.PurchaseID = l.ReferenceID

            WHERE p.PartnerTypeID = ?
            AND (l.AccountID IN (20002, 10008, 10026) OR jv.JVId IS NOT NULL)
            AND ISNULL(pu.PurchaseStatusID, 0) <> 9101
            AND ISNULL(pyb.StatusID, 0) <> 9101
            AND ISNULL(jv.StatusID, 0) <> 9101
        """
        params.extend([PARTNER_TYPE_MAP.get(partner_type, 15)])

    # Filter by specific partner if selected
    if partner_id and partner_id != 'All':
        query += " AND p.PartnerID = ?"
        params.append(int(partner_id))

    # Filter by specific DC/RR No if selected
    if dc_rr_no and dc_rr_no != 'All':
        if partner_type == 'Customer':
            query += " AND s.DeliveryChallanNo = ?"
            params.append(dc_rr_no)
        else:
            query += " AND EXISTS (SELECT 1 FROM Purchase pu WHERE pu.PurchaseID = l.ReferenceID AND pu.RRNo = ?)"
            params.append(dc_rr_no)

    # --- 🟢 NEW: Date filtering dynamically utilizing `date_column` variable ---
    if df_text and dt_text and df_text != 'N/A' and dt_text != 'N/A':
        try:
            df = datetime.strptime(df_text, '%d/%m/%Y').date()
            dt = datetime.strptime(dt_text, '%d/%m/%Y').date()
            query += f" AND CAST({date_column} AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])
        except ValueError:
            flash("Invalid date format. Use YYYY-MM-DD.", "error")

    elif date_range and date_range not in ('allDates', 'na', '', None):
        if date_range == 'today':
            query += f" AND CAST({date_column} AS DATE) = ?"
            params.append(today)

        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += f" AND CAST({date_column} AS DATE) BETWEEN ? AND ?"
            params.extend([week_start, today])

        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += f" AND CAST({date_column} AS DATE) BETWEEN ? AND ?"
            params.extend([month_start, today])

        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += f" AND CAST({date_column} AS DATE) BETWEEN ? AND ?"
            params.extend([year_start, today])

    query += f" ORDER BY {date_column}, l.LedgerID"

    # Pagination
    is_print = request.args.get('print', 'false').lower() == 'true'

    try:
        if is_print:
            cursor.execute(query, params)
            columns = [column[0] for column in cursor.description]
            raw_rows = cursor.fetchall()
            rows = [dict(zip(columns, row)) for row in raw_rows]
            
            pagination_result = {
                'total_pages': 1,
                'total_records': len(rows),
                'start_index': 1 if rows else 0,
                'end_index': len(rows)
            }
        else:
            # 📄 NORMAL MODE: Use Pagination (50 per page)
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)
            rows = pagination_result['results'] or []

        if partner_type_id != 14 and rows:
            rows = collapse_payment_rows_ui(rows)

        report_data = []

        # --- Dynamic opening balance calculation ---
        opening_balance = 0.0

        if partner_id and partner_id != 'All':
            try:
                # 1️⃣ Get base opening balance from Partners table
                cursor.execute(
                    "SELECT OpeningBalance FROM Partners WHERE PartnerID = ?",
                    (int(partner_id),)
                )
                ob_row = cursor.fetchone()
                partner_ob = float(ob_row[0] or 0) if ob_row else 0.0

                total_dr = 0.0
                total_cr = 0.0

                # 2️⃣ If dateFrom exists, calculate previous transactions (🟢 NEW: Date logic isolated)
                if df_text and df_text != 'N/A':
                    df = datetime.strptime(df_text, '%d/%m/%Y').date()

                    if partner_type_id == 14:  # Customer
                        account_ids = [10009]
                        ob_join = """
                            LEFT JOIN Sales s ON Ledger.ReferenceID = s.SalesID
                            LEFT JOIN Receivable r ON r.ReceivableID = Ledger.ReferenceID
                        """
                        ob_filter = """
                            AND ISNULL(s.SalesStatusID, 0) <> 9101
                            AND ISNULL(r.StatusID, 0) <> 9101
                            AND ISNULL(jv.StatusID, 0) <> 9101
                        """
                        ob_date_col = "Ledger.VoucherDate"
                    else:  # Supplier
                        account_ids = [20002, 10008, 10026]
                        ob_join = """
                            LEFT JOIN Payable pyb ON pyb.PayableID = Ledger.ReferenceID
                            AND ISNULL(Ledger.CreditAmount,0) = 0
                            AND ISNULL(Ledger.DebitAmount,0) > 0
                            LEFT JOIN Purchase pu ON pu.PurchaseID = Ledger.ReferenceID
                        """
                        ob_filter = """
                            AND ISNULL(pu.PurchaseStatusID, 0) <> 9101
                            AND ISNULL(pyb.StatusID, 0) <> 9101
                            AND ISNULL(jv.StatusID, 0) <> 9101
                        """
                        ob_date_col = "ISNULL(pyb.LineItemDate, Ledger.VoucherDate)"

                    placeholders = ", ".join("?" for _ in account_ids)

                    cursor.execute(f"""
                        SELECT
                            ISNULL(SUM(Ledger.DebitAmount),0),
                            ISNULL(SUM(Ledger.CreditAmount),0)
                        FROM Ledger
                        LEFT JOIN JournalVouchers jv ON jv.JVId = Ledger.ReferenceID
                        {ob_join}
                        WHERE Ledger.PartnerID = ?
                        AND (Ledger.AccountID IN ({placeholders}) OR jv.JVId IS NOT NULL)
                        AND CAST({ob_date_col} AS DATE) < ?
                        {ob_filter}
                    """, (int(partner_id), *account_ids, df))

                    pre_totals = cursor.fetchone()
                    total_dr = float(pre_totals[0] or 0)
                    total_cr = float(pre_totals[1] or 0)

                # 3️⃣ Final opening balance
                opening_balance = partner_ob + total_dr - total_cr

            except Exception as e:
                flash(f"Error calculating opening balance: {e}", "error")
                opening_balance = 0.0

        # ==============================================================
        # ✅ Calculate "Brought Forward" (B/F) Balance for Paginated UI
        # ==============================================================
        offset_balance = 0.0
        
        if not is_print and page > 1:
            per_page = 50
            offset = (page - 1) * per_page
            
            offset_query = f"""
                SELECT ISNULL(SUM(DR), 0), ISNULL(SUM(CR), 0)
                FROM (
                    {query}
                    OFFSET 0 ROWS FETCH NEXT {offset} ROWS ONLY
                ) AS OffsetData
            """
            try:
                cursor.execute(offset_query, params)
                res = cursor.fetchone()
                if res:
                    offset_balance = float(res[0]) - float(res[1])
            except Exception as e:
                flash(f"Error calculating brought forward balance: {e}", "error")

        running_balance = opening_balance + offset_balance

        for row in rows:
            d = row.copy()
            d['DR'] = float(d.get('DR') or 0)
            d['CR'] = float(d.get('CR') or 0)
            running_balance += d['DR'] - d['CR']
            d['Balance'] = running_balance
            report_data.append(d)

        if is_print:
            # In print mode, report_data contains everything, so local sum() works perfectly
            totals['DR'] = sum(d['DR'] for d in report_data)
            totals['CR'] = sum(d['CR'] for d in report_data)
            totals['Balance'] = report_data[-1]['Balance'] if report_data else opening_balance
        else:
            # 🟢 NEW: Calculate Grand Totals across ALL pages using an aggregate SQL query
            grand_totals_query = f"""
                SELECT ISNULL(SUM(DR), 0), ISNULL(SUM(CR), 0)
                FROM (
                    {query.rsplit('ORDER BY', 1)[0]}
                ) AS GrandTotalsData
            """
            try:
                cursor.execute(grand_totals_query, params)
                gt_res = cursor.fetchone()
                if gt_res:
                    totals['DR'] = float(gt_res[0])
                    totals['CR'] = float(gt_res[1])
                    # The final balance is the initial opening balance +/- total operations
                    totals['Balance'] = opening_balance + totals['DR'] - totals['CR']
            except Exception as e:
                flash(f"Error calculating grand totals: {e}", "error")
        
        show_report = bool(
            partner_id or
            df_text or
            dt_text or
            date_range not in ('', 'na', 'allDates', None)
        )

        partner_name = next((p[1] for p in partners if str(p[0]) == partner_id), 'All')
        selected_filters = {
            'partners': partner_id,
            'partnerName': partner_name,
            'partnerType': partner_type,
            'dc_rr_no': dc_rr_no,
            'dateRange': date_range or 'allDates',
            'dateFrom': df_text if df_text else 'N/A',
            'dateTo': dt_text if dt_text else 'N/A',
            'openingBalance': f"{opening_balance:.2f}"
        }

        conn.close()
        return render_template(
            'reports/party_ledger.html',
            partners=partners,
            partner_type=partner_type,
            report_data=report_data,
            selected_filters=selected_filters,
            show_report=show_report,
            totals=totals,
            page=page,
            total_pages=pagination_result['total_pages'],
            total_records=pagination_result['total_records'],
            start_index=pagination_result['start_index'],
            end_index=pagination_result['end_index'],
            dc_rr_options=dc_rr_options
        )

    except Exception as e:
        flash(f"Query failed: {e}", "error")
        conn.close()
        return render_template(
            'reports/party_ledger.html',
            partners=partners,
            partner_type=partner_type,
            report_data=[],
            selected_filters=default_filters,
            show_report=False,
            totals=totals,
            page=1,
            total_pages=1,
            total_records=0,
            start_index=0,
            end_index=0,
            dc_rr_options=dc_rr_options
        )


@ledger_bp.route('/reports/account_ledger', methods=['GET', 'POST'])
@login_required
def account_ledger():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template(
            'reports/account_ledger.html',
            accounts=[],
            partners=[],
            report_data=[],
            selected_filters={},
            totals={'DR': Decimal(0), 'CR': Decimal(0), 'Balance': Decimal(0)},
            show_report=False
        )

    cursor = conn.cursor()

    # Load Accounts for dropdown
    cursor.execute("SELECT AccountID, AccountName FROM ChartOfAccounts ORDER BY AccountName")
    accounts = [{'AccountID': r[0], 'AccountName': r[1]} for r in cursor.fetchall()]

    # Load Partners for dropdown
    try:
        cursor.execute("""
            SELECT PartnerID, PartnerName
            FROM Partners
            WHERE PartnerTypeID IN (14, 15)
            ORDER BY PartnerName
        """)
        partners = cursor.fetchall()
    except Exception as e:
        flash(f"Error loading partners: {e}", 'error')
        partners = []

    # Defaults
    selected_filters = {
        'accountID': '',
        'accountName': '',
        'partnerID': '',
        'partnerName': '',
        'dateRange': 'allDates',
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'openingBalance': Decimal(0)
    }

    report_data = []
    totals = {'DR': Decimal(0), 'CR': Decimal(0), 'Balance': Decimal(0)}
    show_report = False

    if request.method == 'POST':
        filters = request.form
        account_id = filters.get('accountID')
        partner_id = filters.get('partnerID', '').strip()
        date_range = filters.get('dateRange', 'allDates')
        df_text = (filters.get('dateFrom') or '').strip()
        dt_text = (filters.get('dateTo') or '').strip()

        if not account_id:
            flash("Please select an account.", "warning")
            conn.close()
            return render_template('reports/account_ledger.html', accounts=accounts, partners=partners,
                                   report_data=[], selected_filters=selected_filters, totals=totals, show_report=False)

        account_id = int(account_id)
        today = date.today()
        df, dt = None, None

        # Date Resolution
        if df_text and dt_text and df_text != 'N/A' and dt_text != 'N/A':
            def parse_date(txt):
                t = txt.strip()
                for fmt in ('%d/%m/%Y', '%d%m%Y', '%d%m%y', '%Y-%m-%d', '%d-%m-%Y'):
                    try:
                        return datetime.strptime(t, fmt).date()
                    except ValueError:
                        continue
                return None

            df = parse_date(df_text)
            dt = parse_date(dt_text)
            if not df or not dt:
                flash("Invalid date format. Use DD/MM/YYYY or DDMMYY/DDMMYYYY.", "error")
        elif date_range and date_range not in ('allDates', 'na', '', None):
            if date_range == 'today': df = dt = today
            elif date_range == 'thisWeek': 
                df = today - timedelta(days=today.weekday())
                dt = today
            elif date_range == 'thisMonth':
                df = today.replace(day=1)
                dt = today
            elif date_range == 'thisYear':
                df = today.replace(month=1, day=1)
                dt = today

        # Opening Balance Calculation
        ob_query = """
            SELECT ISNULL(SUM(DebitAmount),0) - ISNULL(SUM(CreditAmount),0)
            FROM Ledger WHERE AccountID = ?
        """
        ob_params = [account_id]
        if partner_id:
            ob_query += " AND PartnerID = ?"
            ob_params.append(int(partner_id))
        if df:
            ob_query += " AND VoucherDate < ?"
            ob_params.append(df)
        cursor.execute(ob_query, ob_params)
        opening_balance = Decimal(cursor.fetchone()[0] or 0)
        running_balance = Decimal(opening_balance)

        # Ledger Query
        query = """
            SELECT FORMAT(VoucherDate,'dd-MMM-yy') AS DisplayDate,
                   ISNULL(VoucherNo, ReferenceID) AS ReferenceID,
                   Description, ISNULL(DebitAmount,0) AS DR, ISNULL(CreditAmount,0) AS CR
            FROM Ledger WHERE AccountID = ?
        """
        params = [account_id]
        if partner_id:
            query += " AND PartnerID = ?"
            params.append(int(partner_id))
        if df and dt:
            query += " AND CAST(VoucherDate AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])
        query += " ORDER BY VoucherDate, LedgerID"

        cursor.execute(query, params)
        rows = cursor.fetchall()

        for r in rows:
            dr, cr = Decimal(r[3] or 0), Decimal(r[4] or 0)
            running_balance += (dr - cr)
            report_data.append({
                'DisplayDate': r[0], 'ReferenceID': r[1], 'Description': r[2],
                'DR': dr, 'CR': cr, 'Balance': running_balance
            })

        totals['DR'] = sum((r['DR'] for r in report_data), Decimal(0))
        totals['CR'] = sum((r['CR'] for r in report_data), Decimal(0))
        totals['Balance'] = running_balance

        partner_name = next((p[1] for p in partners if str(p[0]) == str(partner_id)), '') if partner_id else ''
        account_name = next((a['AccountName'] for a in accounts if a['AccountID'] == account_id), '')

        selected_filters.update({
            'accountID': account_id, 'accountName': account_name,
            'partnerID': partner_id, 'partnerName': partner_name,
            'dateRange': date_range,
            'dateFrom': df.strftime('%d/%m/%Y') if df else (df_text if df_text else 'N/A'),
            'dateTo': dt.strftime('%d/%m/%Y') if dt else (dt_text if dt_text else 'N/A'),
            'openingBalance': opening_balance
        })

        # KEY FIX: Always show report section after POST
        show_report = True

    conn.close()
    return render_template(
        'reports/account_ledger.html',
        accounts=accounts,
        partners=partners,
        report_data=report_data,
        selected_filters=selected_filters,
        totals=totals,
        show_report=show_report
    )


