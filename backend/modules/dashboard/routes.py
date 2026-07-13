"""
modules/dashboard/routes.py
Dashboard and admin panel routes.
"""

from flask import Blueprint, render_template, request, session, redirect, url_for, flash

from extensions import get_db_connection, login_required, role_required

dashboard_bp = Blueprint('dashboard', __name__)


# ─────────────────────────────────────────────────────────────────────────────
# KPI helper queries
# ─────────────────────────────────────────────────────────────────────────────

def get_top_paid_customers(conn):
    """Top 5 customers by fully-paid sales value."""
    sql = """
        SELECT TOP 5
               p.PartnerName,
               SUM(s.PaidAmount + s.BalanceAmount) AS TotalBilled
        FROM   Sales     s
        JOIN   Partners  p ON p.PartnerID = s.PartnerID
        WHERE  s.IsPaid = 1
        GROUP  BY p.PartnerID, p.PartnerName
        ORDER  BY TotalBilled DESC
    """
    cur = conn.cursor()
    cur.execute(sql)
    hdr = ['CustomerName', 'TotalBilled']
    return [dict(zip(hdr, r)) for r in cur.fetchall()]


def get_account_receivables(conn):
    """Outstanding balance for every customer."""
    sql = """
        SELECT p.PartnerName,
               COUNT(CASE WHEN s.IsPaid = 0 THEN 1 END)                 AS UnpaidInvoices,
               SUM(s.PaidAmount + s.BalanceAmount)                      AS TotalBilled,
               SUM(s.BalanceAmount)                                     AS BalanceDue
        FROM   Sales s
        JOIN   Partners p ON p.PartnerID = s.PartnerID
        GROUP  BY p.PartnerID, p.PartnerName
    """
    cur = conn.cursor()
    cur.execute(sql)
    hdr = ['CustomerName', 'UnpaidInvoices', 'TotalBilled', 'BalanceDue']
    return [dict(zip(hdr, r)) for r in cur.fetchall()]


def get_invoice_aging(conn, bucket=None):
    """Aging buckets for unpaid sales (uses InvoiceDate)."""
    sql = """
        SELECT
            CASE
                WHEN DATEDIFF(day, InvoiceDate, GETDATE()) <=   0 THEN 'Current'
                WHEN DATEDIFF(day, InvoiceDate, GETDATE()) <=   7 THEN '1-7 Days'
                WHEN DATEDIFF(day, InvoiceDate, GETDATE()) <=  14 THEN '8-14 Days'
                WHEN DATEDIFF(day, InvoiceDate, GETDATE()) <=  21 THEN '15-21 Days'
                ELSE 'Older'
            END                                  AS AgingBucket,
            COUNT(*)                             AS UnpaidInvoices,
            SUM(BalanceAmount)                   AS BalanceDue
        FROM Sales
        WHERE IsPaid = 0
        GROUP BY
            CASE
                WHEN DATEDIFF(day, InvoiceDate, GETDATE()) <=   0 THEN 'Current'
                WHEN DATEDIFF(day, InvoiceDate, GETDATE()) <=   7 THEN '1-7 Days'
                WHEN DATEDIFF(day, InvoiceDate, GETDATE()) <=  14 THEN '8-14 Days'
                WHEN DATEDIFF(day, InvoiceDate, GETDATE()) <=  21 THEN '15-21 Days'
                ELSE 'Older'
            END
    """
    cur = conn.cursor()
    cur.execute(sql)
    rows = cur.fetchall()
    data = {r[0]: {'UnpaidInvoices': r[1], 'BalanceDue': r[2]} for r in rows}
    return data if bucket is None else {bucket: data.get(bucket, {})}


def get_account_payables(conn):
    """Outstanding payables per purchase."""
    sql = """
        SELECT
          pr.PartnerName       AS SupplierName,
          p.PurchaseID         AS InvoiceID,
          p.TotalAmount        AS TotalPayable,
          (p.TotalAmount - p.BalanceAmount) AS AmountPaid,
          p.BalanceAmount      AS BalanceDue,
          p.InvoiceDate
        FROM Purchase p
        JOIN Partners pr ON pr.PartnerID = p.PartnerID
        WHERE p.BalanceAmount > 0
        ORDER BY pr.PartnerName
    """
    cur = conn.cursor()
    cur.execute(sql)
    hdr = ['SupplierName', 'InvoiceID', 'TotalPayable', 'AmountPaid', 'BalanceDue', 'InvoiceDate']
    return [dict(zip(hdr, row)) for row in cur.fetchall()]


def get_payable_aging(conn):
    """Aging buckets for unpaid purchase invoices."""
    sql = """
        SELECT
          CASE
            WHEN p.InvoiceDate >= CAST(GETDATE() AS date)           THEN 'Current'
            WHEN p.InvoiceDate >= DATEADD(day, -7,  CAST(GETDATE() AS date)) THEN '1-7 Days'
            WHEN p.InvoiceDate >= DATEADD(day, -14, CAST(GETDATE() AS date)) THEN '8-14 Days'
            WHEN p.InvoiceDate >= DATEADD(day, -21, CAST(GETDATE() AS date)) THEN '15-21 Days'
            ELSE 'Older'
          END                                         AS AgingBucket,
          COUNT(*)                                   AS UnpaidInvoices,
          SUM(p.BalanceAmount)                       AS BalanceDue
        FROM Purchase p
        WHERE p.BalanceAmount > 0
        GROUP BY
          CASE
            WHEN p.InvoiceDate >= CAST(GETDATE() AS date)           THEN 'Current'
            WHEN p.InvoiceDate >= DATEADD(day, -7,  CAST(GETDATE() AS date)) THEN '1-7 Days'
            WHEN p.InvoiceDate >= DATEADD(day, -14, CAST(GETDATE() AS date)) THEN '8-14 Days'
            WHEN p.InvoiceDate >= DATEADD(day, -21, CAST(GETDATE() AS date)) THEN '15-21 Days'
            ELSE 'Older'
          END
        ORDER BY
          MIN(p.InvoiceDate)
    """
    cur = conn.cursor()
    cur.execute(sql)
    rows = cur.fetchall()
    return {r[0]: {'UnpaidInvoices': r[1], 'BalanceDue': r[2]} for r in rows}


# ─────────────────────────────────────────────────────────────────────────────
# Dashboard Route
# ─────────────────────────────────────────────────────────────────────────────

@dashboard_bp.route('/dashboard')
@login_required
def dashboard():
    start_products = int(request.args.get('start_products', 0))
    limit          = 5

    receivables_filter = request.args.get('receivables_aging_bucket')
    payables_filter    = request.args.get('payables_aging_bucket')

    conn   = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT *
        FROM   Products
        ORDER  BY ProductID
        OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
    """, (start_products, limit))
    products = cursor.fetchall()

    cursor.execute("""
        SELECT TOP 5 p.PartnerID, p.PartnerName
        FROM   Partners p
        JOIN   Parameter par ON  par.ParameterID      = p.PartnerTypeID
                            AND par.ParameterCategory = 'Partner Type'
                            AND par.ParameterName     = 'Customer'
        ORDER  BY p.PartnerName
    """)
    customers = cursor.fetchall()

    cursor.execute("""
        SELECT TOP 5
               s.SalesID,
               s.InvoiceDate,
               p.PartnerName,
               st.ParameterName,
               (s.PaidAmount + s.BalanceAmount) AS Amount
        FROM   Sales s
        JOIN   Partners  p  ON p.PartnerID   = s.PartnerID
        LEFT  JOIN Parameter st ON st.ParameterID = s.SalesStatusID
        ORDER  BY s.InvoiceDate DESC
    """)
    recent_sales = [
        dict(zip(['SalesID', 'Date', 'Customer', 'Status', 'Amount'], r))
        for r in cursor.fetchall()
    ]

    cursor.execute("""
        SELECT TOP 5 BankName, BankAccountNo, CurrentBalance
        FROM Banks
        ORDER BY CurrentBalance DESC
    """)
    banks = [
        dict(zip(['BankName', 'BankAccountNo', 'CurrentBalance'], r))
        for r in cursor.fetchall()
    ]

    cursor.execute("SELECT ProductID, RemainingQty FROM Inventory")
    products_stock = []
    for pid, qty in cursor.fetchall():
        qty = qty if qty is not None else 0
        color = "green" if qty >= 10 else "blue" if qty > 0 else "orange"
        products_stock.append({'Product': pid, 'Stock': qty, 'StockColor': color})

    cursor.execute("SELECT COUNT(*) FROM Products")
    total_products = cursor.fetchone()[0]

    receivables      = get_account_receivables(conn)
    payables         = get_account_payables(conn)
    total_receivable = sum(r['BalanceDue'] for r in receivables)
    total_payable    = sum(p['BalanceDue'] for p in payables)
    top_customers    = get_top_paid_customers(conn)
    invoice_aging    = get_invoice_aging(conn, bucket=receivables_filter)
    payable_aging    = get_payable_aging(conn)

    conn.close()

    return render_template(
        'dashboard.html',
        username           = session.get('username'),
        products           = products,
        customers          = customers,
        recent_sales       = recent_sales,
        banks              = banks,
        products_stock     = products_stock,
        receivables        = receivables,
        payables           = payables,
        top_customers      = top_customers,
        total_receivable   = total_receivable,
        total_payable      = total_payable,
        invoice_aging      = invoice_aging,
        payable_aging      = payable_aging,
        start_products     = start_products,
        total_products     = total_products,
        receivables_filter = receivables_filter,
        payables_filter    = payables_filter,
    )


# ─────────────────────────────────────────────────────────────────────────────
# Admin Dashboard & Role Assignment
# ─────────────────────────────────────────────────────────────────────────────

@dashboard_bp.route('/admin/dashboard')
@login_required
@role_required(['admin'])
def admin_dashboard():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('SELECT id, username, email, role FROM users')
    users = cursor.fetchall()
    conn.close()
    return render_template('admin_dashboard.html', users=users)


@dashboard_bp.route('/admin/assign_role/<int:user_id>', methods=['POST'])
@login_required
@role_required(['admin'])
def assign_role(user_id):
    new_role = request.form['role'].strip().lower()

    if new_role not in ['admin', 'sales', 'management', 'viewer']:
        flash('Invalid role selected.', 'error')
        return redirect(url_for('dashboard.admin_dashboard'))

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('UPDATE users SET role = ? WHERE id = ?', (new_role, user_id))
    conn.commit()
    conn.close()

    flash('User role updated successfully!', 'success')
    return redirect(url_for('dashboard.admin_dashboard'))


@dashboard_bp.route('/viewer_dashboard')
@login_required
def viewer_dashboard():
    return render_template('viewer_dashboard.html')
