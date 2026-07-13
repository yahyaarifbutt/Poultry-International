"""
modules/partner/routes.py
Partner management: list, add, edit, view, ajax, add_project.
"""

import pyodbc
from decimal import Decimal
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify

from extensions import get_db_connection, login_required, role_required, paginate_query

partner_bp = Blueprint('partner', __name__)


@partner_bp.route('/partners')
@login_required
@role_required(['admin', 'sales', 'management'])
def partner_list():
    page = int(request.args.get('page', 1))
    per_page = 20

    partner_type = request.args.get('partner_type')
    partner_name = request.args.get('partner_name')

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT PartnerID, PartnerName FROM Partners ORDER BY PartnerName")
    partner_names = cursor.fetchall()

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


@partner_bp.route('/edit_partner/<int:partner_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def edit_partner(partner_id):
    conn = get_db_connection()
    cursor = conn.cursor()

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
              AND ParameterID IN (8026, 9104, 9105)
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
        SELECT EmployeeID, EmployeeName, Position
        FROM Employees
        WHERE Position IS NOT NULL
          AND LTRIM(RTRIM(Position)) <> ''
        ORDER BY EmployeeName
    """)
    employees = cursor.fetchall()

    cursor.execute("SELECT * FROM Partners WHERE PartnerID = ?", (partner_id,))
    partner = cursor.fetchone()

    if not partner:
        conn.close()
        flash("Partner not found.", "error")
        return redirect(url_for('partner.partner_list'))

    if request.method == 'POST':
        name             = request.form.get('name', '').strip()
        partner_type_id  = int(request.form.get('partner_type_id', 0))
        status_id        = int(request.form.get('status_id', 0))
        category_code    = request.form.get('category_code', '').strip() or None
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
                    PartnerName = ?,
                    PartnerTypeID = ?,
                    CategoryCode = ?,
                    ContactNo = ?,
                    StatusID = ?,
                    [Address] = ?,
                    ShippingAddress = ?,
                    Email = ?,
                    City = ?,
                    Country = ?,
                    OpeningBalance = ?
                WHERE PartnerID = ?
            """, (
                name, partner_type_id, category_code, phone, status_id,
                address, shipping_address, email, city, country,
                float(opening_balance), partner_id
            ))

            conn.commit()
            flash("Partner updated successfully!", "success")
            return redirect(url_for('partner.partner_list'))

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
        employees=employees,
        is_view=False,
        decimal_fields=['opening_balance']
    )


@partner_bp.route('/add_partner', methods=['GET', 'POST'])
@login_required
def add_partner():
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
            AND ParameterID IN (8026, 9104, 9105)
            ORDER BY ParameterName
        """)
        statuses = cursor.fetchall()

        cursor.execute("""
            SELECT EmployeeID, EmployeeName, Position
            FROM Employees
            WHERE JobID = 1
            AND Position IS NOT NULL
            AND LTRIM(RTRIM(Position)) <> ''
            ORDER BY EmployeeName
        """)
        employees = cursor.fetchall()

    except pyodbc.Error:
        partner_types = []
        statuses = []
        cities = []
        employees = []
    finally:
        conn.close()

    if request.method == 'POST':
        name             = request.form['name'].strip()
        partner_type_id  = int(request.form['partner_type_id'])
        status_id        = int(request.form['status_id'])
        category_code    = request.form.get('category_code', '').strip() or None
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
            cursor.execute("""
                INSERT INTO Partners (
                    PartnerName, PartnerTypeID, CategoryCode, ContactNo, StatusID,
                    [Address], ShippingAddress, Email, City, Country,
                    OpeningBalance, CurrentBalance
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                name, partner_type_id, category_code, phone, status_id,
                address, shipping_address, email, city, country,
                float(opening_balance), float(current_balance)
            ))

            conn.commit()
            flash(f"Partner '{name}' added successfully!", 'success')

        except pyodbc.Error as e:
            conn.rollback()
            flash(f"Error adding partner: {e}", 'error')

        finally:
            conn.close()

        return redirect(url_for('partner.add_partner'))

    return render_template(
        'add_partner.html',
        partner_types=partner_types,
        statuses=statuses,
        cities=cities,
        employees=employees,
        is_view=False,
        decimal_fields=['opening_balance']
    )


@partner_bp.route('/view_partner/<int:partner_id>')
@login_required
@role_required(['admin', 'sales', 'management'])
def view_partner(partner_id):
    conn = get_db_connection()
    cursor = conn.cursor()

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

    cursor.execute("""
        SELECT EmployeeID, EmployeeName, Position
        FROM Employees
        WHERE Position IS NOT NULL
          AND LTRIM(RTRIM(Position)) <> ''
        ORDER BY EmployeeName
    """)
    employees = cursor.fetchall()

    cursor.execute("SELECT * FROM Partners WHERE PartnerID = ?", (partner_id,))
    partner = cursor.fetchone()

    if not partner:
        conn.close()
        flash("Partner not found.", "error")
        return redirect(url_for('partner.partner_list'))

    conn.close()

    return render_template(
        'add_partner.html',
        partner=partner,
        partner_types=partner_types,
        statuses=statuses,
        cities=cities,
        employees=employees,
        is_view=True,
        decimal_fields=['opening_balance']
    )


@partner_bp.route('/add_partner_ajax', methods=['POST'])
@login_required
def add_partner_ajax():
    data = request.get_json(force=True) or {}

    try:
        name            = data['partner_name'].strip()
        partner_type_id = int(data['partner_type_id'])
        status_id       = int(data['status_id'])
        opening_balance = Decimal(data.get('opening_balance', '0') or '0')
        current_balance = opening_balance

        if not name:
            raise ValueError("Partner name is required.")
    except (KeyError, ValueError, TypeError) as e:
        return jsonify(error=f"Missing or invalid data: {e}"), 400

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
                PartnerName, PartnerTypeID, ContactNo, StatusID,
                [Address], ShippingAddress, Email, City, Country,
                OpeningBalance, CurrentBalance
            )
            OUTPUT INSERTED.PartnerID
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            name, partner_type_id, phone, status_id,
            address, shipping, email, city, country,
            float(opening_balance), float(current_balance)
        ))

        new_id = cursor.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify(error=str(e)), 500
    finally:
        conn.close()

    city_name = None
    if city:
        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT ParameterName FROM Parameter WHERE ParameterID = ?", (city,))
        row = cursor.fetchone()
        city_name = row[0] if row else None
        conn.close()

    conn2 = get_db_connection()
    cursor2 = conn2.cursor()
    cursor2.execute("SELECT ParameterName FROM Parameter WHERE ParameterID = ?", (status_id,))
    row = cursor2.fetchone()
    status_name = row[0] if row else None
    conn2.close()

    return jsonify(
        partner_id       = new_id,
        partner_name     = name,
        city_id          = city or "",
        city_name        = city_name or "",
        phone            = phone or "",
        shipping_address = shipping or "",
        status_id        = status_id,
        old_code         = None,
        status_name      = status_name or ""
    ), 200


@partner_bp.route('/add_project', methods=['GET', 'POST'])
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
                    PartnerName, PartnerTypeID, ContactNo, StatusID,
                    [Address], ShippingAddress, Email, City, Country,
                    OpeningBalance, CurrentBalance
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (
                name, 13, phone, status_id,
                address, shipping_address, email, city, country,
                float(opening_balance), float(current_balance)
            ))
            conn.commit()
            flash(f"Project '{name}' added successfully!", 'success')
        except pyodbc.Error as e:
            conn.rollback()
            flash(f"Error adding project: {e}", 'error')
        finally:
            conn.close()

        return redirect(url_for('partner.add_project'))

    return render_template('add_project.html', statuses=statuses)
