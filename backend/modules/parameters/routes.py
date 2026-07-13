"""
modules/parameters/routes.py
Parameter management, taxes, location/vicinity add-ajax.
"""

import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify

from extensions import get_db_connection, login_required, role_required

parameters_bp = Blueprint('parameters', __name__)


@parameters_bp.route('/parameter_management', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def parameter_management():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return redirect(url_for('dashboard.dashboard'))

    cursor = conn.cursor()

    if request.method == 'POST':
        try:
            parameter_name = request.form['parameter_name'].strip()
            parameter_category = request.form['parameter_category'].strip()
            description = request.form['description'].strip()

            if not parameter_name or not parameter_category or not description:
                flash('Please fill out all fields.', 'error')
                return redirect(url_for('parameters.parameter_management'))

            query = """
                INSERT INTO Parameter (ParameterName, ParameterCategory, Description)
                VALUES (?, ?, ?)
            """
            cursor.execute(query, (parameter_name, parameter_category, description))
            conn.commit()
            flash(f'{parameter_category} "{parameter_name}" added successfully!', 'success')
            return redirect(url_for('parameters.parameter_management'))

        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Database error: {str(e)}', 'error')
            return redirect(url_for('parameters.parameter_management'))
        except ValueError as e:
            flash(f'Invalid input: {str(e)}', 'error')
            return redirect(url_for('parameters.parameter_management'))
        finally:
            conn.close()

    conn.close()
    return render_template('parameter_management.html', parameters=parameters)


@parameters_bp.route('/parameters')
@login_required
def parameters():
    return redirect(url_for('parameters.parameter_management'))

@parameters_bp.route('/taxes/add', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_tax():
    # ─── POST REQUEST: Data Save Karna ───
    if request.method == 'POST':
        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            tax_type_id = int(request.form['taxTypeID'])
            tax_date    = request.form['taxDate']
            desc        = request.form.get('description', '').strip() or None
            rate        = float(request.form.get('taxRate', 0) or 0)
            selected_account_id = int(request.form['accountID'])

            # 1. Check Account Type for Input/Output Assignment
            cursor.execute("SELECT AccountTypeID FROM ChartOfAccounts WHERE AccountID = ?", (selected_account_id,))
            row = cursor.fetchone()
            if not row:
                flash('Invalid account selected.', 'error')
                return redirect(url_for('parameters.add_tax'))
            
            acc_type_id = row[0]
            input_acc_id = None
            output_acc_id = None
            tax_nature = ""

            # Agar Asset (18) ya Expense (22) hai -> Input Tax
            if acc_type_id in [18, 22]:
                input_acc_id = selected_account_id
                tax_nature = "INPUT"
            # Agar Liability (19) ya Revenue (21) hai -> Output Tax
            elif acc_type_id in [19, 21]:
                output_acc_id = selected_account_id
                tax_nature = "OUTPUT"
            else:
                # Kisi aur type ke liye default Output mein save kar le
                output_acc_id = selected_account_id
                tax_nature = "OUTPUT"

            # 2. Deactivate existing active tax of this type BUT specifically for the same nature (Input or Output)
            if tax_nature == "INPUT":
                cursor.execute("""
                    UPDATE Taxes 
                    SET IsActive = 0
                    WHERE TaxTypeID = ? AND IsActive = 1 AND InputAccountID IS NOT NULL
                """, (tax_type_id,))
            else:
                cursor.execute("""
                    UPDATE Taxes 
                    SET IsActive = 0
                    WHERE TaxTypeID = ? AND IsActive = 1 AND OutputAccountID IS NOT NULL
                """, (tax_type_id,))

            # 3. Insert the new active tax rate
            cursor.execute("""
                INSERT INTO Taxes
                   (TaxTypeID, TaxDate, [Description], TaxRate, InputAccountID, OutputAccountID, IsActive)
                VALUES (?, ?, ?, ?, ?, ?, 1)
            """, (tax_type_id, tax_date, desc, rate, input_acc_id, output_acc_id))
            
            conn.commit()
            flash('New tax rate added and set as active!', 'success')
            return redirect(url_for('parameters.add_tax'))

        except Exception as e:
            conn.rollback()
            flash(f'Error adding tax: {e}', 'error')
            return redirect(url_for('parameters.add_tax'))
        finally:
            cursor.close()
            conn.close()

    # ─── GET REQUEST: Form Load Karna ───
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        # Fetch Tax Types from Parameter Table
        cursor.execute("""
            SELECT ParameterID, ParameterName
              FROM Parameter
             WHERE ParameterCategory = 'Tax Type'
        """)
        tax_types = cursor.fetchall()

        # Fetch only Tax Related Accounts from COA
        cursor.execute("""
            SELECT AccountID, AccountName
            FROM ChartOfAccounts 
            WHERE AccountID IN (10030, 10031, 20010, 20017, 20018)
               OR AccountName LIKE '%Tax%' 
               OR AccountName LIKE '%GST%' 
               OR AccountName LIKE '%WHT%' 
               OR AccountName LIKE '%FED%'
            ORDER BY AccountName
        """)
        tax_accounts = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor.fetchall()]

    except Exception as e:
        flash(f'Error loading data: {e}', 'error')
        tax_types = []
        tax_accounts = []
    finally:
        cursor.close()
        conn.close()

    return render_template('add_tax.html', tax_types=tax_types, tax_accounts=tax_accounts)



@parameters_bp.route('/taxes/list')
@login_required
@role_required(['admin', 'management'])
def tax_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT 
                T.TaxID, 
                P.ParameterName, 
                T.TaxDate, 
                T.Description, 
                T.TaxRate,
                COA.AccountName,
                T.IsActive
            FROM Taxes T
            LEFT JOIN Parameter P ON T.TaxTypeID = P.ParameterID
            LEFT JOIN ChartOfAccounts COA 
                ON COA.AccountID = COALESCE(T.InputAccountID, T.OutputAccountID)
            ORDER BY T.IsActive DESC, T.TaxDate DESC
        """)
        taxes = cursor.fetchall()
    except Exception as e:
        flash(f'Error loading tax list: {e}', 'error')
        taxes = []
    finally:
        cursor.close()
        conn.close()

    return render_template('tax_list.html', taxes=taxes)



@parameters_bp.route('/taxes/toggle-status', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def toggle_tax_status():
    data = request.get_json()
    tax_id = data.get('tax_id')
    is_active = data.get('is_active') # 1 or 0

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        if is_active == 1:
            # 1. Pehle us TaxTypeID ke baki saare taxes ko inactive karo
            cursor.execute("""
                UPDATE Taxes 
                SET IsActive = 0 
                WHERE TaxTypeID = (SELECT TaxTypeID FROM Taxes WHERE TaxID = ?)
            """, (tax_id,))
            
            # 2. Phir sirf is tax ko active karo
            cursor.execute("UPDATE Taxes SET IsActive = 1 WHERE TaxID = ?", (tax_id,))
        else:
            # Sirf isay inactive karo
            cursor.execute("UPDATE Taxes SET IsActive = 0 WHERE TaxID = ?", (tax_id,))
            
        conn.commit()
        return jsonify(success=True)
    except Exception as e:
        conn.rollback()
        return jsonify(success=False, error=str(e)), 500
    finally:
        cursor.close()
        conn.close()


@parameters_bp.route('/add_tax_ajax', methods=['POST'])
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


@parameters_bp.route('/locations/add-ajax', methods=['POST'])
@login_required
def add_location_ajax():
    data = request.get_json() or {}
    name    = data.get('name', '').strip()
    category = data.get('category', 'City').strip()
    description = data.get('description', name).strip()

    if not name:
        return jsonify({'error': 'Name is required.'}), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO Parameter (ParameterName, ParameterCategory, Description)
            VALUES (?, ?, ?)
        """, (name, category, description))
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

    return jsonify({'id': new_id, 'name': name}), 200


@parameters_bp.route('/uom/add-ajax', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def add_uom_ajax():
    data = request.get_json() or {}
    name        = data.get('uom_name', '').strip()
    description = data.get('description', '').strip() or None

    if not name:
        return jsonify({'error': 'UOM Name is required.'}), 400

    conn = get_db_connection()
    cur  = conn.cursor()

    try:
        cur.execute("""
          INSERT INTO Parameter
            (ParameterName, ParameterCategory, Description)
          VALUES (?, 'Unit Of Measure', ?)
        """, (name, description))

        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        conn.close()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

    return jsonify({
        'uom_id':   new_id,
        'uom_name': name
    }), 200
