from flask import Flask, render_template, request, redirect, url_for, session, flash,current_app
import pyodbc  # Replace sqlite3 with pyodbc
from werkzeug.security import generate_password_hash, check_password_hash
import os
from functools import wraps
import re
import datetime
from itertools import zip_longest
from decimal import Decimal, ROUND_HALF_UP
from itertools import zip_longest
from decimal import Decimal, InvalidOperation
from flask import jsonify
from datetime import timedelta
from datetime import date   
import calendar
import math
from uuid import uuid4
from werkzeug.utils import secure_filename
from utils.fiscal_year import fiscal_year_required

app = Flask(__name__)
app.secret_key = os.environ.get('SECRET_KEY', 'your_secret_key')  # Use environment variable in production
# Ensure sessions are non‑permanent (i.e. they expire on browser close)
app.config['SESSION_PERMANENT'] = False
app.config['UPLOAD_FOLDER'] = os.path.join(app.root_path, 'uploads')

# Optionally, you can set a lifetime if you want an automatic logout after inactivity
# app.config['PERMANENT_SESSION_LIFETIME'] = timedelta(minutes=30)


DATABASE_CONNECTION_STRING = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=localhost;"
    "DATABASE=Poultry_DB;"
    "Trusted_Connection=yes;"
)


def paginate_query(cursor, base_query, count_query, params, page, per_page=20):
    offset = (page - 1) * per_page

    # Get total records
    cursor.execute(count_query, params)
    total_records = cursor.fetchone()[0]
    total_pages = (total_records + per_page - 1) // per_page

    # Apply pagination
    paginated_query = f"{base_query} OFFSET ? ROWS FETCH NEXT ? ROWS ONLY"
    cursor.execute(paginated_query, params + [offset, per_page])
    cols = [d[0] for d in cursor.description]
    results = [dict(zip(cols, row)) for row in cursor.fetchall()]

    start_index = offset + 1 if total_records > 0 else 0
    end_index = min(offset + per_page, total_records)

    return {
        "results": results,
        "total_pages": total_pages,
        "total_records": total_records,
        "start_index": start_index,
        "end_index": end_index,
        "offset": offset
    }




def get_db_connection():
    """Helper function to connect to SQL Server."""
    try:
        conn = pyodbc.connect(DATABASE_CONNECTION_STRING)
        print("✅ Connection Successful!")
        return conn
    except Exception as e:
        print(f"❌ Connection Failed: {e}")

conn = get_db_connection()



def init_db():
    """Initialize the database schema (create tables if they don’t exist)."""
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
            # Create users table
            cursor.execute('''
                IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'users')
                BEGIN
                    CREATE TABLE users (
                        id INT IDENTITY(1,1) PRIMARY KEY,
                        username NVARCHAR(255) NOT NULL UNIQUE,
                        email NVARCHAR(255) NOT NULL UNIQUE,
                        password NVARCHAR(255) NOT NULL,
                        role NVARCHAR(50) NOT NULL
                    )
                END
            ''')

            # Create Parameter table
            cursor.execute('''
                IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'Parameter')
                BEGIN
                    CREATE TABLE Parameter (
                        ParameterID INT IDENTITY(1, 1) PRIMARY KEY,
                        ParameterName VARCHAR(100) NOT NULL,
                        ParameterCategory VARCHAR(100) NOT NULL,
                        Description VARCHAR(150) NOT NULL,
                        CONSTRAINT UQ_ParameterName_Category UNIQUE (ParameterName, ParameterCategory)
                    )
                END
            ''')

            # Create Vicinity table
            cursor.execute('''
                IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'Vicinity')
                BEGIN
                    CREATE TABLE Vicinity (
                        VicinityID INT IDENTITY(1, 1) PRIMARY KEY,
                        VicinityName VARCHAR(100) NOT NULL,
                        VicinityTypeID INT NOT NULL,
                        CityID INT NOT NULL,
                        ContactPersonName VARCHAR(100),
                        ContactNumber VARCHAR(15),
                        FOREIGN KEY (VicinityTypeID) REFERENCES Parameter(ParameterID),
                        FOREIGN KEY (CityID) REFERENCES Parameter(ParameterID)
                    )
                END
            ''')

            # Create Job table
            cursor.execute('''
                IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'Job')
                BEGIN
                    CREATE TABLE Job (
                        JobID INT IDENTITY(1, 1) PRIMARY KEY,
                        JobTitle INT NOT NULL,
                        MinSalary INT DEFAULT 0,
                        MaxSalary INT DEFAULT 0,
                        FOREIGN KEY (JobTitle) REFERENCES Parameter(ParameterID)
                    )
                END
            ''')

            # Create Employees table
            cursor.execute('''
                IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'Employees')
                BEGIN
                    CREATE TABLE Employees (
                        EmployeeID INT IDENTITY(1, 1) PRIMARY KEY,
                        EmployeeName VARCHAR(100) NOT NULL,
                        Salary DECIMAL(18, 2) NULL,
                        HireDate DATE NOT NULL,
                        NICNo NVARCHAR(20),
                        Address NVARCHAR(50),
                        CityID INT NOT NULL,
                        Religion NVARCHAR(50),
                        VicinityID INT,
                        JobID INT,
                        FOREIGN KEY (VicinityID) REFERENCES Vicinity(VicinityID),
                        FOREIGN KEY (JobID) REFERENCES Job(JobID),
                        FOREIGN KEY (CityID) REFERENCES Parameter(ParameterID)
                    )
                END
            ''')

            conn.commit()
            print("✅ POULTRY_DB tables created!")
        except pyodbc.Error as e:
            conn.rollback()
            print(f"❌ Error initializing users_db: {str(e)}")
        finally:
            conn.close()


def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'error')
            return redirect(url_for('login'))  # Redirect non-logged-in users to login page
        return f(*args, **kwargs)
    return decorated_function

# -----------------------------------------------------------------
# Function to generate the next account number based on account type.
# -----------------------------------------------------------------



def generate_account_no(account_type):
    conn = get_db_connection()
    cursor = conn.cursor()
    if account_type == 'Asset':
        cursor.execute("SELECT MAX(AccountID) FROM ChartOfAccounts WHERE AccountID BETWEEN 10001 AND 19999")
    elif account_type == 'Liability':
        cursor.execute("SELECT MAX(AccountID) FROM ChartOfAccounts WHERE AccountID BETWEEN 20001 AND 29999")
    elif account_type == 'Revenue':
        cursor.execute("SELECT MAX(AccountID) FROM ChartOfAccounts WHERE AccountID BETWEEN 60001 AND 69999")
    elif account_type == 'Expense':
        cursor.execute("SELECT MAX(AccountID) FROM ChartOfAccounts WHERE AccountID BETWEEN 80001 AND 89999")
    elif account_type == 'Equity':
        cursor.execute("SELECT MAX(AccountID) FROM ChartOfAccounts WHERE AccountID BETWEEN 30001 AND 39999")
    else:
        conn.close()
        return None

    result = cursor.fetchone()[0]
    conn.close()
    if result is None:
        # starting value per range
        start = {
          'Asset':    10001,
          'Liability':20001,
          'Revenue':  60001,
          'Expense':  80001,
          'Equity':   30001
        }
        return start.get(account_type)
    return result + 1



@app.route('/create_account', methods=['GET', 'POST'])
@login_required
def create_account():
    conn = get_db_connection()
    cur  = conn.cursor()
    # View-only mode
    view_mode = request.args.get('view') == '1'
    edit_mode = request.args.get('edit') == '1'
    account_id = request.args.get('id')


    account_data = None
    if (view_mode or edit_mode) and account_id:
        cur.execute("""
            SELECT AccountID, AccountName, AccountTypeID, Description, ParentAccountID
            FROM ChartOfAccounts
            WHERE AccountID = ?
        """, (account_id,))
        account_data = cur.fetchone()
        if not account_data:
            flash("Account not found", "error")
            return redirect(url_for('create_account'))



    if request.method == 'POST':
        name         = request.form.get('AccountName','').strip()
        acct_type_id = request.form.get('AccountTypeID','').strip()
        description  = request.form.get('Description','').strip()
        parent_id    = request.form.get('ParentAccountID') or None

        if not name or not acct_type_id:
            flash("Account Name & Group are required", 'error')
            conn.close()
            return redirect(url_for('create_account'))

        # Lookup the ParameterName (e.g. "Asset") by ID
        cur.execute("""
            SELECT ParameterName
              FROM Parameter
             WHERE ParameterID = ?
               AND ParameterCategory = 'Account Type'
        """, (acct_type_id,))
        row = cur.fetchone()
        if not row:
            flash("Invalid Account Group", 'error')
            conn.close()
            return redirect(url_for('create_account'))
        acct_type_name = row[0]

        # Generate the next AccountID
        if edit_mode and account_id:
            # Update existing account
            try:
                cur.execute("""
                    UPDATE ChartOfAccounts
                    SET AccountName = ?,
                        AccountTypeID = ?,
                        [Description] = ?,
                        ParentAccountID = ?
                    WHERE AccountID = ?
                """, (name, int(acct_type_id), description, parent_id, account_id))
                conn.commit()
                flash(f"Updated account “{name}” (#{account_id})", 'success')
            except Exception as e:
                conn.rollback()
                flash(f"Error updating account: {e}", 'error')
            finally:
                conn.close()

            return redirect(url_for('create_account'))

        else:
            # Create new account (existing logic here)
            new_id = generate_account_no(acct_type_name)
            if new_id is None:
                flash(f"Could not generate account number for {acct_type_name}", 'error')
                conn.close()
                return redirect(url_for('create_account'))

            try:
                cur.execute("SET IDENTITY_INSERT ChartOfAccounts ON")
                cur.execute("""
                    INSERT INTO ChartOfAccounts
                    (AccountID, AccountName, AccountTypeID, [Description], ParentAccountID)
                    VALUES (?, ?, ?, ?, ?)
                """, (new_id, name, int(acct_type_id), description, parent_id))
                cur.execute("SET IDENTITY_INSERT ChartOfAccounts OFF")
                conn.commit()
                flash(f"Created account “{name}” (#{new_id})", 'success')
            except Exception as e:
                conn.rollback()
                flash(f"Error creating account: {e}", 'error')
            finally:
                conn.close()

            return redirect(url_for('create_account'))


    # ─── GET: load lookups ────────────────────────────────────
    cur.execute("""
      SELECT ParameterID, ParameterName
      FROM   Parameter
      WHERE  ParameterCategory = 'Account Type'
      ORDER  BY ParameterName
    """)
    account_types = cur.fetchall()

    cur.execute("""
      SELECT ca.AccountID,
             ca.AccountName,
             pt.ParameterName AS TypeName,
             ca.Description
        FROM ChartOfAccounts ca
        JOIN Parameter pt
          ON pt.ParameterID = ca.AccountTypeID
       WHERE pt.ParameterCategory = 'Account Type'
       ORDER  BY ca.AccountName
    """)
    parent_accounts = cur.fetchall()

    conn.close()
    return render_template(
        'account_creation_form.html',
        account_types=account_types,
        parent_accounts=parent_accounts,
        account_data=account_data,
        view_mode=view_mode,
        edit_mode=edit_mode
    )



# Route to display accounts.
@app.route('/chart_of_accounts')
@login_required
def chart_of_accounts():
    conn = get_db_connection()
    cur  = conn.cursor()

    # Pull each account, its type name, and its parent’s description
    cur.execute("""
        SELECT 
            c.AccountID,
            c.AccountName,
            -- look up the type name from Parameter
            pt.ParameterName           AS AccountType,
            c.Description,
            c.ParentAccountID,
            ISNULL(p.Description, '')  AS ParentDescription
        FROM ChartOfAccounts AS c
        -- join to Parameter to get human-readable type
        JOIN Parameter AS pt
          ON c.AccountTypeID = pt.ParameterID
         AND pt.ParameterCategory = 'Account Type'
        -- self-join to get the parent’s description
        LEFT JOIN ChartOfAccounts AS p
          ON c.ParentAccountID = p.AccountID
        ORDER BY c.AccountID
    """)
    accounts = cur.fetchall()
    conn.close()

    return render_template('chart_of_accounts.html',
                           accounts=accounts)

# Role-required decorator
def role_required(required_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                flash('Please log in to access this page.', 'error')
                return redirect(url_for('login'))
            user_role = session.get('role')
            if user_role == 'admin':
                return f(*args, **kwargs)
            if user_role not in required_roles:
                flash('You do not have permission to access this page.', 'error')
                return redirect(url_for('dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator




@app.route('/')
def home():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    return redirect(url_for('login'))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))

    if request.method == 'POST':
        # Get and normalize inputs
        username = request.form['username'].strip().lower()
        email = request.form['email'].strip().lower()
        password = request.form['password']
        confirm_password = request.form['confirm_password']

        # Validate inputs
        if not username or not email or not password or not confirm_password:
            flash('Please fill out all fields.', 'error')
            return redirect(url_for('register'))

        if password != confirm_password:
            flash('Passwords do not match.', 'error')
            return redirect(url_for('register'))

        if len(password) < 6:
            flash('Password must be at least 6 characters long.', 'error')
            return redirect(url_for('register'))

        hashed_password = generate_password_hash(password)
        role = 'viewer'

        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            # Check if username or email already exists
            cursor.execute(
                'SELECT id FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?',
                (username, email)
            )
            if cursor.fetchone():
                flash('Username or email already exists.', 'error')
                conn.close()
                return redirect(url_for('register'))

            # Insert new user
            cursor.execute(
                'INSERT INTO users (username, email, password, role) VALUES (?, ?, ?, ?)',
                (username, email, hashed_password, role)
            )
            conn.commit()
            conn.close()

            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('login'))

        except Exception as e:
            # Catch any unexpected database errors
            flash(f'An error occurred: {str(e)}', 'error')
            return redirect(url_for('register'))

    return render_template('register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(url_for('dashboard'))
    if request.method == 'POST':
        username_or_email = request.form['username_or_email'].strip()
        password = request.form['password']

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT id, username, email, password, role FROM users WHERE username = ? OR email = ?', 
                       (username_or_email, username_or_email))
        user = cursor.fetchone()
        conn.close()

        if not user:
            flash('User not found. Please check your username or email.', 'error')
            return redirect(url_for('login'))
        elif not check_password_hash(user[3], password):
            flash('Incorrect password.', 'error')
            return redirect(url_for('login'))
        else:
            session['user_id'] = user[0]
            session['username'] = user[1]
            session['role'] = user[4].strip().lower()
            flash('Logged in successfully!', 'success')
            return redirect(url_for('dashboard'))

    return render_template('login.html')



@app.context_processor
def inject_integer_fields():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE DATA_TYPE IN ('int','smallint','bigint','tinyint')
    """)
    rows = cursor.fetchall()
    conn.close()

    # Extract the column names into a Python list
    integer_fields = [row.COLUMN_NAME for row in rows]
    return dict(integer_fields=integer_fields)


#  DASHBOARD  –  helpers compatible with the new schema

#  DASHBOARD – helper queries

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
    hdr = ['SupplierName','InvoiceID','TotalPayable','AmountPaid','BalanceDue','InvoiceDate']
    return [dict(zip(hdr, row)) for row in cur.fetchall()]


def get_payable_aging(conn):
    """Aging buckets for unpaid purchase invoices (uses InvoiceDate + BalanceAmount)."""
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
          MIN(p.InvoiceDate)  -- keep buckets in date order
    """
    cur = conn.cursor()
    cur.execute(sql)
    rows = cur.fetchall()
    return {r[0]: {'UnpaidInvoices': r[1], 'BalanceDue': r[2]} for r in rows}


#  DASHBOARD ROUTE

@app.route('/dashboard')
@login_required
def dashboard():

    # ---------- pagination controls ----------
    start_products = int(request.args.get('start_products', 0))
    limit          = 5

    receivables_filter = request.args.get('receivables_aging_bucket')
    payables_filter    = request.args.get('payables_aging_bucket')

    conn   = get_db_connection()
    cursor = conn.cursor()

    # ---------- products (paginated) ----------
    cursor.execute("""
        SELECT *
        FROM   Products
        ORDER  BY ProductID
        OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
    """, (start_products, limit))
    products = cursor.fetchall()

    # ---------- recent customers card ----------
    cursor.execute("""
        SELECT TOP 5 p.PartnerID, p.PartnerName
        FROM   Partners p
        JOIN   Parameter par ON  par.ParameterID      = p.PartnerTypeID
                            AND par.ParameterCategory = 'Partner Type'
                            AND par.ParameterName     = 'Customer'
        ORDER  BY p.PartnerName
    """)
    customers = cursor.fetchall()

    # ---------- recent sales card ----------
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
        dict(zip(['SalesID','Date','Customer','Status','Amount'], r))
        for r in cursor.fetchall()
    ]

    # ---------- banks ------------------------
    # ---------- banks ------------------------
    cursor.execute("""
        SELECT TOP 5 BankName, BankAccountNo, CurrentBalance
        FROM Banks
        ORDER BY CurrentBalance DESC
    """)
    banks = [
        dict(zip(['BankName','BankAccountNo','CurrentBalance'], r))
        for r in cursor.fetchall()
    ]

    # ---------- inventory quick view ----------
    cursor.execute("SELECT ProductID, RemainingQty FROM Inventory")
    products_stock = []
    for pid, qty in cursor.fetchall():
        qty = qty if qty is not None else 0
        color = "green" if qty >= 10 else "blue" if qty > 0 else "orange"
        products_stock.append({'Product': pid, 'Stock': qty, 'StockColor': color})



    # ---------- product count for pagination ---
    cursor.execute("SELECT COUNT(*) FROM Products")
    total_products = cursor.fetchone()[0]

    # ---------- management KPIs ---------------
    receivables       = get_account_receivables(conn)
    payables          = get_account_payables(conn)
    total_receivable  = sum(r['BalanceDue'] for r in receivables)
    total_payable     = sum(p['BalanceDue'] for p in payables)
    top_customers     = get_top_paid_customers(conn)
    invoice_aging     = get_invoice_aging(conn, bucket=receivables_filter)
    payable_aging     = get_payable_aging(conn)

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
        payables_filter    = payables_filter
    )


@app.route('/logout', methods=['GET', 'POST'])  # Allow GET for manual testing
def logout():
    session.clear()
    flash('You have been logged out.', 'success')
    return redirect(url_for('login'))


# -----------------------------------------------------------------
# Job Management Route
# -----------------------------------------------------------------
@app.route('/jobs', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])  # only admins can manage job roles
def manage_jobs():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        # Read form inputs
        title_id   = int(request.form['jobTitleID'])
        min_salary = float(request.form['minSalary'])
        max_salary = float(request.form['maxSalary'])

        # Simple validation
        if min_salary < 0 or max_salary < min_salary:
            flash('Please enter a valid salary range.', 'error')
        else:
            try:
                cursor.execute(
                    "INSERT INTO Job (JobTitleID, MinSalary, MaxSalary) VALUES (?, ?, ?)",
                    (title_id, min_salary, max_salary)
                )
                conn.commit()
                flash('Job role added successfully!', 'success')
            except pyodbc.Error as e:
                conn.rollback()
                flash(f'Error adding job: {e}', 'error')

    # Always fetch fresh data for GET and after POST
    # 1) All defined job titles (from Parameter)
    cursor.execute("""
        SELECT ParameterID, ParameterName
          FROM Parameter
         WHERE ParameterCategory = 'Job Title'
         ORDER BY ParameterName
    """)
    job_titles = cursor.fetchall()       # [(id, name), ...]

    # 2) Existing jobs with their salary ranges
    cursor.execute("""
        SELECT 
            j.JobID, 
            p.ParameterName AS JobTitle, 
            j.MinSalary, 
            j.MaxSalary
        FROM Job j
        JOIN Parameter p 
          ON j.JobTitleID = p.ParameterID
        ORDER BY p.ParameterName
    """)
    jobs = cursor.fetchall()             # [(JobID, JobTitle, MinSalary, MaxSalary), ...]

    conn.close()
    return render_template('job.html', job_titles=job_titles, jobs=jobs)

@app.route('/add_employee', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_employee():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return redirect(url_for('dashboard'))
    cursor = conn.cursor()

    if request.method == 'POST':
        try:
            employee_name = request.form['employeeName'].strip()
            salary = float(request.form['salary']) if request.form['salary'] else None
            hire_date = request.form['hireDate']
            nic_no = request.form['nicNo'].strip() or None
            address = request.form['address'].strip() or None
            city_id = int(request.form['cityID'])
            religion = request.form['religion'].strip() or None
            vicinity_id = int(request.form['vicinityID']) if request.form.get('vicinityID') else None
            job_id = int(request.form['jobID'])

            # Basic validation
            if not employee_name or not hire_date or not city_id or not job_id:
                flash('Please fill out all required fields.', 'error')
                return redirect(url_for('add_employee'))

            cursor.execute(
                '''
                INSERT INTO Employees (
                    EmployeeName, Salary, HireDate, NICNo,
                    Address, CityID, Religion, VicinityID, JobID
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    employee_name, salary, hire_date, nic_no,
                    address, city_id, religion, vicinity_id, job_id
                )
            )
            conn.commit()
            flash('Employee added successfully!', 'success')
            return redirect(url_for('add_employee'))
        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Database error: {e}', 'error')
            return redirect(url_for('add_employee'))
        finally:
            conn.close()

    # Fetch dropdown data
    try:
        # Cities
        cursor.execute(
            """
            SELECT ParameterID, ParameterName
              FROM Parameter
             WHERE ParameterCategory = 'City'
            """
        )
        cities = cursor.fetchall()

        # Vicinities with type and city
        cursor.execute(
            """
            SELECT v.VicinityID,
                   v.VicinityName,
                   pt.ParameterName AS VicinityType,
                   pc.ParameterName AS CityName
              FROM Vicinity v
              JOIN Parameter pt ON v.VicinityTypeID = pt.ParameterID
              JOIN Parameter pc ON v.CityID = pc.ParameterID
            """
        )
        vicinities = cursor.fetchall()

        # Jobs
        cursor.execute(
            """
            SELECT j.JobID,
                   p.ParameterName AS JobTitle,
                   j.MinSalary,
                   j.MaxSalary
              FROM Job j
              JOIN Parameter p ON j.JobTitleID = p.ParameterID
            """
        )
        jobs = cursor.fetchall()
    except pyodbc.Error as e:
        flash(f'Database error fetching dropdown data: {e}', 'error')
        cities = vicinities = jobs = []
    finally:
        conn.close()

    return render_template(
        'add_employee.html',
        cities=cities,
        vicinities=vicinities,
        jobs=jobs
    )

#Parameter Management Route
@app.route('/parameter_management', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def parameter_management():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return redirect(url_for('dashboard'))
    
    cursor = conn.cursor()

    if request.method == 'POST':
        try:
            parameter_name = request.form['parameter_name'].strip()
            parameter_category = request.form['parameter_category'].strip()
            description = request.form['description'].strip()

            if not parameter_name or not parameter_category or not description:
                flash('Please fill out all fields.', 'error')
                return redirect(url_for('parameter_management'))

            query = """
                INSERT INTO Parameter (ParameterName, ParameterCategory, Description)
                VALUES (?, ?, ?)
            """
            cursor.execute(query, (parameter_name, parameter_category, description))
            conn.commit()
            flash(f'{parameter_category} "{parameter_name}" added successfully!', 'success')
            return redirect(url_for('parameter_management'))

        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Database error: {str(e)}', 'error')
            return redirect(url_for('parameter_management'))
        except ValueError as e:
            flash(f'Invalid input: {str(e)}', 'error')
            return redirect(url_for('parameter_management'))
        finally:
            conn.close()

    # Fetch all parameters for display
    """try:
        parameters = cursor.execute("SELECT ParameterName, ParameterCategory, Description FROM Parameter").fetchall()
    except pyodbc.Error as e:
        flash(f'Database error fetching parameters: {str(e)}', 'error')
        parameters = []"""
    
    conn.close()
    return render_template('parameter_management.html', parameters=parameters)



# Admin Dashboard Route
@app.route('/admin/dashboard')
@login_required
@role_required(['admin'])
def admin_dashboard():
    conn = get_db_connection()  # Use SQL Server connection
    cursor = conn.cursor()
    cursor.execute('SELECT id, username, email, role FROM users')
    users = cursor.fetchall()
    conn.close()
    return render_template('admin_dashboard.html', users=users)

# Assign Role Route
@app.route('/admin/assign_role/<int:user_id>', methods=['POST'])
@login_required
@role_required(['admin'])
def assign_role(user_id):
    new_role = request.form['role'].strip().lower()
    
    if new_role not in ['admin', 'sales', 'management', 'viewer']:
        flash('Invalid role selected.', 'error')
        return redirect(url_for('admin_dashboard'))
    
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute('UPDATE users SET role = ? WHERE id = ?', (new_role, user_id))
    conn.commit()
    conn.close()
    
    flash('User role updated successfully!', 'success')
    return redirect(url_for('admin_dashboard'))



def load_farms():
    """Return list of (id, name) for every Vicinity tagged as a Farm House."""
    conn = get_db_connection()
    cursor = conn.cursor()
    # 1) find the Farm House parameter
    cursor.execute("""
        SELECT ParameterID
          FROM Parameter
         WHERE ParameterCategory = 'Vicinity Type'
           AND ParameterName   = 'Farm House'
    """)
    row = cursor.fetchone()
    if not row:
        conn.close()
        return []
    farm_type_id = row[0]

    # 2) grab all vicinities of that type
    cursor.execute("""
        SELECT VicinityID, VicinityName
          FROM Vicinity
         WHERE VicinityTypeID = ?
    """, (farm_type_id,))
    farms = cursor.fetchall()
    conn.close()
    return farms
   

@app.route('/uom/add-ajax', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def add_uom_ajax():
    data = request.get_json() or {}
    name        = data.get('uom_name', '').strip()
    description = data.get('description', '').strip() or None

    if not name:
        return jsonify({ 'error': 'UOM Name is required.' }), 400

    conn = get_db_connection()
    cur  = conn.cursor()

    try:
        cur.execute("""
          INSERT INTO Parameter
            (ParameterName, ParameterCategory, Description)
          VALUES (?, 'Unit Of Measure', ?)
        """, (name, description))

        # Retrieve the newly inserted ID (SQL Server)
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({ 'error': str(e) }), 500
    finally:
        conn.close()

    return jsonify({
        'uom_id':   new_id,
        'uom_name': name
    }), 200

@app.route('/add_category', methods=['POST'])
@login_required
def add_category():
    """
    Insert a new 'Product Category' into Parameter.
    Expects JSON { categoryName, categoryDescription }.
    Returns JSON { newId, newName }.
    """
    data = request.get_json() or {}
    name = data.get('categoryName', '').strip()
    description = data.get('categoryDescription', '').strip()

    if not name:
        return jsonify(error="Category Name is required."), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        # 1) Do the INSERT
        cur.execute("""
            INSERT INTO Parameter (ParameterCategory, ParameterName, Description)
            VALUES (?, ?, ?)
        """, ('Product Category', name, description))
        conn.commit()

        # 2) Now fetch the new identity value
        cur.execute("SELECT SCOPE_IDENTITY()")
        row = cur.fetchone()
        new_id = row[0] if row else None

        return jsonify(newId=new_id, newName=name), 200

    except Exception as ex:
        conn.rollback()
        return jsonify(error=str(ex)), 500

    finally:
        conn.close()

@app.route('/add_product', methods=['GET', 'POST'])
@login_required
def add_product():

    # 1) Load list of farms for the “Assign to Farm” dropdown
    farms = load_farms()

    # 2) Load lookup values
    conn = get_db_connection()
    cursor = conn.cursor()

    # Cities
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    # Product Types
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Type'
    """)
    product_types = cursor.fetchall()

    # Product Categories
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Category'
    """)
    product_categories = cursor.fetchall()

    # Units of Measure
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Unit Of Measure'
    """)
    uom_list = cursor.fetchall()

    # Item Types
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Item Type'
    """)
    item_types = cursor.fetchall()

    # Egg Grades
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Egg Grade'
    """)
    egg_grades = cursor.fetchall()

    # ✅ Chart of Accounts (restricted list)
    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        WHERE AccountID IN (
            10002, 10014, 10011, 10017, 10016,
            10004, 10010, 10012, 80001, 10023
        )
        ORDER BY AccountName
    """)
    accounts = cursor.fetchall()

    conn.close()

    # 3) Handle form submission
    if request.method == 'POST':

        name = request.form['productName'].strip()
        desc = request.form.get('description', '').strip() or None

        # Product Type
        try:
            type_id = int(request.form['productTypeID'])
        except (ValueError, KeyError):
            type_id = None

        # Product Category
        try:
            category_id = int(request.form['productCategoryID'])
        except (ValueError, KeyError):
            category_id = None

        # Item Type
        try:
            item_type_id = int(request.form['itemTypeID'])
        except (ValueError, KeyError):
            item_type_id = None

        # Egg Grade
        egg_grade_raw = request.form.get('productGradeID', '')
        try:
            egg_grade_id = int(egg_grade_raw) if egg_grade_raw and egg_grade_raw != 'add-new' else None
        except ValueError:
            egg_grade_id = None

        # ✅ Account
        try:
            account_id = int(request.form['accountID'])
        except (ValueError, KeyError):
            account_id = None

        # 4) Validation
        errors = []

        if not name:
            errors.append("Product Name is required.")
        if type_id is None:
            errors.append("Product Type must be selected.")
        if category_id is None:
            errors.append("Product Category must be selected.")
        if item_type_id is None:
            errors.append("Item Type must be selected.")
        if account_id is None:
            errors.append("Account must be selected.")

        if errors:
            for err in errors:
                flash(err, 'error')
            return redirect(url_for('add_product'))

        # 5) Insert into database
        conn = get_db_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                INSERT INTO Products (
                    ProductName,
                    Description,
                    ProductTypeID,
                    ProductCategoryID,
                    ProductGradeID,
                    AccountID
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                name,
                desc,
                type_id,
                category_id,
                egg_grade_id,
                account_id
            ))

            conn.commit()
            flash('Product added successfully!', 'success')

        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Error adding product: {e}', 'error')

        finally:
            conn.close()

        return redirect(url_for('add_product'))

    # 6) Render template
    return render_template(
        'add_product.html',
        farms=farms,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        egg_grades=egg_grades,
        cities=cities,
        accounts=accounts
    )


@app.route('/add_product_ajax', methods=['POST'])
@login_required
def add_product_ajax():
    data = request.get_json() or {}
    try:
        name            = data['product_name'].strip()
        type_id         = int(data['product_type_id'])
        category_id     = int(data['product_category_id'])
        uom_id          = int(data['uom_id'])
        unit_price      = float(data.get('unit_price') or 0)
        selling_price   = float(data.get('selling_price') or 0)
        min_stock       = int(data.get('min_stock_level') or 0)
        initial_qty     = int(data.get('initial_quantity') or 0)
        item_type_id    = int(data['item_type_id'])
        farm_id         = int(data['farm_id']) if data.get('farm_id') else None
        description     = data.get('description','').strip() or ""
        # **NEW** egg grade ID
        egg_grade_id    = int(data.get('product_grade_id')) if data.get('product_grade_id') else None

    except (KeyError, ValueError):
        return jsonify(error="Missing or invalid data"), 400

    conn   = get_db_connection()
    cursor = conn.cursor()
    try:
        # 1) Insert into Products
        cursor.execute("""
            INSERT INTO Products (
            ProductName, Description, ProductTypeID, ProductCategoryID,
            UnitPrice, UnitOfMeasureID, SellingPrice, MinimumStockLevel,
            ProductGradeID, ProductItemTypeID
            )
            OUTPUT INSERTED.ProductID
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (
            name, description, type_id, category_id,
            unit_price, uom_id, selling_price, min_stock,
            egg_grade_id, item_type_id
        ))

        product_id = cursor.fetchone()[0]

        # 2) Insert into Inventory (TotalQty, RemainingQty, SoldQty)
        cursor.execute("""
            INSERT INTO Inventory (
              ItemDescription,
              ItemType,
              UnitOfMeasureID,
              ProductID,
              TotalQty,
              SoldQty,
              RemainingQty,
              UnitPrice,
              VicinityID,
              LastUpdate
            ) VALUES (?,?,?,?,?,?,?,?,?,GETDATE())
        """, (
            name,
            item_type_id,
            uom_id,
            product_id,
            initial_qty,
            0,               
            initial_qty,    
            unit_price,
            farm_id
        ))

        conn.commit()

    except Exception as e:
        conn.rollback()
        return jsonify(error=str(e)), 500

    finally:
        conn.close()

    return jsonify(
        product_id      = product_id,
        product_name    = name,
        description     = description,    
        unit_price      = unit_price      
    ), 200

@app.route('/edit_product/<int:product_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def edit_product(product_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch product by ID
    cursor.execute("""
        SELECT 
    ProductID, ProductName, Description, ProductTypeID, ProductCategoryID,
    UnitPrice, UnitOfMeasureID, SellingPrice, MinimumStockLevel,
    ProductGradeID, NULL AS FarmID, ProductItemTypeID,
    AccountID
FROM Products
WHERE ProductID = ?

    """, (product_id,))
    product = cursor.fetchone()

    if not product:
        flash("Product not found", "error")
        return redirect(url_for('products'))

    # Load dropdown values (same as add_product)
    farms = load_farms()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Type'")
    product_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Category'")
    product_categories = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Unit Of Measure'")
    uom_list = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Item Type'")
    item_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Egg Grade'")
    egg_grades = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()

    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        WHERE AccountID IN (
            10002, 10014, 10011, 10017, 10016,
            10004, 10010, 10012, 80001, 10023
        )
        ORDER BY AccountName
    """)
    accounts = cursor.fetchall()

    # Handle form submission
    if request.method == 'POST':
        # (same logic as add_product, but do an UPDATE instead of INSERT)
        name            = request.form['productName'].strip()
        desc            = request.form.get('description', '').strip() or None

        try: type_id = int(request.form['productTypeID'])
        except: type_id = None
        try: category_id = int(request.form['productCategoryID'])
        except: category_id = None
        try: unit_price = float(request.form.get('unitPrice', 0) or 0)
        except: unit_price = 0
        try: uom_id = int(request.form['unitOfMeasureID'])
        except: uom_id = None
        try: selling_price = float(request.form.get('sellingPrice', 0) or 0)
        except: selling_price = 0
        try: min_stock = int(request.form.get('minimumStockLevel', 0) or 0)
        except: min_stock = 0
        farm_raw = request.form.get('farm_id', '')
        try: farm_id = int(farm_raw) if farm_raw and farm_raw != 'add-new' else None
        except: farm_id = None
        try: item_type_id = int(request.form['itemTypeID'])
        except: item_type_id = None
        egg_grade_raw = request.form.get('productGradeID', '')
        try: egg_grade_id = int(egg_grade_raw) if egg_grade_raw and egg_grade_raw != 'add-new' else None
        except: egg_grade_id = None
        try:
            account_id = int(request.form['accountID'])
        except:
            account_id = None

        # Update product
        try:
            cursor.execute("""
                UPDATE Products
SET ProductName = ?, Description = ?, ProductTypeID = ?, ProductCategoryID = ?,
    UnitPrice = ?, UnitOfMeasureID = ?, SellingPrice = ?, MinimumStockLevel = ?,
    ProductGradeID = ?, ProductItemTypeID = ? , AccountID = ?
WHERE ProductID = ?

                        """, (
                name, desc, type_id, category_id, unit_price, uom_id,
                selling_price, min_stock, egg_grade_id, item_type_id, account_id, product_id
            ))
            conn.commit()
            flash('Product updated successfully!', 'success')
            return redirect(url_for('products'))
        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Error updating product: {e}', 'error')
        finally:
            conn.close()


    return render_template(
        'add_product.html',
        product=product,  
        farms=farms,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        egg_grades=egg_grades,
        cities=cities,
        accounts=accounts,
        is_edit=True  
    )

    
@app.route('/view_product/<int:product_id>')
@login_required
def view_product(product_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT 
            ProductID, ProductName, Description, ProductTypeID, ProductCategoryID,
            UnitPrice, UnitOfMeasureID, SellingPrice, MinimumStockLevel,
            ProductGradeID, NULL AS FarmID, ProductItemTypeID
        FROM Products
        WHERE ProductID = ?
    """, (product_id,))
    product = cursor.fetchone()

    if not product:
        flash("Product not found", "error")
        return redirect(url_for('products'))

    # Load dropdowns just like add/edit
    farms = load_farms()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Type'")
    product_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Category'")
    product_categories = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Unit Of Measure'")
    uom_list = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Item Type'")
    item_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Egg Grade'")
    egg_grades = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()

    conn.close()

    return render_template(
        'add_product.html',
        product=product,
        is_edit=True,
        is_view=True,  # <-- add this flag to control readonly
        farms=farms,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        egg_grades=egg_grades,
        cities=cities
    )





@app.route('/products/delete/<int:product_id>', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def delete_product(product_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Check if product exists before deleting
    cursor.execute('SELECT ProductID FROM Products WHERE ProductID = ?', (product_id,))
    product = cursor.fetchone()

    if not product:
        conn.close()
        flash('Product not found.', 'error')
        return redirect(url_for('products'))

    try:
        # Delete inventory entries linked to this product
        cursor.execute('DELETE FROM Inventory WHERE ProductID = ?', (product_id,))
        
        # Delete the product
        cursor.execute('DELETE FROM Products WHERE ProductID = ?', (product_id,))
        
        conn.commit()
        flash('Product and its inventory deleted successfully!', 'success')

    except pyodbc.Error as e:
        conn.rollback()
        flash(f'Error: {str(e)}', 'error')

    finally:
        conn.close()
        return redirect(url_for('products'))
    
    
@app.route('/products')
@login_required
@role_required(['admin', 'sales', 'management'])
def products():
    page = int(request.args.get('page', 1))
    per_page = 20

    selected_product_id = request.args.get('product_id', type=int)

    conn = get_db_connection()
    cursor = conn.cursor()

    # Build WHERE clause dynamically based on filter
    where_clauses = []
    params = []

    if selected_product_id:
        where_clauses.append("p.ProductID = ?")
        params.append(selected_product_id)

    where_clause = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""

    base_query = f"""
        SELECT 
            p.ProductID,
            p.ProductName,
            um.ParameterName AS UnitOfMeasurName,
            pt.ParameterName AS ProductTypeName,
            pc.ParameterName AS ProductCategoryName,
            p.UnitPrice,
            p.SellingPrice,
            p.MinimumStockLevel,
            p.Description
        FROM Products p
        LEFT JOIN Parameter pt ON p.ProductTypeID = pt.ParameterID
        LEFT JOIN Parameter pc ON p.ProductCategoryID = pc.ParameterID
        LEFT JOIN Parameter um ON p.UnitOfMeasureID = um.ParameterID
        {where_clause}
        ORDER BY p.ProductName
    """

    count_query = f"""
        SELECT COUNT(*)
        FROM Products p
        LEFT JOIN Parameter pt ON p.ProductTypeID = pt.ParameterID
        LEFT JOIN Parameter pc ON p.ProductCategoryID = pc.ParameterID
        LEFT JOIN Parameter um ON p.UnitOfMeasureID = um.ParameterID
        {where_clause}
    """

    # Paginate filtered results
    pagination = paginate_query(cursor, base_query, count_query, params=params, page=page, per_page=per_page)

    # Populate dropdown options (all products)
    cursor.execute("SELECT ProductID, ProductName FROM Products ORDER BY ProductName")
    product_filter_list = cursor.fetchall()

    conn.close()

    return render_template('products.html',
                           products=pagination["results"],
                           page=page,
                           total_pages=pagination["total_pages"],
                           total_records=pagination["total_records"],
                           start_index=pagination["start_index"],
                           end_index=pagination["end_index"],
                           product_filter_list=product_filter_list)




# Inventory Route (Admin and Management)
@app.route('/inventory')
@login_required
@role_required(['admin', 'management'])
def inventory():
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM Products')
        products = cursor.fetchall()
    except pyodbc.Error:
        products = []  # Fallback if Products table doesn’t exist
    conn.close()
    return render_template('inventory.html', products=products)

@app.route('/partners')
@login_required
@role_required(['admin', 'sales', 'management'])
def partner_list():
    page = int(request.args.get('page', 1))
    per_page = 20

    partner_type = request.args.get('partner_type')
    partner_name = request.args.get('partner_name')

    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch Partner Names for filter
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners ORDER BY PartnerName")
    partner_names = cursor.fetchall()

    # Base query setup
    conditions = []
    params = []

    if partner_type:
        conditions.append("p.PartnerTypeID = ?")
        params.append(partner_type)

    if partner_name:
        conditions.append("p.PartnerID = ?")
        params.append(partner_name)

    where_clause = ""
    if conditions:
        where_clause = "WHERE " + " AND ".join(conditions)

    base_query = f"""
        SELECT
          p.PartnerID,
          p.PartnerName,
          pt.ParameterName AS PartnerType,
          p.ContactNo,
          p.Email,
          p.CurrentBalance,
          st.ParameterName AS StatusName
        FROM Partners p
        LEFT JOIN Parameter pt ON p.PartnerTypeID = pt.ParameterID
        LEFT JOIN Parameter st ON p.StatusID = st.ParameterID
        {where_clause}
        ORDER BY p.PartnerName
    """

    count_query = f"""
        SELECT COUNT(*) FROM Partners p
        LEFT JOIN Parameter pt ON p.PartnerTypeID = pt.ParameterID
        LEFT JOIN Parameter st ON p.StatusID = st.ParameterID
        {where_clause}
    """

    pagination = paginate_query(cursor, base_query, count_query, params, page, per_page)

    conn.close()

    return render_template(
        'partner_list.html',
        partners=pagination['results'],
        page=page,
        total_pages=pagination['total_pages'],
        total_records=pagination['total_records'],
        start_index=pagination['start_index'],
        end_index=pagination['end_index'],
        partner_names=partner_names
    )




@app.route('/edit_partner/<int:partner_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def edit_partner(partner_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch parameter dropdowns
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Partner Type'")
    partner_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Status'")
    statuses = cursor.fetchall()

    # Fetch existing partner data
    cursor.execute("SELECT * FROM Partners WHERE PartnerID = ?", (partner_id,))
    partner = cursor.fetchone()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    if not partner:
        conn.close()
        flash("Partner not found.", "error")
        return redirect(url_for('partner_list'))

    if request.method == 'POST':
        name             = request.form.get('name', '').strip()
        partner_type_id  = int(request.form.get('partner_type_id', 0))
        status_id        = int(request.form.get('status_id', 0))
        phone            = request.form.get('phone', '').strip()
        address          = request.form.get('address', '').strip()
        shipping_address = request.form.get('shipping_address', '').strip()
        email            = request.form.get('email', '').strip()
        city             = request.form.get('city', '').strip()
        country          = request.form.get('country', '').strip()
        opening_balance  = Decimal(request.form.get('opening_balance', '0') or '0')


        try:
            cursor.execute("""
                UPDATE Partners SET
                    PartnerName = ?, PartnerTypeID = ?, ContactNo = ?, StatusID = ?,
                    [Address] = ?, ShippingAddress = ?, Email = ?, City = ?, Country = ?, OpeningBalance = ?
                WHERE PartnerID = ?
            """, (
                name, partner_type_id, phone, status_id,
                address, shipping_address, email, city, country,
                float(opening_balance), partner_id
            ))
            conn.commit()
            flash("Partner updated successfully!", "success")
            return redirect(url_for('partner_list'))
        except pyodbc.Error as e:
            conn.rollback()
            flash(f"Error updating partner: {e}", "error")
        finally:
            conn.close()
    else:
        conn.close()

    return render_template(
        'add_partner.html',
        partner_types=partner_types,
        statuses=statuses,
        partner=partner,
        cities=cities,
        is_view=False,
        decimal_fields=['opening_balance']
        
    )



@app.route('/add_partner', methods=['GET', 'POST'])
@login_required
def add_partner():
    # 1) Fetch parameter lists for Partner Type and Status
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT ParameterID, ParameterName
            FROM Parameter
            WHERE ParameterID IN (12, 14, 15, 16)
            ORDER BY 
                CASE 
                    WHEN ParameterName = 'Others' THEN 1
                    ELSE 0
                END,
                ParameterName
        """)
        partner_types = cursor.fetchall()

        cursor.execute("""
            SELECT ParameterID, ParameterName
            FROM Parameter
            WHERE ParameterCategory = 'City'
            ORDER BY ParameterName
        """)
        cities = cursor.fetchall()


        cursor.execute("""
            SELECT ParameterID, ParameterName
              FROM Parameter
             WHERE ParameterCategory = 'Status'
             ORDER BY ParameterName
        """)
        statuses = cursor.fetchall()
    except pyodbc.Error:
        partner_types = statuses = []
    finally:
        conn.close()

    # 2) Handle form submission
    if request.method == 'POST':
        name             = request.form['name'].strip()
        partner_type_id  = int(request.form['partner_type_id'])
        status_id        = int(request.form['status_id'])
        phone            = request.form['phone'].strip()
        address          = request.form['address'].strip()
        shipping_address = request.form['shipping_address'].strip()
        email            = request.form['email'].strip()
        city             = request.form['city'].strip()
        country          = request.form['country'].strip()
        opening_balance  = Decimal(request.form.get('opening_balance', '0') or '0')
        current_balance  = opening_balance

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute('''
                INSERT INTO Partners (
                    PartnerName,
                    PartnerTypeID,
                    ContactNo,
                    StatusID,
                    [Address],
                    ShippingAddress,
                    Email,
                    City,
                    Country,
                    OpeningBalance,
                    CurrentBalance
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                name,
                partner_type_id,
                phone,
                status_id,
                address,
                shipping_address,
                email,
                city,
                country,
                float(opening_balance),
                float(current_balance)
            ))
            conn.commit()
            flash(f"Partner '{name}' added successfully!", 'success')
        except pyodbc.Error as e:
            conn.rollback()
            flash(f"Error adding partner: {e}", 'error')
        finally:
            conn.close()

        return redirect(url_for('add_partner'))

    # 3) Render form (GET)
    return render_template(
        'add_partner.html',
        partner_types = partner_types,
        statuses = statuses,
        is_view=False,
        cities=cities,
        decimal_fields=['opening_balance']
    )

@app.route('/view_partner/<int:partner_id>')
@login_required
@role_required(['admin', 'sales', 'management'])
def view_partner(partner_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get dropdowns
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Partner Type'")
    partner_types = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Status'")
    statuses = cursor.fetchall()

    # Get partner data
    cursor.execute("SELECT * FROM Partners WHERE PartnerID = ?", (partner_id,))
    partner = cursor.fetchone()

    if not partner:
        conn.close()
        flash("Partner not found.", "error")
        return redirect(url_for('partner_list'))

    conn.close()

    return render_template(
        'add_partner.html',
        partner=partner,
        partner_types=partner_types,
        statuses=statuses,
        is_view=True,
        cities=cities,
        decimal_fields=['opening_balance']
    )


@app.route('/add_partner_ajax', methods=['POST'])
@login_required
def add_partner_ajax():
    data = request.get_json(force=True) or {}

    try:
        name            = data['partner_name'].strip()
        partner_type_id = int(data['partner_type_id'])
        status_id       = int(data['status_id'])  # Include status ID
        opening_balance = Decimal(data.get('opening_balance', '0') or '0')
        current_balance = opening_balance

        if not name:
            raise ValueError("Partner name is required.")
    except (KeyError, ValueError, TypeError) as e:
        return jsonify(error=f"Missing or invalid data: {e}"), 400

    # Optional fields
    phone    = data.get('phone', '').strip() or None
    address  = data.get('billing_address', '').strip() or None
    shipping = data.get('shipping_address', '').strip() or None
    email    = data.get('email', '').strip() or None
    city = data.get('city')
    city = int(city) if city else None

    country  = data.get('country', '').strip() or None

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO Partners (
                PartnerName,
                PartnerTypeID,
                ContactNo,
                StatusID,
                [Address],
                ShippingAddress,
                Email,
                City,
                Country,
                OpeningBalance,
                CurrentBalance
            )
            OUTPUT INSERTED.PartnerID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            name,
            partner_type_id,
            phone,
            status_id,
            address,
            shipping,
            email,
            city,
            country,
            float(opening_balance),
            float(current_balance)
        ))

        new_id = cursor.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify(error=str(e)), 500
    finally:
        conn.close()

        # Fetch the city name using the ParameterID
    city_name = None
    if city:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT ParameterName FROM Parameter WHERE ParameterID = ?", (city,))
        row = cursor.fetchone()
        city_name = row[0] if row else None
        conn.close()

    # Get Status Name
    cursor = get_db_connection().cursor()
    cursor.execute("SELECT ParameterName FROM Parameter WHERE ParameterID = ?", (status_id,))
    row = cursor.fetchone()
    status_name = row[0] if row else None
    cursor.connection.close()

    return jsonify(
        partner_id       = new_id,
        partner_name     = name,
        city_id          = city or "",
        city_name        = city_name or "",
        phone            = phone or "",
        shipping_address = shipping or "",
        status_id        = status_id, 
        old_code = None,          # New partners have no old code yet
        status_name = status_name or ""
    ), 200


@app.route('/add_tax_ajax', methods=['POST'])
@login_required
def add_tax_ajax():
    data = request.get_json(force=True) or {}

    try:
        tax_rate = float(data['tax_rate'])
        tax_date = data.get('tax_date') or None
        tax_type_id = int(data['tax_type_id'])
        tax_description = data['tax_description'].strip()

        if not tax_description:
            raise ValueError("Tax description is required.")
    except (KeyError, ValueError, TypeError) as e:
        return jsonify(error=f"Missing or invalid data: {e}"), 400

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO Taxes (TaxRate, EffectiveDate, TaxTypeID, TaxDescription)
            OUTPUT INSERTED.TaxID
            VALUES (?, ?, ?, ?)
        """, (tax_rate, tax_date, tax_type_id, tax_description))

        new_tax_id = cursor.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify(error=str(e)), 500
    finally:
        conn.close()

    return jsonify(
        tax_id=new_tax_id,
        tax_rate=tax_rate,
        tax_description=tax_description
    ), 200


@app.route('/add_project', methods=['GET', 'POST'])
@login_required
def add_project():
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT ParameterID, ParameterName
              FROM Parameter
             WHERE ParameterCategory = 'Status'
             ORDER BY ParameterName
        """)
        statuses = cursor.fetchall()
    except pyodbc.Error:
        statuses = []
    finally:
        conn.close()

    if request.method == 'POST':
        name             = request.form['name'].strip()
        status_id        = int(request.form['status_id'])
        phone            = request.form['phone'].strip()
        address          = request.form['address'].strip()
        shipping_address = request.form['shipping_address'].strip()
        email            = request.form['email'].strip()
        city             = request.form['city'].strip()
        country          = request.form['country'].strip()
        opening_balance  = Decimal(request.form.get('opening_balance', '0') or '0')
        current_balance  = opening_balance

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute('''
                INSERT INTO Partners (
                    PartnerName,
                    PartnerTypeID,
                    ContactNo,
                    StatusID,
                    [Address],
                    ShippingAddress,
                    Email,
                    City,
                    Country,
                    OpeningBalance,
                    CurrentBalance
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                name,
                13,  # Fixed PartnerTypeID for Projects
                phone,
                status_id,
                address,
                shipping_address,
                email,
                city,
                country,
                float(opening_balance),
                float(current_balance)
            ))
            conn.commit()
            flash(f"Project '{name}' added successfully!", 'success')
        except pyodbc.Error as e:
            conn.rollback()
            flash(f"Error adding project: {e}", 'error')
        finally:
            conn.close()

        return redirect(url_for('add_project'))

    return render_template(
        'add_project.html',
        statuses=statuses
    )




@app.route('/farms')
@login_required
def farms():
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1) Find the ParameterID for the 'Farm House' VicinityType
    cursor.execute("""
        SELECT ParameterID
          FROM Parameter
         WHERE ParameterCategory = 'Vicinity Type'
           AND ParameterName   = 'Farm House'
    """)
    row = cursor.fetchone()
    if not row:
        flash('"Farm House" Vicinity Type not configured.', 'error')
        conn.close()
        return render_template('farms.html', farms=[])

    farm_type_id = row[0]

    # 2) Pull all Vicinity rows of that type, joining on Parameter to get city name
    cursor.execute("""
        SELECT 
            v.VicinityID        AS FarmID,
            v.VicinityName      AS FarmName,
            p.ParameterName     AS Location,
            v.ContactPersonName AS Manager,
            v.ContactNumber     AS Contact
        FROM Vicinity v
        LEFT JOIN Parameter p 
          ON v.CityID = p.ParameterID
        WHERE v.VicinityTypeID = ?
        ORDER BY v.VicinityName
    """, (farm_type_id,))
    farms = cursor.fetchall()

    conn.close()
    return render_template('farms.html', farms=farms)




@app.route('/farms/add', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_farm():
    # Fetch City dropdown
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM   Parameter
        WHERE  ParameterCategory = 'City'
        ORDER  BY ParameterName
    """)
    cities = cursor.fetchall()

    # Get Farm House VicinityTypeID
    cursor.execute("""
        SELECT ParameterID
        FROM   Parameter
        WHERE  ParameterCategory = 'Vicinity Type'
          AND  ParameterName = 'Farm House'
    """)
    row = cursor.fetchone()
    if not row:
        conn.close()
        flash('"Farm House" VicinityType not found. Please add it under Parameter Management.', 'error')
        return redirect(url_for('farms'))

    farm_type_id = row[0]
    conn.close()

    if request.method == 'POST':
        name    = request.form['FarmName'].strip()
        city_id = int(request.form['cityID'])
        manager = request.form.get('ManagerName', '').strip() or None
        contact = request.form.get('ContactNumber', '').strip() or None

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            cursor.execute("""
                INSERT INTO Vicinity
                (VicinityName, VicinityTypeID, CityID, ContactPersonName, ContactNumber)
                VALUES (?, ?, ?, ?, ?)
            """, (name, farm_type_id, city_id, manager, contact))
            conn.commit()
            flash('Farm added successfully!', 'success')
        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Error adding farm: {e}', 'error')
        finally:
            conn.close()

        # Refetch cities for re-render after POST
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("""
            SELECT ParameterID, ParameterName
            FROM   Parameter
            WHERE  ParameterCategory = 'City'
            ORDER  BY ParameterName
        """)
        cities = cursor.fetchall()
        conn.close()

        return render_template(
            'add_farm.html',
            cities=cities,
            farm_type_id=farm_type_id
        )

    # Final fallback return for GET
    return render_template(
        'add_farm.html',
        cities=cities,
        farm_type_id=farm_type_id
    )


@app.route('/farms/view/<int:farm_id>')
@login_required
def view_farm(farm_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get the farm details
    cursor.execute("""
        SELECT VicinityID, VicinityName, CityID, ContactPersonName, ContactNumber
        FROM Vicinity
        WHERE VicinityID = ?
    """, (farm_id,))
    farm = cursor.fetchone()

    if not farm:
        flash('Farm not found.', 'error')
        return redirect(url_for('farms'))

    # Get city dropdown
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    conn.close()

    # Convert farm row to dict if needed
    farm_dict = {
        'VicinityID': farm[0],
        'VicinityName': farm[1],
        'CityID': farm[2],
        'ContactPersonName': farm[3],
        'ContactNumber': farm[4]
    }

    return render_template(
        'add_farm.html',
        farm=farm_dict,
        cities=cities,
        view_mode=True
    )

@app.route('/farms/edit/<int:farm_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def edit_farm(farm_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Get Farm House VicinityTypeID
    cursor.execute("""
        SELECT ParameterID
        FROM   Parameter
        WHERE  ParameterCategory = 'Vicinity Type'
          AND  ParameterName = 'Farm House'
    """)
    row = cursor.fetchone()
    if not row:
        conn.close()
        flash('"Farm House" VicinityType not found.', 'error')
        return redirect(url_for('farms'))

    farm_type_id = row[0]

    # Get city list
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM   Parameter
        WHERE  ParameterCategory = 'City'
        ORDER  BY ParameterName
    """)
    cities = cursor.fetchall()

    if request.method == 'POST':
        # Update farm logic
        name    = request.form['FarmName'].strip()
        city_id = int(request.form['cityID'])
        manager = request.form.get('ManagerName', '').strip() or None
        contact = request.form.get('ContactNumber', '').strip() or None

        try:
            cursor.execute("""
                UPDATE Vicinity
                SET VicinityName = ?, CityID = ?, ContactPersonName = ?, ContactNumber = ?
                WHERE VicinityID = ? AND VicinityTypeID = ?
            """, (name, city_id, manager, contact, farm_id, farm_type_id))
            conn.commit()
            flash('Farm updated successfully!', 'success')
        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Error updating farm: {e}', 'error')
        finally:
            conn.close()

        return redirect(url_for('farms'))

    # GET: fetch farm data
    cursor.execute("""
        SELECT VicinityID, VicinityName, CityID, ContactPersonName, ContactNumber
        FROM Vicinity
        WHERE VicinityID = ? AND VicinityTypeID = ?
    """, (farm_id, farm_type_id))
    farm = cursor.fetchone()
    conn.close()

    if not farm:
        flash('Farm not found.', 'error')
        return redirect(url_for('farms'))

    farm_dict = {
        'VicinityID': farm[0],
        'VicinityName': farm[1],
        'CityID': farm[2],
        'ContactPersonName': farm[3],
        'ContactNumber': farm[4]
    }

    return render_template(
        'add_farm.html',
        farm=farm_dict,
        cities=cities,
        is_edit_mode=True
    )



@app.route('/farms/add-ajax', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def add_farm_ajax():
    data = request.get_json() or {}
    name    = data.get('farm_name', '').strip()
    city_id = data.get('city_id')
    manager = data.get('manager_name', '').strip() or None
    contact = data.get('contact_number', '').strip() or None

    # validation
    if not name or not city_id:
        return jsonify({ 'error': 'Name and City are required.' }), 400

    conn = get_db_connection()
    cur  = conn.cursor()

    # lookup "Farm House" ParameterID again
    cur.execute("""
      SELECT ParameterID
      FROM   Parameter
      WHERE  ParameterCategory = 'Vicinity Type'
        AND  ParameterName   = 'Farm House'
    """)
    row = cur.fetchone()
    if not row:
        conn.close()
        return jsonify({ 'error': '"Farm House" type is missing' }), 500

    farm_type_id = row[0]

    try:
        cur.execute("""
          INSERT INTO Vicinity
            (VicinityName, VicinityTypeID, CityID, ContactPersonName, ContactNumber)
          VALUES (?, ?, ?, ?, ?)
        """, (name, farm_type_id, city_id, manager, contact))

        # Retrieve new ID (SQL Server)
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()

    except Exception as e:
        conn.rollback()
        return jsonify({ 'error': str(e) }), 500

    finally:
        conn.close()

    return jsonify({
        'farm_id':   new_id,
        'farm_name': name
    }), 200
    


@app.route('/vicinities/add', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_vicinity():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch Vicinity Types
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM   Parameter
        WHERE  ParameterCategory = 'Vicinity Type'
        ORDER  BY ParameterName
    """)
    vicinity_types = cursor.fetchall()

    # Fetch Cities
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM   Parameter
        WHERE  ParameterCategory = 'City'
        ORDER  BY ParameterName
    """)
    cities = cursor.fetchall()

    if request.method == 'POST':
        name       = request.form['VicinityName'].strip()
        type_id    = int(request.form['VicinityTypeID'])
        city_id    = int(request.form['CityID'])
        contact    = request.form.get('ContactNumber', '').strip() or None
        person     = request.form.get('ContactPersonName', '').strip() or None

        try:
            cursor.execute("""
                INSERT INTO Vicinity
                (VicinityName, VicinityTypeID, CityID, ContactNumber, ContactPersonName)
                VALUES (?, ?, ?, ?, ?)
            """, (name, type_id, city_id, contact, person))
            conn.commit()
            flash('Vicinity added successfully!', 'success')
        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Error adding vicinity: {e}', 'error')

        # Refetch dropdown data before re-rendering
        cursor.execute("""
            SELECT ParameterID, ParameterName
            FROM   Parameter
            WHERE  ParameterCategory = 'Vicinity Type'
            ORDER  BY ParameterName
        """)
        vicinity_types = cursor.fetchall()

        cursor.execute("""
            SELECT ParameterID, ParameterName
            FROM   Parameter
            WHERE  ParameterCategory = 'City'
            ORDER  BY ParameterName
        """)
        cities = cursor.fetchall()

        conn.close()
        return render_template('add_vicinity.html',
                               vicinity_types=vicinity_types,
                               cities=cities)

    conn.close()
    return render_template('add_vicinity.html',
                           vicinity_types=vicinity_types,
                           cities=cities)

    


@app.route('/flock-types/add-ajax', methods=['POST'])
@login_required
@role_required(['admin','management'])
def add_flock_type_ajax():
    data = request.get_json() or {}
    name = data.get('name', '').strip()
    desc = data.get('description', '').strip() or None

    if not name:
        return jsonify({ 'error': 'Name is required.' }), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO Parameter
                (ParameterName, ParameterCategory, Description)
            VALUES (?, 'Flock Type', ?)
        """, (name, desc))
        # get new ParameterID back (SQL Server):
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({ 'error': str(e) }), 500
    finally:
        conn.close()

    return jsonify({ 'id': new_id, 'name': name }), 200
    
# Helper Function: Database Connection

def get_db_connection():
    conn = pyodbc.connect(DATABASE_CONNECTION_STRING)
    # Set row factory equivalent for pyodbc (fetch as dictionary)
    cursor = conn.cursor()
    cursor.fast_executemany = True
    return conn


# Helper Function: Insert Sales Transaction
def insert_sale(partner_id, farm_id, invoice_no, invoice_date, mode_of_payment, total_amount, paid_amount):
    balance_amount = total_amount - paid_amount
    is_paid = 1 if balance_amount <= 0 else 0  

    conn = get_db_connection()
    cursor = conn.cursor()
    
    try:
        cursor.execute('''
            INSERT INTO Sales (PartnerID, FarmID, SaleDate, InvoiceNo, InvoiceDate, Status, ModeOfPayment, PaidAmount, BalanceAmount, IsPaid)
            VALUES (?, ?, GETDATE(), ?, ?, 'Approved', ?, ?, ?, ?)
        ''', (partner_id, farm_id, invoice_no, invoice_date, mode_of_payment, paid_amount, balance_amount, is_paid))
        sale_id = cursor.execute('SELECT SCOPE_IDENTITY()').fetchone()[0]  # Get last inserted ID in SQL Server
        conn.commit()
    except pyodbc.Error as e:
        conn.rollback()
        raise e
    finally:
        conn.close()
    
    return sale_id, balance_amount  # Return Sale ID and Balance Amount

# Helper Function: Insert Ledger Entry

def insert_ledger_entry(date, description, account_id, debit_amount, credit_amount, 
                        farm_id, partner_id, mode_of_payment):
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute('''
            INSERT INTO Ledger (
                [Date], 
                [Description], 
                AccountID, 
                DebitAmount, 
                CreditAmount, 
                PartnerID,
                ModeOfPayment
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        ''', (
            date, 
            description, 
            account_id, 
            debit_amount, 
            credit_amount, 
            farm_id, 
            partner_id,
            mode_of_payment
        ))
        conn.commit()
    except pyodbc.Error as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

# Helper function to get an account ID from ChartOfAccounts by its account name.
def get_account_id(account_name, default_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName = ?", (account_name,))
        result = cursor.fetchone()
        if result:
            return result[0]
        else:
            print(f"Warning: Account '{account_name}' not found in ChartOfAccounts. Using default ID {default_id} if provided.")
            return default_id
    except pyodbc.Error as e:
        print(f"Database error while fetching AccountID for '{account_name}': {str(e)}")
        return default_id
    finally:
        conn.close()


@app.route('/taxes/add', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_tax():
    conn = get_db_connection()
    cursor = conn.cursor()

    # 1) load all tax‐type parameters
    cursor.execute("""
        SELECT ParameterID, ParameterName
          FROM Parameter
         WHERE ParameterCategory = 'Taxes'
    """)
    tax_types = cursor.fetchall()
    
    if request.method == 'POST':
        try:
            tax_type_id = int(request.form['taxTypeID'])
            tax_date    = request.form['taxDate']
            desc        = request.form.get('description', '').strip() or None
            rate        = float(request.form.get('taxRate', 0) or 0)

            cursor.execute("""
                INSERT INTO Taxes
                   (TaxTypeID, TaxDate, [Description], TaxRate)
                VALUES (?, ?, ?, ?)
            """, (tax_type_id, tax_date, desc, rate))
            conn.commit()
            flash('New tax added!', 'success')
            return redirect(url_for('add_tax'))

        except Exception as e:
            conn.rollback()
            flash(f'Error adding tax: {e}', 'error')
        finally:
            conn.close()

    conn.close()
    return render_template('add_tax.html', tax_types=tax_types)

@app.route('/taxes/list')
@login_required
@role_required(['admin', 'management'])
def tax_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT T.TaxID, P.ParameterName, T.TaxDate, T.Description, T.TaxRate
          FROM Taxes T
          LEFT JOIN Parameter P ON T.TaxTypeID = P.ParameterID
         ORDER BY T.TaxID DESC
    """)
    taxes = cursor.fetchall()
    conn.close()

    return render_template('tax_list.html', taxes=taxes)



@app.route('/add_account_ajax', methods=['POST'])
@login_required
def add_account_ajax():
    conn = get_db_connection()
    cur  = conn.cursor()

    try:
        data = request.get_json()
        name         = (data.get("account_name") or "").strip()
        acct_type_id = (data.get("account_group") or "").strip()
        description  = (data.get("account_description") or "").strip()
        parent_id    = data.get("parent_account") or None

        if not name or not acct_type_id:
            return jsonify({"error": "Account Name & Group are required"}), 400

        # Lookup the ParameterName (e.g. "Asset") by ID
        cur.execute("""
            SELECT ParameterName
            FROM   Parameter
            WHERE  ParameterID = ?
              AND  ParameterCategory = 'Account Type'
        """, (acct_type_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "Invalid Account Group"}), 400

        acct_type_name = row[0]

        # Generate the next AccountID (same helper you use in create_account)
        new_id = generate_account_no(acct_type_name)
        if new_id is None:
            return jsonify({"error": f"Could not generate account number for {acct_type_name}"}), 500

        # Insert new account
        cur.execute("SET IDENTITY_INSERT ChartOfAccounts ON")
        cur.execute("""
            INSERT INTO ChartOfAccounts
                   (AccountID, AccountName, AccountTypeID, [Description], ParentAccountID)
            VALUES (?, ?, ?, ?, ?)
        """, (new_id, name, int(acct_type_id), description, parent_id))
        cur.execute("SET IDENTITY_INSERT ChartOfAccounts OFF")
        conn.commit()

        return jsonify({
            "success": True,
            "account_id": new_id,
            "account_name": name
        })

    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        conn.close()


@app.route('/add_salesman_ajax', methods=['POST'])
@login_required
def add_salesman_ajax():
    conn = get_db_connection()
    if not conn:
        return jsonify({"error": "Database connection failed"}), 500

    cursor = conn.cursor()
    try:
        data = request.get_json()

        employee_name = data.get('name', '').strip()
        salary        = float(data.get('salary')) if data.get('salary') else None
        hire_date     = data.get('hire_date')
        nic_no        = data.get('nic', '').strip() or None
        address       = data.get('address', '').strip() or None
        city_id       = int(data.get('city')) if data.get('city') else None
        religion      = data.get('religion', '').strip() or None
        vicinity_id   = int(data.get('vicinity')) if data.get('vicinity') else None
        job_id        = 1  # always 1 for salesman

        # Basic validation
        if not employee_name or not hire_date or not city_id:
            return jsonify({"error": "Missing required fields"}), 400

        cursor.execute(
            '''
            INSERT INTO Employees (
                EmployeeName, Salary, HireDate, NICNo,
                Address, CityID, Religion, VicinityID, JobID
            ) OUTPUT INSERTED.EmployeeID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''',
            (
                employee_name, salary, hire_date, nic_no,
                address, city_id, religion, vicinity_id, job_id
            )
        )

        new_id = cursor.fetchone()[0]
        conn.commit()

        return jsonify({
            "salesman_id": new_id,
            "salesman_name": employee_name
        }), 201

    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500
    finally:
        conn.close()

def safe_int(value):
    if value is None:
        return None
    if str(value).strip().lower() in ('', 'none', 'null', 'undefined'):
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None



from uuid import uuid4
import os
from flask import current_app
try:
    from werkzeug.utils import secure_filename
except Exception:
    # werkzeug is standard in Flask; this is just a defensive fallback
    def secure_filename(name): return name



from datetime import datetime

def parse_date(date_str):
    if not date_str:
        return None

    date_str = date_str.strip()

    # Try common formats
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue

    # If nothing matched
    raise ValueError(f"Invalid date format: {date_str}")


@app.route('/check_dcno', methods=['POST'])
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


@app.route('/add_sale', methods=['GET', 'POST'])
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
    cursor.execute("SELECT TaxID, [Description] AS TaxDescription, TaxRate FROM Taxes")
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

                # CALCULATE AMOUNT
                line_amount = float(q or 0) * float(r or 0)

                # 🔥 IMPORTANT FIX HERE
                line_account = int(acc) if acc else 10009

                detail_lines.append((line_account, line_amount))

                # ✅ Inventory check & update ONLY if hatchery selected
                if hatchery_id:
                    cursor.execute("""
                        SELECT RemainingQty
                        FROM Inventory
                        WHERE HatcheryID=? AND ProductID=?
                    """, (hatchery_id, int(pid)))

                    inv = cursor.fetchone()
                    if not inv or inv[0] < line_qty:
                        name = next(
                            p['ProductDisplayName']
                            for p in products
                            if p['ProductID'] == int(pid)
                        )
                        flash(f"Insufficient stock for {name}", 'error')
                        conn.rollback()
                        return redirect(url_for('add_sale'))

                    cursor.execute("""
                        UPDATE Inventory
                        SET SoldQty      = ISNULL(SoldQty,0) + ?,
                            RemainingQty = ISNULL(TotalQty,0) - (ISNULL(SoldQty,0) + ?)
                        WHERE HatcheryID=? AND ProductID=?
                    """, (line_qty, line_qty, hatchery_id, int(pid)))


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

            cursor.execute("""
                INSERT INTO Ledger (
                    ReferenceID, [Date], Description, VoucherNo,
                    ModeOfPayment, AccountID,
                    DebitAmount, CreditAmount,
                    PartnerID, EmployeeID, LedgerDate, VoucherDate
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                sale_id, ledger_date, f"Sales Revenue {invoice_no}", invoice_no,
                mop_id, sales_rev_acct, 0.0, float(total_invoice),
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
            flash(f"Sale {invoice_no} generated successfully!", "sale_success")
            return redirect(url_for('add_sale'))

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


@app.route('/edit_sale/<int:sale_id>', methods=['GET', 'POST'])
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
                                SET SoldQty = SoldQty - ?
                                WHERE HatcheryID=? AND ProductID=?
                            """, (old_qty, old_hid, pid))

                        if new_hid:
                            cursor.execute("""
                                UPDATE Inventory
                                SET SoldQty = SoldQty + ?
                                WHERE HatcheryID=? AND ProductID=?
                            """, (new_qty, new_hid, pid))

                    elif new_hid:
                        cursor.execute("""
                            UPDATE Inventory
                            SET SoldQty = SoldQty + ?
                            WHERE HatcheryID=? AND ProductID=?
                        """, (diff_qty, new_hid, pid))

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
                            SET SoldQty = SoldQty + ?
                            WHERE HatcheryID=? AND ProductID=?
                        """, (new_qty, new_hid, pid))

            # ─── DELETE REMOVED ROWS ───
            for old_id, old in old_details.items():
                if old_id not in used_ids:
                    if old.HatcheryID:
                        cursor.execute("""
                            UPDATE Inventory
                            SET SoldQty = SoldQty - ?
                            WHERE HatcheryID=? AND ProductID=?
                        """, (old.Quantity, old.HatcheryID, old.ProductID))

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

            for i in range(row_count):
                if not pids[i]:
                    continue

                amt = float(qtys[i] or 0) * float(rates[i] or 0)
                total += amt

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
                    amt, 0,
                    partner_id, employee_id,
                    ledger_date, voucher_date
                ))

            # SALES CREDIT
            cursor.execute("""
                INSERT INTO Ledger
                (ReferenceID, Date, Description, VoucherNo,
                 ModeOfPayment, AccountID,
                 DebitAmount, CreditAmount,
                 PartnerID, EmployeeID, LedgerDate, VoucherDate)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """, (
                sale_id, ledger_date, f"Sale {invoice_no}", invoice_no,
                29, sales_rev_acct,
                0, float(total_invoice),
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

    cursor.execute("SELECT TaxID, [Description] AS TaxDescription, TaxRate FROM Taxes")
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


from flask import Response, send_file, abort
import io
import mimetypes

@app.route('/attachment/<int:attachment_id>/inline')
@login_required
def attachment_inline(attachment_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT AttachmentID, ImageBytes, FilePath, MimeType, FileName
            FROM Attachment
            WHERE AttachmentID = ?
        """, (attachment_id,))
        row = cursor.fetchone()
        if not row:
            abort(404)

        AttachmentID, ImageBytes, FilePath, MimeType, FileName = row

        # Guess mimetype if missing
        mt = MimeType
        if not mt and FileName:
            guessed, _ = mimetypes.guess_type(FileName)
            mt = guessed or 'application/octet-stream'
        if not mt:
            mt = 'application/octet-stream'

        # Serve bytes
        if ImageBytes is not None:
            resp = Response(ImageBytes, mimetype=mt)
            resp.headers["Content-Disposition"] = f'inline; filename="{FileName or "file"}"'
            return resp

        # Serve from disk path
        if FilePath:
            return send_file(
                FilePath,
                mimetype=mt,
                as_attachment=False,
                download_name=(FileName or "file"),
                conditional=True
            )

        abort(404)

    finally:
        conn.close()


@app.route('/attachment/<int:attachment_id>/download')
@login_required
def attachment_download(attachment_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT ImageBytes, FilePath, MimeType, FileName
            FROM Attachment
            WHERE AttachmentID = ?
        """, (attachment_id,))
        row = cursor.fetchone()
        if not row:
            abort(404)

        ImageBytes, FilePath, MimeType, FileName = row

        mt = MimeType
        if not mt and FileName:
            guessed, _ = mimetypes.guess_type(FileName)
            mt = guessed or 'application/octet-stream'
        if not mt:
            mt = 'application/octet-stream'

        if ImageBytes is not None:
            return send_file(
                io.BytesIO(ImageBytes),
                mimetype=mt,
                as_attachment=True,
                download_name=(FileName or "file")
            )

        if FilePath:
            return send_file(
                FilePath,
                mimetype=mt,
                as_attachment=True,
                download_name=(FileName or "file"),
                conditional=True
            )

        abort(404)

    finally:
        conn.close()





from flask import render_template, redirect, url_for, flash, request
from decimal import Decimal
import mimetypes

@app.route('/view_sale/<int:sale_id>', methods=['GET'])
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


@app.route('/add_sale/api/add_farm', methods=['POST'])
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


from decimal import Decimal
from datetime import date


@app.route('/purchase-bill-list')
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
    query = """
        SELECT 
    p.PayableID,
    p.VoucherNo,
    p.VoucherDate,
    pr.PartnerName,
    p.DebitAmount,
    pm.ParameterName AS Status
FROM Payable p
LEFT JOIN Partners  pr ON pr.PartnerID = p.PartnerID
LEFT JOIN Parameter pm ON pm.ParameterID = p.StatusID
WHERE 1=1


    """
    params = []

    # -------- FILTER: SUPPLIER --------
    if supplier_id:
        query += " AND p.PartnerID = ?"
        params.append(supplier_id)

    # -------- FILTER: DATE FROM --------
    if dateFrom:
        query += " AND p.VoucherDate >= ?"
        params.append(dateFrom)

    # -------- FILTER: DATE TO --------
    if dateTo:
        query += " AND p.VoucherDate <= ?"
        params.append(dateTo)

    # -------- COUNT TOTAL RECORDS --------
    count_query = "SELECT COUNT(*) FROM (" + query + ") AS X"
    cur.execute(count_query, params)
    total_records = cur.fetchone()[0]

    # -------- PAGINATION --------
    page_size = 10
    offset = (page - 1) * page_size
    total_pages = math.ceil(total_records / page_size)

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



@app.route('/receipt_purchase/<int:payable_id>')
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
                b.BankAccountNo
            FROM Payable p
            LEFT JOIN Partners pa ON p.PartnerID = pa.PartnerID
            LEFT JOIN Vicinity v ON p.VicinityID = v.VicinityID
            LEFT JOIN Ledger l ON l.ReferenceID = p.PayableID
            LEFT JOIN Parameter mop ON mop.ParameterID = l.ModeOfPayment
            LEFT JOIN BankTransaction bt ON bt.ReferenceID = p.VoucherNo
            LEFT JOIN Banks b ON b.BankID = bt.BankID
            WHERE p.VoucherNo = ?
            GROUP BY p.PartnerID, pa.PartnerName, p.Description, 
                     p.DebitAmount, p.VicinityID, v.VicinityName,
                     mop.ParameterName, bt.BankID, b.BankName, b.BankAccountNo
        """, (voucher_no,))

        rows = []
        for r in cur.fetchall():
            rows.append({
                "supplier_id": r.PartnerID,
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


@app.route('/receipt', methods=['GET', 'POST'])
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
            voucher_no = request.form.get("voucherNo", "").strip()
            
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
                    bank_name, bank_partner_id = get_bank_info(bank_id)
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

            # ✅ Save attachments ONCE (voucher-level) linked to first receivable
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
                    flash(f"Receipt saved. Attachments saved: {len(receipt_files)}", "success")
                except Exception as e:
                    # Decide: keep receipt but warn
                    flash(f"Receipt saved, but attachment save failed: {e}", "warning")
            else:
                flash("Receipt saved successfully.", "success")

            conn.commit()
            return redirect(url_for("receipt"))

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
                rows=rows,
                voucher_no=request.form.get("voucherNo", "").strip(),
                voucher_date=request.form.get("voucherDate"),
                cheque_date=None,
                payment_mode=None,
                deposit_bank_id=None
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
        deposit_bank_id=None
    )

@app.route('/receipt/edit/<int:receivable_id>', methods=['GET', 'POST'])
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
                        INSERT INTO BankTransaction
                        (BankID,CRAmount,TransactionDate,ReferenceID)
                        VALUES (?,?,?,?)
                    """, (r["bank_id"], amt, vdate, rec_id))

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

    cursor.execute("""
        SELECT PartnerID, Description, CreditAmount, VicinityID
        FROM Receivable
        WHERE VoucherNo = ?
        ORDER BY ReceivableID
    """, (voucher_no,))
    rows_raw = cursor.fetchall()

    rows = []
    for r in rows_raw:
        rows.append({
            "customer_id": r[0],
            "description": r[1],
            "amount": float(r[2]),
            "vicinity_id": r[3],
            "payment_mode": "cash",  # UI only (not updating ledger now)
            "bank_id": None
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


@app.route('/receipt/view/<int:rid>')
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



@app.route('/api/pending_sales/<int:customer_id>')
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




# Helper function to get AccountID (assuming it's defined elsewhere)
def get_account_id(account_name, default_id=None):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("SELECT AccountID FROM ChartOfAccounts WHERE AccountName = ?", (account_name,))
        result = cursor.fetchone()
        return result[0] if result else default_id
    except pyodbc.Error as e:
        print(f"Database error while fetching AccountID for '{account_name}': {str(e)}")
        return default_id
    finally:
        conn.close()


#  VIEW-SALE  (read-only page)
#  – handles missing TotalInvoiceAmount
#  – includes Chart-of-Accounts list so |tojson| works
#  – falls back to the previous page (or 'home') on any error
from flask import (
    render_template, redirect, url_for, flash, request
)
# other imports: session, get_db_connection, load_farms, login_required …



@app.route('/record_payment', methods=['POST'])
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

# Receive Payment Route
@app.route('/receive_payment', methods=['POST'])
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



@app.route('/sales_invoices')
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
            CONVERT(varchar(10), s.DeliveryChallanDate, 105) AS InvoiceDate,
            s.DeliveryChallanNo,            -- ✅ NEW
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
            s.BalanceAmount,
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

        # ─── Customers dropdown ───────────────────────────────────────
        cursor.execute("""
            SELECT PartnerID, PartnerName
            FROM Partners
            ORDER BY PartnerName
        """)
        customers = cursor.fetchall()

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

        # Map "Not Approved" → "Hold" (UI only)
        statuses = []
        for s in raw_statuses:
            statuses.append({
                "ParameterID": s.ParameterID,
                "ParameterName": "Hold" if s.ParameterName == "Not Approved" else s.ParameterName
            })

    except pyodbc.Error as e:
        flash(f"Database error: {e}", "error")
        invoices = []
        total_pages = 1
        page = 1
        total_records = 0
        customers = []
        statuses = []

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

@app.route('/check_rrno', methods=['POST'])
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



from datetime import datetime, date

# ─── HELPER FUNCTIONS ──────────────────────────────
def parse_dd_mm_yyyy(val):
    """Parse date string DD/MM/YYYY into date object; fallback to today"""
    if not val:
        return date.today()
    if isinstance(val, date):
        return val
    try:
        return datetime.strptime(val, "%d/%m/%Y").date()
    except Exception:
        # fallback to try YYYY-MM-DD format if needed
        try:
            return datetime.strptime(str(val)[:10], "%Y-%m-%d").date()
        except Exception:
            return date.today()


def format_dd_mm_yyyy(d):
    """Format date object as DD/MM/YYYY string for template"""
    if not d:
        return ""
    if isinstance(d, str):
        try:
            d = datetime.strptime(d[:10], "%Y-%m-%d").date()
        except Exception:
            return ""
    return d.strftime("%d/%m/%Y")



@app.route('/add_purchase', methods=['GET', 'POST'])
@login_required
@fiscal_year_required(["invoiceDate"], redirect_endpoint="add_purchase")
def add_purchase():
    conn   = get_db_connection()
    cursor = conn.cursor()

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
            today = date.today()

            invoice_date_raw = request.form.get('invoiceDate')
            invoice_date = parse_dd_mm_yyyy(invoice_date_raw)

            partner_id   = int(request.form['PartnerID'])
            vicinity_id  = request.form.get('vicinity_id') or None
            invoice_no   = (request.form.get('invoiceNo') or None)
            rr_no        = request.form.get('RR-No') or None
            notes        = request.form.get('notes') or None

            total_amt    = Decimal(request.form.get('totalInvoiceAmount') or '0')
            tax_amt      = Decimal(request.form.get('taxAmount') or '0')

            # Purchase Status (Hold / Post)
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

            # ─── Insert Purchase header (robust ID retrieval) ─────────────────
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
                None,               # BankID = NULL (credit)
                today,
                invoice_date,
                invoice_no,
                rr_no,
                purchase_status_id,
                credit_mode_id,     # credit
                None,               # ChequeNo NULL
                total_amt,          # BalanceAmount = full total (credit)
                total_amt,          # TotalAmount
                notes,
                tax_amt
            ))
            purchase_id_row = cursor.fetchone()
            if not purchase_id_row or purchase_id_row[0] is None:
                raise RuntimeError("Failed to retrieve PurchaseID after insert.")
            purchase_id = int(purchase_id_row[0])

            # ─── Attachments (MULTI) into dbo.Attachment + update Purchase.AttachID ──
            # HTML must be: <input type="file" name="attachments" multiple>
            files = request.files.getlist('attachments')
            if files:
                # This will insert multiple rows in Attachment and update Purchase.AttachID with the first one (if column exists)
                save_attachments_for(
                    cursor=cursor,
                    ref_type='P',
                    ref_id=purchase_id,
                    request_files=files,
                    doc_date=invoice_date,
                    ref_code=invoice_no or f"P{purchase_id}",
                    attach_column_name='AttachID'
                )

            # ─── Line‐item details ───────────────────────────────────────────
            product_ids  = request.form.getlist('ProductID[]')
            
            qtys         = request.form.getlist('Quantity[]')
            prices       = request.form.getlist('UnitPrice[]')
            discounts_li = request.form.getlist('Discount[]')

            for prod_id, q, pr, d in zip(product_ids, qtys, prices, discounts_li):

                qty = Decimal(q or '0')

                unit_price = Decimal(pr or '0')
                disc_pct   = Decimal(d or '0')

                line_total = qty * unit_price * (Decimal('1') - disc_pct / Decimal('100'))

                cursor.execute("SELECT ProductName FROM Products WHERE ProductID = ?", (prod_id,))
                prod_name = cursor.fetchone()[0]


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
                    float(disc_pct)
                ))





                # Ledger: DR fixed account 80001, CR Accounts Payable
                debit_account = 80001  # Fixed debit account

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


            conn.commit()
            flash("Purchase recorded successfully!", "success")
            return redirect(url_for('add_purchase'))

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
            generated_invoice_no=invoice_no or "PR-???????",
            status_list=status_list
        )

    # ─── GET ──────────────────────────────────────────────────
    else:
        cursor.execute("""
            SELECT TOP 1 InvoiceNo
            FROM Purchase
            WHERE InvoiceNo LIKE 'PR-%'
            ORDER BY PurchaseID DESC
        """)
        row = cursor.fetchone()

        invoice_date_str = format_dd_mm_yyyy(None)  # default for new purchase
        if row and row[0] and str(row[0]).startswith("PR-"):
            try:
                last_number = int(str(row[0])[3:])
                new_invoice_no = f"PR-{last_number + 1:07d}"
            except:
                new_invoice_no = "PR-1000001"
        else:
            new_invoice_no = "PR-1000001"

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
            generated_invoice_no=new_invoice_no,
            status_list=status_list
        )



@app.route('/edit_purchase/<int:purchase_id>', methods=['GET', 'POST'])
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

                invoice_date = parse_dd_mm_yyyy(request.form.get('invoiceDate'))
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
                    disc_pct = Decimal(d or '0')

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
                            float(qty), float(unit_price), float(disc_pct),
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
                            float(unit_price), float(disc_pct)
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

                    line_total = qty * price * (Decimal('1') - disc / Decimal('100'))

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




@app.route('/view_purchase/<int:purchase_id>')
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

from decimal import Decimal
from datetime import date



@app.route('/receipt_purchase', methods=['GET', 'POST'])
@login_required
@fiscal_year_required(["voucherDate"], redirect_endpoint="receipt_purchase")
def receipt_purchase():
    conn = get_db_connection()
    cursor = conn.cursor()

    # ---------- Helper: generate next voucher no ----------
    def generate_next_voucher_no(prefix='PAY-', start=1000001):
        cursor.execute("""
            SELECT TOP 1 VoucherNo
            FROM Payable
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
                    "supplier_id":  r.get("supplier_id"),
                    "description":  r.get("description", ""),
                    "amount":       float(r.get("amount") or 0),
                    "vicinity_id":  r.get("vicinity_id"),
                    "payment_mode": r.get("payment_mode", "cash"),
                    "bank_id":      r.get("bank_id"),
                })

        return render_template(
            "receipt_purchase.html",
            suppliers=suppliers,
            banks=banks,
            vicinities=vicinities,
            rows=rows_for_tpl,
            voucher_no=v_no,
            voucher_date=voucher_date_obj.strftime("%d/%m/%Y") if voucher_date_obj else ""
        )

    # ======================================================
    #                      POST — SAVE
    # ======================================================
    if request.method == 'POST':
        try:
            conn.autocommit = False

            voucher_no   = (request.form.get('voucherNo') or "").strip()
            voucher_date_raw = request.form.get('voucherDate', '').strip()
            if not voucher_date_raw:
                conn.rollback()
                return render_form_with_data("Voucher Date is required.", rows=None, voucher_date_obj=None)

            # Convert DD/MM/YYYY → datetime.date
            try:
                day, month, year = map(int, voucher_date_raw.split("/"))
                voucher_date_obj = date(year, month, day)
            except Exception:
                conn.rollback()
                return render_form_with_data("Invalid Voucher Date format.", rows=None, voucher_date_obj=None)


            # ✅ ADD THIS LINE
            payable_status_id = int(request.form.get("payable_status", pending_id))

            # ✅ IMPORTANT: read file list from request (requires form enctype multipart/form-data)
            uploaded_files = request.files.getlist('attachments')  # name="attachments"

            if not voucher_no:
                conn.rollback()
                return render_form_with_data("Voucher No is required.", rows=None)

            


            supplier_ids = request.form.getlist('supplier_id[]')
            descriptions = request.form.getlist('description[]')
            row_vics_raw = request.form.getlist('vicinity_id[]')
            pmodes_raw   = request.form.getlist('payment_mode[]')
            bank_ids_raw = request.form.getlist('bank_id[]')
            amounts_raw  = request.form.getlist('amount[]')

            rows = []

            for i, (sup, desc, row_vic, pm_raw, bank_str, amt) in enumerate(
                zip_longest(
                    supplier_ids,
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

                try:
                    amt_dec = Decimal(amt)
                except:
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
                WHERE ParameterCategory='Mode of Payment'
            """)
            mop_map = {name: pid for (pid, name) in cursor.fetchall()}

            # ---------- Validate bank balances ----------
            bank_totals = {}
            for r in rows:
                if r["payment_mode"] == "bank" and r["bank_id"]:
                    bank_totals[r["bank_id"]] = bank_totals.get(r["bank_id"], Decimal("0")) + r["amount"]

            for bank_id, total_amt in bank_totals.items():
                cursor.execute("""
                    SELECT CurrentBalance, BankName, BankAccountNo
                    FROM Banks
                    WHERE BankID=?
                """, (bank_id,))
                b_row = cursor.fetchone()
                if not b_row:
                    conn.rollback()
                    return render_form_with_data("Selected bank not found.", rows=rows)

                current_bal = Decimal(str(b_row[0] or 0))
                bank_name   = b_row[1]
                bank_acctno = b_row[2]

                if total_amt > current_bal:
                    msg = (f"Insufficient balance in {bank_name} - {bank_acctno}. "
                           f"Required {total_amt:.2f}, available {current_bal:.2f}.")
                    conn.rollback()
                    return render_form_with_data(msg, rows=rows)

            # =====================================================
            #           PROCESS EACH ROW
            # =====================================================
            first_payable_id = None  # ✅ we will attach files to the voucher (first Payable row)

            for row in rows:
                supplier_id = row["supplier_id"]
                desc        = row["description"] or "Payment"
                amt_dec     = row["amount"]
                amt         = float(amt_dec)
                vic_id      = row["vicinity_id"]
                pmode       = row["payment_mode"]
                bank_id     = row["bank_id"]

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
                    (PartnerID, ReferenceID, VoucherDate, Description,
                    VoucherNo, AccountID, DebitAmount, EmployeeID, VicinityID, StatusID)
                    OUTPUT INSERTED.PayableID
                    VALUES (?,?,?,?,?,?,?,?,?,?)
                """, (
                    supplier_id, None, voucher_date_obj, desc,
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
                    ORDER BY InvoiceDate ASC
                """, (supplier_id,))
                open_bills = [(pid, Decimal(str(bal))) for pid, bal in cursor.fetchall()]
                remaining = amt_dec



                for pid, bal in open_bills:
                    if remaining <= 0:
                        break

                    pay_amt_dec = min(remaining, bal)
                    pay_amt = float(pay_amt_dec)

                    new_bal = bal - pay_amt_dec
                    status = paid_id if new_bal == 0 else pending_id

                    cursor.execute("""
                        UPDATE Purchase
                        SET BalanceAmount=?, PurchaseStatusID=?
                        WHERE PurchaseID=?
                    """, (float(new_bal), status, pid))

                    cursor.execute("""
                        INSERT INTO Ledger (
                            LedgerDate, ReferenceID, [Date], Description,
                            VoucherNo, VoucherDate, ModeOfPayment,
                            AccountID, DebitAmount, CreditAmount,
                            PartnerID, EmployeeID
                        )
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        date.today(), pid, date.today(), desc,
                        voucher_no, voucher_date_obj, mode_id,
                        payable_acct, pay_amt, 0.00,
                        supplier_id, session["user_id"]
                    ))

                    

                    remaining -= pay_amt_dec

                # -----------------------------------------
                # HANDLE OVERPAYMENT / ADVANCE
                # -----------------------------------------
                if remaining > 0 and open_bills:


                    advance_amt = float(remaining)

                    advance_acct = 10026   # Advance to Supplier account

                    # 1️⃣ Debit Advance Account
                    cursor.execute("""
                        INSERT INTO Ledger (
                            LedgerDate, ReferenceID, [Date], Description,
                            VoucherNo, VoucherDate, ModeOfPayment,
                            AccountID, DebitAmount, CreditAmount,
                            PartnerID, EmployeeID
                        )
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        date.today(), payable_id, date.today(), desc + " (Advance)",
                        voucher_no, voucher_date_obj, mode_id,
                        advance_acct, advance_amt, 0.00,
                        supplier_id, session["user_id"]
                    ))

                # -----------------------------------------
                # SINGLE CASH / BANK CREDIT (FULL AMOUNT)
                # -----------------------------------------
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
                    voucher_no, voucher_date_obj, mode_id,
                    credit_acct, 0.00, amt,   # FULL PAYMENT AMOUNT
                    supplier_id, session["user_id"]
                ))



                # 🔁 NO PURCHASE BILLS → still post Ledger
                if not open_bills:
                    debit_acct = 10008   # ❗ your required account

                    # Debit entry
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
                        voucher_no, voucher_date_obj, mode_id,
                        debit_acct, amt, 0.00,
                        supplier_id, session["user_id"]
                    ))

                    # Credit entry (same as existing logic)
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
                        voucher_no, voucher_date_obj, mode_id,
                        credit_acct, 0.00, amt,
                        supplier_id, session["user_id"]
                    ))


                # 5️⃣ BANK TRANSACTION (if Bank mode)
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
                    bank_name   = bank_row[1]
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
                        voucher_no
                    ))

            # ✅ SAVE ATTACHMENTS (ONCE per voucher)
            # ref_type must exist in your helper mapping, e.g. 'Y' -> Payable
            if first_payable_id:
                save_attachments_for(
                    cursor=cursor,
                    ref_type='Y',                       # ✅ Payable voucher
                    ref_id=first_payable_id,            # attach to first Payable row for this voucher
                    request_files=uploaded_files,       # request.files.getlist('attachments')
                    doc_date=voucher_date_obj,
                    ref_code=voucher_no,
                    attach_column_name='AttachID'
                )

            conn.commit()
            conn.close()
            flash("Payment recorded successfully!", "success")
            return redirect(url_for('receipt_purchase'))

        except Exception as e:
            conn.rollback()
            flash(f"Error: {e}", "error")

            # rebuild rows from POST for re-render
            supplier_ids = request.form.getlist('supplier_id[]')
            descriptions = request.form.getlist('description[]')
            row_vics_raw = request.form.getlist('vicinity_id[]')
            pmodes_raw   = request.form.getlist('payment_mode[]')
            bank_ids_raw = request.form.getlist('bank_id[]')
            amounts_raw  = request.form.getlist('amount[]')

            rows = []
            for sup, desc, row_vic, pm_raw, bank_str, amt in zip(
                supplier_ids, descriptions, row_vics_raw, pmodes_raw, bank_ids_raw, amounts_raw
            ):
                if not (sup or "").strip():
                    continue
                pmode = (pm_raw or "cash").strip().lower()
                if pmode not in ("cash", "bank"):
                    pmode = "cash"
                rows.append({
                    "supplier_id":  sup,
                    "description":  desc,
                    "amount":       amt,
                    "vicinity_id":  (row_vic or "").strip() or None,
                    "payment_mode": pmode,
                    "bank_id":      (bank_str or "").strip() or None
                })

            return render_form_with_data(rows=rows, voucher_date_obj=voucher_date_obj)


        finally:
            try:
                conn.close()
            except:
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
        voucher_date=None
    )

    
from datetime import datetime, date

@app.route('/receipt_purchase/edit/<voucher_no>', methods=['GET', 'POST'])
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


    # ---------------- POST → FULL REBUILD ----------------
    if request.method == 'POST':
        try:
            conn.autocommit = False

            voucher_date_raw = request.form.get("voucherDate", "").strip()
            if not voucher_date_raw:
                flash("Voucher Date is required.", "error")
                return redirect(request.url)

            try:
                day, month, year = map(int, voucher_date_raw.split("/"))
                voucher_date_obj = date(year, month, day)
            except Exception:
                flash("Invalid Voucher Date format.", "error")
                return redirect(request.url)

            payable_status_id = int(request.form.get("payable_status"))

            # ================================
            # 🔁 STEP 1: REVERSE OLD EFFECTS
            # ================================

            # Reverse Purchase balances (FIXED)
            cursor.execute("""
                SELECT ReferenceID, SUM(DebitAmount)
                FROM Ledger
                WHERE VoucherNo=? 
                AND DebitAmount > 0
                AND ReferenceID IS NOT NULL
                AND AccountID = ?
                GROUP BY ReferenceID
            """, (voucher_no, payable_acct))

            for purchase_id, amt in cursor.fetchall():
                cursor.execute("""
                    UPDATE Purchase
                    SET BalanceAmount = BalanceAmount + ?
                    WHERE PurchaseID=?
                """, (amt, purchase_id))

            # Reverse Bank balances
            cursor.execute("""
                SELECT BankID, DRAmount
                FROM BankTransaction
                WHERE ReferenceID=?
            """, (voucher_no,))
            for bank_id, amt in cursor.fetchall():
                cursor.execute("""
                    UPDATE Banks
                    SET CurrentBalance = CurrentBalance + ?
                    WHERE BankID=?
                """, (amt, bank_id))

            # Delete old Ledger + BankTransaction
            cursor.execute("DELETE FROM Ledger WHERE VoucherNo=?", (voucher_no,))
            cursor.execute("DELETE FROM BankTransaction WHERE ReferenceID=?", (voucher_no,))

            # ================================
            # 🔁 STEP 2: UPDATE PAYABLE
            # ================================
            payable_ids = request.form.getlist("payable_id[]")
            supplier_ids = request.form.getlist("supplier_id[]")
            descriptions = request.form.getlist("description[]")
            vic_ids = request.form.getlist("vicinity_id[]")
            amounts = request.form.getlist("amount[]")
            pmodes = request.form.getlist("payment_mode[]")
            bank_ids = request.form.getlist("bank_id[]")

            rows = []

            for pid, sup, desc, vic, amt, pmode, bank_id in zip(
                payable_ids, supplier_ids, descriptions, vic_ids, amounts, pmodes, bank_ids
            ):
                if not pid:
                    continue

                amt_dec = Decimal(amt)

                cursor.execute("""
                    UPDATE Payable
                    SET PartnerID=?,
                        VoucherDate=?,
                        Description=?,
                        DebitAmount=?,
                        VicinityID=?,
                        StatusID=?
                    WHERE PayableID=? AND VoucherNo=?
                """, (
                    int(sup),
                    voucher_date_obj,
                    (desc or "Payment").strip(),
                    float(amt),
                    int(vic) if vic else None,
                    payable_status_id,
                    int(pid),
                    voucher_no
                ))

                rows.append({
                    "payable_id": int(pid),
                    "supplier_id": int(sup),
                    "amount": amt_dec,
                    "description": (desc or "Payment").strip(),
                    "payment_mode": (pmode or "cash").lower(),
                    "bank_id": int(bank_id) if bank_id else None
                })

            # ================================
            # 🔁 STEP 3: LOOKUPS
            # ================================
            cursor.execute("""
                SELECT ParameterID, LOWER(ParameterName)
                FROM Parameter
                WHERE ParameterCategory='Mode of Payment'
            """)
            mop_map = {name: pid for (pid, name) in cursor.fetchall()}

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

           
            # ================================
            # 🔁 STEP 4: REBUILD (LIKE ADD)
            # ================================
            for row in rows:
                payable_id = row["payable_id"]
                supplier_id = row["supplier_id"]
                amt_dec = row["amount"]
                amt = float(amt_dec)
                desc = row["description"]
                pmode = row["payment_mode"]
                bank_id = row["bank_id"]

                mode_id = mop_map.get(pmode)

                # FIFO
                cursor.execute("""
                    SELECT PurchaseID, BalanceAmount
                    FROM Purchase
                    WHERE PartnerID=? AND BalanceAmount>0
                    ORDER BY InvoiceDate
                """, (supplier_id,))
                open_bills = [(pid, Decimal(str(b))) for pid, b in cursor.fetchall()]

                remaining = amt_dec

                for pid, bal in open_bills:
                    if remaining <= 0:
                        break

                    pay_amt = min(remaining, bal)
                    new_bal = bal - pay_amt

                    cursor.execute("""
                        UPDATE Purchase
                        SET BalanceAmount=?, PurchaseStatusID=?
                        WHERE PurchaseID=?
                    """, (float(new_bal), paid_id if new_bal == 0 else pending_id, pid))

                    cursor.execute("""
                        INSERT INTO Ledger (
                            LedgerDate, ReferenceID, [Date], Description,
                            VoucherNo, VoucherDate, ModeOfPayment,
                            AccountID, DebitAmount, CreditAmount,
                            PartnerID, EmployeeID
                        )
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        date.today(), pid, date.today(), desc,
                        voucher_no, voucher_date_obj, mode_id,
                        payable_acct, float(pay_amt), 0.00,
                        supplier_id, session["user_id"]
                    ))

                    remaining -= pay_amt

                # CREDIT ENTRY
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
                    voucher_no, voucher_date_obj, mode_id,
                    credit_acct, 0.00, amt,
                    supplier_id, session["user_id"]
                ))

                # BANK
                if pmode == "bank" and bank_id:
                    cursor.execute("SELECT CurrentBalance FROM Banks WHERE BankID=?", (bank_id,))
                    opening_bal = Decimal(str(cursor.fetchone()[0]))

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
                        f"Supplier payment {voucher_no}",
                        float(new_bal),
                        amt,
                        0.0,
                        None, None, None,
                        supplier_id,
                        voucher_date_obj,
                        float(opening_bal),
                        voucher_no
                    ))

            conn.commit()
            flash("Payment updated successfully!", "success")
            return redirect(url_for("purchase_bill_list"))

        except Exception as e:
            conn.rollback()
            flash(f"Update failed: {e}", "error")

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
            StatusID
        FROM Payable
        WHERE VoucherNo=?
        ORDER BY PayableID
    """, (voucher_no,))

    rows = cursor.fetchall()
    if not rows:
        conn.close()
        flash("Voucher not found.", "error")
        return redirect(url_for("purchase_bill_list"))

    # Convert DB date to DD/MM/YYYY string for the form
    voucher_date_str = rows[0][5].strftime("%d/%m/%Y")  # always DD/MM/YYYY

    payable_status_id = rows[0][6]

    rows_for_tpl = []
    for r in rows:
        rows_for_tpl.append({
            "payable_id": r[0],
            "supplier_id": r[1],
            "description": r[2],
            "amount": float(r[3]),
            "vicinity_id": r[4],
            "payment_mode": "cash",  # display only
            "bank_id": None
        })

    conn.close()

    return render_template(
        "receipt_purchase.html",
        suppliers=suppliers,
        banks=banks,
        vicinities=vicinities,
        rows=rows_for_tpl,
        voucher_no=voucher_no,
        voucher_date=voucher_date_str,          # ✅ pre-filled form date
        payable_status_id=payable_status_id,
        view_mode=False,
        edit_mode=True
    )


@app.route('/receipt_purchase/due/<int:partner_id>')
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


@app.route('/receipt_purchase/validate_voucher')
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




@app.route('/add_expense', methods=['GET', 'POST'])
@login_required
@fiscal_year_required("expenseDate", redirect_endpoint="add_expense")
def add_expense():
    conn   = get_db_connection()
    cursor = conn.cursor()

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
        FROM   Partners p
        JOIN   Parameter par ON p.PartnerTypeID = par.ParameterID
        WHERE  par.ParameterCategory = 'Partner Type'
          AND  par.ParameterName     = 'Supplier'
    """)
    suppliers = cursor.fetchall()

    cursor.execute("""
        SELECT coa.AccountID, coa.AccountName
        FROM   ChartOfAccounts coa
        JOIN   Parameter par ON coa.AccountTypeID = par.ParameterID
        WHERE  par.ParameterCategory = 'Account Type'
          AND  par.ParameterName     = 'Expense'
          AND  coa.ParentAccountID IS NOT NULL
        ORDER BY coa.AccountName
    """)
    accounts = cursor.fetchall()

    cursor.execute("SELECT InventoryID, ItemDescription FROM Inventory")
    inventory = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM   Parameter
        WHERE  ParameterCategory = 'Mode of Payment'
        ORDER BY ParameterName
    """)
    payment_modes = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID AS id, ParameterName AS name
        FROM   Parameter
        WHERE  ParameterCategory = 'Account Type'
        ORDER  BY ParameterName
    """)
    account_groups = cursor.fetchall()

    cursor.execute("""
        SELECT ca.AccountID AS id, ca.AccountName AS name
        FROM   ChartOfAccounts ca
        JOIN   Parameter pt ON pt.ParameterID = ca.AccountTypeID
        WHERE  pt.ParameterCategory = 'Account Type'
        ORDER  BY ca.AccountName
    """)
    parent_accounts = cursor.fetchall()

    cursor.execute("SELECT PartnerID, PartnerName FROM Partners ORDER BY PartnerName")
    partners = [tuple(row) for row in cursor.fetchall()]

    cursor.execute("SELECT EmployeeID, EmployeeName FROM Employees ORDER BY EmployeeName")
    employees = [tuple(row) for row in cursor.fetchall()]

    def get_payment_account_id(mop_name: str):
        if not mop_name:
            return None
        mop = mop_name.strip().lower()
        if mop == "cash":
            return 10005
        elif mop in ("bank", "online"):
            return 10006
        return None

    if request.method == 'POST':
        try:
            from datetime import datetime, date
            today = date.today()

            raw_exp_date = request.form.get('expenseDate')
            if raw_exp_date:
                try:
                    expense_date = datetime.strptime(raw_exp_date, "%Y-%m-%d").date()
                except ValueError:
                    expense_date = today
            else:
                expense_date = today

            partner_id  = request.form.get('PartnerID') or None
            vicinity_id = request.form.get('farm_id') or None

            mode_name = request.form.get('modeOfPayment')
            if not mode_name:
                raise ValueError("Mode of Payment is required.")

            cheque_no     = request.form.get('chequeNo') or None
            bank_name_txt = request.form.get('bankName') or None
            notes         = request.form.get('notes') or None

            tax_amount   = float(request.form.get('taxAmount') or 0)
            total_amount = float(request.form.get('grandTotal') or 0)

            paid_amount = float(request.form.get('paidAmount') or 0)
            balance     = float(request.form.get('balanceAmount') or 0)

            status_id = request.form.get('expense_status') or 9101
            status_id = int(status_id)

            

            if mode_name in ('Cash', 'Bank', 'Online'):
                paid_amount, balance = total_amount, 0
            elif mode_name == 'Credit':
                paid_amount, balance = 0, total_amount

            cursor.execute("""
                SELECT ParameterID
                FROM   Parameter
                WHERE  ParameterCategory = 'Mode of Payment'
                  AND  ParameterName     = ?
            """, (mode_name,))
            mop_row = cursor.fetchone()
            if not mop_row:
                raise ValueError(f"Mode of Payment not found in Parameter: {mode_name}")
            mop_id = mop_row[0]

            bank_id = None
            if bank_name_txt:
                cursor.execute("SELECT TOP 1 BankID FROM Banks WHERE BankName = ?", (bank_name_txt,))
                b_row = cursor.fetchone()
                if not b_row:
                    raise ValueError(f"Bank not found: {bank_name_txt}")
                bank_id = b_row[0]

            # Insert Expense
            cursor.execute("""
                SET NOCOUNT ON;
                INSERT INTO Expense
                    (PartnerID, VicinityID, BankID,
                    [Date], ExpenseDate,
                    ModeOfPaymentID, ChequeNo,
                    BalanceAmount, TotalAmount,
                    Notes, TaxAmount,
                    StatusID)

                VALUES (?,?,?,?,?,?,?,?,?,?,?,?);

                SELECT CAST(SCOPE_IDENTITY() AS BIGINT) AS ExpenseID;
            """, (
                partner_id, vicinity_id, bank_id,
                today, expense_date,
                mop_id, cheque_no,
                balance, total_amount,
                notes, tax_amount, status_id
            ))
            expense_id = int(cursor.fetchone()[0])

            # ✅ Attachments (your input name is attachments)
            files = request.files.getlist('attachments')

            if files:
                new_attach_ids = save_attachments_for(
                    cursor=cursor,
                    ref_type='E',
                    ref_id=expense_id,
                    request_files=files,
                    doc_date=expense_date,
                    ref_code=f"E{expense_id}",
                    attach_column_name='AttachID'
                )

            # Detail rows
            items_desc   = request.form.getlist('ItemDescriptions[]')
            items_acc_id = request.form.getlist('DetailAccountID[]')
            items_party  = request.form.getlist('PartyOrEmployee[]')
            items_amt    = request.form.getlist('Amount[]')     # per-item amount
            items_qty    = request.form.getlist('Quantity[]')   # quantity

            row_count = len(items_desc)

            for i in range(row_count):
                desc         = items_desc[i]
                acc_id       = items_acc_id[i] if i < len(items_acc_id) else None
                party_value  = items_party[i] if i < len(items_party) else None
                amount_raw   = items_amt[i] if i < len(items_amt) else 0
                qty_raw      = items_qty[i] if i < len(items_qty) else None

                # per-item amount
                amount = float(amount_raw or 0)

                # ✅ qty default = 1 if not provided / invalid / 0 / negative
                try:
                    qty = int(qty_raw) if qty_raw not in (None, "", "null") else 1
                except Exception:
                    qty = 1
                if qty <= 0:
                    qty = 1

                # ✅ ledger line total
                line_total = round(qty * amount, 2)

                emp_id = None
                line_partner_id = None
                if party_value:
                    if party_value.startswith("partner_"):
                        line_partner_id = int(party_value.split("_")[1])
                    elif party_value.startswith("employee_"):
                        emp_id = int(party_value.split("_")[1])

                # ✅ ExpenseDetail stores PER-ITEM amount (you'll rename column later)
                cursor.execute("""
                    INSERT INTO ExpenseDetail
                        (ExpenseID, AccountID, ItemDescription, DebitAmount, EmployeeID, Quantity)
                    VALUES (?,?,?,?,?,?)
                """, (
                    expense_id,
                    int(acc_id) if acc_id else None,
                    (desc or "").strip() or None,
                    amount,     # ✅ per-item amount
                    emp_id,
                    qty
                ))

                if line_partner_id:
                    cursor.execute("UPDATE Expense SET PartnerID=? WHERE ExpenseID=?", (line_partner_id, expense_id))

                # ✅ Ledger debit stores qty * amount
                if line_total > 0:
                    cursor.execute("""
                        INSERT INTO Ledger
                               (ReferenceID, [Date], VoucherNo,
                                ModeOfPayment, AccountID,
                                DebitAmount, CreditAmount,
                                PartnerID,
                                LedgerDate, VoucherDate,
                                Description, Tran_type)
                        VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                    """, (
                        expense_id, expense_date, None,
                        mop_id, int(acc_id) if acc_id else None,
                        line_total, 0,
                        line_partner_id or partner_id,
                        today, today,
                        (desc or "").strip() or None,
                        'E'
                    ))

            payment_account_id = get_payment_account_id(mode_name)
            payment_desc = "Expense Payment - Cash" if mode_name == "Cash" else "Expense Payment - Bank"

            if payment_account_id and mode_name != 'Credit':
                cursor.execute("""
                    INSERT INTO Ledger
                        (ReferenceID, [Date], VoucherNo,
                         ModeOfPayment, AccountID,
                         DebitAmount, CreditAmount,
                         PartnerID,
                         LedgerDate, VoucherDate,
                         Description, Tran_type)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (
                    expense_id, expense_date, None,
                    mop_id, payment_account_id,
                    0, total_amount,
                    partner_id,
                    today, today,
                    payment_desc,
                    'E'
                ))

            conn.commit()
            flash("Expense recorded successfully!", "success")
            return redirect(url_for('add_expense'))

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
        cities=cities
    )


@app.route('/edit_expense/<int:expense_id>', methods=['GET', 'POST'])
@login_required
def edit_expense(expense_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    farms = load_farms()

    # Lookup tables
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Partner Type' ORDER BY ParameterName")
    partner_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Status' ORDER BY ParameterName")
    statuses = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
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

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Mode of Payment' ORDER BY ParameterName")
    payment_modes = cursor.fetchall()

    cursor.execute("SELECT ParameterID AS id, ParameterName AS name FROM Parameter WHERE ParameterCategory = 'Account Type' ORDER BY ParameterName")
    account_groups = cursor.fetchall()

    cursor.execute("""
        SELECT ca.AccountID AS id, ca.AccountName AS name
        FROM ChartOfAccounts ca
        JOIN Parameter pt ON pt.ParameterID = ca.AccountTypeID
        WHERE pt.ParameterCategory = 'Account Type'
        ORDER BY ca.AccountName
    """)
    parent_accounts = cursor.fetchall()

    cursor.execute("SELECT PartnerID, PartnerName FROM Partners ORDER BY PartnerName")
    partners = [tuple(row) for row in cursor.fetchall()]

    cursor.execute("SELECT EmployeeID, EmployeeName FROM Employees ORDER BY EmployeeName")
    employees = [tuple(row) for row in cursor.fetchall()]

    # Fetch expense and details, convert to dict
    cursor.execute("SELECT * FROM Expense WHERE ExpenseID=?", (expense_id,))

    row = cursor.fetchone()
    if row:
        expense_columns = [col[0] for col in cursor.description]
        expense = dict(zip(expense_columns, row))
    else:
        expense = None

    cursor.execute("SELECT * FROM ExpenseDetail WHERE ExpenseID=? ORDER BY ExpenseDetailID", (expense_id,))
    rows = cursor.fetchall()
    if rows:
        detail_columns = [col[0] for col in cursor.description]
        expense_details = [dict(zip(detail_columns, r)) for r in rows]
    else:
        expense_details = []

    def get_payment_account_id(mop_name: str):
        if not mop_name:
            return None
        mop = mop_name.strip().lower()
        if mop == "cash":
            return 10005
        elif mop in ("bank", "online"):
            return 10006
        return None

    if request.method == 'POST':
        try:
            from datetime import datetime, date
            today = date.today()

            raw_exp_date = request.form.get('expenseDate')
            expense_date = datetime.strptime(raw_exp_date, "%Y-%m-%d").date() if raw_exp_date else today

            partner_id  = request.form.get('PartnerID') or None
            vicinity_id = request.form.get('farm_id') or None

            mode_name = request.form.get('modeOfPayment')
            if not mode_name:
                raise ValueError("Mode of Payment is required.")

            cheque_no     = request.form.get('chequeNo') or None
            bank_name_txt = request.form.get('bankName') or None
            notes         = request.form.get('notes') or None

            tax_amount   = float(request.form.get('taxAmount') or 0)
            total_amount = float(request.form.get('grandTotal') or 0)
            paid_amount  = float(request.form.get('paidAmount') or 0)
            balance      = float(request.form.get('balanceAmount') or 0)

            status_id = int(request.form.get('expense_status') or 9101)

            if mode_name in ('Cash', 'Bank', 'Online'):
                paid_amount, balance = total_amount, 0
            elif mode_name == 'Credit':
                paid_amount, balance = 0, total_amount

            cursor.execute("SELECT ParameterID FROM Parameter WHERE ParameterCategory='Mode of Payment' AND ParameterName=?", (mode_name,))
            mop_row = cursor.fetchone()
            mop_id = mop_row[0] if mop_row else None

            bank_id = None
            if bank_name_txt:
                cursor.execute("SELECT BankID FROM Banks WHERE BankName=? LIMIT 1", (bank_name_txt,))
                b_row = cursor.fetchone()
                if b_row:
                    bank_id = b_row[0]

            # Update Expense
            cursor.execute("""
                UPDATE Expense
                SET PartnerID=?, VicinityID=?, BankID=?,
                    ExpenseDate=?, ModeOfPaymentID=?, ChequeNo=?,
                    BalanceAmount=?, TotalAmount=?, Notes=?, TaxAmount=?, StatusID=?
                WHERE ExpenseID=?
            """, (
                partner_id, vicinity_id, bank_id,
                expense_date, mop_id, cheque_no,
                balance, total_amount, notes, tax_amount, status_id,
                expense_id
            ))



            # Update ExpenseDetail rows
            items_desc   = request.form.getlist('ItemDescriptions[]')
            items_acc_id = request.form.getlist('DetailAccountID[]')
            items_party  = request.form.getlist('PartyOrEmployee[]')
            items_amt    = request.form.getlist('Amount[]')
            items_qty    = request.form.getlist('Quantity[]')

            for i, detail in enumerate(expense_details):
                desc         = items_desc[i] if i < len(items_desc) else detail['ItemDescription']
                acc_id       = items_acc_id[i] if i < len(items_acc_id) else detail['AccountID']
                party_value  = items_party[i] if i < len(items_party) else None
                amount       = float(items_amt[i] if i < len(items_amt) else detail['DebitAmount'])
                qty          = int(items_qty[i] if i < len(items_qty) else detail['Quantity'])

                emp_id = None
                line_partner_id = None
                if party_value:
                    if party_value.startswith("partner_"):
                        line_partner_id = int(party_value.split("_")[1])
                    elif party_value.startswith("employee_"):
                        emp_id = int(party_value.split("_")[1])

                cursor.execute("""
                    UPDATE ExpenseDetail
                    SET AccountID=?, ItemDescription=?, DebitAmount=?, EmployeeID=?, Quantity=?
                    WHERE ExpenseDetailID=?
                """, (
                    acc_id, (desc or "").strip(), amount, emp_id, qty,
                    detail['ExpenseDetailID']
                ))


                if line_partner_id:
                    cursor.execute("UPDATE Expense SET PartnerID=%s WHERE ExpenseID=%s", (line_partner_id, expense_id))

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
        edit_mode=True
    )




@app.route('/locations/add-ajax', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def add_location_ajax():
    data = request.get_json() or {}
    name        = data.get('name', '').strip()
    description = data.get('description', '').strip() or None

    if not name:
        return jsonify({ 'error': 'Location Name is required.' }), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO Parameter
              (ParameterName, ParameterCategory, Description)
            VALUES (?, 'City', ?)
        """, (name, description))
        # retrieve new ParameterID
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({ 'error': str(e) }), 500
    finally:
        conn.close()

    return jsonify({ 'id': new_id, 'name': name }), 200



@app.route('/parameters')
@login_required
def parameters():
    return render_template('parameters.html')


@app.route('/flock', methods=['GET', 'POST'])
@login_required
def flock():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
      SELECT ParameterID, ParameterName
      FROM   Parameter
      WHERE  ParameterCategory = 'City'
      ORDER  BY ParameterName
    """)
    cities = cursor.fetchall()

    # 1) Load the LOV of Flock Types (ParameterCategory = 'Flock Type')
    cursor.execute("""
      SELECT ParameterID, ParameterName
      FROM   Parameter
      WHERE  ParameterCategory = 'Flock Type'
      ORDER  BY ParameterName
    """)
    flock_types = cursor.fetchall()  # List of (ParameterID, ParameterName)
    valid_names = [name for (_id, name) in flock_types]

    # 2) Lookup the “Farm House” VicinityTypeID
    cursor.execute("""
      SELECT ParameterID
      FROM   Parameter
      WHERE  ParameterCategory = 'Vicinity Type'
        AND  ParameterName   = 'Farm House'
    """)
    row = cursor.fetchone()
    if not row:
        flash(
            '“Farm House” Vicinity Type not found. '
            'Please add it under Parameter Management.',
            'error'
        )
        conn.close()
        return redirect(url_for('flock'))

    farm_house_type_id = row[0]

    # 3) Load all Vicinities of type “Farm House”
    cursor.execute("""
      SELECT VicinityID, VicinityName
      FROM   Vicinity
      WHERE  VicinityTypeID = ?
      ORDER  BY VicinityName
    """, (farm_house_type_id,))
    vicinities = cursor.fetchall()  # List of (VicinityID, VicinityName)

    if request.method == 'POST':

        flock_data = {
            'flockType':  request.form.get('flockType') or None,
            'vicinityId': request.form.get('vicinityId') or None,
            'flockDate':  request.form.get('flockDate', '').strip(),
            'numBirds':   request.form.get('numBirds') or None,
            'ageWeeks':   request.form.get('ageWeeks') or None,
            'remarks':    request.form.get('remarks') or None,
            'flockNo':    request.form.get('flockNo', '').strip(),
        }

        errors = []

        # ✅ REQUIRED validations
        if not flock_data['flockNo']:
            errors.append("Flock Number is required.")

        if not flock_data['flockDate']:
            errors.append("Flock Date is required.")

        # ✅ OPTIONAL validations (only if filled)

        if flock_data['numBirds'] is not None:
            if not flock_data['numBirds'].isdigit() or int(flock_data['numBirds']) <= 0:
                errors.append("Number of Chicks must be a positive integer.")

        if flock_data['ageWeeks'] is not None:
            if not flock_data['ageWeeks'].isdigit() or int(flock_data['ageWeeks']) <= 0:
                errors.append("Age in Weeks must be a positive integer.")

        if flock_data['flockType'] is not None:
            valid_ids = [pid for (pid, _name) in flock_types]
            if not flock_data['flockType'].isdigit() or int(flock_data['flockType']) not in valid_ids:
                errors.append("Invalid Flock Type selected.")

        if flock_data['vicinityId'] is not None:
            if not flock_data['vicinityId'].isdigit():
                errors.append("Invalid Farm House selected.")

        if errors:
            for msg in errors:
                flash(msg, 'error')

            conn.close()
            return render_template(
                'flock.html',
                flock_types=flock_types,
                vicinities=vicinities,
                flock_data=flock_data
            )

        # ✅ INSERT (convert only if value exists)
        try:
            cursor.execute("""
                INSERT INTO Flocks
                    (FlockNo, FlockDate, FlockType, NumberOfBirds,
                    AgeInWeeks, VicinityID, Remarks)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (
                flock_data['flockNo'],
                flock_data['flockDate'],
                int(flock_data['flockType']) if flock_data['flockType'] else None,
                int(flock_data['numBirds']) if flock_data['numBirds'] else None,
                int(flock_data['ageWeeks']) if flock_data['ageWeeks'] else None,
                int(flock_data['vicinityId']) if flock_data['vicinityId'] else None,
                flock_data['remarks']
            ))

            conn.commit()
            flash("Flock data saved successfully.", 'success')
            conn.close()
            return redirect(url_for('flock'))

        except pyodbc.Error as ex:
            conn.rollback()
            flash(f"Database error: {ex}", 'error')
            conn.close()
            return render_template(
                'flock.html',
                flock_types=flock_types,
                vicinities=vicinities,
                flock_data=flock_data
            )

        

    # GET → render empty form
    empty = {
        'flockType': '', 'vicinityId': '',
        'flockDate': '', 'numBirds': '',
        'ageWeeks': '', 'remarks': '',
        'flockNo': ''
    }
    conn.close()
    return render_template(
        'flock.html',
        flock_types=flock_types,
        vicinities=vicinities,
        cities=cities,
        flock_data=empty
    )





@app.route('/hatchery', methods=['GET', 'POST'])
@login_required
def hatchery():
    locked = False

    # ─── pull any in-progress values out of session ─────────────────────────
    hatchery_data = session.get('hatchery_data', {
        "hatchId":   "",
        "flockId":   "",
        "capacity":  "",
        "cityId":    "",
        "hatchDate": "",
        "statusId": 9101
    })

    # ─── FETCH ALL LOVs ───────────────────────────────────────────────────────
    conn = get_db_connection()
    cur  = conn.cursor()

    # 1) flocks (with VicinityID) for main form
    cur.execute("SELECT FlockID, FlockNo, VicinityID FROM Flocks")
    flocks = cur.fetchall()

    # 2) products for main form (Grade A/B/S/Cull)
    cur.execute("""
        SELECT p.ProductID,
               p.ProductName,
               g.ParameterName AS GradeName
        FROM Products p
        JOIN Parameter g
          ON p.ProductGradeID = g.ParameterID
        WHERE g.ParameterCategory = 'Product Grade'
          AND p.ProductGradeID IN (8035, 8036, 8037, 8038)
        ORDER BY p.ProductName
    """)
    products = cur.fetchall()

    # 3) cities for Location dropdown
    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cur.fetchall()

    # 4) farms for “Assign to Farm” in Add New Product modal
    farms = [(f[0], f[1]) for f in load_farms()]

    # LOVs for Partner Type modal
    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Partner Type'
        ORDER BY ParameterName
    """)
    partner_types = cur.fetchall()

    # LOVs for Add New Product modal
    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Type'
        ORDER BY ParameterName
    """)
    product_types = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Category'
        ORDER BY ParameterName
    """)
    product_categories = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Unit Of Measure'
        ORDER BY ParameterName
    """)
    uom_list = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Item Type'
        ORDER BY ParameterName
    """)
    item_types = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Egg Grade'
        ORDER BY ParameterName
    """)
    egg_grades = cur.fetchall()

    # LOVs for Add New Flock modal
    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Flock Type'
        ORDER BY ParameterName
    """)
    flock_types = cur.fetchall()

    # Farm Houses (vicinities of type 'Farm House')
    cur.execute("""
        SELECT ParameterID
        FROM Parameter
        WHERE ParameterCategory = 'Vicinity Type'
          AND ParameterName   = 'Farm House'
    """)
    row = cur.fetchone()
    if row:
        farm_house_type_id = row[0]
        cur.execute("""
            SELECT VicinityID, VicinityName
            FROM Vicinity
            WHERE VicinityTypeID = ?
            ORDER BY VicinityName
        """, (farm_house_type_id,))
        vicinities = cur.fetchall()
    else:
        vicinities = []

    conn.close()

    # ─── helper: render page (keeps code DRY) ────────────────────────────────
    def render_page(hatchery_data_local, hatchery_details_local=None):
        if hatchery_details_local is None:
            hatchery_details_local = session.get('hatchery_details', [])
            if not hatchery_details_local:
                hatchery_details_local = [
                    {"ProductID": None, "GradeQTY": None},
                    {"ProductID": None, "GradeQTY": None},
                    {"ProductID": None, "GradeQTY": None},
                    {"ProductID": None, "GradeQTY": None},
                ]

        return render_template(
            'hatchery.html',
            locked=locked,
            hatchery_data=hatchery_data_local,
            flocks=flocks,
            products=products,
            cities=cities,
            partner_types=partner_types,
            product_types=product_types,
            product_categories=product_categories,
            uom_list=uom_list,
            item_types=item_types,
            egg_grades=egg_grades,
            flock_types=flock_types,
            vicinities=vicinities,
            farms=farms,
            hatchery_details=hatchery_details_local
        )

    # ─── helper: insert header (unchanged) ───────────────────────────────────
    def insert_header(data, vic_id, status_id):
        conn2 = get_db_connection()
        c2    = conn2.cursor()
        try:
            c2.execute('''
                INSERT INTO Hatchery (
                    Capacity,
                    Location,
                    VicinityID,
                    FlockID,
                    HatchNo,
                    HatchDate,
                    StatusID
                )
                OUTPUT INSERTED.HatcheryID
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                int(data['capacity']),
                data['cityId'],        # Location (your schema)
                vic_id,
                int(data['flockId']),
                data['hatchId'],       # HatchNo
                data['hatchDate'],
                int(status_id)
            ))
            new_id = c2.fetchone()[0]
            conn2.commit()
            flash("Hatchery header saved.", 'success')
            return new_id
        except Exception as ex:
            conn2.rollback()
            flash(f"Error saving header: {ex}", 'error')
            return None
        finally:
            conn2.close()

    # ======================================================
    #                      POST
    # ======================================================
    if request.method == 'POST':
        action = request.form.get('action')

        if action != 'finalSubmit':
            # If you later add other actions, keep safe fallback
            return render_page(hatchery_data)

        # ── VALIDATION ────────────────────────────────────────────────
        errs = []
        hatch_id = (request.form.get('hatchId', '') or '').strip()
        flock_id = (request.form.get('flockId', '') or '').strip()
        cap      = (request.form.get('capacity', '') or '').strip()
        city_id  = (request.form.get('cityId', '') or '').strip()
        hatch_dt = (request.form.get('hatchDate', '') or '').strip()

        if not hatch_id:
            errs.append("Hatch No is required.")
        if not flock_id.isdigit():
            errs.append("Flock must be selected.")
        if not cap.isdigit() or int(cap) <= 0:
            errs.append("Capacity must be a positive integer.")
        if not city_id.isdigit():
            errs.append("City (Location) must be selected.")
        if not hatch_dt:
            errs.append("Hatch Date is required.")

        hatchery_data = {
            "hatchId":   hatch_id,
            "flockId":   flock_id,
            "capacity":  cap,
            "cityId":    city_id,
            "hatchDate": hatch_dt
        }

        status_id = int(request.form.get('receipt_status', '9101') or 9101)  # default Hold

        if errs:
            for e in errs:
                flash(e, 'error')
            return render_page(hatchery_data)

        # look up VicinityID from selected flock
        selected = next((f for f in flocks if str(f.FlockID) == str(flock_id)), None)
        if not selected:
            flash("Selected flock not found.", 'error')
            return render_page(hatchery_data)
        vic_id = selected.VicinityID

        # insert header
        new_header_id = insert_header(hatchery_data, vic_id, status_id)
        if not new_header_id:
            return render_page(hatchery_data)

        # ✅ attachments list (requires enctype=multipart/form-data + name="attachments" in template)
        files = request.files.getlist('attachments')

        # ── INSERT DETAILS + INVENTORY + ATTACHMENTS IN ONE TX ────────────────
        conn3 = get_db_connection()
        c3    = conn3.cursor()
        try:
            # ✅ Save attachments FIRST (keeps SortOrder in UI order)
            # NOTE: you must have added 'H' to _REF mapping in attachments helper.
            if files:
                save_attachments_for(
                    cursor=c3,
                    ref_type='H',
                    ref_id=new_header_id,
                    request_files=files,
                    doc_date=hatch_dt,
                    ref_code=hatch_id,          # folder name
                    attach_column_name='AttachID'
                )

            # details
            pids = request.form.getlist('productId[]')
            qtys = request.form.getlist('quantity[]')

            for pid_s, qty_s in zip(pids, qtys):
                pid_s = (pid_s or '').strip()
                qty_s = (qty_s or '').strip()

                if not pid_s.isdigit():
                    continue

                # allow 0 quantities? (you were allowing min=0 in UI)
                # if you want to skip zeros:
                try:
                    qty = float(qty_s) if qty_s != '' else 0.0
                except ValueError:
                    qty = 0.0

                pid = int(pid_s)

                # insert detail row
                c3.execute('''
                    INSERT INTO HatcheryDetails
                      (HatcheryID, ProductID, GradeQTY, FlockID)
                    VALUES (?, ?, ?, ?)
                ''', (new_header_id, pid, qty, int(flock_id)))

                # only non-cull into Inventory
                c3.execute('''
                    SELECT param.ParameterName
                    FROM Products p
                    JOIN Parameter param
                      ON p.ProductGradeID = param.ParameterID
                    WHERE p.ProductID = ?
                ''', (pid,))
                grade = (c3.fetchone() or [''])[0].lower()

                if grade != 'cull':
                    c3.execute('SELECT ProductTypeID FROM Products WHERE ProductID = ?', (pid,))
                    item_type_row = c3.fetchone()
                    item_type = item_type_row[0] if item_type_row else None

                    c3.execute('''
                        INSERT INTO Inventory
                          (HatcheryID, ProductID, ItemType, TotalQty, RemainingQty, SoldQty, LastUpdate)
                        VALUES (?, ?, ?, ?, ?, ?, GETDATE())
                    ''', (new_header_id, pid, item_type, qty, qty, 0))

            conn3.commit()
            flash("Hatchery + details + attachments saved successfully.", 'success')
            return redirect(url_for('hatchery'))

        except Exception as ex:
            conn3.rollback()
            flash(f"Error saving hatchery/details/attachments: {ex}", 'error')
            # header is already inserted in a separate connection; you can optionally delete it here if you want rollback behavior
            return render_page(hatchery_data)

        finally:
            conn3.close()

    # ======================================================
    #                      GET
    # ======================================================
    hatchery_details = session.get('hatchery_details', [])
    if not hatchery_details:
        hatchery_details = [
            {"ProductID": None, "GradeQTY": None},
            {"ProductID": None, "GradeQTY": None},
            {"ProductID": None, "GradeQTY": None},
            {"ProductID": None, "GradeQTY": None},
        ]

    return render_page(hatchery_data, hatchery_details)

from flask import request, render_template, redirect, url_for, flash, current_app
import os

# make sure these are imported from your helper file
# from attach_helpers import save_attachments_for, _col_exists

def _delete_attachments_by_ids(cursor, attachment_ids):
    """Delete rows from dbo.Attachment and also delete files from disk if FilePath exists."""
    if not attachment_ids:
        return 0

    has_filepath = _col_exists(cursor, "Attachment", "FilePath")

    # fetch file paths first (so we can delete physical files)
    filepaths = []
    if has_filepath:
        qmarks = ",".join(["?"] * len(attachment_ids))
        cursor.execute(f"""
            SELECT AttachmentID, FilePath
            FROM dbo.Attachment
            WHERE AttachmentID IN ({qmarks})
        """, tuple(attachment_ids))
        filepaths = cursor.fetchall()

    # delete rows
    qmarks = ",".join(["?"] * len(attachment_ids))
    cursor.execute(f"DELETE FROM dbo.Attachment WHERE AttachmentID IN ({qmarks})", tuple(attachment_ids))

    # delete files from disk (best-effort)
    if has_filepath:
        for _, rel_path in filepaths:
            try:
                if rel_path:
                    abs_path = os.path.join(current_app.root_path, rel_path)
                    if os.path.exists(abs_path):
                        os.remove(abs_path)
            except Exception:
                pass

    return len(attachment_ids)


def _load_attachments_for_ui(cursor, ref_type, ref_id):
    """Return list of dicts with inline_url/download_url for template."""
    if not ref_type or not ref_id:
        return []

    has_sort = _col_exists(cursor, "Attachment", "SortOrder")
    order_by = "SortOrder, AttachmentID" if has_sort else "AttachmentID"

    cursor.execute(f"""
        SELECT AttachmentID, FileName, MimeType
        FROM dbo.Attachment
        WHERE ReferenceType=? AND ReferenceID=?
        ORDER BY {order_by}
    """, (ref_type, int(ref_id)))

    rows = cursor.fetchall()
    out = []
    for r in rows:
        out.append({
            "AttachmentID": r.AttachmentID,
            "FileName": r.FileName,
            "MimeType": r.MimeType,
            # ✅ Use the SAME endpoints you use elsewhere (Purchase/Sales view)
            "inline_url": url_for("attachment_inline", attachment_id=r.AttachmentID),
            "download_url": url_for("attachment_download", attachment_id=r.AttachmentID),
        })
    return out


@app.route('/hatchery/edit/<int:hatchery_id>', methods=['GET', 'POST'])
@login_required
def edit_hatchery(hatchery_id):
    locked = False

    conn = get_db_connection()
    cur = conn.cursor()

    # ✅ Always load current attachments for edit screen
    attachments = _load_attachments_for_ui(cur, 'H', hatchery_id)

    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'finalSubmit':
            status_id = int(request.form.get('receipt_status', 9101))

            hatchery_data = {
                "hatchId": request.form.get('hatchId', '').strip(),
                "flockId": request.form.get('flockId', '').strip(),
                "capacity": request.form.get('capacity', '').strip(),
                "cityId": request.form.get('cityId', '').strip(),
                "hatchDate": request.form.get('hatchDate', '').strip(),
                "statusId": status_id
            }

            cur.execute("SELECT VicinityID FROM Flocks WHERE FlockID = ?", (hatchery_data['flockId'],))
            row = cur.fetchone()
            vic_id = row[0] if row else None

            try:
                conn.autocommit = False

                # ✅ Update main record
                cur.execute("""
                    UPDATE Hatchery
                    SET Capacity   = ?,
                        Location   = ?,
                        VicinityID = ?,
                        FlockID    = ?,
                        HatchNo    = ?,
                        HatchDate  = ?,
                        StatusID   = ?
                    WHERE HatcheryID = ?
                """, (
                    int(hatchery_data['capacity']),
                    hatchery_data['cityId'],
                    vic_id,
                    int(hatchery_data['flockId']),
                    hatchery_data['hatchId'],
                    hatchery_data['hatchDate'],
                    hatchery_data['statusId'],
                    hatchery_id
                ))

                # ✅ Replace details (your existing behavior)
                cur.execute("DELETE FROM HatcheryDetails WHERE HatcheryID = ?", (hatchery_id,))
                cur.execute("DELETE FROM Inventory WHERE HatcheryID = ?", (hatchery_id,))

                pids = request.form.getlist('productId[]')
                qtys = request.form.getlist('quantity[]')

                for pid_s, qty_s in zip(pids, qtys):
                    if pid_s.isdigit() and qty_s.strip():
                        pid = int(pid_s)
                        qty = float(qty_s)

                        cur.execute("""
                            INSERT INTO HatcheryDetails (HatcheryID, ProductID, GradeQTY, FlockID)
                            VALUES (?, ?, ?, ?)
                        """, (hatchery_id, pid, qty, int(hatchery_data['flockId'])))

                        cur.execute("""
                            SELECT param.ParameterName
                            FROM Products p
                            JOIN Parameter param ON p.ProductGradeID = param.ParameterID
                            WHERE p.ProductID = ?
                        """, (pid,))
                        grade = (cur.fetchone() or [''])[0].lower()

                        if grade != 'cull':
                            cur.execute("SELECT ProductTypeID FROM Products WHERE ProductID = ?", (pid,))
                            item_type = cur.fetchone()[0]
                            cur.execute("""
                                INSERT INTO Inventory
                                  (HatcheryID, ProductID, ItemType, TotalQty, RemainingQty, SoldQty, LastUpdate)
                                VALUES (?, ?, ?, ?, ?, ?, GETDATE())
                            """, (hatchery_id, pid, item_type, qty, qty, 0))

                # ==========================================================
                # ✅ ATTACHMENTS: delete selected + add new uploads
                # ==========================================================
                delete_ids = []
                for x in request.form.getlist("delete_attachment_ids[]"):
                    if str(x).isdigit():
                        delete_ids.append(int(x))

                if delete_ids:
                    _delete_attachments_by_ids(cur, delete_ids)

                new_files = request.files.getlist("attachments")
                if new_files:
                    save_attachments_for(
                        cur,
                        ref_type='H',
                        ref_id=hatchery_id,
                        request_files=new_files,
                        doc_date=hatchery_data["hatchDate"],
                        ref_code=hatchery_data["hatchId"],   # folder name
                        attach_column_name='AttachID'        # ignored if column not present
                    )

                conn.commit()
                flash("Hatchery updated successfully.", "success")
                return redirect(url_for('hatchery'))

            except Exception as ex:
                conn.rollback()
                flash(f"Error while updating: {ex}", "error")

            finally:
                try:
                    conn.autocommit = True
                except:
                    pass

            # reload attachments after failure
            attachments = _load_attachments_for_ui(cur, 'H', hatchery_id)

    # ---------------- GET DATA (your existing) ----------------
    cur.execute("""
        SELECT HatchNo, HatchDate, Capacity, FlockID, Location, StatusID
        FROM Hatchery
        WHERE HatcheryID = ?
    """, (hatchery_id,))
    row = cur.fetchone()
    if not row:
        flash("Hatchery record not found.", "error")
        return redirect(url_for('hatchery'))

    hatchery_data = {
        "hatchId": row.HatchNo,
        "hatchDate": row.HatchDate.strftime('%Y-%m-%d'),
        "capacity": row.Capacity,
        "flockId": str(row.FlockID),
        "cityId": str(row.Location),
        "statusId": row.StatusID
    }

    cur.execute("""
        SELECT d.ProductID, d.GradeQTY, p.ProductName, g.ParameterName AS GradeName
        FROM HatcheryDetails d
        JOIN Products p ON d.ProductID = p.ProductID
        JOIN Parameter g ON p.ProductGradeID = g.ParameterID
        WHERE d.HatcheryID = ?
    """, (hatchery_id,))
    hatchery_details = cur.fetchall()

    # dropdown LOVs (unchanged from your code)
    cur.execute("SELECT FlockID, FlockNo, VicinityID FROM Flocks")
    flocks = cur.fetchall()

    cur.execute("""
        SELECT p.ProductID, p.ProductName, g.ParameterName AS GradeName
        FROM Products p
        JOIN Parameter g ON p.ProductGradeID = g.ParameterID
        WHERE g.ParameterCategory = 'Product Grade'
          AND p.ProductGradeID IN (8035,8036,8037,8038)
        ORDER BY p.ProductName
    """)
    products = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cur.fetchall()

    farms = [(f[0], f[1]) for f in load_farms()]

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Partner Type'")
    partner_types = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Type'")
    product_types = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Category'")
    product_categories = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Unit Of Measure'")
    uom_list = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Item Type'")
    item_types = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Egg Grade'")
    egg_grades = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Flock Type'")
    flock_types = cur.fetchall()

    cur.execute("""
        SELECT ParameterID FROM Parameter
        WHERE ParameterCategory = 'Vicinity Type' AND ParameterName = 'Farm House'
    """)
    row2 = cur.fetchone()
    if row2:
        cur.execute("""
            SELECT VicinityID, VicinityName
            FROM Vicinity
            WHERE VicinityTypeID = ?
            ORDER BY VicinityName
        """, (row2[0],))
        vicinities = cur.fetchall()
    else:
        vicinities = []

    conn.close()

    return render_template(
        'hatchery.html',
        locked=locked,
        is_edit=True,
        hatchery_id=hatchery_id,
        hatchery_data=hatchery_data,
        hatchery_details=hatchery_details,
        flocks=flocks,
        products=products,
        cities=cities,
        partner_types=partner_types,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        egg_grades=egg_grades,
        flock_types=flock_types,
        vicinities=vicinities,
        farms=farms,
        attachments=attachments,   # ✅ IMPORTANT
    )



from flask import url_for

@app.route('/hatchery/view/<int:hatchery_id>')
@login_required
def view_hatchery(hatchery_id):
    locked = True

    conn = get_db_connection()
    cur = conn.cursor()

    # --- Check if Attachment.ReferenceType exists ---
    cur.execute("""
        SELECT 1
        FROM sys.columns
        WHERE object_id = OBJECT_ID('dbo.Attachment')
          AND name = 'ReferenceType'
    """)
    has_ref_type = cur.fetchone() is not None

    # --- Fetch main hatchery data ---
    cur.execute("""
        SELECT HatchNo, HatchDate, Capacity, FlockID, Location, StatusID
        FROM Hatchery
        WHERE HatcheryID = ?
    """, (hatchery_id,))
    row = cur.fetchone()

    if not row:
        conn.close()
        flash("Hatchery record not found.", "error")
        return redirect(url_for('hatchery'))

    hatchery_data = {
        "hatchId": row.HatchNo,
        "hatchDate": row.HatchDate.strftime('%Y-%m-%d') if row.HatchDate else '',
        "capacity": row.Capacity,
        "flockId": str(row.FlockID),
        "cityId": str(row.Location),
        "statusId": row.StatusID
    }

    # --- Fetch hatchery details ---
    cur.execute("""
        SELECT d.ProductID, d.GradeQTY, p.ProductName, g.ParameterName AS GradeName
        FROM HatcheryDetails d
        JOIN Products p ON d.ProductID = p.ProductID
        JOIN Parameter g ON p.ProductGradeID = g.ParameterID
        WHERE d.HatcheryID = ?
    """, (hatchery_id,))
    columns = [c[0] for c in cur.description]
    hatchery_details = [dict(zip(columns, r)) for r in cur.fetchall()]

    # --- Fetch attachments for this hatchery ---
    if has_ref_type:
        cur.execute("""
            SELECT AttachmentID, FileName, MimeType, FilePath, SortOrder, CreatedAt
            FROM dbo.Attachment
            WHERE ReferenceType = 'H' AND ReferenceID = ?
            ORDER BY ISNULL(SortOrder, 999999), ISNULL(CreatedAt, GETDATE()), AttachmentID
        """, (hatchery_id,))
    else:
        # fallback (less safe if IDs overlap across modules)
        cur.execute("""
            SELECT AttachmentID, FileName, MimeType, FilePath, SortOrder, CreatedAt
            FROM dbo.Attachment
            WHERE ReferenceID = ?
            ORDER BY ISNULL(SortOrder, 999999), ISNULL(CreatedAt, GETDATE()), AttachmentID
        """, (hatchery_id,))

    attachments = []
    for a in cur.fetchall():
        attachments.append({
            "AttachmentID": a.AttachmentID,
            "FileName": a.FileName,
            "MimeType": a.MimeType,
            "inline_url": url_for('attachment_inline', attachment_id=a.AttachmentID),
            "download_url": url_for('attachment_download', attachment_id=a.AttachmentID),
        })

    # --- LOVs for display ---
    cur.execute("SELECT FlockID, FlockNo, VicinityID FROM Flocks")
    flocks = cur.fetchall()

    cur.execute("""
        SELECT p.ProductID, p.ProductName, g.ParameterName AS GradeName
        FROM Products p
        JOIN Parameter g ON p.ProductGradeID = g.ParameterID
        WHERE g.ParameterCategory = 'Product Grade'
        ORDER BY p.ProductName
    """)
    products = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cur.fetchall()

    conn.close()

    return render_template(
        'hatchery.html',
        locked=locked,
        hatchery_data=hatchery_data,
        hatchery_details=hatchery_details,
        attachments=attachments,          # ✅ IMPORTANT
        flocks=flocks,
        products=products,
        cities=cities,
        partner_types=[],
        product_types=[],
        product_categories=[],
        uom_list=[],
        item_types=[],
        egg_grades=[],
        flock_types=[],
        vicinities=[],
        farms=[]
    )



@app.route('/flock/add-ajax', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def add_flock_ajax():
    data = request.get_json() or {}
    flock_type   = data.get('flock_type', '').strip()
    farm_house   = data.get('farm_house')
    flock_number = data.get('flock_number', '').strip()
    flock_date   = data.get('flock_date', '').strip()
    num_birds    = data.get('num_birds')
    age_weeks    = data.get('age_weeks')
    remarks      = data.get('remarks', '').strip() or None

    # Basic validation
    errors = []
    if not flock_type:
        errors.append('Flock Type is required.')
    if not farm_house:
        errors.append('Farm House is required.')
    if not flock_number:
        errors.append('Flock Number is required.')
    if not flock_date:
        errors.append('Flock Date is required.')
    if not (isinstance(num_birds, int) and num_birds > 0):
        errors.append('Number of Birds must be a positive integer.')
    if not (isinstance(age_weeks, int) and age_weeks > 0):
        errors.append('Age in Weeks must be a positive integer.')

    if errors:
        return jsonify({ 'error': ' '.join(errors) }), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO Flocks
              (FlockNo, FlockDate, FlockType, NumberOfBirds,
               AgeInWeeks, VicinityID, Remarks)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            flock_number,
            flock_date,
            flock_type,
            num_birds,
            age_weeks,
            int(farm_house),
            remarks
        ))
        # retrieve new FlockID
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({ 'error': str(e) }), 500
    finally:
        conn.close()

    return jsonify({ 'flock_id': new_id, 'flock_number': flock_number }), 200



@app.route('/hatch_inventory')
@login_required
def hatch_inventory():
    conn = get_db_connection()
    cursor = conn.cursor()

    page = int(request.args.get('page', 1))
    per_page = 21

    # Get filters from request
    hatch_no = request.args.get('hatch_no')
    date_from = request.args.get('dateFrom')
    date_to = request.args.get('dateTo')

    where_clauses = []
    params = []

    if hatch_no:
        where_clauses.append("h.HatchNo = ?")
        params.append(hatch_no)

    if date_from:
        where_clauses.append("CAST(h.HatchDate AS DATE) >= ?")
        params.append(date_from)

    if date_to:
        where_clauses.append("CAST(h.HatchDate AS DATE) <= ?")
        params.append(date_to)

    where_sql = ""
    if where_clauses:
        where_sql = "WHERE " + " AND ".join(where_clauses)

    base_query = f"""
        SELECT
            h.HatcheryID,
            h.HatchNo,
            CONVERT(varchar(10), h.HatchDate, 105) AS HatchDate,
            h.Capacity,
            p.ProductName AS ProductName,
            inv.TotalQty AS Total,
            inv.SoldQty AS Sold,
            inv.RemainingQty AS Remaining,
            ps.ParameterName AS Status
        FROM Inventory inv
        JOIN Products p ON p.ProductID = inv.ProductID
        JOIN Hatchery h ON h.HatcheryID = inv.HatcheryID
        LEFT JOIN Parameter ps ON ps.ParameterID = h.StatusID   -- ✅ ADD THIS
        {where_sql}
        ORDER BY h.HatchDate DESC

    """

    count_query = f"""
        SELECT COUNT(*)
        FROM Inventory inv
        JOIN Products p ON p.ProductID = inv.ProductID
        LEFT JOIN Parameter param ON p.ProductGradeID = param.ParameterID
        JOIN Hatchery h ON h.HatcheryID = inv.HatcheryID
        {where_sql}
    """

    pagination = paginate_query(cursor, base_query, count_query, params, page, per_page=per_page)

    # Get distinct hatch numbers for the filter dropdown
    cursor.execute("SELECT DISTINCT HatchNo FROM Hatchery ORDER BY HatchNo")
    hatch_nos = [row for row in cursor.execute("SELECT DISTINCT HatchNo FROM Hatchery ORDER BY HatchNo").fetchall()]


    return render_template(
        'hatch_inventory.html',
        hatch_data=pagination['results'],
        total_pages=pagination['total_pages'],
        total_records=pagination['total_records'],
        start_index=pagination['start_index'],
        end_index=pagination['end_index'],
        page=page,
        hatch_no=hatch_no,
        date_from=date_from,
        date_to=date_to,
        hatch_nos=hatch_nos  
    )



@app.route('/receipt_list')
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



@app.route('/expense_list')
@login_required
def expense_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    # ─── Filters ─────────────────────────────────────────────
    date_from = request.args.get('dateFrom')
    date_to = request.args.get('dateTo')
    page = request.args.get('page', default=1, type=int)
    per_page = 20

    try:
        filters = []
        params = []

        if date_from:
            filters.append("e.ExpenseDate >= ?")
            params.append(date_from)

        if date_to:
            filters.append("e.ExpenseDate <= ?")
            params.append(date_to)

        where_clause = ""
        if filters:
            where_clause = "WHERE " + " AND ".join(filters)

        # ─── Count Query ──────────────────────────────────────
        count_query = f"""
            SELECT COUNT(*)
            FROM ExpenseDetail ed
            INNER JOIN Expense e ON ed.ExpenseID = e.ExpenseID
            {where_clause}
        """

        # ─── Main Query ───────────────────────────────────────
        base_query = f"""
            SELECT
    e.ExpenseID,
    FORMAT(e.ExpenseDate, 'yyyy-MM-dd') AS ExpenseDate,
    ed.ItemDescription,
    coa.AccountName,
    ed.DebitAmount,
    param.ParameterName AS Status
FROM ExpenseDetail ed
INNER JOIN Expense e ON ed.ExpenseID = e.ExpenseID
LEFT JOIN ChartOfAccounts coa ON ed.AccountID = coa.AccountID
LEFT JOIN Parameter param ON e.StatusID = param.ParameterID
{where_clause}
ORDER BY e.ExpenseID DESC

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
            'page': 1, 'total_pages': 1, 'total_records': 0,
            'start_index': 0, 'end_index': 0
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





@app.route('/purchase_bill')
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



#REPORTS:

@app.route('/reports')
@login_required
def reports():
    return render_template('reports.html')

# At the top of your app.py (or reports module)
from datetime import datetime, timedelta, date
# … other imports …

@app.route('/reports/sale_invoices_by_date', methods=['GET', 'POST'])
@login_required
def sale_invoices_by_date():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/sale_invoices_by_date.html',
                               customers=[], selected_filters={}, totals={})

    cursor = conn.cursor()

    # Fetch customers for the dropdown
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerTypeID = "
                   "(SELECT ParameterID FROM Parameter WHERE ParameterCategory='Partner Type' AND ParameterName='Customer')")
    customers = cursor.fetchall()

    default_filters = {
        'transactionType': 'All',
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'customers': 'All'
    }
    default_totals = {
        'SubTotal': 0.00,
        'GST': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    filters = request.form if request.method == 'POST' else request.args

    customer_id      = filters.get('customers', '').strip()
    date_range       = filters.get('dateRange', '').strip()
    date_from_str    = filters.get('dateFrom', '').strip()
    date_to_str      = filters.get('dateTo', '').strip()
    invoice_from     = filters.get('invoiceFrom', '').strip()
    invoice_to       = filters.get('invoiceTo', '').strip()
    
    query = """
        SELECT 
            s.InvoiceNo AS [Inv. No.],
            s.InvoiceDate AS Date,
            p.PartnerName AS Customer,
            STRING_AGG(prod.ProductName, ', ') AS Products,
            ISNULL(s.PaidAmount, 0) AS SubTotal,
            ISNULL(s.TaxAmount, 0) AS GST,
            (ISNULL(s.PaidAmount, 0) + ISNULL(s.TaxAmount, 0)) AS Total,
            s.BalanceAmount AS Balance
        FROM Sales s
        JOIN Partners p ON s.PartnerID = p.PartnerID
        LEFT JOIN SalesDetails sd ON s.SalesID = sd.SalesID
        LEFT JOIN Products prod ON sd.ProductID = prod.ProductID
        WHERE 1=1
    """

    params = []

    # Customer filter
    if customer_id and customer_id != 'All':
        query += " AND s.PartnerID = ?"
        params.append(customer_id)

    # Date filters
    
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
            query += " AND s.InvoiceDate = ?"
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
        elif date_range == 'lastMonth':
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            last_day_last_month = today.replace(day=1) - timedelta(days=1)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([first_day_last_month, last_day_last_month])

        elif date_range == 'lastMonthToDate':
            # First day of last month
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            # End date should be today (current month)
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([first_day_last_month, today])

    elif df or dt:
        if df and dt:
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND s.InvoiceDate >= ?"
            params.append(df)
        elif dt:
            query += " AND s.InvoiceDate <= ?"
            params.append(dt)


    # Invoice No range
    if invoice_from and invoice_to:
        query += " AND s.InvoiceNo BETWEEN ? AND ?"
        params.extend([invoice_from, invoice_to])

    query += """
                GROUP BY s.InvoiceNo, s.InvoiceDate, p.PartnerName, 
                        s.PaidAmount, s.TaxAmount, s.BalanceAmount
                ORDER BY s.InvoiceDate DESC
            """


    show_report = request.method == 'POST' or any([
        request.args.get('page'),
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('customers'),
        request.args.get('transactionType'),
        request.args.get('invoiceFrom'),
        request.args.get('invoiceTo'),
        request.args.get('dateRange'),
    ])

    if show_report:
        try:
            page = int(request.args.get('page', 1))
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)

            report_data = pagination_result['results']
            totals = {
                'SubTotal': sum(r['SubTotal'] for r in report_data),
                'GST':      sum(r['GST']      for r in report_data),
                'Total':    sum(r['Total']    for r in report_data),
                'Balance':  sum(r['Balance']  for r in report_data),
            }

            customer_name = next((c[1] for c in customers if str(c[0]) == customer_id), 'All')
            selected_filters = {
                'dateFrom': date_from_str or 'N/A',
                'dateTo': date_to_str or 'N/A',
                'customers': customer_id or 'All',
                'customer_name': customer_name,
                'dateRange': date_range or 'allDates',
                'invoiceFrom': invoice_from or '',
                'invoiceTo': invoice_to or ''
            }


            conn.close()
            return render_template('reports/sale_invoices_by_date.html',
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
            conn.close()

    # Default fallback: just render the form
    return render_template('reports/sale_invoices_by_date.html',
                        customers=customers,
                        report_data=[],
                        totals=default_totals,
                        selected_filters=default_filters,
                        show_report=False,
                        page=1,
                        total_pages=1,
                        total_records=0,
                        start_index=0,
                        end_index=0)



@app.route('/reports/sale-invoices-by-customer', methods=['GET', 'POST'])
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


    query = """
        SELECT
            s.SalesID,
            CASE WHEN s.ModeOfPaymentID = 
                (SELECT ParameterID FROM Parameter WHERE ParameterCategory='Mode Of Payment' AND ParameterName='Credit')
                THEN 'SC' ELSE 'SI' END AS Type,
            s.InvoiceDate AS Date,
            c.AccountID AS [A/C No.],
            p.PartnerName AS Customer,
            s.InvoiceNo AS [Inv. No.],
            (ISNULL(s.PaidAmount,0)) AS SubTotal,
            ISNULL(s.TaxAmount,0) AS GST,
            (ISNULL(s.PaidAmount,0)+ISNULL(s.TaxAmount,0)) AS Total,
            DATEADD(day, 30, s.InvoiceDate) AS DueDate,
            s.BalanceAmount AS Balance
        FROM Sales s
        JOIN Partners p ON s.PartnerID = p.PartnerID
        LEFT JOIN ChartOfAccounts c ON s.AccountID = c.AccountID
        WHERE 1=1
    """
    params = []

    if cust_id and cust_id != 'All':
        query += " AND s.PartnerID = ?"
        params.append(cust_id)

    today = date.today()
    try:
        if date_rng and date_rng not in ['allDates', 'na', '']:

            if date_rng == 'today':
                query += " AND s.InvoiceDate = ?"
                params.append(today)

            elif date_rng == 'thisWeek' or date_rng == 'weekToDate':
                start = today - timedelta(days=today.weekday())  # Monday
                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([start, today])

            elif date_rng == 'thisMonth' or date_rng == 'monthToDate':
                start = today.replace(day=1)
                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([start, today])

            elif date_rng == 'thisYear' or date_rng == 'yearToDate':
                start = today.replace(month=1, day=1)
                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([start, today])

        elif date_from and date_to:
            df = datetime.strptime(date_from, '%Y-%m-%d').date()
            dt = datetime.strptime(date_to, '%Y-%m-%d').date()
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([df, dt])

    except ValueError:
        flash("Invalid date format. Use YYYY-MM-DD.", "error")

    query += " ORDER BY s.InvoiceDate DESC"

    show_report = request.method == 'POST' or any([
        request.args.get('page'),
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('customers'),
        request.args.get('transactionType'),
        request.args.get('dateRange'),
    ])

    if show_report:
        try:
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)

            report_data = pagination_result['results']
            totals = {
                'SubTotal': sum(r['SubTotal'] for r in report_data),
                'GST': sum(r['GST'] for r in report_data),
                'Total': sum(r['Total'] for r in report_data),
                'Balance': sum(r['Balance'] for r in report_data),
            }

            cust_name = next((c[1] for c in customers if str(c[0]) == cust_id), 'All')

            selected_filters = {
                'dateFrom': date_from or '',
                'dateTo': date_to or '',
                'customers': cust_id or 'All',
                'customer_name': cust_name,
                'dateRange': date_rng or ''
            }




            conn.close()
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
            conn.close()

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

@app.route('/reports/sale-invoices-detail-date', methods=['GET', 'POST'])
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




@app.route('/reports/sale-invoices-detail-customer', methods=['GET', 'POST'])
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



@app.route('/reports/sale_summary_by_date', methods=['GET', 'POST'])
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

    query = """
        SELECT 
            CAST(s.InvoiceDate AS DATE) AS Date,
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
            query += " AND s.InvoiceDate = ?"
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
            conn.close()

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

@app.route('/reports/sale_summary_by_customer', methods=['GET', 'POST'])
@login_required
def sale_summary_by_customer():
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

    report_data = []
    totals = {
        'subTotal':     0.00,
        'gstTotal':     0.00,
        'total':        0.00,
        'invBalance':   0.00,
        'retailMargin': 0.00
    }
    show_report = False

    if request.method == 'POST':
        customer   = request.form.get('customers')
        date_range = request.form.get('dateRange')
        date_from  = request.form.get('dateFrom')
        date_to    = request.form.get('dateTo')

        query = """
            SELECT 
                p.PartnerID             AS AccountNo,
                p.PartnerName           AS Customer,
                SUM(s.PaidAmount)       AS SubTotal,
                SUM(ISNULL(s.TaxAmount,0)) AS GST,
                SUM(s.PaidAmount + ISNULL(s.TaxAmount,0)) AS Total,
                SUM(s.BalanceAmount)    AS InvBalance,
                SUM(s.PaidAmount) - SUM(s.BalanceAmount) AS RetailMargin
            FROM Sales s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            WHERE 1=1
        """
        params = []

        if customer:
            query += " AND s.PartnerID = ?"
            params.append(customer)

        if not customer:
            flash("Please select a customer.", "error")
            return render_template('reports/sale_summary_by_customer.html',
                                customers=customers,
                                report_data=[],
                                totals=totals,
                                show_report=False)

        # Date filters
        today = date.today()
        if date_range and date_range != 'allDates':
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
        elif date_from and date_to:
            try:
                df = datetime.strptime(date_from, '%Y-%m-%d').date()
                dt = datetime.strptime(date_to, '%Y-%m-%d').date()


                query += " AND s.InvoiceDate BETWEEN ? AND ?"
                params.extend([df, dt])
            except ValueError:
                flash("Invalid date format. Use YYYY-MM-DD.", "error")

        query += " GROUP BY p.PartnerID, p.PartnerName ORDER BY p.PartnerName ASC"

        try:
            cursor.execute(query, params)
            cols = [c[0] for c in cursor.description]
            rows = cursor.fetchall()
            report_data = [dict(zip(cols, row)) for row in rows]

            for row in report_data:
                totals['subTotal']     += float(row['SubTotal']     or 0)
                totals['gstTotal']     += float(row['GST']          or 0)
                totals['total']        += float(row['Total']        or 0)
                totals['invBalance']   += float(row['InvBalance']   or 0)
                totals['retailMargin'] += float(row['RetailMargin'] or 0)

            show_report = True

        except Exception as e:
            flash(f"Database error: {e}", "error")

    conn.close()
    return render_template('reports/sale_summary_by_customer.html',
                           customers=customers,
                           report_data=report_data,
                           totals=totals,
                           show_report=show_report)

@app.route('/reports/sale_inv_recovery_detail_date', methods=['GET', 'POST'])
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
@app.route('/reports/sale_inv_recovery_detail_customer', methods=['GET', 'POST'])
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



@app.route('/reports/customer_statement', methods=['GET', 'POST'])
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




@app.route('/reports/party_ledger', methods=['GET', 'POST'])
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
    # into one row for display, keep ledger unchanged.
    # =========================================================
    def collapse_payment_rows_ui(rows):

        allowed_accounts = [20002, 10008, 10026]
        """
        Merge multiple debit-only payment lines for same payment voucher into a single UI row.

        Example:
          PAY-1000022:
            DR 9000 (Accounts Payable)
            DR 1000 (Advance)
          => UI shows one row: DR 10000, Description includes advance info.

        Notes:
        - Only collapses Supplier view (ReferenceID is VoucherNo e.g. PAY-xxxx)
        - Groups consecutive rows with same VoucherDate + ReferenceID
        - Assumes rows are ordered by VoucherDate, VoucherNo (as your query does)
        """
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

            # Only collapse debit-only PAY lines
            is_pay_debit = (
                ref.upper().startswith("PAY-")
                and dr > 0
                and cr == 0
                and r.get("AccountID") in allowed_accounts   # ✅ IMPORTANT
            )

            if not is_pay_debit:
                # normalize numeric types
                r["DR"] = dr
                r["CR"] = cr
                out.append(r)
                i += 1
                continue

            key_date = r.get("VoucherDate")
            key_ref = ref

            total_dr = dr
            total_cr = cr

            # Description base (remove "(Advance)" if present)
            base_desc = (r.get("Description") or "").replace(" (Advance)", "").strip()

            # Track how much was advance (for label only)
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
                    and r2.get("AccountID") != r.get("AccountID")   # ✅ KEY FIX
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
    partner_type = (request.form.get('partnerType') if request.method == 'POST'
                    else request.args.get('partnerType', 'Customer'))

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

    # Show report ONLY when form is submitted
    show_report = (request.method == 'POST')

    # Handle filters
    filters = request.form if request.method == 'POST' else request.args
    partner_type = filters.get('partnerType', 'Customer').strip()
    partner_id = filters.get('partners', '').strip()
    dc_rr_no = filters.get('dc_rr_no', 'All').strip()

    date_range = filters.get('dateRange', '').strip()
    df_text = filters.get('dateFrom', '').strip()
    dt_text = filters.get('dateTo', '').strip()
    page = int(request.args.get('page', 1))

    # Fetch DC/RR options for the filter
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
        """
        params.extend([PARTNER_TYPE_MAP.get(partner_type, 10)])

        # AccountID filter
        query += " AND (l.AccountID = ? OR jv.JVId IS NOT NULL)"
        params.append(10009)

    else:  # Supplier
        query = """
            SELECT 
                l.VoucherDate,
                FORMAT(l.VoucherDate, 'dd-MMM-yy') AS DisplayDate,
                l.AccountID,
                -- Ref No Logic (JV first)
                CASE
                    WHEN jv.JVId IS NOT NULL THEN jv.JVNumber
                    ELSE l.VoucherNo
                END AS ReferenceID,

                -- Description Logic (JV first)
                CASE
                    WHEN jv.JVId IS NOT NULL THEN l.Description

                    WHEN ISNULL(l.CreditAmount,0) = 0 
                        AND ISNULL(l.DebitAmount,0) > 0 
                    THEN
                        ISNULL((
                            SELECT STRING_AGG(pyb.Description, ', ')
                            FROM Payable pyb
                            WHERE pyb.PayableID = l.ReferenceID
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

            WHERE p.PartnerTypeID = ?
            AND (l.AccountID IN (20002, 10008, 10026) OR jv.JVId IS NOT NULL)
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

    # --- Date filtering ---
    if df_text and dt_text and df_text != 'N/A' and dt_text != 'N/A':
        try:
            df = datetime.strptime(df_text, '%d/%m/%Y').date()
            dt = datetime.strptime(dt_text, '%d/%m/%Y').date()
            query += " AND CAST(l.VoucherDate AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])
        except ValueError:
            flash("Invalid date format. Use YYYY-MM-DD.", "error")

    elif date_range and date_range not in ('allDates', 'na', '', None):
        if date_range == 'today':
            query += " AND CAST(l.VoucherDate AS DATE) = ?"
            params.append(today)

        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND CAST(l.VoucherDate AS DATE) BETWEEN ? AND ?"
            params.extend([week_start, today])

        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND CAST(l.VoucherDate AS DATE) BETWEEN ? AND ?"
            params.extend([month_start, today])

        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND CAST(l.VoucherDate AS DATE) BETWEEN ? AND ?"
            params.extend([year_start, today])

    query += " ORDER BY l.VoucherDate, l.VoucherNo"

    try:
        # Pagination
        count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
        pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)
        rows = pagination_result['results'] or []

        # ✅ UI-only collapse for Supplier payments (PAY-xxx debit lines)
        # Only do it for Supplier (partner_type_id == 15) to avoid touching customer sales line logic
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

                # 2️⃣ If dateFrom exists, calculate previous transactions
                if df_text and df_text != 'N/A':
                    df = datetime.strptime(df_text, '%d/%m/%Y').date()

                    if partner_type_id == 14:  # Customer
                        account_ids = [10009]
                    else:  # Supplier
                        account_ids = [20002, 10008, 10026]

                    placeholders = ", ".join("?" for _ in account_ids)

                    cursor.execute(f"""
                        SELECT 
                            ISNULL(SUM(DebitAmount),0),
                            ISNULL(SUM(CreditAmount),0)
                        FROM Ledger
                        LEFT JOIN JournalVouchers jv ON jv.JVId = Ledger.ReferenceID
                        WHERE PartnerID = ?
                        AND (AccountID IN ({placeholders}) OR jv.JVId IS NOT NULL)
                        AND VoucherDate < ?
                    """, (int(partner_id), *account_ids, df))

                    pre_totals = cursor.fetchone()
                    total_dr = float(pre_totals[0] or 0)
                    total_cr = float(pre_totals[1] or 0)

                # 3️⃣ Final opening balance
                opening_balance = partner_ob + total_dr - total_cr

            except Exception as e:
                flash(f"Error calculating opening balance: {e}", "error")
                opening_balance = 0.0



        running_balance = opening_balance


        for row in rows:
            d = row.copy()
            d['DR'] = float(d.get('DR') or 0)
            d['CR'] = float(d.get('CR') or 0)
            running_balance += d['DR'] - d['CR']
            d['Balance'] = running_balance
            report_data.append(d)

        totals['DR'] = sum(d['DR'] for d in report_data)
        totals['CR'] = sum(d['CR'] for d in report_data)
        totals['Balance'] = report_data[-1]['Balance'] if report_data else opening_balance

        # Always show report after form submission
        if request.method == 'POST':
            show_report = True
        else:
            show_report = False


        partner_name = next((p[1] for p in partners if str(p[0]) == partner_id), 'All')
        selected_filters = {
            'partners': partner_id,
            'partnerName': partner_name,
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




@app.route('/reports/account_ledger', methods=['GET', 'POST'])
@login_required
def account_ledger():

    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template(
            'reports/account_ledger.html',
            accounts=[],
            report_data=[],
            selected_filters={},
            totals={'DR': Decimal(0), 'CR': Decimal(0), 'Balance': Decimal(0)},
            show_report=False
        )

    cursor = conn.cursor()

    # --------------------------------------------------
    # Load Accounts
    # --------------------------------------------------
    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        ORDER BY AccountName
    """)
    accounts = [{'AccountID': r[0], 'AccountName': r[1]} for r in cursor.fetchall()]

    # --------------------------------------------------
    # Defaults
    # --------------------------------------------------
    selected_filters = {
        'accountID': '',
        'accountName': '',
        'dateRange': 'allDates',
        'dateFrom': 'N/A',
        'dateTo': 'N/A',
        'openingBalance': Decimal(0)
    }

    report_data = []
    totals = {'DR': Decimal(0), 'CR': Decimal(0), 'Balance': Decimal(0)}
    show_report = False

    # --------------------------------------------------
    # Handle POST
    # --------------------------------------------------
    if request.method == 'POST':

        filters = request.form

        account_id = filters.get('accountID')
        date_range = filters.get('dateRange', 'allDates')
        df_text = (filters.get('dateFrom') or '').strip()
        dt_text = (filters.get('dateTo') or '').strip()

        if not account_id:
            flash("Please select an account.", "warning")
            conn.close()
            return render_template(
                'reports/account_ledger.html',
                accounts=accounts,
                report_data=[],
                selected_filters=selected_filters,
                totals=totals,
                show_report=False
            )

        account_id = int(account_id)
        today = date.today()

        # --------------------------------------------------
        # Date Resolution (SAME LOGIC AS PARTY LEDGER)
        # --------------------------------------------------
        df = None
        dt = None

        # 1️⃣ Manual dates (highest priority)
        if df_text and dt_text and df_text != 'N/A' and dt_text != 'N/A':
            try:
                df = datetime.strptime(df_text, '%d/%m/%Y').date()
                dt = datetime.strptime(dt_text, '%d/%m/%Y').date()
            except ValueError:
                flash("Invalid date format. Use DD/MM/YYYY.", "error")

        # 2️⃣ Preset ranges
        elif date_range and date_range not in ('allDates', 'na', '', None):
            if date_range == 'today':
                df = dt = today

            elif date_range == 'thisWeek':
                df = today - timedelta(days=today.weekday())
                dt = today

            elif date_range == 'thisMonth':
                df = today.replace(day=1)
                dt = today

            elif date_range == 'thisYear':
                df = today.replace(month=1, day=1)
                dt = today

        # --------------------------------------------------
        # Opening Balance
        # --------------------------------------------------
        if df:
            cursor.execute("""
                SELECT 
                    ISNULL(SUM(DebitAmount),0) - ISNULL(SUM(CreditAmount),0)
                FROM Ledger
                WHERE AccountID = ?
                AND VoucherDate < ?
            """, (account_id, df))
        else:
            cursor.execute("""
                SELECT 
                    ISNULL(SUM(DebitAmount),0) - ISNULL(SUM(CreditAmount),0)
                FROM Ledger
                WHERE AccountID = ?
            """, (account_id,))

        opening_balance = Decimal(cursor.fetchone()[0] or 0)
        running_balance = Decimal(opening_balance)

        # --------------------------------------------------
        # Ledger Query
        # --------------------------------------------------
        query = """
            SELECT
                FORMAT(VoucherDate,'dd-MMM-yy') AS DisplayDate,
                ISNULL(VoucherNo, ReferenceID) AS ReferenceID,
                Description,
                ISNULL(DebitAmount,0) AS DR,
                ISNULL(CreditAmount,0) AS CR
            FROM Ledger
            WHERE AccountID = ?
        """
        params = [account_id]

        if df and dt:
            query += " AND CAST(VoucherDate AS DATE) BETWEEN ? AND ?"
            params.extend([df, dt])

        query += " ORDER BY VoucherDate, LedgerID"

        cursor.execute(query, params)
        rows = cursor.fetchall()

        # --------------------------------------------------
        # Build Report + Running Balance
        # --------------------------------------------------
        for r in rows:
            dr = Decimal(r[3] or 0)
            cr = Decimal(r[4] or 0)

            running_balance += (dr - cr)

            report_data.append({
                'DisplayDate': r[0],
                'ReferenceID': r[1],
                'Description': r[2],
                'DR': dr,
                'CR': cr,
                'Balance': running_balance
            })

        totals['DR'] = sum((r['DR'] for r in report_data), Decimal(0))
        totals['CR'] = sum((r['CR'] for r in report_data), Decimal(0))
        totals['Balance'] = running_balance

        account_name = next(
            (a['AccountName'] for a in accounts if a['AccountID'] == account_id),
            ''
        )

        selected_filters.update({
            'accountID': account_id,
            'accountName': account_name,
            'dateRange': date_range,
            'dateFrom': df_text if df_text else 'N/A',
            'dateTo': dt_text if dt_text else 'N/A',
            'openingBalance': opening_balance
        })

        show_report = True if report_data else False

    conn.close()

    return render_template(
        'reports/account_ledger.html',
        accounts=accounts,
        report_data=report_data,
        selected_filters=selected_filters,
        totals=totals,
        show_report=show_report
    )




@app.route('/get_partners/<partner_type>')
@login_required
def get_partners(partner_type):
    conn = get_db_connection()
    if not conn:
        return jsonify([])

    cursor = conn.cursor()
    PARTNER_TYPE_MAP = {
        'Customer': 14,
        'Supplier': 15
    }

    try:
        cursor.execute("""
            SELECT PartnerID, PartnerName
            FROM Partners
            WHERE PartnerTypeID = ?
            ORDER BY PartnerName
        """, PARTNER_TYPE_MAP.get(partner_type, 14))
        partners = cursor.fetchall()
        conn.close()
        return jsonify([{'id': p[0], 'name': p[1]} for p in partners])
    except Exception:
        conn.close()
        return jsonify([])



@app.route('/reports/customer_statement_inv_detail', methods=['GET', 'POST'])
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
@app.route('/reports/customer_list_reports', methods=['GET', 'POST'])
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
        st_opt = st_opt.strip().lower()
        mapped = status_map.get(st_opt)


        base_query = """
            SELECT
                PartnerID AS [Account Code],
                PartyOldCode AS [Old Party Code],
                PartnerName AS Name,
                PartyOldCode AS [Category Code],
                ContactNo AS [Contact Number],
                City AS City,
                Address AS Address,
                Email AS Email
            FROM Partners
            WHERE PartnerTypeID = (
                SELECT ParameterID FROM Parameter
                WHERE ParameterCategory='Partner Type' AND ParameterName='Customer'
            )
        """
        params = []
        if mapped:
            base_query += " AND StatusID = (SELECT ParameterID FROM Parameter WHERE ParameterCategory='Status' AND ParameterName=?)"
            params.append(mapped)

        base_query += " ORDER BY PartnerName"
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

@app.route('/reports/customer-performance', methods=['GET', 'POST'])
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


@app.route('/reports/customer-opening-balance', methods=['GET', 'POST'])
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



@app.route('/reports/purchase-order-by-date', methods=['GET', 'POST'])
@login_required
def purchase_order_date():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/purchase_order_date.html', 
                              suppliers=[], 
                              report_data=[], 
                              selected_filters={}, 
                              totals={}, 
                              show_report=False)

    cursor = conn.cursor()

    # Default values
    default_filters = {
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': ''
    }
    default_totals = {
        'Sub Total': 0.00,
        'Total': 0.00,
        'Balance': 0.00
    }

    filters = request.form if request.method == 'POST' else request.args
    date_range = filters.get('dateRange', '').strip()
    date_from = filters.get('dateFrom', '').strip()
    date_to = filters.get('dateTo', '').strip()

    query = """
        SELECT 
        p.InvoiceNo AS [Bill No.],
        CONVERT(VARCHAR, p.Date, 23) AS [Date],
        partner.PartnerName AS [Supplier],
        prod.ProductName AS [Item],  
        pd.Quantity,
        pd.UnitPrice,
        pd.DiscountAmount AS [Discount],
        ISNULL(pd.Quantity, 0) * ISNULL(pd.UnitPrice, 0) - ISNULL(pd.DiscountAmount, 0) AS [SubTotal],
        ISNULL(p.TotalAmount, 0) AS [Total],
        ISNULL(p.BalanceAmount, 0) AS [Balance]
        FROM Purchase p
        LEFT JOIN PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
        LEFT JOIN Partners partner ON p.PartnerID = partner.PartnerID
        LEFT JOIN Products prod ON pd.ProductID = prod.ProductID
        WHERE 1 = 1
    """
    params = []
    today = datetime.now().date()

    if date_range and date_range != 'selectDate' and date_range != 'allDates':
        if date_range == 'today':
            query += " AND CAST(p.Date AS DATE) = ?"
            params.append(today)
            date_from = date_to = today.strftime('%Y-%m-%d')

        elif date_range in ['thisWeek', 'weekToDate']:
            week_start = today - timedelta(days=today.weekday())
            query += " AND CAST(p.Date AS DATE) >= ?"
            params.append(week_start)
            date_from = week_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')

        elif date_range in ['thisMonth', 'monthToDate']:
            month_start = today.replace(day=1)
            query += " AND CAST(p.Date AS DATE) >= ?"
            params.append(month_start)
            date_from = month_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')

        elif date_range in ['thisYear', 'yearToDate']:
            year_start = today.replace(month=1, day=1)
            query += " AND CAST(p.Date AS DATE) >= ?"
            params.append(year_start)
            date_from = year_start.strftime('%Y-%m-%d')
            date_to = today.strftime('%Y-%m-%d')
        elif date_range == 'lastMonth':
            first_of_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            last_of_last_month = today.replace(day=1) - timedelta(days=1)
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([first_of_last_month, last_of_last_month])
            date_from = first_of_last_month.strftime('%Y-%m-%d')
            date_to = last_of_last_month.strftime('%Y-%m-%d')

        elif date_range == 'lastMonthToDate':
            first_of_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            same_day_last_month = first_of_last_month + timedelta(days=today.day - 1)
            # Make sure we don't go past the actual end of last month
            last_of_last_month = today.replace(day=1) - timedelta(days=1)
            if same_day_last_month > last_of_last_month:
                same_day_last_month = last_of_last_month
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([first_of_last_month, same_day_last_month])
            date_from = first_of_last_month.strftime('%Y-%m-%d')
            date_to = same_day_last_month.strftime('%Y-%m-%d')


    elif date_range == 'selectDate' and date_from and date_to:
        try:
            date_from_dt = datetime.strptime(date_from, '%Y-%m-%d').date()
            date_to_dt = datetime.strptime(date_to, '%Y-%m-%d').date()
            query += " AND CAST(p.Date AS DATE) BETWEEN ? AND ?"
            params.extend([date_from_dt, date_to_dt])
        except ValueError:
            flash("Invalid date format. Use YYYY-MM-DD.", "error")
            date_from = date_to = ''

    query += " ORDER BY p.Date DESC"

    # Detect if we should show report (POST or filters in GET)
    show_report = request.method == 'POST' or any([
        request.args.get('page'),
        request.args.get('dateFrom'),
        request.args.get('dateTo'),
        request.args.get('dateRange'),
    ])

    if show_report:
        try:
            page = int(request.args.get('page', 1))
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)

            report_data = pagination_result['results']

            totals = {
                'Sub Total': sum(float(row['SubTotal']) if row['SubTotal'] is not None else 0.0 for row in report_data),
                'Total': sum(float(row['Total']) if row['Total'] is not None else 0.0 for row in report_data),
                'Balance': sum(float(row['Balance']) if row['Balance'] is not None else 0.0 for row in report_data)
            }

            selected_filters = {
                'dateRange': date_range if date_range else 'selectDate',
                'dateFrom': date_from or '',
                'dateTo': date_to or ''
            }

            conn.close()
            return render_template('reports/purchase_order_date.html',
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
    return render_template('reports/purchase_order_date.html',
                           report_data=[],
                           selected_filters=default_filters,
                           totals=default_totals,
                           show_report=False,
                           page=1,
                           total_pages=1,
                           total_records=0,
                           start_index=0,
                           end_index=0)


from decimal import Decimal
@app.route('/reports/purchase-order-by-supplier', methods=['GET', 'POST'])
@login_required
def purchase_order_supplier():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/purchase_order_supplier.html', 
                              suppliers=[], 
                              report_data=[], 
                              selected_filters={}, 
                              totals={}, 
                              show_report=False)

    cursor = conn.cursor()

    # Fetch suppliers with PartnerTypeID = 15
    cursor.execute("SELECT PartnerID, PartnerName FROM Partners WHERE PartnerTypeID = 15")
    suppliers = cursor.fetchall()

    default_filters = {
        'dateRange': 'selectDate',
        'dateFrom': '',
        'dateTo': '',
        'supplier': ''
    }

    default_totals = {
        'Sub Total': Decimal('0.00'),
        'Total': Decimal('0.00'),
        'Balance': Decimal('0.00')
    }

    report_data = []
    totals = default_totals.copy()
    show_report = False
    selected_filters = default_filters.copy()

    filters = request.form if request.method == 'POST' else request.args

    date_range = filters.get('dateRange', '').strip()
    date_from = filters.get('dateFrom', '').strip()
    date_to = filters.get('dateTo', '').strip()
    supplier_id = filters.get('supplier', '').strip()

    selected_filters.update({
        'dateRange': date_range,
        'dateFrom': date_from,
        'dateTo': date_to,
        'supplier': int(supplier_id) if supplier_id else ''
    })

    query = """
        SELECT 
            p.InvoiceNo AS [Bill No.],
            CONVERT(VARCHAR, p.Date, 23) AS [Date],
            prod.ProductName AS [Item],
            pd.Quantity,
            pd.UnitPrice,
            pd.DiscountAmount AS [Discount],
            ISNULL(pd.Quantity, 0) * ISNULL(pd.UnitPrice, 0) - ISNULL(pd.DiscountAmount, 0) AS [SubTotal],
            ISNULL(p.TotalAmount, 0) AS [Total],
            ISNULL(p.BalanceAmount, 0) AS [Balance]
        FROM Purchase p
        LEFT JOIN PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
        LEFT JOIN Partners partner ON p.PartnerID = partner.PartnerID
        LEFT JOIN Products prod ON pd.ProductID = prod.ProductID
        WHERE 1 = 1
    """

    params = []

    # Supplier filter
    if supplier_id:
        query += " AND p.PartnerID = ?"
        params.append(supplier_id)

    # Date filter
    today = datetime.now().date()

    if date_range and date_range != 'selectDate' and date_range != 'allDates':
        if date_range == 'today':
            query += " AND CAST(p.Date AS DATE) = ?"
            params.append(today)
            selected_filters['dateFrom'] = selected_filters['dateTo'] = today.strftime('%Y-%m-%d')

        elif date_range in ['thisWeek', 'weekToDate']:
            week_start = today - timedelta(days=today.weekday())
            query += " AND p.Date >= ?"
            params.append(week_start)

            if date_range == 'weekToDate':
                query += " AND p.Date <= ?"
                params.append(today)

            selected_filters['dateFrom'] = week_start.strftime('%Y-%m-%d')
            selected_filters['dateTo'] = today.strftime('%Y-%m-%d')

        elif date_range == 'thisMonth':
            first_day = today.replace(day=1)
            query += " AND p.Date >= ?"
            params.append(first_day)
            selected_filters['dateFrom'] = first_day.strftime('%Y-%m-%d')
            selected_filters['dateTo'] = today.strftime('%Y-%m-%d')

        elif date_range == 'monthToDate':
            first_day = today.replace(day=1)
            query += " AND p.Date >= ? AND p.Date <= ?"
            params.extend([first_day, today])
            selected_filters['dateFrom'] = first_day.strftime('%Y-%m-%d')
            selected_filters['dateTo'] = today.strftime('%Y-%m-%d')

        elif date_range == 'thisYear':
            first_day = today.replace(month=1, day=1)
            query += " AND p.Date >= ?"
            params.append(first_day)
            selected_filters['dateFrom'] = first_day.strftime('%Y-%m-%d')
            selected_filters['dateTo'] = today.strftime('%Y-%m-%d')

        elif date_range == 'yearToDate':
            first_day = today.replace(month=1, day=1)
            query += " AND p.Date >= ? AND p.Date <= ?"
            params.extend([first_day, today])
            selected_filters['dateFrom'] = first_day.strftime('%Y-%m-%d')
            selected_filters['dateTo'] = today.strftime('%Y-%m-%d')
        elif date_range == 'lastMonth':
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            last_day_last_month = today.replace(day=1) - timedelta(days=1)
            query += " AND p.Date >= ? AND p.Date <= ?"
            params.extend([first_day_last_month, last_day_last_month])
            selected_filters['dateFrom'] = first_day_last_month.strftime('%Y-%m-%d')
            selected_filters['dateTo'] = last_day_last_month.strftime('%Y-%m-%d')

        elif date_range == 'lastMonthToDate':
            first_day_last_month = (today.replace(day=1) - timedelta(days=1)).replace(day=1)
            same_day_last_month = first_day_last_month + timedelta(days=today.day - 1)
            # Ensure we don't go past last month’s end
            last_day_last_month = today.replace(day=1) - timedelta(days=1)
            end_date = min(same_day_last_month, last_day_last_month)

            query += " AND p.Date >= ? AND p.Date <= ?"
            params.extend([first_day_last_month, end_date])
            selected_filters['dateFrom'] = first_day_last_month.strftime('%Y-%m-%d')
            selected_filters['dateTo'] = end_date.strftime('%Y-%m-%d')


    elif date_range == 'selectDate' and date_from and date_to:
        query += " AND p.Date BETWEEN ? AND ?"
        params.extend([date_from, date_to])

    query += " ORDER BY p.Date DESC"

    show_report = request.method == 'POST' or request.args.get('page')

    if show_report:
        try:
            page = int(request.args.get('page', 1))
            count_query = f"SELECT COUNT(*) FROM ({query.rsplit('ORDER BY', 1)[0]}) AS subquery"
            pagination_result = paginate_query(cursor, query, count_query, params, page, per_page=50)

            report_data = pagination_result['results']

            for row in report_data:
                totals['Sub Total'] += row['SubTotal'] or 0
                totals['Total'] += row['Total'] or 0
                totals['Balance'] += row['Balance'] or 0

            return render_template('reports/purchase_order_supplier.html',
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

    return render_template('reports/purchase_order_supplier.html',
                           suppliers=suppliers,
                           report_data=[],
                           selected_filters=selected_filters,
                           totals=default_totals,
                           show_report=False,
                           page=1,
                           total_pages=1,
                           total_records=0,
                           start_index=0,
                           end_index=0)


@app.route('/reports/purchase-order-summary-by-product', methods=['GET', 'POST'])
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



@app.route('/reports/purchase-order-summary-by-supplier', methods=['GET', 'POST'])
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
@app.route('/reports/supplier-list', methods=['GET', 'POST'])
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



@app.route('/reports/supplier-opening-balance', methods=['GET', 'POST'])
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



@app.route('/reports/supplier-statement-bill-detail', methods=['GET', 'POST'])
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

@app.route('/reports/supplier-statement', methods=['GET', 'POST'])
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

@app.route('/reports/purchase-bill-by-date', methods=['GET'])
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

@app.route('/reports/purchase-bill-by-supplier', methods=['GET', 'POST'])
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



@app.route('/reports/supplier-performance', methods=['GET', 'POST'])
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


@app.route('/reports/bill-payment-date', methods=['GET', 'POST'])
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




@app.route('/reports/bill-payment-supplier', methods=['GET', 'POST'])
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


@app.route('/reports/unpaid-sale-inv-customer', methods=['GET', 'POST'])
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





@app.route('/reports/part-paid-sale-inv-customer', methods=['GET', 'POST'])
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


@app.route('/reports/sale_recovery_date', methods=['GET', 'POST'])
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



@app.route('/reports/sale_recovery_customer', methods=['GET', 'POST'])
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





@app.route('/reports/sale_recovery_inv_detail_date', methods=['GET', 'POST'])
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



@app.route('/reports/aged-debtors-detail-date', methods=['GET', 'POST'])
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


@app.route('/reports/aged-debtors-detail-customer', methods=['GET', 'POST'])
@login_required
def aged_debtors_detail_customer():
    # ─── 1) Load dropdowns ───────────────────────────
    conn = get_db_connection()
    cursor = conn.cursor()

    # Customers (all customers initially)
    cursor.execute("""
        SELECT PartnerID, PartnerName, City, CategoryCode
        FROM Partners
        WHERE PartnerTypeID = 14
        ORDER BY PartnerName
    """)
    customers = cursor.fetchall()

    # Salesmen / Employees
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
    totals = {k: 0 for k in ('OpeningBalance', 'Balance', '4 Days', '10 Days', '20 Days', '30 Days', '60 Days', '90 Days', 'Above 90')}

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
        salesman_id = request.form.get('salesmanId', 'all')  # employee selected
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

        # ─── Update selected_filters ─────────────────
        selected_filters.update(
            customerId=cust_id,
            locationId=loc_id,
            salesmanId=salesman_id,
            cityId=city_id,
            dateRange=preset
        )

        if df and dt:
            selected_filters.update(dateFrom=df, dateTo=dt)
            selected_filters['dateFromDisplay'] = datetime.strptime(df, '%Y-%m-%d').strftime('%d/%m/%Y')
            selected_filters['dateToDisplay'] = datetime.strptime(dt, '%Y-%m-%d').strftime('%d/%m/%Y')

        # Filter Names for Header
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
        # NOTE:
        # - LEFT JOIN stays intact so ALL customers appear
        # - Sales filters stay inside JOIN (not WHERE)
        # - We DO NOT filter out 0-balance rows anymore
        sql = """
            SELECT
                p.PartnerName AS Customer,
                p.PartyOldCode AS Code,
                CAST(ISNULL(p.OpeningBalance, 0) AS decimal(18,2)) AS OpeningBalance,

                CAST(
                    ISNULL(p.OpeningBalance, 0) + ISNULL(SUM(ISNULL(s.BalanceAmount, 0)), 0)
                AS decimal(18,2)) AS Balance,

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) <= 4
                          THEN ISNULL(s.BalanceAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS [4 Days],

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 5 AND 10
                          THEN ISNULL(s.BalanceAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS [10 Days],

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 11 AND 20
                          THEN ISNULL(s.BalanceAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS [20 Days],

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 21 AND 30
                          THEN ISNULL(s.BalanceAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS [30 Days],

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 31 AND 60
                          THEN ISNULL(s.BalanceAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS [60 Days],

                CAST(ISNULL(SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) BETWEEN 61 AND 90
                          THEN ISNULL(s.BalanceAmount,0) ELSE 0 END), 0) AS decimal(18,2)) AS [90 Days],

                CAST(
                    ISNULL(p.OpeningBalance, 0) +
                    ISNULL(SUM(CASE WHEN DATEDIFF(day, s.InvoiceDate, GETDATE()) > 90
                              THEN ISNULL(s.BalanceAmount,0) ELSE 0 END), 0)
                AS decimal(18,2)) AS [Above 90]

            FROM Partners p
            LEFT JOIN Sales s
                ON p.PartnerID = s.PartnerID
                AND ISNULL(s.BalanceAmount, 0) > 0
        """

        params = []

        # Sales-related filters go into JOIN (so customers still show even with no sales)
        if df and dt:
            sql += " AND s.InvoiceDate BETWEEN ? AND ?\n"
            params += [df, dt]

        if loc_id != 'all' and str(loc_id).isdigit():
            sql += " AND s.VicinityID = ?\n"
            params.append(int(loc_id))

        # Partner filters go in WHERE
        sql += " WHERE p.PartnerTypeID = 14\n"

        if cust_id != 'all' and str(cust_id).isdigit():
            sql += " AND p.PartnerID = ?\n"
            params.append(int(cust_id))

        # City filter
        if city_id != 'all' and str(city_id).isdigit():
            sql += " AND TRY_CONVERT(int, p.City) = ?\n"
            params.append(int(city_id))

        # Salesman filter (Partners.CategoryCode ↔ Employees.Position)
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
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(cols, r)) for r in rows]

        # ✅ IMPORTANT CHANGE:
        # Do NOT remove 0 rows.
        # (This is why previously only “amount” parties were appearing.)
        # report_data = [r for r in report_data if (r.get('Balance') or 0) != 0]

        # Calculate totals for footer (includes 0 and negatives)
        for b in totals:
            totals[b] = sum((r.get(b) or 0) for r in report_data)

        # Optional: Filter customer dropdown AFTER post if salesman chosen (UI-only)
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

@app.route('/reports/aged-debtors-summary', methods=['GET', 'POST'])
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


@app.route('/reports/customers-balances-summary', methods=['GET', 'POST'])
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



@app.route('/reports/customers-activity-summary', methods=['GET', 'POST'])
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



@app.route('/reports/sale_recovery_inv_data', methods=['GET', 'POST'])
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


@app.route('/reports/combine-acc-balance-summary', methods=['GET', 'POST'])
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


@app.route('/reports/combine-acc-activity-summary', methods=['GET', 'POST'])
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


@app.route('/reports/unpaid-supplier-bill-date', methods=['GET', 'POST'])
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


@app.route('/reports/part-paid-supplier-bill-date', methods=['GET', 'POST'])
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


@app.route('/reports/part-paid-supplier-bill-supplier', methods=['GET', 'POST'])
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



@app.route('/reports/supplier-payments-date', methods=['GET', 'POST'])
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


@app.route('/reports/supplier-payments-supplier', methods=['GET', 'POST'])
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



@app.route('/reports/unallocated-supplier-payments-date', methods=['GET', 'POST'])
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


@app.route('/reports/unallocated-supplier-payments-supplier', methods=['GET', 'POST'])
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



@app.route('/reports/aged-creditors-detail-date', methods=['GET', 'POST'])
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


@app.route('/reports/aged-creditors-detail-supplier', methods=['GET', 'POST'])
@login_required
def aged_creditors_detail_supplier():
    # ─── 1) Load dropdowns ───────────────────────────
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT PartnerID, PartnerName, City FROM Partners WHERE PartnerTypeID = 15")
    suppliers = cursor.fetchall()

    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity")
    locations = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()
    conn.close()

    # ─── defaults ────────────────────────────────────
    show_report = False
    report_data = []
    totals = {k: 0 for k in ('Balance','4 Days','10 Days','20 Days','30 Days','60 Days','90 Days','Above 90')}
    selected_filters = {
        'supplierId':'all','locationId':'all','cityId':'all','dateRange':'allDates',
        'dateFrom':'','dateTo':'',
        'supplierName':'All Suppliers','locationName':'All Locations','cityName':'All Cities',
        'dateFromDisplay':'','dateToDisplay':''
    }

    if request.method == 'POST':
        show_report = True
        supp_id = request.form.get('supplierId','all')
        loc_id  = request.form.get('locationId','all')
        city_id = request.form.get('cityId','all')
        preset  = request.form.get('dateRange','allDates')
        df = request.form.get('dateFrom','').strip() or None
        dt = request.form.get('dateTo','').strip() or None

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

        # ─── Update selected_filters ─────────────────
        selected_filters.update(supplierId=supp_id, locationId=loc_id, cityId=city_id, dateRange=preset)
        if df and dt:
            selected_filters.update(dateFrom=df, dateTo=dt)
            selected_filters['dateFromDisplay'] = datetime.strptime(df,'%Y-%m-%d').strftime('%d/%m/%Y')
            selected_filters['dateToDisplay']   = datetime.strptime(dt,'%Y-%m-%d').strftime('%d/%m/%Y')
        if supp_id != 'all':
            selected_filters['supplierName'] = next((n for (pid,n,_) in suppliers if str(pid)==supp_id), "Selected Supplier")
        if loc_id != 'all':
            selected_filters['locationName'] = next((n for (vid,n) in locations if str(vid)==loc_id), "Selected Location")
        if city_id != 'all':
            selected_filters['cityName'] = next((n for (cid,n) in cities if str(cid)==city_id), "Selected City")

        # ─── Build query ─────────────────────────────
        sql = """
            SELECT
              p.PartnerName AS Supplier,
              p.PartyOldCode AS Code,
              SUM(s.BalanceAmount) AS Balance,
              SUM(CASE WHEN DATEDIFF(day,s.InvoiceDate,GETDATE()) <= 4 THEN s.BalanceAmount ELSE 0 END) AS [4 Days],
              SUM(CASE WHEN DATEDIFF(day,s.InvoiceDate,GETDATE()) BETWEEN 5 AND 10 THEN s.BalanceAmount ELSE 0 END) AS [10 Days],
              SUM(CASE WHEN DATEDIFF(day,s.InvoiceDate,GETDATE()) BETWEEN 11 AND 20 THEN s.BalanceAmount ELSE 0 END) AS [20 Days],
              SUM(CASE WHEN DATEDIFF(day,s.InvoiceDate,GETDATE()) BETWEEN 21 AND 30 THEN s.BalanceAmount ELSE 0 END) AS [30 Days],
              SUM(CASE WHEN DATEDIFF(day,s.InvoiceDate,GETDATE()) BETWEEN 31 AND 60 THEN s.BalanceAmount ELSE 0 END) AS [60 Days],
              SUM(CASE WHEN DATEDIFF(day,s.InvoiceDate,GETDATE()) BETWEEN 61 AND 90 THEN s.BalanceAmount ELSE 0 END) AS [90 Days],
              SUM(CASE WHEN DATEDIFF(day,s.InvoiceDate,GETDATE()) > 90 THEN s.BalanceAmount ELSE 0 END) AS [Above 90]
            FROM Purchase s
            JOIN Partners p ON s.PartnerID = p.PartnerID
            WHERE p.PartnerTypeID = 15 AND s.BalanceAmount > 0
        """
        params = []

        if df and dt:
            sql += " AND s.InvoiceDate BETWEEN ? AND ?"
            params += [df, dt]
        if supp_id != 'all':
            sql += " AND p.PartnerID = ?"
            params.append(int(supp_id))
        if loc_id != 'all':
            sql += " AND s.VicinityID = ?"
            params.append(int(loc_id))
        if city_id != 'all':
            sql += " AND p.City = ?"  # Filter by city in Partners table
            params.append(int(city_id))

        sql += " GROUP BY p.PartnerName, p.PartyOldCode ORDER BY p.PartnerName"

        # ─── Execute query ──────────────────────────
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(sql, params)
        cols = [c[0] for c in cursor.description]
        rows = cursor.fetchall()
        conn.close()

        report_data = [dict(zip(cols,r)) for r in rows]
        for k in totals:
            totals[k] = sum(r[k] for r in report_data)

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


@app.route('/reports/supplier-balance-summary', methods=['GET', 'POST'])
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



@app.route('/reports/product-list', methods=['GET', 'POST'])
@login_required
def product_list_reports():
    if request.method == 'POST':
        # Process any form data if needed
        category = request.form.get('category')

        # Fetch product list data from the database
        # Example: products = fetch_product_list(category)

        return render_template('reports/product_list_reports.html', category=category)

    return render_template('reports/product_list_reports.html')




@app.route('/reports/product-list', methods=['GET', 'POST'])
@login_required
def product_list_reports_view():  # ✅ Unique function name
    if request.method == 'POST':
        category = request.form.get('category')
        return render_template('reports/product_list_reports.html', category=category)
    return render_template('reports/product_list_reports.html')








@app.route('/reports/product-sale-detail-date', methods=['GET', 'POST'])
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

    report_data = []
    show_report = False
    selected_product = None
    date_from = None
    date_to = None

    if request.method == 'POST':

        product_id = request.form.get('products')
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Product must be selected
        if not product_id:
            flash("Please select a product to run the report.", "error")
            conn.close()
            return render_template(
                'reports/product_sale_detail_date.html',
                products=products,
                report_data=[],
                show_report=False
            )

        selected_product = product_id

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
        """

        params = [product_id]

        if date_from and date_to:
            query += " AND s.InvoiceDate BETWEEN ? AND ?"
            params.extend([date_from, date_to])

        query += " ORDER BY s.InvoiceDate DESC"

        cursor.execute(query, params)
        report_data = cursor.fetchall()

        show_report = True

    conn.close()

    return render_template(
        'reports/product_sale_detail_date.html',
        products=products,
        report_data=report_data,
        show_report=show_report,
        selected_product=selected_product,
        date_from=date_from,
        date_to=date_to
    )




@app.route('/reports/product-purchase-detail-date', methods=['GET', 'POST'])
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
                (pd.Quantity * pd.UnitPrice) AS Total
            FROM Purchase p
            JOIN PurchaseDetails pd ON p.PurchaseID = pd.PurchaseID
            JOIN Products pr ON pd.ProductID = pr.ProductID
            JOIN Partners prt ON p.PartnerID = prt.PartnerID
            WHERE pr.ProductID = ?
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



@app.route('/reports/product-sale-purchase-summary', methods=['GET', 'POST'])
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


@app.route('/reports/bank-sales-receipt', methods=['GET', 'POST'])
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


@app.route('/reports/supplier-payments', methods=['GET', 'POST'])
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


@app.route('/reports/bank-receipts', methods=['GET', 'POST'])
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


@app.route('/reports/bank-payments', methods=['GET', 'POST'])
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


@app.route('/reports/bank-balances', methods=['GET', 'POST'])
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


@app.route('/reports/bank-transfers', methods=['GET', 'POST'])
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


@app.route('/reports/bank-activity', methods=['GET', 'POST'])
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


@app.route('/reports/bank-activity-summary', methods=['GET', 'POST'])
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


@app.route('/reports/bank-reconciled-items', methods=['GET', 'POST'])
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


@app.route('/reports/bank-unreconciled-items', methods=['GET', 'POST'])
@login_required
def bank_unreconciled_items():
    if request.method == 'POST':
        # Extract form data
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch unreconciled items data (replace with actual query)
        # Example: unreconciled_data = fetch_bank_unreconciled_items(date_from, date_to)

        return render_template('reports/bank_unreconciled_items.html', 
                               date_from=date_from, 
                               date_to=date_to)

    return render_template('reports/bank_unreconciled_items.html')
    

@app.route('/reports/hatch-sale-detail', methods=['GET', 'POST'])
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
        LEFT JOIN Employees E ON S.EmployeeID = E.EmployeeID 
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



@app.route('/reports/electricity-expense', methods=['GET', 'POST'])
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

    query = """
        SELECT 
            e.LegacyVoucherNo AS VoucherNo,
            e.ExpenseDate     AS [Date],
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
            query += " AND e.ExpenseDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND e.ExpenseDate >= ?"
            params.append(df)
        elif dt:
            query += " AND e.ExpenseDate <= ?"
            params.append(dt)

    query += """
       GROUP BY e.LegacyVoucherNo, e.ExpenseDate, v.VicinityName
       ORDER BY e.ExpenseDate DESC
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


@app.route('/reports/rent-expense', methods=['GET', 'POST'])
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

    # ✅ AccountID = 80013 for Rent Expense
    query = """
        SELECT 
            e.LegacyVoucherNo AS VoucherNo,
            e.ExpenseDate     AS [Date],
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
            query += " AND e.ExpenseDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND e.ExpenseDate >= ?"
            params.append(df)
        elif dt:
            query += " AND e.ExpenseDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, e.ExpenseDate
        ORDER BY e.ExpenseDate DESC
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


@app.route('/reports/balance-sheet', methods=['GET', 'POST'])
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


@app.route('/reports/income-statement', methods=['GET', 'POST'])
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

@app.route('/reports/nominal-activities', methods=['GET', 'POST'])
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


@app.route('/reports/journal-day-book', methods=['GET', 'POST'])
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


@app.route('/reports/nominal-acc-list', methods=['GET', 'POST'])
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


@app.route('/reports/user-list', methods=['GET', 'POST'])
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


from collections import OrderedDict


@app.route('/reports/trial-balance', methods=['GET', 'POST'])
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



@app.route('/reports/trial-balance-detail')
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




@app.route('/reports/main-acc-report', methods=['GET', 'POST'])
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

@app.route('/reports/main-acc-list', methods=['GET', 'POST'])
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


@app.route('/reports/party-code-list', methods=['GET', 'POST'])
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



@app.route('/reports/party-opening', methods=['GET', 'POST'])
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



@app.route('/reports/party-closing', methods=['GET', 'POST'])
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

    # Salesman dropdown (Employees with JobID = 1)
    cursor.execute("""
        SELECT EmployeeID, EmployeeName, Position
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

        date_from = request.form.get('dateFrom')  # kept for UI only
        date_to = request.form.get('dateTo')      # used for closing as-of
        selected_salesman_id = request.form.get('salesmanId', 'all')

        # UI meta
        if selected_salesman_id != 'all' and str(selected_salesman_id).isdigit():
            salesman_name, salesman_position = salesman_meta(selected_salesman_id)
            if not salesman_name:
                salesman_name = 'Selected Salesman'
        else:
            selected_salesman_id = 'all'
            salesman_name = 'All Salesmen'
            salesman_position = ''

        try:
            # ✅ Hybrid: Partner OpeningBalance + Ledger net (VoucherDate <= date_to)
            query = """
                WITH PartyNet AS (
                    SELECT
                        p.PartnerName,
                        p.PartyOldCode,
                        p.ContactNo,
                        ISNULL(p.OpeningBalance, 0) AS OpeningBalance,

                        -- Ledger net up to date_to (VoucherDate)
                        SUM(
                            CASE
                                WHEN COALESCE(l.VoucherDate, l.LedgerDate, l.[Date]) <= ?
                                THEN ISNULL(l.DebitAmount, 0) - ISNULL(l.CreditAmount, 0)
                                ELSE 0
                            END
                        ) AS LedgerNet
                    FROM Partners p
                    LEFT JOIN Ledger l
                        ON l.PartnerID = p.PartnerID
                    WHERE p.PartnerTypeID IN (14,15)
                      AND (
                            ? = 'all'
                            OR EXISTS (
                                SELECT 1
                                FROM Employees e
                                WHERE e.EmployeeID = ?
                                  AND LTRIM(RTRIM(ISNULL(e.Position,''))) = LTRIM(RTRIM(ISNULL(p.CategoryCode,'')))
                            )
                      )
                    GROUP BY p.PartnerName, p.PartyOldCode, p.ContactNo, p.OpeningBalance
                )
                SELECT
                    PartnerName,
                    PartyOldCode,
                    ContactNo,
                    OpeningBalance,

                    -- Closing = Opening + LedgerNet
                    CASE WHEN (OpeningBalance + LedgerNet) > 0 THEN (OpeningBalance + LedgerNet) ELSE 0 END AS DebitBalance,
                    CASE WHEN (OpeningBalance + LedgerNet) < 0 THEN ABS(OpeningBalance + LedgerNet) ELSE 0 END AS CreditBalance
                FROM PartyNet
                ORDER BY PartnerName;
            """

            emp_id_int = int(selected_salesman_id) if str(selected_salesman_id).isdigit() else 0
            params = [date_to, str(selected_salesman_id), emp_id_int]

            cursor.execute(query, params)
            rows = cursor.fetchall()
            cols = [c[0] for c in cursor.description]
            data = [dict(zip(cols, r)) for r in rows]

            # Optional: remove rows where everything is zero
            data = [
                r for r in data
                if (r.get('OpeningBalance') or 0) != 0
                or (r.get('DebitBalance') or 0) != 0
                or (r.get('CreditBalance') or 0) != 0
            ]

        except Exception as e:
            print(f"❌ Error fetching party closing report: {e}")
        finally:
            conn.close()

        return render_template(
            'reports/party_closing.html',
            salesmen=salesmen,
            selected_salesman_id=selected_salesman_id,
            salesman_name=salesman_name,
            salesman_position=salesman_position,
            date_from=date_from,
            date_to=date_to,
            data=data,
            report_run=True
        )

    # GET
    conn.close()
    return render_template(
        'reports/party_closing.html',
        salesmen=salesmen,
        selected_salesman_id='all',
        salesman_name='All Salesmen',
        salesman_position='',
        date_from=None,
        date_to=None,
        data=[],
        report_run=False
    )


@app.route('/reports/payment-detail', methods=['GET', 'POST'])
@login_required
def paymanet_detail():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch payment receipt detail data
        return render_template('reports/payment_detail.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/payment_detail.html')

@app.route('/reports/payment-voucher-detail', methods=['GET', 'POST'])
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
@app.route('/reports/payment-voucher', methods=['GET', 'POST'])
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


@app.route('/reports/trial-balance-report', methods=['GET', 'POST'])
@login_required
def trial_balance_report():
    from collections import defaultdict

    date_from = request.form.get('dateFrom', '')
    date_to   = request.form.get('dateTo', '')
    report    = []
    total_dr  = 0.0
    total_cr  = 0.0

    if request.method == 'POST' and date_from and date_to:
        conn   = get_db_connection()
        cursor = conn.cursor()

        sql = r"""
DECLARE @date_from date = ?;
DECLARE @date_to   date = ?;

;WITH
Open_ED AS (
  SELECT ed.AccountID, SUM(COALESCE(ed.DebitAmount,0)) AS Net
  FROM dbo.ExpenseDetail ed
  JOIN dbo.Expense e ON e.ExpenseID = ed.ExpenseID
  WHERE e.[Date] < @date_from
  GROUP BY ed.AccountID
),
Move_ED AS (
  SELECT ed.AccountID, SUM(COALESCE(ed.DebitAmount,0)) AS Net
  FROM dbo.ExpenseDetail ed
  JOIN dbo.Expense e ON e.ExpenseID = ed.ExpenseID
  WHERE e.[Date] >= @date_from AND e.[Date] <= @date_to
  GROUP BY ed.AccountID
),

Open_AR AS (
  SELECT r.AccountID, SUM(COALESCE(r.DebitAmount,0) - COALESCE(r.CreditAmount,0)) AS Net
  FROM dbo.Receivable r
  WHERE r.VoucherDate < @date_from
  GROUP BY r.AccountID
),
Move_AR AS (
  SELECT r.AccountID, SUM(COALESCE(r.DebitAmount,0) - COALESCE(r.CreditAmount,0)) AS Net
  FROM dbo.Receivable r
  WHERE r.VoucherDate >= @date_from AND r.VoucherDate <= @date_to
  GROUP BY r.AccountID
),
Open_AP AS (
  SELECT p.AccountID, SUM(COALESCE(p.DebitAmount,0) - COALESCE(p.CreditAmount,0)) AS Net
  FROM dbo.Payable p
  WHERE p.VoucherDate < @date_from
  GROUP BY p.AccountID
),
Move_AP AS (
  SELECT p.AccountID, SUM(COALESCE(p.DebitAmount,0) - COALESCE(p.CreditAmount,0)) AS Net
  FROM dbo.Payable p
  WHERE p.VoucherDate >= @date_from AND p.VoucherDate <= @date_to
  GROUP BY p.AccountID
),
Open_JV AS (
  SELECT jvd.AccountID, SUM(COALESCE(jvd.DebitAmount,0) - COALESCE(jvd.CreditAmount,0)) AS Net
  FROM dbo.JournalVoucherDetail jvd
  JOIN dbo.JournalVouchers jv ON jv.JVId = jvd.JVId
  WHERE jv.JVDate < @date_from
  GROUP BY jvd.AccountID
),
Move_JV AS (
  SELECT jvd.AccountID, SUM(COALESCE(jvd.DebitAmount,0) - COALESCE(jvd.CreditAmount,0)) AS Net
  FROM dbo.JournalVoucherDetail jvd
  JOIN dbo.JournalVouchers jv ON jv.JVId = jvd.JVId
  WHERE jv.JVDate >= @date_from AND jv.JVDate <= @date_to
  GROUP BY jvd.AccountID
),
Open_GL_Cash AS (
  SELECT l.AccountID,
         SUM(COALESCE(l.DebitAmount,0) - COALESCE(l.CreditAmount,0)) AS Net
  FROM dbo.Ledger l
  WHERE l.LedgerDate < @date_from
    AND l.AccountID = 10005
  GROUP BY l.AccountID
),
Move_GL_Cash AS (
  SELECT l.AccountID,
         SUM(COALESCE(l.DebitAmount,0) - COALESCE(l.CreditAmount,0)) AS Net
  FROM dbo.Ledger l
  WHERE l.LedgerDate >= @date_from AND l.LedgerDate <= @date_to
    AND l.AccountID = 10005
  GROUP BY l.AccountID
),
OpenRaw AS (
  SELECT AccountID, SUM(Net) AS Net FROM (
    SELECT * FROM Open_ED
    UNION ALL SELECT * FROM Open_AR
    UNION ALL SELECT * FROM Open_AP
    UNION ALL SELECT * FROM Open_JV
    UNION ALL SELECT * FROM Open_GL_Cash
  ) X GROUP BY AccountID
),
MoveRaw AS (
  SELECT AccountID, SUM(Net) AS Net FROM (
    SELECT * FROM Move_ED
    UNION ALL SELECT * FROM Move_AR
    UNION ALL SELECT * FROM Move_AP
    UNION ALL SELECT * FROM Move_JV
    UNION ALL SELECT * FROM Move_GL_Cash
  ) X GROUP BY AccountID
),
CloseSplit AS (
  SELECT COALESCE(o.AccountID, m.AccountID) AS AccountID,
         COALESCE(o.Net, 0) + COALESCE(m.Net, 0) AS CloseNet
  FROM OpenRaw o
  FULL OUTER JOIN MoveRaw m ON m.AccountID = o.AccountID
),
Own AS (
  SELECT c.AccountID,
         CASE WHEN cs.CloseNet >= 0 THEN cs.CloseNet ELSE 0 END AS OwnDr,
         CASE WHEN cs.CloseNet <  0 THEN -cs.CloseNet ELSE 0 END AS OwnCr
  FROM dbo.ChartOfAccounts c
  LEFT JOIN CloseSplit cs ON cs.AccountID = c.AccountID
),

-- ========= 2) CoA tree =========
Tree AS (
   SELECT c.AccountID, c.AccountName, c.Description, c.ParentAccountID,
          0 AS Level,
          CAST(RIGHT('000000'+CAST(c.AccountID AS varchar(6)),6) AS varchar(1024)) AS Path
   FROM dbo.ChartOfAccounts c
   WHERE c.ParentAccountID IS NULL
   UNION ALL
   SELECT ch.AccountID, ch.AccountName, ch.Description, ch.ParentAccountID,
          t.Level + 1,
          CAST(t.Path + '-' + RIGHT('000000'+CAST(ch.AccountID AS varchar(6)),6) AS varchar(1024))
   FROM dbo.ChartOfAccounts ch
   JOIN Tree t ON t.AccountID = ch.ParentAccountID
),
Flags AS (
  SELECT c.AccountID,
         CASE WHEN EXISTS (SELECT 1 FROM dbo.ChartOfAccounts cc WHERE cc.ParentAccountID = c.AccountID)
              THEN 0 ELSE 1 END AS IsPosting
  FROM dbo.ChartOfAccounts c
),

-- ========= 3) Virtual detail datasets =========

-- BANKS snapshot
BankRows AS (
  SELECT
    10006 AS ParentAccountID,
    'BANKS' AS GroupLabel,
    b.BankAccountNo AS AccountCode,
    b.BankName      AS DetailName,
    CASE WHEN COALESCE(b.CurrentBalance,0) >= 0
         THEN CAST(COALESCE(b.CurrentBalance,0) AS decimal(18,2))
         ELSE CAST(0 AS decimal(18,2)) END AS Dr,
    CASE WHEN COALESCE(b.CurrentBalance,0)  < 0
         THEN CAST(ABS(COALESCE(b.CurrentBalance,0)) AS decimal(18,2))
         ELSE CAST(0 AS decimal(18,2)) END AS Cr
  FROM dbo.Banks b
  WHERE COALESCE(b.CurrentBalance,0) <> 0
),

-- Customers under A/R (10009) using OldAccountName
CustMov AS (
  SELECT r.PartnerID, SUM(COALESCE(r.DebitAmount,0) - COALESCE(r.CreditAmount,0)) AS Net
  FROM dbo.Receivable r
  WHERE r.VoucherDate >= @date_from AND r.VoucherDate <= @date_to
  GROUP BY r.PartnerID
),
CustBal AS (
  SELECT
      p.PartnerID,
      p.PartnerName,
      p.PartyOldCode AS AccountCode,
      LTRIM(RTRIM(p.OldAccountName)) AS OldAccountName,
      CAST(COALESCE(p.OpeningBalance,0) + COALESCE(cm.Net,0) AS decimal(18,2)) AS CloseNet
  FROM dbo.Partners p
  LEFT JOIN CustMov cm ON cm.PartnerID = p.PartnerID
  WHERE p.PartnerTypeID = 14
),
CustRows AS (
  SELECT
    10009 AS ParentAccountID,
    COALESCE(NULLIF(OldAccountName, ''), 'TRADE DEBTORS') AS GroupLabel,
    AccountCode,
    PartnerName AS DetailName,
    CASE WHEN CloseNet >= 0 THEN CloseNet ELSE 0 END AS Dr,
    CASE WHEN CloseNet <  0 THEN -CloseNet ELSE 0 END AS Cr
  FROM CustBal
  WHERE COALESCE(CloseNet,0) <> 0
),

-- Supplier receivables (advances) under A/R (10009)
SuppMovPartner AS (
  SELECT py.PartnerID,
         SUM(COALESCE(py.DebitAmount,0) - COALESCE(py.CreditAmount,0)) AS Net
  FROM dbo.Payable py
  WHERE py.VoucherDate >= @date_from AND py.VoucherDate <= @date_to
  GROUP BY py.PartnerID
),
SuppBalPartner AS (
  SELECT p.PartnerID,
         p.PartnerName,
         p.PartyOldCode AS AccountCode,
         CAST(COALESCE(p.OpeningBalance,0) + COALESCE(sm.Net,0) AS decimal(18,2)) AS CloseNet
  FROM dbo.Partners p
  LEFT JOIN SuppMovPartner sm ON sm.PartnerID = p.PartnerID
  WHERE p.PartnerTypeID = 15
),
SuppRecvRows AS (
  SELECT
    10009 AS ParentAccountID,
    'RECEIVABLE FROM SUPPLIERS' AS GroupLabel,
    AccountCode,
    PartnerName AS DetailName,
    CASE WHEN CloseNet > 0 THEN CloseNet ELSE 0 END AS Dr,
    CAST(0 AS decimal(18,2)) AS Cr
  FROM SuppBalPartner
  WHERE CloseNet > 0
),

-- SALES by Product under Sales Revenue (60001)
SalesLines AS (
  SELECT
    sd.ProductID,
    SUM(
      COALESCE(sd.Quantity,0) * COALESCE(sd.UnitPrice,0)
      - COALESCE(sd.Discount,0)
    ) AS LineAmount
  FROM dbo.SalesDetails sd
  JOIN dbo.Sales s ON s.SalesID = sd.SalesID
  WHERE s.SaleDate >= @date_from AND s.SaleDate <= @date_to
  GROUP BY sd.ProductID
),
SalesProdRows AS (
  SELECT
    60001 AS ParentAccountID,
    'SALES – BY PRODUCT' AS GroupLabel,
    CAST(NULL AS varchar(30)) AS AccountCode,
    COALESCE(p.ProductName,'(Unknown Product)') AS DetailName,
    CASE WHEN COALESCE(sl.LineAmount,0) < 0
         THEN CAST(ABS(sl.LineAmount) AS decimal(18,2)) ELSE CAST(0 AS decimal(18,2)) END AS Dr,
    CASE WHEN COALESCE(sl.LineAmount,0) > 0
         THEN CAST(     sl.LineAmount  AS decimal(18,2)) ELSE CAST(0 AS decimal(18,2)) END AS Cr
  FROM SalesLines sl
  LEFT JOIN dbo.Products p ON p.ProductID = sl.ProductID
  WHERE COALESCE(sl.LineAmount,0) <> 0
),

-- PURCHASES by Product under COGS (80001)
PurchProd AS (
  SELECT pd.ProductID,
         SUM(COALESCE(pd.Quantity,0) * COALESCE(pd.UnitPrice,0) - COALESCE(pd.DiscountAmount,0)) AS Amount
  FROM dbo.PurchaseDetails pd
  JOIN dbo.Purchase pr ON pr.PurchaseID = pd.PurchaseID
  WHERE pr.[Date] >= @date_from AND pr.[Date] <= @date_to
  GROUP BY pd.ProductID
),
PurchProdRows AS (
  SELECT
    80001 AS ParentAccountID,
    'PURCHASES – BY PRODUCT' AS GroupLabel,
    CAST(NULL AS varchar(30)) AS AccountCode,
    COALESCE(p.ProductName,'(Unknown Product)') AS DetailName,
    CAST(COALESCE(pp.Amount,0) AS decimal(18,2)) AS Dr,
    CAST(0 AS decimal(18,2)) AS Cr
  FROM PurchProd pp
  LEFT JOIN dbo.Products p ON p.ProductID = pp.ProductID
  WHERE COALESCE(pp.Amount,0) <> 0
),

-- FIXED ASSETS by type
AssetBase AS (
  SELECT
    a.AssetID,
    a.AssetName,
    a.AssetTypeID,
    CAST(COALESCE(a.CurrentValue, a.PurchaseValue, 0) AS decimal(18,2)) AS Amt
  FROM dbo.Assets a
  WHERE COALESCE(a.CurrentValue, a.PurchaseValue, 0) <> 0
),
AssetTypeName AS (
  SELECT ParameterID, UPPER(ParameterName) AS TypeName
  FROM dbo.Parameter
  WHERE ParameterCategory = 'Asset Type'
),
AssetRows AS (
  SELECT
    CASE
      WHEN ab.AssetTypeID IN (8063, 8066) THEN 10011
      WHEN ab.AssetTypeID = 8062           THEN 10017
      WHEN ab.AssetTypeID = 8064           THEN 10012
      WHEN ab.AssetTypeID = 9089           THEN 10010
      ELSE 10002
    END AS ParentAccountID,
    CONCAT('FIXED ASSET – ', COALESCE(atn.TypeName,'OTHER')) AS GroupLabel,
    CAST(NULL AS varchar(30)) AS AccountCode,
    ab.AssetName AS DetailName,
    ab.Amt AS Dr,
    CAST(0 AS decimal(18,2)) AS Cr
  FROM AssetBase ab
  LEFT JOIN AssetTypeName atn ON atn.ParameterID = ab.AssetTypeID
),

AllDetails AS (
  SELECT * FROM AssetRows
  UNION ALL SELECT * FROM BankRows
  UNION ALL SELECT * FROM CustRows
  UNION ALL SELECT * FROM SuppRecvRows
  UNION ALL SELECT * FROM SalesProdRows
  UNION ALL SELECT * FROM PurchProdRows
)

SELECT
  'GROUP' AS RowType, t.Level, t.Path, t.ParentAccountID,
  f.IsPosting, t.AccountID,
  c.AccountName AS Description,
  CAST(NULL AS varchar(30))  AS AccountCode,
  CAST(NULL AS varchar(100)) AS Name,
  CAST(0 AS decimal(18,2))   AS Dr,
  CAST(0 AS decimal(18,2))   AS Cr,
  CAST(NULL AS varchar(100)) AS GroupLabel
FROM Tree t
JOIN dbo.ChartOfAccounts c ON c.AccountID = t.AccountID
JOIN Flags f ON f.AccountID = t.AccountID
WHERE f.IsPosting = 0

UNION ALL
SELECT
  'POSTING' AS RowType, t.Level, t.Path, t.ParentAccountID,
  f.IsPosting, t.AccountID,
  c.AccountName AS Description,
  CAST(NULL AS varchar(30))  AS AccountCode,
  CAST(NULL AS varchar(100)) AS Name,
  COALESCE(o.OwnDr,0) AS Dr,
  COALESCE(o.OwnCr,0) AS Cr,
  CAST(NULL AS varchar(100)) AS GroupLabel
FROM Tree t
JOIN Flags f ON f.AccountID = t.AccountID
JOIN dbo.ChartOfAccounts c ON c.AccountID = t.AccountID
LEFT JOIN Own o ON o.AccountID = t.AccountID
WHERE f.IsPosting = 1

UNION ALL
SELECT
  'DETAIL' AS RowType,
  0 AS Level, '' AS Path,
  d.ParentAccountID,
  1 AS IsPosting,
  d.ParentAccountID AS AccountID,
  CAST(NULL AS varchar(100)) AS Description,
  d.AccountCode,
  d.DetailName AS Name,
  d.Dr, d.Cr,
  d.GroupLabel
FROM AllDetails d

ORDER BY Path
OPTION (MAXRECURSION 32767);
        """

        cursor.execute(sql, (date_from, date_to))
        cols = [c[0] for c in cursor.description]
        rows = [dict(zip(cols, r)) for r in cursor.fetchall()]
        conn.close()

        # ---------- Build hierarchy ----------
        nodes    = {}
        children = defaultdict(list)

        # Petty Cash (10007) visually under Cash (10005)
        virtual_parent_override = {10007: 10005}

        posting_has_details = defaultdict(bool)
        detail_sum_by_acc   = defaultdict(lambda: {'dr': 0.0, 'cr': 0.0})
        vgroup_sum          = defaultdict(lambda: {'dr': 0.0, 'cr': 0.0})

        # 1) CoA nodes
        for r in rows:
            if r['RowType'] not in ('GROUP', 'POSTING'):
                continue
            accid  = int(r['AccountID'])
            parent = r['ParentAccountID']
            if accid in virtual_parent_override:
                parent = virtual_parent_override[accid]

            key = ('A', accid)
            nodes[key] = {
                'rowtype': r['RowType'],
                'id': accid,
                'parent': ('A', parent),
                'name': r.get('Description') or '',
                'acct_code': str(accid),
                'extra': '',
                'dr': float(r['Dr'] or 0),
                'cr': float(r['Cr'] or 0),
                'path': r.get('Path') or ''
            }

        for k, n in nodes.items():
            children[n['parent']].append(k)

        # 2) Virtual groups + details
        def vgroup_key(parent_id, label): return ('G', parent_id, label)

        for r in rows:
            if r['RowType'] != 'DETAIL':
                continue
            parent_id = int(r['ParentAccountID'])
            label     = (r.get('GroupLabel') or '').strip()
            acct_code = (r.get('AccountCode') or '').strip()
            name      = (r.get('Name') or '').strip()
            dr        = float(r['Dr'] or 0)
            cr        = float(r['Cr'] or 0)

            if dr == 0.0 and cr == 0.0:
                continue

            gk = vgroup_key(parent_id, label)
            if gk not in nodes:
                nodes[gk] = {
                    'rowtype': 'VGROUP',
                    'id': None,
                    'parent': ('A', parent_id),
                    'name': label,
                    'acct_code': '',
                    'extra': '',
                    'dr': 0.0, 'cr': 0.0,
                    'path': ''
                }
                children[('A', parent_id)].append(gk)

            vgroup_sum[gk]['dr'] += dr
            vgroup_sum[gk]['cr'] += cr

            dk = ('D', parent_id, label, acct_code or name)
            nodes[dk] = {
                'rowtype': 'DETAIL',
                'id': parent_id,
                'parent': gk,
                'name': '',
                'acct_code': acct_code,
                'extra': name,
                'dr': dr, 'cr': cr,
                'path': ''
            }
            children[gk].append(dk)

            posting_has_details[parent_id] = True
            detail_sum_by_acc[parent_id]['dr'] += dr
            detail_sum_by_acc[parent_id]['cr'] += cr

        for gk, sums in vgroup_sum.items():
            if gk in nodes:
                nodes[gk]['dr'] = sums['dr']
                nodes[gk]['cr'] = sums['cr']

        # ---------- Sorting ----------
        ROOT = ('A', None)

        def sort_siblings(keys):
            def sk(k):
                n = nodes[k]
                if n['rowtype'] in ('GROUP', 'POSTING'):
                    return (0, n.get('path') or '', n['name'])
                if n['rowtype'] == 'VGROUP':
                    return (1, n['name'])
                if n['rowtype'] == 'DETAIL':
                    return (2, n.get('acct_code') or n.get('extra') or '')
                return (9, '')
            keys.sort(key=sk)

        for pk in list(children.keys()):
            if pk == ROOT:
                continue
            sort_siblings(children[pk])

        # Fixed Assets → Current Assets → others
        top_level_order_ids = [10002, 10001]
        root_children = children.get(ROOT, [])

        def root_key(k):
            n = nodes[k]
            accid = n['id']
            try:
                idx = top_level_order_ids.index(accid)
            except ValueError:
                idx = 9999
            return (idx, n.get('path') or '', n.get('name') or '')

        children[ROOT] = sorted(root_children, key=root_key)

        # ---------- Effective sums ----------
        eff_cache = {}

        def effective_sum_for_account(accid):
            if accid in eff_cache:
                return eff_cache[accid]
            key = ('A', accid)
            node = nodes.get(key)
            if not node:
                eff_cache[accid] = (0.0, 0.0)
                return eff_cache[accid]

            if node['rowtype'] == 'POSTING':
                if posting_has_details.get(accid):
                    s = detail_sum_by_acc.get(accid, {'dr': 0.0, 'cr': 0.0})
                    res = (s['dr'], s['cr'])
                else:
                    res = (node['dr'], node['cr'])
                eff_cache[accid] = res
                return res

            dr = cr = 0.0
            for ck in children.get(key, []):
                cn = nodes[ck]
                if cn['rowtype'] in ('GROUP', 'POSTING'):
                    cdr, ccr = effective_sum_for_account(cn['id'])
                    dr += cdr
                    cr += ccr
                elif cn['rowtype'] == 'VGROUP':
                    dr += float(cn.get('dr') or 0.0)
                    cr += float(cn.get('cr') or 0.0)
            eff_cache[accid] = (dr, cr)
            return eff_cache[accid]

        def fmt_text_and_flag(v):
            if not v or float(v) == 0.0:
                return '–', True
            return f"{float(v):,.2f}", False

        # ---------- Render ----------
        def render_node(key, level=0):
            nonlocal total_dr, total_cr
            n   = nodes[key]
            typ = n['rowtype']

            acct_sum_dr = acct_sum_cr = None
            if typ in ('GROUP', 'POSTING'):
                acct_sum_dr, acct_sum_cr = effective_sum_for_account(n['id'])
                if acct_sum_dr == 0.0 and acct_sum_cr == 0.0:
                    return

            if typ == 'GROUP':
                report.append({
                    'is_header': True,
                    'level': level,
                    'description': n['name'],
                    'acct_code': n['acct_code'],
                    'extra_description': '',
                    'dr_balance': '',
                    'cr_balance': '',
                    'dr_is_dash': False,
                    'cr_is_dash': False,
                    'show_dot': False
                })

            elif typ == 'POSTING':
                dr = n['dr']
                cr = n['cr']
                if posting_has_details.get(n['id']):
                    dr = 0.0
                    cr = 0.0
                if dr == 0.0 and cr == 0.0 and not posting_has_details.get(n['id']):
                    return
                if dr or cr:
                    total_dr += dr
                    total_cr += cr
                dr_txt, dr_dash = fmt_text_and_flag(dr)
                cr_txt, cr_dash = fmt_text_and_flag(cr)
                report.append({
                    'is_header': False,
                    'level': level,
                    'description': n['name'],
                    'acct_code': n['acct_code'],
                    'extra_description': '',
                    'dr_balance': dr_txt,
                    'cr_balance': cr_txt,
                    'dr_is_dash': dr_dash,
                    'cr_is_dash': cr_dash,
                    'show_dot': (dr != 0.0 or cr != 0.0)
                })

            elif typ == 'VGROUP':
                dr = n['dr']
                cr = n['cr']
                if dr == 0.0 and cr == 0.0:
                    return
                dr_txt, dr_dash = fmt_text_and_flag(dr)
                cr_txt, cr_dash = fmt_text_and_flag(cr)
                report.append({
                    'is_header': False,
                    'level': level,
                    'description': n['name'],
                    'acct_code': '',
                    'extra_description': '',
                    'dr_balance': dr_txt,
                    'cr_balance': cr_txt,
                    'dr_is_dash': dr_dash,
                    'cr_is_dash': cr_dash,
                    'show_dot': True
                })

            elif typ == 'DETAIL':
                dr = n['dr']
                cr = n['cr']
                if dr == 0.0 and cr == 0.0:
                    return
                total_dr += dr
                total_cr += cr
                dr_txt, dr_dash = fmt_text_and_flag(dr)
                cr_txt, cr_dash = fmt_text_and_flag(cr)
                report.append({
                    'is_header': False,
                    'level': level,
                    'description': '',
                    'acct_code': n['acct_code'],
                    'extra_description': n['extra'],
                    'dr_balance': dr_txt,
                    'cr_balance': cr_txt,
                    'dr_is_dash': dr_dash,
                    'cr_is_dash': cr_dash,
                    'show_dot': False
                })

            for ck in children.get(key, []):
                render_node(ck, level + 1)

            if typ in ('GROUP', 'POSTING'):
                sdr, scr = acct_sum_dr, acct_sum_cr
                if sdr == 0.0 and scr == 0.0:
                    return
                dr_txt, dr_dash = fmt_text_and_flag(sdr)
                cr_txt, cr_dash = fmt_text_and_flag(scr)
                report.append({
                    'is_header': False,
                    'level': level,
                    'description': 'Sum',
                    'acct_code': '',
                    'extra_description': '',
                    'dr_balance': dr_txt,
                    'cr_balance': cr_txt,
                    'dr_is_dash': dr_dash,
                    'cr_is_dash': cr_dash,
                    'show_dot': False
                })

        for top in children.get(('A', None), []):
            render_node(top, 0)

    return render_template(
        'reports/trial_balance_report.html',
        date_from=date_from,
        date_to=date_to,
        report=report,
        total_dr=f"{total_dr:,.2f}",
        total_cr=f"{total_cr:,.2f}"
    )


@app.route('/reports/expense-nominal-summary', methods=['GET', 'POST'])
@login_required
def expense_nominal_summary():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch expense nominal summary data
        # Example: expense_data = fetch_expense_nominal_summary(date_from, date_to)

        return render_template('reports/expense_nominal_summary.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/expense_nominal_summary.html')





@app.route('/reports/general-expense', methods=['GET','POST'])
@login_required
def general_expense():

    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch all expense accounts
    cursor.execute("""
        SELECT coa.AccountID, coa.AccountName
        FROM ChartOfAccounts coa
        JOIN Parameter par ON coa.AccountTypeID = par.ParameterID
        WHERE par.ParameterCategory = 'Account Type'
        AND par.ParameterName = 'Expense'
        AND coa.ParentAccountID IS NOT NULL
    """)
    accounts = cursor.fetchall()

    # DEFAULTS
    default_filters = {
        'accountID': 'N/A',
        'accountName': 'N/A',
        'dateFrom': 'N/A',
        'dateTo': 'N/A'
    }
    default_totals = {'Amount': 0.0}

    # If form submitted
    if request.method == "POST":
        accountID = request.form.get('accountID')
        date_range = request.form.get('dateRange')
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Build Query
        # Build Query
        query = """
            SELECT 
    e.LegacyVoucherNo AS VoucherNo,
    e.ExpenseDate     AS [Date],
    STRING_AGG(ed.ItemDescription, ', ') AS Description,

    CASE 
        WHEN SUM(CASE WHEN ed.Quantity IS NOT NULL THEN 1 ELSE 0 END) = 0 
            THEN 'N/A'
        ELSE CAST(SUM(ISNULL(ed.Quantity,0)) AS NVARCHAR(20))
    END AS Quantity,

    SUM(ISNULL(ed.DebitAmount,0)) AS Amount
FROM Expense e
LEFT JOIN ExpenseDetail ed ON e.ExpenseID = ed.ExpenseID
WHERE ed.AccountID = ?

        """
        params = [accountID]


        # Apply date filters
        today = date.today()

        def safe(d):
            try: return datetime.strptime(d, "%Y-%m-%d").date()
            except: return None

        df, dt = safe(date_from), safe(date_to)

        if date_range and date_range != "allDates":
            if date_range == "today":
                query += " AND e.ExpenseDate = ?"
                params.append(today)
            elif date_range == "thisWeek":
                start = today - timedelta(days=today.weekday())
                query += " AND e.ExpenseDate BETWEEN ? AND ?"
                params.extend([start, today])
            elif date_range == "thisMonth":
                start = today.replace(day=1)
                query += " AND e.ExpenseDate BETWEEN ? AND ?"
                params.extend([start, today])
            elif date_range == "thisYear":
                start = today.replace(month=1, day=1)
                query += " AND e.ExpenseDate BETWEEN ? AND ?"
                params.extend([start, today])
        else:
            if df:
                query += " AND e.ExpenseDate >= ?"
                params.append(df)
            if dt:
                query += " AND e.ExpenseDate <= ?"
                params.append(dt)


        # Run Query
        query += " GROUP BY e.LegacyVoucherNo, e.ExpenseDate ORDER BY e.ExpenseDate DESC"

        cursor.execute(query, params)
        cols = [c[0] for c in cursor.description]
        rows = cursor.fetchall()
        report_data = [dict(zip(cols, row)) for row in rows]

        totals = {
            "Quantity": "",  # no calculation, show nothing
            "Amount": sum(r["Amount"] for r in report_data)
        }




        # get selected account name
        account_name = ""
        for a in accounts:
            if str(a.AccountID) == accountID:
                account_name = a.AccountName
                break

        selected_filters = {
            "accountID": accountID,
            "accountName": account_name,
            "dateFrom": date_from,
            "dateTo": date_to
        }

        return render_template("reports/general_expense.html",
                               accounts=accounts,
                               report_data=report_data,
                               totals=totals,
                               selected_filters=selected_filters,
                               show_report=True)

    # Initial GET load
    return render_template("reports/general_expense.html",
                           accounts=accounts,
                           report_data=[],
                           totals=default_totals,
                           selected_filters=default_filters,
                           show_report=False)












@app.route('/reports/transportation-expense', methods=['GET', 'POST'])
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
            e.ExpenseDate     AS [Date],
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
            query += " AND e.ExpenseDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND e.ExpenseDate >= ?"
            params.append(df)
        elif dt:
            query += " AND e.ExpenseDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, e.ExpenseDate
        ORDER BY e.ExpenseDate DESC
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




@app.route('/reports/utility-expense', methods=['GET', 'POST'])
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
        e.ExpenseDate     AS [Date],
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
            query += " AND e.ExpenseDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND e.ExpenseDate >= ?"
            params.append(df)
        elif dt:
            query += " AND e.ExpenseDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, e.ExpenseDate
        ORDER BY e.ExpenseDate DESC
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

@app.route('/reports/marketing-expense', methods=['GET', 'POST'])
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
            e.ExpenseDate     AS [Date],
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
            query += " AND e.ExpenseDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND e.ExpenseDate >= ?"
            params.append(df)
        elif dt:
            query += " AND e.ExpenseDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, e.ExpenseDate
        ORDER BY e.ExpenseDate DESC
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


@app.route('/reports/production-expense', methods=['GET', 'POST'])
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
            e.ExpenseDate     AS [Date],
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
            query += " AND e.ExpenseDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND e.ExpenseDate >= ?"
            params.append(df)
        elif dt:
            query += " AND e.ExpenseDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, e.ExpenseDate
        ORDER BY e.ExpenseDate DESC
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



@app.route('/reports/admin-expense', methods=['GET', 'POST'])
@login_required
def admin_expense():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return render_template('reports/admin_expense.html',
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

    # ✅ Use AccountID = 80023 for Admin Expense
    query = """
    SELECT 
    e.LegacyVoucherNo AS VoucherNo,
    e.ExpenseDate     AS [Date],
    STRING_AGG(ed.ItemDescription, ', ') AS Description,
    STRING_AGG(
        CASE 
            WHEN ed.Quantity IS NULL THEN 'N/A'
            ELSE CAST(ed.Quantity AS NVARCHAR(20))
        END,
        ', '
    ) AS Quantity,
    SUM(ISNULL(ed.DebitAmount, 0)) AS Amount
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

    # Apply Date Range filters
    if date_range and date_range != 'allDates':
        if date_range == 'today':
            query += " AND e.ExpenseDate = ?"
            params.append(today)
        elif date_range == 'thisWeek':
            week_start = today - timedelta(days=today.weekday())
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([week_start, today])
        elif date_range == 'thisMonth':
            month_start = today.replace(day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([month_start, today])
        elif date_range == 'thisYear':
            year_start = today.replace(month=1, day=1)
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([year_start, today])
    elif df or dt:
        if df and dt:
            query += " AND e.ExpenseDate BETWEEN ? AND ?"
            params.extend([df, dt])
        elif df:
            query += " AND e.ExpenseDate >= ?"
            params.append(df)
        elif dt:
            query += " AND e.ExpenseDate <= ?"
            params.append(dt)

    query += """
        GROUP BY e.LegacyVoucherNo, e.ExpenseDate
        ORDER BY e.ExpenseDate DESC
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
            return render_template('reports/admin_expense.html',
                                   report_data=report_data,
                                   totals=totals,
                                   selected_filters=selected_filters,
                                   show_report=True)
        except Exception as e:
            flash(f"Database error: {e}", "error")
            conn.close()

    # Default render without report
    return render_template('reports/admin_expense.html',
                           report_data=[],
                           totals=default_totals,
                           selected_filters=default_filters,
                           show_report=False)





@app.route('/reports/profit-loss-cash-acc-detail', methods=['GET', 'POST'])
@login_required
def profit_loss_cash_acc_detail():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch detail data
        # Example: detail_data = fetch_profit_loss_cash_acc_detail(date_from, date_to)

        return render_template('reports/profit_loss_cash_acc_detail.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/profit_loss_cash_acc_detail.html')


@app.route('/reports/income-statement-cash-acc', methods=['GET', 'POST'])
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

@app.route('/reports/balance-sheet-cash-acc', methods=['GET', 'POST'])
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


@app.route('/reports/periodic-balance-sheet-cash-acc', methods=['GET', 'POST'])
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


@app.route('/reports/trial-balance-cash-acc', methods=['GET', 'POST'])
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


@app.route('/reports/nominal-activities-cash-acc', methods=['GET', 'POST'])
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


from num2words import num2words  # pip install num2words

@app.route('/reports/journal-day-book-cash-acc', methods=['GET', 'POST'])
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

@app.route('/reports/project-cash-flow', methods=['GET', 'POST'])
@login_required
def project_cash_flow():
    date_from = ''
    date_to = ''
    report_data = []
    selected_grade_name = ''  # ✅ initialize early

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
            S.EmployeeID,
            SUM(SD.Quantity) AS TotalQty,
            AVG(SD.UnitPrice) AS Rate
        FROM Sales S
        JOIN SalesDetails SD ON S.SalesID = SD.SalesID
        JOIN Products PR ON SD.ProductID = PR.ProductID
        WHERE S.SaleDate BETWEEN ? AND ?
          AND S.EmployeeID IN (5,6,8,9,10,12)
        """

        params = [date_from, date_to]

        # --- Apply Grade Filter ---
        if grade_filter:
            query += " AND PR.ProductGradeID = ? "
            params.append(grade_filter)
            # Fetch grade name for filter display
            cursor.execute("SELECT ParameterName FROM Parameter WHERE ParameterID = ?", (grade_filter,))
            row = cursor.fetchone()
            selected_grade_name = row[0] if row else ''

        query += """
        GROUP BY S.SaleDate, S.EmployeeID
        ORDER BY S.SaleDate;
        """

        cursor.execute(query, params)
        rows = cursor.fetchall()

        # --- Transform to Table Format ---
        data_by_date = {}
        for row in rows:
            sale_date = row[0]
            emp_id = row[1]
            qty = row[2]
            rate = row[3]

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

            if emp_id == 8:   # GH
                data_by_date[sale_date]["GH_Qty"] += qty
                data_by_date[sale_date]["GH_Rate"] = rate
                data_by_date[sale_date]["GR_Qty"] += qty
                data_by_date[sale_date]["GR_Rate"] = rate
            elif emp_id == 5:  # NZ
                data_by_date[sale_date]["NZ_Qty"] += qty
                data_by_date[sale_date]["NZ_Rate"] = rate
            elif emp_id == 6:  # MR
                data_by_date[sale_date]["MR_Qty"] += qty
                data_by_date[sale_date]["MR_Rate"] = rate
            elif emp_id == 9:  # IM
                data_by_date[sale_date]["IM_Qty"] += qty
                data_by_date[sale_date]["IM_Rate"] = rate
            elif emp_id == 10:  # SH
                data_by_date[sale_date]["SH_Qty"] += qty
                data_by_date[sale_date]["SH_Rate"] = rate
            elif emp_id == 12:  # TH
                data_by_date[sale_date]["TH_Qty"] += qty
                data_by_date[sale_date]["TH_Rate"] = rate

        report_data = list(data_by_date.values())

    conn.close()

    # ✅ Always render with all variables
    return render_template(
        'reports/project_cash_flow.html',
        date_from=date_from,
        date_to=date_to,
        grades=grades,
        report_data=report_data,
        selected_grade_name=selected_grade_name
    )





@app.route('/reports/project-listing', methods=['GET', 'POST'])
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


@app.route('/reports/project-norminal-activity', methods=['GET', 'POST'])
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


@app.route('/reports/project-profit-loss-acc', methods=['GET', 'POST'])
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


@app.route('/reports/project-payments', methods=['GET', 'POST'])
@login_required
def project_payments():
    if request.method == 'POST':
        date_from = request.form.get('dateFrom')
        date_to = request.form.get('dateTo')

        # Fetch project payments data
        return render_template('reports/project_payments.html',
                               date_from=date_from,
                               date_to=date_to)

    return render_template('reports/project_payments.html')


@app.route('/reports/project-reciepts', methods=['GET', 'POST'])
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





@app.route('/reports/hatch-summary', methods=['GET', 'POST'])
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



@app.route('/reports/hatch-detail', methods=['GET', 'POST'])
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

@app.route('/reports/hatch-report', methods=['GET', 'POST'])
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
    if hatch_from:
        if hatch_to:  # Range filter
            hatch_condition = " AND h.HatchNo BETWEEN ? AND ? "
            params.extend([hatch_from, hatch_to])
        else:  # Only Hatch From
            hatch_condition = " AND h.HatchNo = ? "
            params.append(hatch_from)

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
        selected_filters=selected_filters
    )


    
@app.route('/reports/flock-detail-report', methods=['GET', 'POST'])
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
        hatch_no, hatch_date, flock_no_row, grade_a, grade_s, grade_b, total_birds, capacity = row
        total = (grade_a or 0) + (grade_s or 0) + (grade_b or 0)
        hatch_percent = round((total_birds / capacity) * 100, 2) if capacity else 0

        flock_detail_data.append({
            'hatch_no': hatch_no,
            'hatch_date': hatch_date,
            'flock_no': flock_no_row,
            'grade_a': grade_a,
            'grade_s': grade_s,
            'grade_b': grade_b,
            'total': total,
            'hatch_percent': hatch_percent
        })

    conn.close()

    return render_template('reports/flock_detail_report.html',
                           date_from=date_from,
                           date_to=date_to,
                           flock_no=flock_no,
                           flocks=flocks,
                           flock_detail_data=flock_detail_data)





@app.route('/reports/acc-code-list', methods=['GET', 'POST'])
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

@app.route('/reports/chart-of-acc-report', methods=['GET', 'POST'])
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
    query = """
        SELECT 
            c.AccountID AS [ID],
            ISNULL(p.Description, 'N/A') AS [Main Account],
            c.AccountID AS [Code],
            c.AccountName AS [Account Title]
        FROM ChartOfAccounts c
        LEFT JOIN ChartOfAccounts p ON c.ParentAccountID = p.AccountID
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


@app.route('/reports/chart-of-acc-detail', methods=['GET', 'POST'])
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

@app.route("/journal_vouchers/add", methods=["GET", "POST"])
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

    party_options = []
    for pid, pname in partners:
        party_options.append((f"P:{pid}", pname))
    for eid, ename in employees:
        party_options.append((f"E:{eid}", ename))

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
        'P:12' -> (partner_id=12, employee_id=None)
        'E:7'  -> (partner_id=None, employee_id=7)
        empty/invalid -> (None, None)
        """
        if not party_val:
            return None, None

        party_val = str(party_val).strip()
        if not party_val:
            return None, None

        if party_val.startswith("P:"):
            try:
                return int(party_val.split(":", 1)[1]), None
            except ValueError:
                return None, None

        if party_val.startswith("E:"):
            try:
                return None, int(party_val.split(":", 1)[1])
            except ValueError:
                return None, None

        return None, None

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
                products=products,
                next_voucher_no=next_voucher_no,
                form_data=request.form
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
                    products=products,
                    next_voucher_no=next_voucher_no,
                    form_data=request.form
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
                    products=products,
                    next_voucher_no=next_voucher_no,
                    form_data=request.form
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
                    products=products,
                    next_voucher_no=next_voucher_no,
                    form_data=request.form
                )

            # must be either debit or credit (not both, not neither)
            if (d == 0 and c == 0) or (d > 0 and c > 0):
                flash(f"Row {idx+1}: Enter either Debit OR Credit (not both).", "error")
                conn.close()
                return render_template(
                    "journal_voucher.html",
                    accounts=accounts,
                    party_options=party_options,
                    products=products,
                    next_voucher_no=next_voucher_no,
                    form_data=request.form
                )

            partner_id_line, employee_id_line = parse_party_value(party_val)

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
                products=products,
                next_voucher_no=next_voucher_no,
                form_data=request.form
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
                products=products,
                next_voucher_no=next_voucher_no,
                form_data=request.form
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
                    (description or x["line_desc"]),
                    "J",
                    "JV",
                    x["product_id"]
                ))

            conn.commit()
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
                products=products,
                next_voucher_no=next_voucher_no,
                form_data=request.form
            )

    # ─────────────────────────────────────────────────────────────────────────
    # GET
    # ─────────────────────────────────────────────────────────────────────────
    conn.close()
    return render_template(
        "journal_voucher.html",
        accounts=accounts,
        party_options=party_options,
        products=products,
        next_voucher_no=next_voucher_no,
        form_data=None
    )

@app.route("/journal_vouchers/edit/<int:jv_id>", methods=["GET", "POST"])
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
        FROM Partners WHERE PartnerTypeID IN (14,15,16)
        ORDER BY PartnerName
    """)
    partners = cursor.fetchall()

    cursor.execute("""
        SELECT EmployeeID, EmployeeName
        FROM Employees
        ORDER BY EmployeeName
    """)
    employees = cursor.fetchall()

    party_options = [(f"P:{pid}", pname) for pid, pname in partners] + [(f"E:{eid}", ename) for eid, ename in employees]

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
            return None, None
        party_val = str(party_val).strip()
        if not party_val:
            return None, None
        if party_val.startswith("P:"):
            try:
                return int(party_val.split(":", 1)[1]), None
            except ValueError:
                return None, None
        if party_val.startswith("E:"):
            try:
                return None, int(party_val.split(":", 1)[1])
            except ValueError:
                return None, None
        return None, None

    def get_at(lst, i, default=""):
        return lst[i] if i < len(lst) else default

    # ─────────────────────────────────────────────
    # POST (Update JV)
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

        try:
            status_id = int(status_id)
        except ValueError:
            status_id = 9101

        # Raw lists
        acct_ids    = request.form.getlist("account_id[]")
        party_vals  = request.form.getlist("party_emp_id[]")
        product_ids = request.form.getlist("product_id[]")
        debits      = request.form.getlist("debit_amount[]")
        credits     = request.form.getlist("credit_amount[]")
        line_descs  = request.form.getlist("line_description[]")

        row_count = max(len(acct_ids), len(debits), len(credits), len(party_vals), len(line_descs), 0)
        lines = []

        for idx in range(row_count):
            acct_str  = (get_at(acct_ids, idx, "") or "").strip()
            party_val = (get_at(party_vals, idx, "") or "").strip() or None
            prod_str  = (get_at(product_ids, idx, "") or "").strip() or None
            d         = safe_decimal(get_at(debits, idx, "0"))
            c         = safe_decimal(get_at(credits, idx, "0"))
            ld        = (get_at(line_descs, idx, "") or "").strip() or None

            has_amount = (d > 0) or (c > 0)

            # Validation: amount but no account
            if has_amount and not acct_str:
                flash(f"Row {idx+1}: Please select Account Title (you entered Debit/Credit).", "error")
                conn.close()
                return redirect(request.url)

            # Skip empty row
            if not acct_str and not has_amount:
                continue

            # Parse account ID
            try:
                acct_id = int(acct_str)
            except (ValueError, TypeError):
                flash(f"Row {idx+1}: Invalid Account Title selected.", "error")
                conn.close()
                return redirect(request.url)

            # Debit/Credit validation
            if (d == 0 and c == 0) or (d > 0 and c > 0):
                flash(f"Row {idx+1}: Enter either Debit OR Credit (not both).", "error")
                conn.close()
                return redirect(request.url)

            # Party parsing
            partner_id_line, employee_id_line = parse_party_value(party_val)

            # Product: only if partner selected
            product_id_line = None
            if partner_id_line and prod_str:
                try:
                    product_id_line = int(prod_str)
                except (ValueError, TypeError):
                    product_id_line = None

            lines.append({
                "row_no": idx + 1,
                "account_id": acct_id,
                "partner_id": partner_id_line,
                "employee_id": employee_id_line,
                "product_id": product_id_line,
                "debit": d,
                "credit": c,
                "line_desc": ld
            })

        if not lines:
            flash("Please enter at least one valid JV line.", "error")
            conn.close()
            return redirect(request.url)

        # Totals check
        total_d = sum(x["debit"] for x in lines)
        total_c = sum(x["credit"] for x in lines)
        if total_d != total_c:
            flash(f"Total Debit ({total_d}) and Credit ({total_c}) must be equal.", "error")
            conn.close()
            return redirect(request.url)

        try:
            # ─────────────────────────
            # Update header
            # ─────────────────────────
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

            # ─────────────────────────
            # Update details
            # ─────────────────────────
            cursor.execute("""
                SELECT JVDetailID
                FROM JournalVoucherDetail
                WHERE JVId = ?
                ORDER BY JVDetailID
            """, (jv_id,))
            existing_details = cursor.fetchall()

            for i, line in enumerate(lines):
                if i < len(existing_details):
                    detail_id = existing_details[i][0]
                    cursor.execute("""
                        UPDATE JournalVoucherDetail
                        SET AccountID = ?,
                            DebitAmount = ?,
                            CreditAmount = ?,
                            LineDescription = ?,
                            ProductID = ?,
                            PartnerID = ?,
                            EmployeeID = ?
                        WHERE JVDetailID = ?
                    """, (
                        line["account_id"],
                        line["debit"] if line["debit"] > 0 else None,
                        line["credit"] if line["credit"] > 0 else None,
                        line["line_desc"],
                        line["product_id"],
                        line["partner_id"],
                        line["employee_id"],
                        detail_id
                    ))
                else:
                    # Insert new lines if added
                    cursor.execute("""
                        INSERT INTO JournalVoucherDetail
                            (JVId, AccountID, DebitAmount, CreditAmount,
                             LineDescription, ProductID, PartnerID, EmployeeID)
                        VALUES (?,?,?,?,?,?,?,?)
                    """, (
                        jv_id,
                        line["account_id"],
                        line["debit"] if line["debit"] > 0 else None,
                        line["credit"] if line["credit"] > 0 else None,
                        line["line_desc"],
                        line["product_id"],
                        line["partner_id"],
                        line["employee_id"]
                    ))

            conn.commit()
            flash(f"Journal Voucher updated successfully.", "success")
            return redirect(url_for("list_journal_vouchers"))

        except Exception as e:
            conn.rollback()
            flash(f"Error updating journal voucher: {e}", "error")
            return redirect(request.url)
        finally:
            conn.close()

    # ─────────────────────────────────────────────
    # GET (load header + details for edit)
    # ─────────────────────────────────────────────
    cursor.execute("SELECT * FROM JournalVouchers WHERE JVId = ?", (jv_id,))
    header = cursor.fetchone()
    if header:
        # convert pyodbc.Row -> dict
        header = dict(zip([column[0] for column in cursor.description], header))

    cursor.execute("""
        SELECT *
        FROM JournalVoucherDetail
        WHERE JVId = ?
        ORDER BY JVDetailID
    """, (jv_id,))
    details = cursor.fetchall()

    conn.close()

    return render_template(
        "journal_voucher.html",
        accounts=accounts,
        party_options=party_options,
        products=products,
        form_data=header,
        details=details,
        view_mode=False
    )




@app.route("/journal_vouchers")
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
            WHERE l.Tran_type = 'J'
              AND l.Code = 'JV'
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


@app.route("/voucher_pay/add", methods=["GET","POST"])
@login_required
@fiscal_year_required(["TransactionDate"], redirect_endpoint="add_voucher_pay")
def add_voucher_pay():
    conn   = get_db_connection()
    cursor = conn.cursor()

    # load accounts
    cursor.execute("""
      SELECT AccountID, AccountName
      FROM   ChartOfAccounts
      ORDER  BY AccountName
    """)
    accounts = cursor.fetchall()

    # compute next voucher for blank form
    year = datetime.now().year
    cursor.execute("""
      SELECT ISNULL(
    MAX(
        TRY_CONVERT(
            INT,
            SUBSTRING(
                JVNumber,
                4,
                NULLIF(CHARINDEX('-', JVNumber, 4) - 4, -4)
            )
        )
    ),
0) + 1
FROM JournalVouchers
WHERE RIGHT(JVNumber, 4) = ?
  AND JVNumber LIKE 'PV-%-%'

    """, (str(year),))
    seq = cursor.fetchone()[0]
    # instead of JV
    next_voucher_no = f"PV-{seq}-{year}"


    if request.method == "POST":
        # basic header inputs
        jv_date     = request.form.get("TransactionDate","").strip()
        description = request.form.get("description") or None
        acct_no     = request.form.get("AccountNo")    or None
        cheque_no   = request.form.get("ChequeNo")     or None
        cheque_date = request.form.get("ChequeDate")   or None
        employee_id = session["user_id"]

        if not jv_date:
            flash("Transaction Date is required.", "error")
            return render_template(
                "voucher_pay.html",   # 👈 changed template
                accounts=accounts,
                next_voucher_no=next_voucher_no,
                form_data=request.form
            )

        # collect detail lines
        acct_ids   = request.form.getlist("account_id[]")
        debits     = request.form.getlist("debit_amount[]")
        credits    = request.form.getlist("credit_amount[]")
        line_descs = request.form.getlist("line_description[]")

        # server‐side check: totals must match
        total_d = sum(Decimal(x or 0) for x in debits)
        total_c = sum(Decimal(x or 0) for x in credits)
        if total_d != total_c:
            flash("Total Debit and Credit must be equal before saving.", "error")
            return render_template(
                "voucher_pay.html",   # 👈 changed template
                accounts=accounts,
                next_voucher_no=next_voucher_no,
                form_data=request.form
            )

        try:
            # re‐compute seq under lock to avoid race
            cursor.execute("""
              SELECT ISNULL(MAX(
                       CAST(
                         SUBSTRING(JVNumber,4,
                                   CHARINDEX('-', JVNumber,4)-4)
                         AS INT)
                     ),0) + 1
              FROM JournalVouchers
              WHERE RIGHT(JVNumber,4) = ?
            """, (str(year),))
            seq = cursor.fetchone()[0]
            jv_number = f"PV-{seq}-{year}"

            # insert header with OUTPUT
            cursor.execute("""
              INSERT INTO JournalVouchers
                (JVNumber, JVDate, Description,
                 CreatedBy, AccountNo, ChequeNo, ChequeDate)
              OUTPUT inserted.JVId
              VALUES (?,?,?,?,?,?,?)
            """, (jv_number, jv_date, description,
                  employee_id, acct_no, cheque_no, cheque_date))
            jv_id = cursor.fetchone()[0]

            # insert details + ledger
            for acct_str, d_str, c_str, ld in zip(
                  acct_ids, debits, credits, line_descs):

                acct_id = None
                try:
                    acct_id = int(acct_str)
                except ValueError:
                    continue

                d = Decimal(d_str or 0)
                c = Decimal(c_str or 0)
                ld = ld.strip() or None

                # skip empties or both‐sides
                if (d == 0 and c == 0) or (d > 0 and c > 0):
                    continue

                # detail row
                cursor.execute("""
                  INSERT INTO JournalVoucherDetail
                    (JVId, AccountID, DebitAmount, CreditAmount, LineDescription)
                  VALUES (?,?,?,?,?)
                """, (jv_id, acct_id,
                      (d if d>0 else None),
                      (c if c>0 else None),
                      ld))

                # ledger row
                cursor.execute("""
                  INSERT INTO Ledger
                    (ReferenceID, Date, Description, VoucherNo,
                     ModeOfPayment, AccountID,
                     DebitAmount, CreditAmount,
                     PartnerID, EmployeeID, LedgerDate, VoucherDate)
                  VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """, (jv_id, jv_date,
                      description or ld,
                      jv_number,
                      0,                # your default MOP
                      acct_id,
                      float(d if d>0 else 0),
                      float(c if c>0 else 0),
                      None,
                      employee_id,
                      jv_date,
                      jv_date))

            conn.commit()
            flash(f"Journal Voucher {jv_number} saved.", "success")
            return redirect(url_for("list_journal_vouchers"))

        except Exception as e:
            conn.rollback()
            flash(f"Error saving journal voucher: {e}", "error")

    # GET (or failed POST)
    conn.close()
    return render_template(
        "voucher_pay.html",   # 👈 changed template
        accounts=accounts,
        next_voucher_no=next_voucher_no,
        form_data=request.form if request.method=="POST" else None
    )




@app.route("/bank/<int:bank_id>/details")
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







@app.route("/bank_deposit/add", methods=["GET", "POST"])
@login_required
def add_bank_deposit():
    # Inline constants (adjust to your Chart of Accounts / enums)
    BANK_ACCOUNT_ID  = 10006  # DR on deposit
    CASH_ACCOUNT_ID  = 10005  # CR on deposit
    MOP_BANK_DEPOSIT = 28
    MOP_CASH_OUT     = 27

    conn = None
    cursor = None
    banks = []
    try:
        conn = get_db_connection()
        cursor = conn.cursor()
        today = date.today().strftime("%Y-%m-%d")

        # Banks dropdown
        cursor.execute("SELECT BankID, BankName FROM Banks ORDER BY BankName;")
        banks = cursor.fetchall()

        # ─────────────── GET ───────────────
        if request.method == "GET":
            return render_template("bank_deposit.html", banks=banks, today=today)

        # ─────────────── POST ──────────────
        transaction_date = (request.form.get("TransactionDate") or "").strip()
        bank_id_str      = (request.form.get("BankID") or "").strip()

        # Optional BankTransaction fields
        cheque_no_str    = (request.form.get("ChequeNo") or "").strip()
        cheque_date      = (request.form.get("ChequeDate") or "").strip() or None
        cheque_clear_str = (request.form.get("ChequeClearenceDate") or "").strip()
        reference_id     = (request.form.get("ReferenceID") or "").strip() or None

        # Repeating rows
        descriptions     = request.form.getlist("description[]")
        deposit_amounts  = request.form.getlist("deposit_amount[]")

        if not transaction_date or not bank_id_str.isdigit():
            flash("Transaction Date and Bank are required.", "error")
            return render_template("bank_deposit.html", banks=banks, form_data=request.form, today=today)

        bank_id = int(bank_id_str)

        # Normalize optional ints/dates
        cheque_no         = int(cheque_no_str) if cheque_no_str.isdigit() else None
        cheque_clear_date = cheque_clear_str or None

        # 1) Fetch bank context
        cursor.execute("""
            SELECT PartnerID, ISNULL(CurrentBalance, 0) AS CurrentBalance
            FROM Banks
            WHERE BankID = ?
        """, (bank_id,))
        bank_row = cursor.fetchone()
        if not bank_row:
            raise ValueError(f"Bank not found for BankID={bank_id}")

        bank_partner_id = bank_row.PartnerID
        running_balance = int(bank_row.CurrentBalance)  # INT per schema

        total_deposit_int = 0
        posted_rows = 0

        # 2) Process each deposit line
        for desc_raw, amt_raw in zip(descriptions, deposit_amounts):
            desc    = (desc_raw or "").strip()
            amt_raw = (amt_raw or "").strip()

            # Skip empty rows
            if not desc and not amt_raw:
                continue

            try:
                amt_dec = Decimal(amt_raw) if amt_raw else Decimal("0")
            except InvalidOperation:
                raise ValueError(f"Invalid amount: {amt_raw!r}")
            if amt_dec == 0:
                continue

            amt_int = int(amt_dec)    # BankTransaction uses INT
            amt_flt = float(amt_dec)  # Ledger typically decimal(18,2)

            # Balance snapshots
            opening_balance_line = running_balance
            running_balance      = running_balance + amt_int
            current_balance_line = running_balance

            # 2a) INSERT with OUTPUT (always returns the new identity)
            cursor.execute("""
                INSERT INTO BankTransaction
                (BankID, Description, CurrentBalance, DRAmount, CRAmount,
                 ChequeNo, ChequeDate, ChequeClearenceDate, PartnerID,
                 TransactionDate, OpeningBalance, ReferenceID)
                OUTPUT INSERTED.[BankTransaction]
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                bank_id,                  # BankID
                (desc or None),           # Description (NULL if blank)
                current_balance_line,     # CurrentBalance (post-line)
                amt_int,                  # DRAmount
                0,                        # CRAmount (deposit)
                cheque_no,                # ChequeNo (NULL ok)
                cheque_date,              # ChequeDate (NULL ok)
                cheque_clear_date,        # ChequeClearenceDate (NULL ok)
                bank_partner_id,          # PartnerID (NOT NULL)
                transaction_date,         # TransactionDate
                opening_balance_line,     # OpeningBalance (pre-line)
                reference_id              # ReferenceID (NULL ok)
            ))
            bank_txn_id = cursor.fetchone()[0]  # <-- now guaranteed to have a row

            # 2b) Ledger DR (Bank)
            cursor.execute("""
                INSERT INTO Ledger
                (ReferenceID, AccountID, DebitAmount, CreditAmount, ModeOfPayment,
                 PartnerID, LedgerDate, Date, Description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                bank_txn_id,
                BANK_ACCOUNT_ID,
                amt_flt, 0.0,
                MOP_BANK_DEPOSIT,
                bank_partner_id,
                transaction_date,
                transaction_date,
                desc
            ))

            # 2c) Ledger CR (Cash)
            cursor.execute("""
                INSERT INTO Ledger
                (ReferenceID, AccountID, DebitAmount, CreditAmount, ModeOfPayment,
                 PartnerID, LedgerDate, Date, Description)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                bank_txn_id,
                CASH_ACCOUNT_ID,
                0.0, amt_flt,
                MOP_CASH_OUT,
                bank_partner_id,
                transaction_date,
                transaction_date,
                desc
            ))

            total_deposit_int += amt_int
            posted_rows += 1

        # No valid lines? Just re-render politely.
        if posted_rows == 0:
            flash("No valid deposit lines to post.", "warning")
            return render_template("bank_deposit.html", banks=banks, form_data=request.form, today=today)

        # 3) Update Banks.CurrentBalance once (final running balance)
        if total_deposit_int != 0:
            cursor.execute("""
                UPDATE Banks
                SET CurrentBalance = ?
                WHERE BankID = ?
            """, (running_balance, bank_id))

        conn.commit()
        flash("Bank deposit transaction saved successfully.", "success")
        return redirect(url_for("add_bank_deposit"))

    except Exception as e:
        # Best-effort rollback; ignore 'already closed' errors
        try:
            if conn:
                conn.rollback()
        except pyodbc.ProgrammingError:
            pass

        flash(f"Error saving bank deposit: {e}", "error")
        # Re-render with previously loaded banks if possible
        try:
            return render_template("bank_deposit.html", banks=banks, form_data=request.form, today=date.today().strftime("%Y-%m-%d"))
        except Exception:
            return redirect(url_for("add_bank_deposit"))

    finally:
        # Close resources exactly once
        if cursor:
            try:
                cursor.close()
            except pyodbc.ProgrammingError:
                pass
        if conn:
            try:
                conn.close()
            except pyodbc.ProgrammingError:
                pass




@app.template_filter('datetimeformat')
def datetimeformat(value, fmt='%Y-%m-%d'):
    return value.strftime(fmt) if hasattr(value, 'strftime') else value

@app.route("/journal_vouchers/<int:jv_id>")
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
        'TransactionDate': header[2].strftime('%Y-%m-%d'),
        'description':     header[3] or '',
        'AccountNo':       header[4] or '',
        'ChequeNo':        header[5] or '',
        'ChequeDate':      header[6].strftime('%Y-%m-%d') if header[6] else ''
    }

    return render_template(
        "journal_voucher.html",
        view_mode=True,
        next_voucher_no=header[1],  # JVNumber
        form_data=form_data,
        details=details,
        accounts=accounts
    )




@app.route('/add_asset', methods=['GET', 'POST'])
@login_required
def add_asset():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        data = {
            'AssetName': request.form['AssetName'],
            'AssetTypeID': request.form['AssetTypeID'],
            'CityID': request.form.get('CityID') or None,
            
            'PurchaseDate': request.form.get('PurchaseDate') or None,
            'PurchaseValue': request.form.get('PurchaValue') or 0,
            'DepreciationRate': request.form.get('DepreciationRate') or 0,
            'CurrentValue': request.form.get('CurrentValue') or 0,
            'Description': request.form.get('Description') or '',
            'VicinityID': request.form['VicinityID']
        }

        cursor.execute("""
            INSERT INTO Assets (
                AssetName, AssetTypeID, PurchaseDate, PurchaseValue, DepreciationRate, 
                CurrentValue, Description, CityID, VicinityID
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            data['AssetName'], data['AssetTypeID'], data['PurchaseDate'],
            data['PurchaseValue'], data['DepreciationRate'], data['CurrentValue'],
            data['Description'], data['CityID'], data['VicinityID']
        ))

        conn.commit()
        conn.close()
        flash("Asset saved successfully!", "success")
        return redirect(url_for('add_asset'))

    # Load dropdown values
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Asset Type'")
    asset_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()
    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity")
    farms = cursor.fetchall()

    conn.close()
    return render_template("add_asset.html", asset_types=asset_types, cities=cities, farms=farms)


    
@app.route('/asset_list')
@login_required
def asset_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Query params
    page = int(request.args.get('page', 1))
    asset_type = request.args.get('asset_type')
    farm_id = request.args.get('farm_id')
    per_page = 20

    # WHERE clause building
    where_clauses = []
    params = []

    if asset_type:
        where_clauses.append("A.AssetTypeID = ?")
        params.append(asset_type)

    if farm_id:
        where_clauses.append("A.VicinityID = ?")
        params.append(farm_id)

    where_sql = ""
    if where_clauses:
        where_sql = "WHERE " + " AND ".join(where_clauses)

    # Base query with joins for filter labels
    base_query = f"""
        SELECT 
            A.AssetID,
            A.AssetName,
            AT.ParameterName AS AssetType,
            A.PurchaseDate,
            A.PurchaseValue,
            C.ParameterName AS City,
            V.VicinityName AS Farm
        FROM Assets A
        LEFT JOIN Parameter AT ON A.AssetTypeID = AT.ParameterID
        LEFT JOIN Parameter C ON A.CityID = C.ParameterID
        LEFT JOIN Vicinity V ON A.VicinityID = V.VicinityID
        {where_sql}
        ORDER BY A.AssetID DESC
    """

    # Count query for pagination
    count_query = f"""
        SELECT COUNT(*)
        FROM Assets A
        LEFT JOIN Parameter AT ON A.AssetTypeID = AT.ParameterID
        LEFT JOIN Parameter C ON A.CityID = C.ParameterID
        LEFT JOIN Vicinity V ON A.VicinityID = V.VicinityID
        {where_sql}
    """

    pagination_data = paginate_query(cursor, base_query, count_query, params, page, per_page)

    # DISTINCT Asset Types actually used in Assets table
    cursor.execute("""
        SELECT DISTINCT P.ParameterID, P.ParameterName
        FROM Assets A
        INNER JOIN Parameter P ON A.AssetTypeID = P.ParameterID
    """)
    asset_types = cursor.fetchall()

    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity")
    farms = cursor.fetchall()

    conn.close()

    return render_template(
        'asset_list.html',
        assets=pagination_data['results'],
        total_pages=pagination_data['total_pages'],
        total_records=pagination_data['total_records'],
        start_index=pagination_data['start_index'],
        end_index=pagination_data['end_index'],
        page=page,
        asset_types=asset_types,
        farms=farms,
        selected_asset_type=asset_type,
        selected_farm_id=farm_id
    )

@app.route('/view_asset/<int:asset_id>')
@login_required
def view_asset(asset_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch the asset by ID
    cursor.execute("""
        SELECT 
            A.AssetID, A.AssetName, A.AssetTypeID, A.CityID,
            A.PurchaseDate, A.PurchaseValue, A.DepreciationRate,
            A.CurrentValue, A.Description, A.VicinityID,
            AT.ParameterName AS AssetType,
            C.ParameterName AS City,
            V.VicinityName AS Vicinity
        FROM Assets A
        LEFT JOIN Parameter AT ON A.AssetTypeID = AT.ParameterID
        LEFT JOIN Parameter C ON A.CityID = C.ParameterID
        LEFT JOIN Vicinity V ON A.VicinityID = V.VicinityID
        WHERE A.AssetID = ?
    """, (asset_id,))
    asset = cursor.fetchone()

    # Load dropdowns (for display purposes)
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Asset Type'")
    asset_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()

    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity")
    farms = cursor.fetchall()

    conn.close()

    if not asset:
        flash("Asset not found", "error")
        return redirect(url_for('asset_list'))

    return render_template('add_asset.html', 
        asset=asset, 
        asset_types=asset_types, 
        cities=cities,  
        farms=farms, 
        view_mode=True
    )
@app.route('/edit_asset/<int:asset_id>', methods=['GET', 'POST'])
@login_required
def edit_asset(asset_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        # Update asset
        data = {
            'AssetName': request.form['AssetName'],
            'AssetTypeID': request.form['AssetTypeID'],
            'CityID': request.form.get('CityID') or None,
            'PurchaseDate': request.form.get('PurchaseDate') or None,
            'PurchaseValue': request.form.get('PurchaseValue') or 0,
            'DepreciationRate': request.form.get('DepreciationRate') or 0,
            'CurrentValue': request.form.get('CurrentValue') or 0,
            'Description': request.form.get('Description') or '',
            'VicinityID': request.form['VicinityID']
        }

        cursor.execute("""
            UPDATE Assets
            SET AssetName = ?, AssetTypeID = ?, PurchaseDate = ?, PurchaseValue = ?, 
                DepreciationRate = ?, CurrentValue = ?, Description = ?, CityID = ?, VicinityID = ?
            WHERE AssetID = ?
        """, (
            data['AssetName'], data['AssetTypeID'], data['PurchaseDate'], data['PurchaseValue'],
            data['DepreciationRate'], data['CurrentValue'], data['Description'],
            data['CityID'], data['VicinityID'], asset_id
        ))

        conn.commit()
        conn.close()
        flash("Asset updated successfully!", "success")
        return redirect(url_for('asset_list'))

    # GET method: load form
    cursor.execute("""
        SELECT * FROM Assets WHERE AssetID = ?
    """, (asset_id,))
    asset = cursor.fetchone()

    if not asset:
        flash("Asset not found", "error")
        return redirect(url_for('asset_list'))

    # Load dropdown values
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Asset Type'")
    asset_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()
    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity")
    farms = cursor.fetchall()

    conn.close()

    return render_template("add_asset.html", asset=asset, asset_types=asset_types, cities=cities, farms=farms, view_mode=False)

@app.route('/banks/add', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_bank():
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch Locations
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Location'
        ORDER BY ParameterName
    """)
    locations = cursor.fetchall()

    # Fetch Cities
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    if request.method == 'POST':
        bank_name = request.form['BankName'].strip()
        location_id = int(request.form['LocationID'])
        account_no = request.form['BankAccountNo'].strip()
        branch_name = request.form['BranchName'].strip()
        city_id = int(request.form['CityID'])
        current_balance = float(request.form['CurrentBalance'])

        try:
            cursor.execute("""
                INSERT INTO Banks (BankName, LocationID, BankAccountNo, BranchName, CityID, CurrentBalance, PartnerID)
                VALUES (?, ?, ?, ?, ?, ?, ?)
            """, (bank_name, location_id, account_no, branch_name, city_id, current_balance, 9999))
            conn.commit()
            flash('Bank added successfully!', 'success')
            return redirect(url_for('add_bank'))  # stays on the form
        except Exception as e:
            conn.rollback()
            flash(f'Error adding bank: {e}', 'error')

    conn.close()
    return render_template(
        'add_bank.html',
        locations=locations,
        cities=cities
    )

    
@app.route('/banks/list')
@login_required
@role_required(['admin', 'management'])
def bank_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT 
            b.BankID, 
            b.BankName, 
            c.ParameterName AS CityName,
            l.ParameterName AS LocationName,
            b.BranchName,
            b.BankAccountNo,
            b.CurrentBalance
        FROM Banks b
        LEFT JOIN Parameter c ON b.CityID = c.ParameterID
        LEFT JOIN Parameter l ON b.LocationID = l.ParameterID
        ORDER BY b.BankID DESC
    """)
    banks = cursor.fetchall()
    conn.close()

    return render_template('bank_list.html', banks=banks)


@app.route('/banks/edit/<int:bank_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def edit_bank(bank_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch Locations
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Location'
        ORDER BY ParameterName
    """)
    locations = cursor.fetchall()

    # Fetch Cities
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    # Fetch the specific bank
    cursor.execute("SELECT * FROM Banks WHERE BankID = ?", (bank_id,))
    bank = cursor.fetchone()

    if not bank:
        flash('Bank not found!', 'error')
        return redirect(url_for('bank_list'))

    if request.method == 'POST':
        bank_name = request.form['BankName'].strip()
        location_id = int(request.form['LocationID'])
        account_no = request.form['BankAccountNo'].strip()
        branch_name = request.form['BranchName'].strip()
        city_id = int(request.form['CityID'])
        current_balance = float(request.form['CurrentBalance'])

        try:
            cursor.execute("""
                UPDATE Banks
                SET BankName = ?, LocationID = ?, BankAccountNo = ?, BranchName = ?, CityID = ?, CurrentBalance = ?
                WHERE BankID = ?
            """, (bank_name, location_id, account_no, branch_name, city_id, current_balance, bank_id))
            conn.commit()
            flash('Bank updated successfully!', 'success')
            return redirect(url_for('bank_list'))
        except Exception as e:
            conn.rollback()
            flash(f'Error updating bank: {e}', 'error')

    conn.close()
    return render_template(
        'add_bank.html',
        bank=bank,
        locations=locations,
        cities=cities,
        view_mode=False  # Allow editing
    )



@app.route('/banks/view/<int:bank_id>')
@login_required
@role_required(['admin', 'management'])
def view_bank(bank_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    # Fetch Locations and Cities
    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Location'
        ORDER BY ParameterName
    """)
    locations = cursor.fetchall()

    cursor.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cursor.fetchall()

    # Fetch the specific bank
    cursor.execute("""
        SELECT * FROM Banks WHERE BankID = ?
    """, (bank_id,))
    bank = cursor.fetchone()

    if not bank:
        flash('Bank not found!', 'error')
        return redirect(url_for('bank_list'))

    conn.close()
    return render_template(
        'add_bank.html',
        bank=bank,
        locations=locations,
        cities=cities,
        view_mode=True  # this flag tells the template to render as read-only
    )# --- attachments helper (multi) ---


import os
from uuid import uuid4
from werkzeug.utils import secure_filename
from flask import current_app, flash

# ✅ Add Payable voucher support for receipt_purchase via ref_type='Y'
_REF = {
    'S': {'table': 'Sales',      'pk': 'SalesID',      'folder': 'sales'},
    'P': {'table': 'Purchase',   'pk': 'PurchaseID',   'folder': 'purchase'},
    'E': {'table': 'Expense',    'pk': 'ExpenseID',    'folder': 'expense'},
    'R': {'table': 'Receivable', 'pk': 'ReceivableID', 'folder': 'receipt'},
    'J': {'table': 'JournalVouchers', 'pk': 'JVId',    'folder': 'journal_voucher'},  # ✅ NEW
    'Y': {'table': 'Payable',    'pk': 'PayableID',    'folder': 'payable'},          # ✅ if you used in receipt_purchase
    'H': {'table': 'Hatchery',   'pk': 'HatcheryID',   'folder': 'hatchery'},  # ✅ NEW

}


def _col_exists(cursor, table, col):
    cursor.execute("""
        SELECT 1
        FROM sys.columns
        WHERE object_id = OBJECT_ID(?)
          AND name = ?
    """, (f'dbo.{table}', col))
    return cursor.fetchone() is not None

def save_attachments_for(
    cursor,
    ref_type,                 # 'S' | 'P' | 'E' | 'R' | 'Y'
    ref_id,                   # inserted PK id
    request_files,            # request.files.getlist('attachments') OR a single file
    doc_date=None,            # 'YYYY-MM-DD' (or date/datetime)
    ref_code=None,            # e.g. InvoiceNo / VoucherNo (used as folder name)
    attach_column_name='AttachID',   # legacy single FK column (optional)
    max_db_bytes=20*1024*1024,
):
    meta = _REF.get(ref_type)
    if not meta or not request_files or not ref_id:
        return []

    # Allow passing a single file too
    if not isinstance(request_files, (list, tuple)):
        request_files = [request_files]

    # Filter out empties safely (empty filename should be ignored)
    files = []
    for f in request_files:
        if not f:
            continue
        fn = getattr(f, 'filename', '') or ''
        if not fn.strip():
            continue
        files.append(f)

    if not files:
        return []

    # Detect Attachment table columns (schema varies)
    has_ref_type   = _col_exists(cursor, 'Attachment', 'ReferenceType')
    has_imagebytes = _col_exists(cursor, 'Attachment', 'ImageBytes')
    has_filepath   = _col_exists(cursor, 'Attachment', 'FilePath')
    has_filename   = _col_exists(cursor, 'Attachment', 'FileName')
    has_mimetype   = _col_exists(cursor, 'Attachment', 'MimeType')
    has_sortorder  = _col_exists(cursor, 'Attachment', 'SortOrder')

    # Folder bucketing by yyyy/mm from doc_date
    yyyy, mm = 'unknown', 'unknown'
    if doc_date:
        try:
            s = str(doc_date)[:10]  # works for date/datetime/str
            parts = s.split('-')
            if len(parts) >= 2:
                yyyy, mm = parts[0], parts[1]
        except Exception:
            pass

    kind_folder = meta['folder']
    code_folder = ref_code or f"{ref_type}-{ref_id}"

    new_ids = []

    # Supported extensions
    allowed_ext = {'.png', '.jpg', '.jpeg', '.pdf', '.gif', '.webp'}

    for sort_index, request_file in enumerate(files, start=1):
        original_name = secure_filename(getattr(request_file, 'filename', '') or '')
        mimetype = getattr(request_file, 'mimetype', None) or 'application/octet-stream'

        # Read bytes once (seek to start just in case)
        try:
            if hasattr(request_file, "stream"):
                try:
                    request_file.stream.seek(0)
                except Exception:
                    pass
            filebytes = request_file.read()
        except Exception as e:
            flash(f"Attachment read error: {e}", "warning")
            continue

        if not filebytes:
            flash(f"Attachment skipped: empty file ({original_name}).", "warning")
            continue

        _, ext = os.path.splitext(original_name)
        ext = (ext or "").lower()

        if ext not in allowed_ext:
            flash(f"Attachment skipped: unsupported file type {ext}.", "warning")
            continue

        new_attach_id = None

        # Save to filesystem if FilePath exists in Attachment table
        if has_filepath:
            upload_root = current_app.config.get(
                'UPLOAD_FOLDER',
                os.path.join(current_app.root_path, 'uploads')
            )

            base_abs = os.path.join(upload_root, kind_folder, yyyy, mm, code_folder)
            os.makedirs(base_abs, exist_ok=True)

            unique_name = f"{uuid4().hex}{ext}"
            abs_path = os.path.join(base_abs, unique_name)

            try:
                with open(abs_path, 'wb') as f:
                    f.write(filebytes)
            except Exception as e:
                flash(f"Attachment write error: {e}", "warning")
                continue

            # store relative path (normalize slashes for web use)
            rel_path = os.path.relpath(abs_path, current_app.root_path)
            rel_path = rel_path.replace("\\", "/")

            cols, params = [], []
            if has_ref_type:
                cols.append('ReferenceType'); params.append(ref_type)
            cols.append('ReferenceID'); params.append(int(ref_id))
            if has_filename:
                cols.append('FileName'); params.append(original_name)
            if has_mimetype:
                cols.append('MimeType'); params.append(mimetype)
            cols.append('FilePath'); params.append(rel_path)
            if has_sortorder:
                cols.append('SortOrder'); params.append(int(sort_index))

            placeholders = ','.join(['?'] * len(params))
            sql = f"""
                INSERT INTO dbo.Attachment ({', '.join(cols)})
                OUTPUT INSERTED.AttachmentID
                VALUES ({placeholders})
            """
            cursor.execute(sql, tuple(params))
            new_attach_id = cursor.fetchone()[0]

        # Else store bytes in DB if ImageBytes exists
        elif has_imagebytes:
            if len(filebytes) > int(max_db_bytes):
                flash("Attachment too large to store in DB; skipped.", "warning")
                continue

            cols, params = [], []
            if has_ref_type:
                cols.append('ReferenceType'); params.append(ref_type)
            cols.append('ReferenceID'); params.append(int(ref_id))
            if has_filename:
                cols.append('FileName'); params.append(original_name)
            if has_mimetype:
                cols.append('MimeType'); params.append(mimetype)
            cols.append('ImageBytes'); params.append(filebytes)
            if has_sortorder:
                cols.append('SortOrder'); params.append(int(sort_index))

            placeholders = ','.join(['?'] * len(params))
            sql = f"""
                INSERT INTO dbo.Attachment ({', '.join(cols)})
                OUTPUT INSERTED.AttachmentID
                VALUES ({placeholders})
            """
            cursor.execute(sql, tuple(params))
            new_attach_id = cursor.fetchone()[0]

        else:
            flash("Attachment table lacks FilePath/ImageBytes; skipped saving the file.", "warning")
            break

        if new_attach_id:
            new_ids.append(int(new_attach_id))

    # Optional: keep legacy single AttachID column updated (first attachment)
    table = meta['table']
    pk    = meta['pk']

    if new_ids and _col_exists(cursor, table, attach_column_name):
        cursor.execute(
            f"UPDATE dbo.{table} SET {attach_column_name}=? WHERE {pk}=?",
            (int(new_ids[0]), int(ref_id))
        )

    return new_ids

if __name__ == '__main__':
    init_db()
    app.run(host='0.0.0.0', port=5152, debug=True)
