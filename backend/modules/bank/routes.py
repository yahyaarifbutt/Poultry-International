"""
modules/bank/routes.py
Bank management: add, list, edit, view bank, bank deposit.
"""

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify

from extensions import get_db_connection, login_required, role_required

bank_bp = Blueprint('bank', __name__)


@bank_bp.route('/banks/add', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_bank():
    conn = get_db_connection()
    cursor = conn.cursor()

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
            return redirect(url_for('bank.add_bank'))
        except Exception as e:
            conn.rollback()
            flash(f'Error adding bank: {e}', 'error')

    conn.close()
    return render_template('add_bank.html', locations=locations, cities=cities)


@bank_bp.route('/banks/list')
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


@bank_bp.route('/banks/edit/<int:bank_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def edit_bank(bank_id):
    conn = get_db_connection()
    cursor = conn.cursor()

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

    cursor.execute("SELECT * FROM Banks WHERE BankID = ?", (bank_id,))
    bank = cursor.fetchone()

    if not bank:
        flash('Bank not found!', 'error')
        return redirect(url_for('bank.bank_list'))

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
            return redirect(url_for('bank.bank_list'))
        except Exception as e:
            conn.rollback()
            flash(f'Error updating bank: {e}', 'error')

    conn.close()
    return render_template(
        'add_bank.html',
        bank=bank,
        locations=locations,
        cities=cities,
        view_mode=False
    )


@bank_bp.route('/banks/view/<int:bank_id>')
@login_required
@role_required(['admin', 'management'])
def view_bank(bank_id):
    conn = get_db_connection()
    cursor = conn.cursor()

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

    cursor.execute("SELECT * FROM Banks WHERE BankID = ?", (bank_id,))
    bank = cursor.fetchone()

    if not bank:
        flash('Bank not found!', 'error')
        return redirect(url_for('bank.bank_list'))

    conn.close()
    return render_template(
        'add_bank.html',
        bank=bank,
        locations=locations,
        cities=cities,
        view_mode=True
    )


@bank_bp.route('/bank/<int:bank_id>/details')
@login_required
def bank_details(bank_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT BankID, BankName, BankAccountNo, CurrentBalance
        FROM Banks
        WHERE BankID = ?
    """, (bank_id,))
    bank = cursor.fetchone()
    conn.close()

    if not bank:
        return jsonify({'error': 'Bank not found'}), 404

    return jsonify({
        'BankID': bank[0],
        'BankName': bank[1],
        'BankAccountNo': bank[2],
        'CurrentBalance': float(bank[3]) if bank[3] is not None else 0.0
    })
