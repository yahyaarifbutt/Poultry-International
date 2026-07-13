from flask import Blueprint, request, session, redirect, url_for, flash, render_template, abort
from functools import wraps
import pyodbc

rbac_bp = Blueprint('rbac', __name__, template_folder='templates')

# ─────────────────────────────────────────────────────────────────────────────
# 1. FIXED CONNECTION STRING
# ─────────────────────────────────────────────────────────────────────────────
DATABASE_CONNECTION_STRING = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=DESKTOP-E4OHDFT;"
    "DATABASE=Poultry_DB;"
    "Trusted_Connection=yes;"
    "TrustServerCertificate=yes;"
)

RBAC_SYSTEM_VERSION = 1

WHITELIST_EXCLUSIONS = {
    # Endpoints
    'login', 'logout', 'register', 'home', 'dashboard', 'static',
    # Paths
    '/', '/login', '/logout', '/register', '/dashboard'
}

def get_db_connection():
    try:
        return pyodbc.connect(DATABASE_CONNECTION_STRING)
    except Exception as e:
        print(f"RBAC DB Connection Failed: {e}")
        return None

# 1. Global Permission Helper
def has_perm(module_name, action, strict=False):
    # Check if user is logged in
    if 'user_id' not in session:
        return False
        
    role_name = session.get('role', '').strip().lower()
    
    # Superadmin bypass
    if role_name == 'admin':
        return True
        
    # Check session-cached permissions for high performance
    perms = session.get('permissions', [])
    perm_string = f"{module_name.strip().lower()}:{action.strip().lower()}"
    if perm_string in perms:
        return True
        
    # Cascading/Legacy fallbacks for Vouchers
    if module_name.strip().lower() in ('journal voucher', 'payment voucher'):
        # If user has Accounts permission, grant access to Vouchers
        accounts_perm = f"accounts:{action.strip().lower()}"
        if accounts_perm in perms:
            return True
        if not strict and action.strip().lower() == 'view':
            for act in ['create', 'edit', 'delete']:
                if f"accounts:{act}" in perms:
                    return True

    # Cascading Logic: If 'View' is checked and user has 'Create', 'Edit', or 'Delete', grant 'View'
    if not strict and action.strip().lower() == 'view':
        for act in ['create', 'edit', 'delete']:
            if f"{module_name.strip().lower()}:{act}" in perms:
                return True
                
    return False

# 2. Dynamic Route to Permission Mapper
def map_endpoint_to_permission(endpoint, path, method, args):
    endpoint_lower = (endpoint or "").lower()
    path_lower = (path or "").lower()
    
    # Identify Module
    if 'report' in endpoint_lower or '/reports/' in path_lower or endpoint_lower == 'reports':
        module = 'Reports'
    elif 'receipt_purchase' in endpoint_lower or 'receipt_purchase' in path_lower:
        module = 'Purchases'
    elif 'journal_voucher' in endpoint_lower or 'list_journal_vouchers' in endpoint_lower or '/journal_vouchers' in path_lower:
        module = 'Journal Voucher'
    elif 'voucher_pay' in endpoint_lower or 'add_voucher_pay' in endpoint_lower or '/voucher_pay' in path_lower:
        module = 'Payment Voucher'
    elif 'receipt' in endpoint_lower or 'payment' in endpoint_lower or 'receive' in endpoint_lower:
        module = 'Receipts'
    elif 'expense' in endpoint_lower:
        module = 'Expenses'
    elif 'sale' in endpoint_lower or 'customer_sales' in endpoint_lower:
        module = 'Sales'
    elif 'purchase' in endpoint_lower or 'bill' in endpoint_lower:
        module = 'Purchases'
    elif 'employee' in endpoint_lower or 'emp_' in endpoint_lower or 'job' in endpoint_lower:
        module = 'Employees'
    elif 'farm' in endpoint_lower or 'flock' in endpoint_lower:
        module = 'Farms'
    elif 'hatch' in endpoint_lower:
        module = 'Hatchery'
    elif 'bank' in endpoint_lower:
        module = 'Banks'
    elif 'asset' in endpoint_lower:
        module = 'Assets'
    elif 'account' in endpoint_lower or 'voucher' in endpoint_lower or 'chart' in endpoint_lower:
        module = 'Accounts'
    elif 'parameter' in endpoint_lower or 'partner' in endpoint_lower or 'product' in endpoint_lower or 'inventory' in endpoint_lower or 'stock' in endpoint_lower or 'vicinity' in endpoint_lower or 'tax' in endpoint_lower or 'project' in endpoint_lower or 'role' in endpoint_lower or 'rbac' in endpoint_lower or 'uom' in endpoint_lower or 'location' in endpoint_lower or 'dcno' in endpoint_lower or 'rrno' in endpoint_lower or 'draft' in endpoint_lower or 'attachment' in endpoint_lower or 'category' in endpoint_lower:
        module = 'System'
    elif 'admin_dashboard' in endpoint_lower or 'user' in endpoint_lower or 'status' in endpoint_lower or '/admin/' in path_lower:
        module = 'System'
    else:
        # Fallback to none for truly unregistered system routes
        return None, None
        
    # Identify Action
    if module == 'Reports':
        action = 'View'
    elif 'check_dcno' in endpoint_lower or 'check_rrno' in endpoint_lower:
        action = 'View'
    elif 'assign_role' in endpoint_lower or 'toggle_user_status' in endpoint_lower:
        action = 'Edit'
    elif args.get('edit') == '1' or args.get('update') == '1':
        action = 'Edit'
    elif args.get('view') == '1':
        action = 'View'
    elif args.get('delete') == '1':
        action = 'Delete'
    elif args.get('add') == '1' or args.get('create') == '1':
        action = 'Create'
    elif 'edit' in endpoint_lower or 'update' in endpoint_lower or '/edit/' in path_lower or '/update/' in path_lower:
        action = 'Edit'
    elif 'delete' in endpoint_lower or 'remove' in endpoint_lower or '/delete' in path_lower or '/remove' in path_lower:
        action = 'Delete'
    elif 'add' in endpoint_lower or 'create' in endpoint_lower or 'register' in endpoint_lower or '/add' in path_lower or '/create' in path_lower:
        action = 'Create'
    elif method == 'POST':
        action = 'Create'
    else:
        action = 'View'
        
    return module, action

# 3. Middleware to intercept requests
def register_rbac(app):
    @app.before_request
    def check_permissions():
        endpoint = request.endpoint
        path = request.path
        
        # Exclude static assets immediately
        if path.startswith('/static/'):
            return
            
        # 1. Load user role & granular permissions cache immediately if logged in
        if 'user_id' in session:
            conn = get_db_connection()
            
            # GUARD CLAUSE: Database connection failed
            if not conn:
                session.clear()
                flash('Database connection failed. You have been logged out for safety.', 'error')
                return redirect('/login')

            try:
                cursor = conn.cursor()
                # Sync user's relational role_id with text role column dynamically
                cursor.execute("""
                    UPDATE u
                    SET u.role_id = r.id
                    FROM users u
                    JOIN roles r ON LOWER(u.role) = LOWER(r.name)
                    WHERE u.role_id IS NULL OR LOWER(r.name) != LOWER(u.role)
                """)
                conn.commit()
                
                cursor.execute("""
                    SELECT u.role_id, r.name, u.is_active 
                    FROM users u 
                    LEFT JOIN roles r ON u.role_id = r.id 
                    WHERE u.id = ?
                """, (session['user_id'],))
                row = cursor.fetchone()
                
                if row:
                    role_id, role_name, is_active = row
                    
                    # Safe fallback: If successfully authenticated but role_id is NULL/None, auto-assign default 'viewer' role ID
                    if role_id is None:
                        cursor.execute("SELECT id FROM roles WHERE LOWER(name) = 'viewer'")
                        viewer_row = cursor.fetchone()
                        if viewer_row:
                            viewer_role_id = viewer_row[0]
                            cursor.execute("UPDATE users SET role_id = ?, role = 'viewer' WHERE id = ?", (viewer_role_id, session['user_id']))
                            conn.commit()
                            role_id = viewer_role_id
                            role_name = 'viewer'
                            
                    if not is_active:
                        conn.close()
                        session.clear()
                        flash('Your account has been suspended by an administrator.', 'error')
                        return redirect(url_for('login'))
                        
                    # If role changed in DB, or system permissions version mismatch, force re-cache permissions
                    if (session.get('role_id') != role_id or 
                        session.get('role') != (role_name.strip().lower() if role_name else 'viewer') or
                        session.get('permissions_version') != RBAC_SYSTEM_VERSION):
                        
                        session['role_id'] = role_id
                        session['role'] = role_name.strip().lower() if role_name else 'viewer'
                        session['permissions_version'] = RBAC_SYSTEM_VERSION
                        
                        # Load permissions cache
                        if session['role'] == 'admin':
                            session['permissions'] = [] # Superadmin has total access
                        else:
                            cursor.execute("""
                                SELECT module_name, action_name 
                                FROM role_permissions 
                                WHERE role_id = ?
                            """, (role_id,))
                            perms = [f"{r[0].strip().lower()}:{r[1].strip().lower()}" for r in cursor.fetchall()]
                            session['permissions'] = perms
            except Exception as e:
                print(f"Error checking user state: {e}")
            finally:
                if conn:
                    conn.close()

            # Enforce Dashboard View control and auto-routing for authenticated users
            if endpoint in ['dashboard', 'home'] or path in ['/dashboard', '/']:
                role_name = session.get('role', '').strip().lower()
                if role_name != 'admin' and not has_perm('Dashboard', 'View'):
                    allowed_modules = ['Accounts', 'Sales', 'Receipts', 'Expenses', 'Purchases', 'Employees', 'Farms', 'Hatchery', 'Banks', 'Assets', 'Reports', 'System']
                    module_paths = {
                        'Accounts': '/chart_of_accounts',
                        'Sales': '/sales_invoices',
                        'Receipts': '/receipt_list',
                        'Expenses': '/expense_list',
                        'Purchases': '/purchase_bill_list',
                        'Employees': '/add_employee',
                        'Farms': '/farms',
                        'Hatchery': '/hatch_inventory',
                        'Banks': '/bank_list',
                        'Assets': '/asset_list',
                        'Reports': '/reports',
                        'System': '/partner_list'
                    }
                    target_url = None
                    for mod in allowed_modules:
                        if has_perm(mod, 'View'):
                            target_url = module_paths.get(mod)
                            break
                            
                    if target_url:
                        flash("You do not have permission to view the Dashboard. Redirected to authorized section.", "info")
                        return redirect(target_url)
                    else:
                        session.clear()
                        flash("Access Denied: You do not have permission to access any system modules.", "error")
                        return redirect(url_for('login'))

        # 2. Exclude public/whitelisted routes using WHITELIST_EXCLUSIONS
        if not endpoint or endpoint in WHITELIST_EXCLUSIONS or path in WHITELIST_EXCLUSIONS or path.startswith('/static/') or '/draft/' in path:
            return
            
        # 3. For restricted routes, ensure user is logged in
        if 'user_id' not in session:
            flash('Please log in to access this page.', 'error')
            return redirect(url_for('login'))
            
        # 4. Superadmin has full bypass
        if session.get('role') == 'admin':
            return
            
        # 5. Resolve required permissions for the current request
        module, action = map_endpoint_to_permission(endpoint, path, request.method, request.args)
        
        # Enforce fail-closed for any unmapped route
        if not module or not action:
            flash(f"Access Denied: Unregistered system route ({endpoint or path}).", "error")
            return redirect(url_for('dashboard'))
            
        # Enforce RBAC validation
        if not has_perm(module, action):
            flash(f"Access Denied: You do not have permission to perform this action ({module}:{action}).", "error")
            return redirect(url_for('dashboard'))
            
    app.register_blueprint(rbac_bp)
    app.context_processor(lambda: dict(has_perm=has_perm, get_all_roles=get_all_roles, get_all_users=get_all_users))

# 4. Database Initialization & Legacy Sync
def init_rbac_db():
    conn = get_db_connection()
    if not conn:
        print("❌ Cannot initialize RBAC DB: Connection failed.")
        return

    try:
        cursor = conn.cursor()
        # Create roles table
        cursor.execute('''
            IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'roles')
            BEGIN
                CREATE TABLE roles (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    name NVARCHAR(50) NOT NULL UNIQUE,
                    description NVARCHAR(255) NULL
                )
            END
        ''')
        
        # Create role_permissions table
        cursor.execute('''
            IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'role_permissions')
            BEGIN
                CREATE TABLE role_permissions (
                    id INT IDENTITY(1,1) PRIMARY KEY,
                    role_id INT NOT NULL FOREIGN KEY REFERENCES roles(id) ON DELETE CASCADE,
                    module_name NVARCHAR(100) NOT NULL,
                    action_name NVARCHAR(50) NOT NULL,
                    CONSTRAINT UQ_Role_Module_Action UNIQUE (role_id, module_name, action_name)
                )
            END
        ''')
        
        # Alter users table to support relational integrity & activation
        cursor.execute('''
            IF NOT EXISTS (SELECT * FROM sys.columns WHERE object_id = OBJECT_ID('users') AND name = 'role_id')
            BEGIN
                ALTER TABLE users ADD role_id INT NULL FOREIGN KEY REFERENCES roles(id)
            END
        ''')
        
        cursor.execute('''
            IF NOT EXISTS (SELECT * FROM sys.columns WHERE object_id = OBJECT_ID('users') AND name = 'is_active')
            BEGIN
                ALTER TABLE users ADD is_active BIT NOT NULL DEFAULT 1
            END
        ''')
        
        # Seed default roles (matching the standard Poultry International options)
        default_roles = [
            ('admin', 'System Administrator with full access'),
            ('sales', 'Sales Specialist role'),
            ('management', 'Management role with write access across modules'),
            ('viewer', 'Read-only access to all modules')
        ]
        for role_name, desc in default_roles:
            cursor.execute("SELECT id FROM roles WHERE LOWER(name) = ?", (role_name,))
            if not cursor.fetchone():
                cursor.execute("INSERT INTO roles (name, description) VALUES (?, ?)", (role_name, desc))
                
        # Seed default permissions for management role (all modules except Delete)
        cursor.execute("SELECT id FROM roles WHERE name = 'management'")
        mgt_row = cursor.fetchone()
        if mgt_row:
            mgt_role_id = mgt_row[0]
            modules = ['Dashboard', 'Accounts', 'Journal Voucher', 'Payment Voucher', 'Sales', 'Receipts', 'Expenses', 'Purchases', 'Employees', 'Farms', 'Hatchery', 'Banks', 'Assets', 'Reports', 'System']
            for mod in modules:
                for act in ['View', 'Create', 'Edit']:
                    try:
                        cursor.execute("""
                            INSERT INTO role_permissions (role_id, module_name, action_name)
                            VALUES (?, ?, ?)
                        """, (mgt_role_id, mod, act))
                    except pyodbc.IntegrityError:
                        pass
                        
        # Seed default permissions for sales role (Sales, Receipts, Purchases, Reports)
        cursor.execute("SELECT id FROM roles WHERE name = 'sales'")
        sales_row = cursor.fetchone()
        if sales_row:
            sales_role_id = sales_row[0]
            for mod in ['Dashboard', 'Sales', 'Receipts', 'Purchases', 'Reports']:
                for act in ['View', 'Create', 'Edit']:
                    try:
                        cursor.execute("""
                            INSERT INTO role_permissions (role_id, module_name, action_name)
                            VALUES (?, ?, ?)
                        """, (sales_role_id, mod, act))
                    except pyodbc.IntegrityError:
                        pass
                        
        # Seed default permissions for viewer role (View only for all modules)
        cursor.execute("SELECT id FROM roles WHERE name = 'viewer'")
        viewer_row = cursor.fetchone()
        if viewer_row:
            viewer_role_id = viewer_row[0]
            modules = ['Dashboard', 'Accounts', 'Journal Voucher', 'Payment Voucher', 'Sales', 'Receipts', 'Expenses', 'Purchases', 'Employees', 'Farms', 'Hatchery', 'Banks', 'Assets', 'Reports', 'System']
            for mod in modules:
                try:
                    cursor.execute("""
                        INSERT INTO role_permissions (role_id, module_name, action_name)
                        VALUES (?, ?, 'View')
                    """, (viewer_role_id, mod))
                except pyodbc.IntegrityError:
                    pass
                    
        # Perform dynamic user migration
        cursor.execute("""
            UPDATE u
            SET u.role_id = r.id
            FROM users u
            JOIN roles r ON LOWER(u.role) = LOWER(r.name)
            WHERE u.role_id IS NULL
        """)
        
        # Fallback for empty or unrecognized text roles
        cursor.execute("SELECT id FROM roles WHERE name = 'viewer'")
        viewer_id = cursor.fetchone()[0]
        cursor.execute("UPDATE users SET role_id = ? WHERE role_id IS NULL", (viewer_id,))
        
        # Sync Journal Voucher and Payment Voucher permissions from Accounts for all roles (Migration)
        cursor.execute("SELECT id FROM roles")
        role_ids = [r[0] for r in cursor.fetchall()]
        for rid in role_ids:
            for new_mod in ['Journal Voucher', 'Payment Voucher']:
                try:
                    cursor.execute("""
                        INSERT INTO role_permissions (role_id, module_name, action_name)
                        SELECT ?, ?, action_name
                        FROM role_permissions
                        WHERE role_id = ? AND LOWER(module_name) = 'accounts'
                        AND action_name NOT IN (
                            SELECT action_name 
                            FROM role_permissions 
                            WHERE role_id = ? AND LOWER(module_name) = LOWER(?)
                        )
                    """, (rid, new_mod, rid, rid, new_mod))
                except Exception as ex:
                    print(f"Error migrating permissions for role ID {rid}: {ex}")
                    
        conn.commit()
        print("✅ RBAC database initialized and users migrated successfully!")
    except Exception as e:
        conn.rollback()
        print(f"❌ Error during RBAC database initialization: {e}")
    finally:
        if conn:
            conn.close()

# 5. Role Blueprint Management Handlers (Admin Only)

@rbac_bp.route('/roles', methods=['GET'])
def list_roles():
    if 'user_id' not in session or session.get('role') != 'admin':
        flash('Only administrators can access Role Management.', 'error')
        return redirect(url_for('dashboard'))
        
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return redirect(url_for('dashboard'))

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, description FROM roles ORDER BY id")
        roles_list = []
        for rid, name, desc in cursor.fetchall():
            cursor.execute("SELECT module_name, action_name FROM role_permissions WHERE role_id = ?", (rid,))
            perms = [f"{r[0]}:{r[1]}" for r in cursor.fetchall()]
            roles_list.append({
                'id': rid,
                'name': name,
                'description': desc or '',
                'permissions': ','.join(perms)
            })
            
        return render_template('roles.html', roles=roles_list)
    except Exception as e:
        flash(f"Error loading roles: {e}", "error")
        return redirect(url_for('dashboard'))
    finally:
        if conn:
            conn.close()

@rbac_bp.route('/add_role', methods=['POST'])
def add_role():
    global RBAC_SYSTEM_VERSION
    if 'user_id' not in session or session.get('role') != 'admin':
        return 'Unauthorized', 403
        
    name = request.form.get('name', '').strip()
    permissions = request.form.getlist('permissions') or request.form.getlist('permissions[]')
    
    if not name:
        return 'Role name is required', 400
        
    conn = get_db_connection()
    if not conn:
        return 'Database connection failed', 500

    try:
        cursor = conn.cursor()
        cursor.execute("INSERT INTO roles (name, description) OUTPUT INSERTED.id VALUES (?, ?)", (name, f"Custom role: {name}"))
        new_role_id = cursor.fetchone()[0]
        
        for perm in permissions:
            if ':' in perm:
                mod, act = perm.split(':', 1)
                cursor.execute("""
                    INSERT INTO role_permissions (role_id, module_name, action_name)
                    VALUES (?, ?, ?)
                """, (new_role_id, mod.strip(), act.strip()))
                
        conn.commit()
        RBAC_SYSTEM_VERSION += 1
        flash(f"Role '{name}' created successfully!", "success")
        return 'Success', 200
    except Exception as e:
        conn.rollback()
        return str(e), 500
    finally:
        if conn:
            conn.close()

@rbac_bp.route('/update_role', methods=['POST'])
def update_role():
    global RBAC_SYSTEM_VERSION
    if 'user_id' not in session or session.get('role') != 'admin':
        return 'Unauthorized', 403
        
    role_id = request.form.get('id')
    name = request.form.get('name', '').strip()
    permissions = request.form.getlist('permissions') or request.form.getlist('permissions[]')
    
    if not role_id or not name:
        return 'Missing parameters', 400
        
    conn = get_db_connection()
    if not conn:
        return 'Database connection failed', 500

    try:
        cursor = conn.cursor()
        cursor.execute("UPDATE roles SET name = ? WHERE id = ?", (name, int(role_id)))
        cursor.execute("DELETE FROM role_permissions WHERE role_id = ?", (int(role_id),))
        
        for perm in permissions:
            if ':' in perm:
                mod, act = perm.split(':', 1)
                cursor.execute("""
                    INSERT INTO role_permissions (role_id, module_name, action_name)
                    VALUES (?, ?, ?)
                """, (int(role_id), mod.strip(), act.strip()))
                
        conn.commit()
        RBAC_SYSTEM_VERSION += 1
        flash(f"Role '{name}' updated successfully!", "success")
        return 'Success', 200
    except Exception as e:
        conn.rollback()
        return str(e), 500
    finally:
        if conn:
            conn.close()

@rbac_bp.route('/delete_role', methods=['POST'])
def delete_role():
    global RBAC_SYSTEM_VERSION
    if 'user_id' not in session or session.get('role') != 'admin':
        return 'Unauthorized', 403
        
    role_id = request.form.get('id')
    if not role_id:
        return 'Missing role ID', 400
        
    conn = get_db_connection()
    if not conn:
        return 'Database connection failed', 500

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM roles WHERE id = ?", (int(role_id),))
        row = cursor.fetchone()
        if row and row[0].lower() in ['admin', 'sales', 'management', 'viewer']:
            return 'Cannot delete default system roles', 400
            
        cursor.execute("DELETE FROM roles WHERE id = ?", (int(role_id),))
        conn.commit()
        RBAC_SYSTEM_VERSION += 1
        flash("Role deleted successfully!", "success")
        return 'Success', 200
    except Exception as e:
        conn.rollback()
        return str(e), 500
    finally:
        if conn:
            conn.close()

# 6. Global Context Database Helper Functions

def get_all_roles():
    conn = get_db_connection()
    if not conn:
        return []

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name, description FROM roles ORDER BY id")
        roles_list = []
        for rid, name, desc in cursor.fetchall():
            cursor.execute("SELECT module_name, action_name FROM role_permissions WHERE role_id = ?", (rid,))
            perms = [f"{r[0].strip()}:{r[1].strip()}" for r in cursor.fetchall()]
            roles_list.append({
                'id': rid,
                'name': name.strip(),
                'description': desc or '',
                'permissions': ','.join(perms)
            })
        return roles_list
    except Exception as e:
        print(f"Error in get_all_roles: {e}")
        return []
    finally:
        if conn:
            conn.close()

def get_all_users():
    conn = get_db_connection()
    if not conn:
        return []

    try:
        cursor = conn.cursor()
        cursor.execute("""
            SELECT u.id, u.username, u.email, u.role, u.role_id, u.is_active, r.name as role_name
            FROM users u
            LEFT JOIN roles r ON u.role_id = r.id
            ORDER BY u.id
        """)
        users_list = []
        for row in cursor.fetchall():
            users_list.append({
                'id': row[0],
                'username': row[1].strip() if row[1] else '',
                'email': row[2].strip() if row[2] else '',
                'role': row[3].strip() if row[3] else '',
                'role_id': row[4],
                'is_active': bool(row[5]),
                'role_name': (row[6] or row[3] or 'viewer').strip()
            })
        return users_list
    except Exception as e:
        print(f"Error in get_all_users: {e}")
        return []
    finally:
        if conn:
            conn.close()

# 7. Dynamic User Status and Custom Role Blueprint Handlers

@rbac_bp.route('/toggle_user_status/<int:user_id>', methods=['POST'])
def toggle_user_status(user_id):
    global RBAC_SYSTEM_VERSION
    if 'user_id' not in session or session.get('role') != 'admin':
        return 'Unauthorized', 403
        
    conn = get_db_connection()
    if not conn:
        return 'Database connection failed', 500

    try:
        cursor = conn.cursor()
        # Get current status
        cursor.execute("SELECT is_active FROM users WHERE id = ?", (user_id,))
        row = cursor.fetchone()
        if not row:
            return 'User not found', 404
            
        new_status = 0 if row[0] else 1
        cursor.execute("UPDATE users SET is_active = ? WHERE id = ?", (new_status, user_id))
        conn.commit()
        RBAC_SYSTEM_VERSION += 1
        return {'status': 'success', 'is_active': bool(new_status)}, 200
    except Exception as e:
        conn.rollback()
        return str(e), 500
    finally:
        if conn:
            conn.close()

@rbac_bp.route('/admin/assign_role_custom/<int:user_id>', methods=['POST'])
def assign_role_custom(user_id):
    global RBAC_SYSTEM_VERSION
    if 'user_id' not in session or session.get('role') != 'admin':
        return 'Unauthorized', 403
        
    role_id = request.form.get('role_id')
    if not role_id:
        return 'Role ID is required', 400
        
    conn = get_db_connection()
    if not conn:
        return 'Database connection failed', 500

    try:
        cursor = conn.cursor()
        cursor.execute("SELECT id, name FROM roles WHERE id = ?", (int(role_id),))
        role_row = cursor.fetchone()
        if not role_row:
            return 'Role not found', 404
            
        r_id, r_name = role_row
        # Update both relational role_id and text role column so both match perfectly
        cursor.execute("UPDATE users SET role_id = ?, role = ? WHERE id = ?", (r_id, r_name.strip().lower(), user_id))
        conn.commit()
        RBAC_SYSTEM_VERSION += 1
        return {'status': 'success', 'role_name': r_name}, 200
    except Exception as e:
        conn.rollback()
        return str(e), 500
    finally:
        if conn:
            conn.close()