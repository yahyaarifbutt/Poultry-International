"""
extensions.py — Shared infrastructure for all Blueprint modules.

All modules import from here to avoid circular imports and code duplication.
Nothing in this file imports from any module/* file.
"""

import os
import json
import math
import re
import calendar
import mimetypes
import io
import datetime as dt_module

from functools import wraps
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from uuid import uuid4
from datetime import datetime, date, timedelta
from itertools import zip_longest

import pyodbc
from flask import (
    Flask, render_template, request, redirect, url_for,
    session, flash, current_app, jsonify, Response, send_file, abort
)
from flask_caching import Cache
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

from config import DATABASE_CONNECTION_STRING, LOCAL_DATABASE_CONNECTION_STRING

# ─────────────────────────────────────────────────────────────────────────────
# Cache (initialised in app factory via cache.init_app(app))
# ─────────────────────────────────────────────────────────────────────────────
cache = Cache()

# ─────────────────────────────────────────────────────────────────────────────
# Database helpers
# ─────────────────────────────────────────────────────────────────────────────

def get_db_connection():
    """Connect to SQL Server and return a pyodbc connection.

    Uses LOCAL_DATABASE_CONNECTION_STRING when the environment variable
    USE_LOCAL_DB=1 is set (local testing only).
    Falls back to DATABASE_CONNECTION_STRING for all other cases (production).
    """
    use_local = os.environ.get('USE_LOCAL_DB', '0').strip() == '1'
    conn_string = LOCAL_DATABASE_CONNECTION_STRING if use_local else DATABASE_CONNECTION_STRING
    try:
        conn = pyodbc.connect(conn_string)
        cursor = conn.cursor()
        cursor.fast_executemany = True
        return conn
    except Exception as e:
        print(f"Connection Failed: {e}")
        return None


def paginate_query(cursor, base_query, count_query, params, page, per_page=20):
    """Generic paginator using SQL Server OFFSET/FETCH NEXT."""
    offset = (page - 1) * per_page

    cursor.execute(count_query, params)
    total_records = cursor.fetchone()[0]
    total_pages = (total_records + per_page - 1) // per_page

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
        "offset": offset,
    }


# ─────────────────────────────────────────────────────────────────────────────
# Auth decorators
# ─────────────────────────────────────────────────────────────────────────────

def login_required(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'error')
            return redirect(url_for('auth.login'))
        return f(*args, **kwargs)
    return decorated_function


def role_required(required_roles):
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            if 'user_id' not in session:
                flash('Please log in to access this page.', 'error')
                return redirect(url_for('auth.login'))
            user_role = session.get('role')
            if user_role == 'admin':
                return f(*args, **kwargs)
            if user_role not in required_roles:
                flash('You do not have permission to access this page.', 'error')
                return redirect(url_for('dashboard.dashboard'))
            return f(*args, **kwargs)
        return decorated_function
    return decorator


# ─────────────────────────────────────────────────────────────────────────────
# Template filter
# ─────────────────────────────────────────────────────────────────────────────

def format_currency(value):
    try:
        return "{:,.2f}".format(float(value))
    except (ValueError, TypeError):
        return "0.00"

def datetimeformat(value, format='%Y-%m-%d'):
    if value is None:
        return ""
    try:
        return value.strftime(format)
    except Exception:
        return str(value)


# ─────────────────────────────────────────────────────────────────────────────
# Chart of Accounts helpers
# ─────────────────────────────────────────────────────────────────────────────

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
        start = {
            'Asset':    10001,
            'Liability': 20001,
            'Revenue':  60001,
            'Expense':  80001,
            'Equity':   30001,
        }
        return start.get(account_type)
    return result + 1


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


# ─────────────────────────────────────────────────────────────────────────────
# Farm / Vicinity helpers
# ─────────────────────────────────────────────────────────────────────────────

def load_farms():
    """Return list of (VicinityID, VicinityName) for every Vicinity tagged as a Farm House."""
    conn = get_db_connection()
    cursor = conn.cursor()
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

    cursor.execute("""
        SELECT VicinityID, VicinityName
          FROM Vicinity
         WHERE VicinityTypeID = ?
    """, (farm_type_id,))
    farms = cursor.fetchall()
    conn.close()
    return farms


# ─────────────────────────────────────────────────────────────────────────────
# Ledger helpers
# ─────────────────────────────────────────────────────────────────────────────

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
        sale_id = cursor.execute('SELECT SCOPE_IDENTITY()').fetchone()[0]
        conn.commit()
    except pyodbc.Error as e:
        conn.rollback()
        raise e
    finally:
        conn.close()

    return sale_id, balance_amount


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


# ─────────────────────────────────────────────────────────────────────────────
# Utility helpers
# ─────────────────────────────────────────────────────────────────────────────

def safe_int(value):
    if value is None:
        return None
    if str(value).strip().lower() in ('', 'none', 'null', 'undefined'):
        return None
    try:
        return int(value)
    except (ValueError, TypeError):
        return None


def parse_date(date_str):
    if not date_str:
        return None
    date_str = date_str.strip()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%m/%d/%Y", "%d%m%y", "%d%m%Y"):
        try:
            return datetime.strptime(date_str, fmt)
        except ValueError:
            continue
    raise ValueError(f"Invalid date format: {date_str}")


# ─────────────────────────────────────────────────────────────────────────────
# Draft helpers
# ─────────────────────────────────────────────────────────────────────────────

def delete_active_form_draft(cursor, form_name):
    user_id = session.get("user_id")
    if not user_id:
        return
    cursor.execute("""
        DELETE FROM FormDrafts
        WHERE UserID = ?
          AND FormName = ?
          AND IsSubmitted = 0
    """, (user_id, form_name))


# ─────────────────────────────────────────────────────────────────────────────
# Attachment helpers
# ─────────────────────────────────────────────────────────────────────────────

_REF = {
    'S': {'table': 'Sales',      'pk': 'SalesID',      'folder': 'sales'},
    'P': {'table': 'Purchase',   'pk': 'PurchaseID',   'folder': 'purchase'},
    'E': {'table': 'Expense',    'pk': 'ExpenseID',    'folder': 'expense'},
    'R': {'table': 'Receivable', 'pk': 'ReceivableID', 'folder': 'receipt'},
    'J': {'table': 'JournalVouchers', 'pk': 'JVId',    'folder': 'journal_voucher'},
    'Y': {'table': 'Payable',    'pk': 'PayableID',    'folder': 'payable'},
    'H': {'table': 'Hatchery',   'pk': 'HatcheryID',   'folder': 'hatchery'},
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
    ref_type,
    ref_id,
    request_files,
    doc_date=None,
    ref_code=None,
    attach_column_name='AttachID',
    max_db_bytes=20*1024*1024,
):
    meta = _REF.get(ref_type)
    if not meta or not request_files or not ref_id:
        return []

    if not isinstance(request_files, (list, tuple)):
        request_files = [request_files]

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

    has_ref_type   = _col_exists(cursor, 'Attachment', 'ReferenceType')
    has_imagebytes = _col_exists(cursor, 'Attachment', 'ImageBytes')
    has_filepath   = _col_exists(cursor, 'Attachment', 'FilePath')
    has_filename   = _col_exists(cursor, 'Attachment', 'FileName')
    has_mimetype   = _col_exists(cursor, 'Attachment', 'MimeType')
    has_sortorder  = _col_exists(cursor, 'Attachment', 'SortOrder')

    yyyy, mm = 'unknown', 'unknown'
    if doc_date:
        try:
            s = str(doc_date)[:10]
            parts = s.split('-')
            if len(parts) >= 2:
                yyyy, mm = parts[0], parts[1]
        except Exception:
            pass

    kind_folder = meta['folder']
    code_folder = ref_code or f"{ref_type}-{ref_id}"
    new_ids = []
    allowed_ext = {'.png', '.jpg', '.jpeg', '.pdf', '.gif', '.webp'}

    for sort_index, request_file in enumerate(files, start=1):
        original_name = secure_filename(getattr(request_file, 'filename', '') or '')
        mimetype = getattr(request_file, 'mimetype', None) or 'application/octet-stream'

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

    table = meta['table']
    pk    = meta['pk']

    if new_ids and _col_exists(cursor, table, attach_column_name):
        cursor.execute(
            f"UPDATE dbo.{table} SET {attach_column_name}=? WHERE {pk}=?",
            (int(new_ids[0]), int(ref_id))
        )

    return new_ids


# ─────────────────────────────────────────────────────────────────────────────
# Context Processors (to be registered on app)
# ─────────────────────────────────────────────────────────────────────────────

def inject_integer_fields():
    conn = get_db_connection()
    if conn is None:
        return dict(integer_fields=[])
    cursor = conn.cursor()
    cursor.execute("""
        SELECT COLUMN_NAME
        FROM INFORMATION_SCHEMA.COLUMNS
        WHERE DATA_TYPE IN ('int','smallint','bigint','tinyint')
    """)
    rows = cursor.fetchall()
    conn.close()
    integer_fields = [row.COLUMN_NAME for row in rows]
    return dict(integer_fields=integer_fields)


# ─────────────────────────────────────────────────────────────────────────────
# Database initialisation (called once from app factory)
# ─────────────────────────────────────────────────────────────────────────────

def init_db():
    """Initialize the database schema (create tables if they don't exist)."""
    conn = get_db_connection()
    if conn:
        cursor = conn.cursor()
        try:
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

            cursor.execute('''
                IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'FormDrafts')
                BEGIN
                    CREATE TABLE FormDrafts (
                        DraftID INT IDENTITY(1, 1) PRIMARY KEY,
                        UserID INT NOT NULL,
                        FormName VARCHAR(100) NOT NULL,
                        DraftData NVARCHAR(MAX) NOT NULL,
                        IsSubmitted BIT NOT NULL DEFAULT 0,
                        CreatedAt DATETIME NOT NULL DEFAULT GETDATE(),
                        UpdatedAt DATETIME NOT NULL DEFAULT GETDATE(),
                        FOREIGN KEY (UserID) REFERENCES users(id)
                    )
                END
            ''')

            conn.commit()
            print("POULTRY_DB tables created!")
        except pyodbc.Error as e:
            conn.rollback()
            print(f"Error initializing database: {str(e)}")
        finally:
            conn.close()
