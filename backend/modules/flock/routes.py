"""
modules/flock/routes.py
Flock management: add, list, view, edit flock, plus farms and vicinities routes.
"""

import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify

from extensions import get_db_connection, login_required, role_required, load_farms

flock_bp = Blueprint('flock', __name__)


@flock_bp.route('/flock', methods=['GET', 'POST'])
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

    cursor.execute("""
      SELECT ParameterID, ParameterName
      FROM   Parameter
      WHERE  ParameterCategory = 'Flock Type'
      ORDER  BY ParameterName
    """)
    flock_types = cursor.fetchall()

    cursor.execute("""
      SELECT ParameterID
      FROM   Parameter
      WHERE  ParameterCategory = 'Vicinity Type'
        AND  ParameterName   = 'Farm House'
    """)
    row = cursor.fetchone()
    if not row:
        flash('"Farm House" Vicinity Type not found. Please add it under Parameter Management.', 'error')
        conn.close()
        return redirect(url_for('flock.flock'))

    farm_house_type_id = row[0]

    cursor.execute("""
      SELECT VicinityID, VicinityName
      FROM   Vicinity
      WHERE  VicinityTypeID = ?
      ORDER  BY VicinityName
    """, (farm_house_type_id,))
    vicinities = cursor.fetchall()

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

        if not flock_data['flockNo']:
            errors.append("Flock Number is required.")

        if not flock_data['flockDate']:
            errors.append("Flock Date is required.")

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
            return render_template('flock.html', flock_types=flock_types, vicinities=vicinities, flock_data=flock_data)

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
            return redirect(url_for('flock.flock'))

        except pyodbc.Error as ex:
            conn.rollback()
            flash(f"Database error: {ex}", 'error')
            conn.close()
            return render_template('flock.html', flock_types=flock_types, vicinities=vicinities, flock_data=flock_data)

    empty = {'flockType': '', 'vicinityId': '', 'flockDate': '', 'numBirds': '', 'ageWeeks': '', 'remarks': '', 'flockNo': ''}
    conn.close()
    return render_template('flock.html', flock_types=flock_types, vicinities=vicinities, cities=cities, flock_data=empty)


@flock_bp.route('/flock_list')
@login_required
def flock_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        page = request.args.get('page', default=1, type=int)
        per_page = 20
        offset = (page - 1) * per_page

        date_from = request.args.get('dateFrom')
        date_to   = request.args.get('dateTo')
        flock_no  = request.args.get('flock_no')

        filters = []
        params = []

        if date_from:
            filters.append("FlockDate >= ?")
            params.append(date_from)

        if date_to:
            filters.append("FlockDate <= ?")
            params.append(date_to)

        if flock_no:
            filters.append("FlockNo LIKE ?")
            params.append(f"%{flock_no}%")

        where_clause = "WHERE " + " AND ".join(filters) if filters else ""

        cursor.execute(f"SELECT COUNT(*) FROM Flocks {where_clause}", params)
        total_records = cursor.fetchone()[0]
        total_pages = (total_records + per_page - 1) // per_page

        cursor.execute(f"""
            SELECT
                FlockID,
                FlockNo,
                CONVERT(varchar(10), FlockDate, 105) AS FlockDate,
                FlockType
            FROM Flocks
            {where_clause}
            ORDER BY FlockID DESC
            OFFSET ? ROWS FETCH NEXT ? ROWS ONLY
        """, params + [offset, per_page])

        cols = [d[0] for d in cursor.description]
        flocks = [dict(zip(cols, row)) for row in cursor.fetchall()]

        cursor.execute("""
            SELECT DISTINCT FlockNo
            FROM Flocks
            WHERE FlockNo IS NOT NULL
            AND LTRIM(RTRIM(FlockNo)) <> ''
            ORDER BY FlockNo
        """)
        flock_nos = [row[0] for row in cursor.fetchall()]

    except Exception as e:
        flash(f"Database error: {e}", "error")
        flocks = []
        total_pages = 1
        page = 1
        total_records = 0
        offset = 0
        flock_nos = []

    finally:
        conn.close()

    start_index = offset + 1 if total_records > 0 else 0
    end_index = min(offset + per_page, total_records)

    return render_template(
        'flock_list.html',
        flocks=flocks,
        page=page,
        total_pages=total_pages,
        start_index=start_index,
        end_index=end_index,
        total_records=total_records,
        dateFrom=date_from,
        dateTo=date_to,
        flock_no=flock_no,
        flock_nos=flock_nos
    )


@flock_bp.route('/flock/view/<int:flock_id>', methods=['GET'])
@login_required
def view_flock(flock_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
    cities = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Flock Type' ORDER BY ParameterName")
    flock_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID FROM Parameter WHERE ParameterCategory = 'Vicinity Type' AND ParameterName = 'Farm House'")
    row = cursor.fetchone()
    farm_house_type_id = row[0] if row else None

    vicinities = []
    if farm_house_type_id:
        cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity WHERE VicinityTypeID = ? ORDER BY VicinityName", (farm_house_type_id,))
        vicinities = cursor.fetchall()

    cursor.execute("""
        SELECT FlockNo, FlockDate, FlockType, NumberOfBirds, AgeInWeeks, VicinityID, Remarks
        FROM Flocks WHERE FlockID = ?
    """, (flock_id,))
    flock_row = cursor.fetchone()

    if not flock_row:
        flash("Flock record not found.", "error")
        conn.close()
        return redirect(url_for('flock.flock'))

    flock_data = {
        'flockNo': flock_row.FlockNo,
        'flockDate': flock_row.FlockDate,
        'flockType': str(flock_row.FlockType) if flock_row.FlockType else '',
        'numBirds': flock_row.NumberOfBirds if flock_row.NumberOfBirds else '',
        'ageWeeks': flock_row.AgeInWeeks if flock_row.AgeInWeeks else '',
        'vicinityId': str(flock_row.VicinityID) if flock_row.VicinityID else '',
        'remarks': flock_row.Remarks if flock_row.Remarks else ''
    }

    conn.close()
    return render_template('flock.html', flock_types=flock_types, vicinities=vicinities, cities=cities, flock_data=flock_data, mode='view')


@flock_bp.route('/flock/edit/<int:flock_id>', methods=['GET', 'POST'])
@login_required
def edit_flock(flock_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
    cities = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Flock Type' ORDER BY ParameterName")
    flock_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID FROM Parameter WHERE ParameterCategory = 'Vicinity Type' AND ParameterName = 'Farm House'")
    row = cursor.fetchone()
    farm_house_type_id = row[0] if row else None

    vicinities = []
    if farm_house_type_id:
        cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity WHERE VicinityTypeID = ? ORDER BY VicinityName", (farm_house_type_id,))
        vicinities = cursor.fetchall()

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
        if not flock_data['flockNo']: errors.append("Flock Number is required.")
        if not flock_data['flockDate']: errors.append("Flock Date is required.")

        if errors:
            for msg in errors:
                flash(msg, 'error')
            conn.close()
            return render_template('flock.html', flock_types=flock_types, vicinities=vicinities, cities=cities, flock_data=flock_data, mode='edit')

        try:
            cursor.execute("""
                UPDATE Flocks
                SET FlockNo = ?, FlockDate = ?, FlockType = ?, NumberOfBirds = ?,
                    AgeInWeeks = ?, VicinityID = ?, Remarks = ?
                WHERE FlockID = ?
            """, (
                flock_data['flockNo'],
                flock_data['flockDate'],
                int(flock_data['flockType']) if flock_data['flockType'] else None,
                int(flock_data['numBirds']) if flock_data['numBirds'] else None,
                int(flock_data['ageWeeks']) if flock_data['ageWeeks'] else None,
                int(flock_data['vicinityId']) if flock_data['vicinityId'] else None,
                flock_data['remarks'],
                flock_id
            ))
            conn.commit()
            flash("Flock data updated successfully.", 'success')
            conn.close()
            return redirect(url_for('flock.flock'))

        except pyodbc.Error as ex:
            conn.rollback()
            flash(f"Database error: {ex}", 'error')
            conn.close()
            return render_template('flock.html', flock_types=flock_types, vicinities=vicinities, cities=cities, flock_data=flock_data, mode='edit')

    cursor.execute("SELECT FlockNo, FlockDate, FlockType, NumberOfBirds, AgeInWeeks, VicinityID, Remarks FROM Flocks WHERE FlockID = ?", (flock_id,))
    flock_row = cursor.fetchone()

    if not flock_row:
        flash("Flock record not found.", "error")
        conn.close()
        return redirect(url_for('flock.flock'))

    flock_data = {
        'flockNo': flock_row.FlockNo,
        'flockDate': flock_row.FlockDate,
        'flockType': str(flock_row.FlockType) if flock_row.FlockType else '',
        'numBirds': flock_row.NumberOfBirds if flock_row.NumberOfBirds else '',
        'ageWeeks': flock_row.AgeInWeeks if flock_row.AgeInWeeks else '',
        'vicinityId': str(flock_row.VicinityID) if flock_row.VicinityID else '',
        'remarks': flock_row.Remarks if flock_row.Remarks else ''
    }

    conn.close()
    return render_template('flock.html', flock_types=flock_types, vicinities=vicinities, cities=cities, flock_data=flock_data, mode='edit')


@flock_bp.route('/flock/add-ajax', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def add_flock_ajax():
    data = request.get_json() or {}
    flock_no  = (data.get('flock_no', '') or '').strip()
    flock_date = data.get('flock_date', '').strip()
    flock_type_id = data.get('flock_type_id')
    vicinity_id   = data.get('vicinity_id')
    num_birds  = data.get('num_birds')
    age_weeks  = data.get('age_weeks')

    if not flock_no or not flock_date:
        return jsonify({'error': 'Flock No and Date are required.'}), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO Flocks (FlockNo, FlockDate, FlockType, NumberOfBirds, AgeInWeeks, VicinityID)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            flock_no, flock_date,
            int(flock_type_id) if flock_type_id else None,
            int(num_birds) if num_birds else None,
            int(age_weeks) if age_weeks else None,
            int(vicinity_id) if vicinity_id else None
        ))
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

    return jsonify({'flock_id': new_id, 'flock_no': flock_no}), 200


@flock_bp.route('/farms')
@login_required
def farms():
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
        flash('"Farm House" Vicinity Type not configured.', 'error')
        conn.close()
        return render_template('farms.html', farms=[])

    farm_type_id = row[0]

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


@flock_bp.route('/farms/add', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_farm():
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
    cities = cursor.fetchall()

    cursor.execute("SELECT ParameterID FROM Parameter WHERE ParameterCategory = 'Vicinity Type' AND ParameterName = 'Farm House'")
    row = cursor.fetchone()
    if not row:
        conn.close()
        flash('"Farm House" VicinityType not found. Please add it under Parameter Management.', 'error')
        return redirect(url_for('flock.farms'))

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
                INSERT INTO Vicinity (VicinityName, VicinityTypeID, CityID, ContactPersonName, ContactNumber)
                VALUES (?, ?, ?, ?, ?)
            """, (name, farm_type_id, city_id, manager, contact))
            conn.commit()
            flash('Farm added successfully!', 'success')
        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Error adding farm: {e}', 'error')
        finally:
            conn.close()

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
        cities = cursor.fetchall()
        conn.close()

        return render_template('add_farm.html', cities=cities, farm_type_id=farm_type_id)

    return render_template('add_farm.html', cities=cities, farm_type_id=farm_type_id)


@flock_bp.route('/farms/view/<int:farm_id>')
@login_required
def view_farm(farm_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT VicinityID, VicinityName, CityID, ContactPersonName, ContactNumber FROM Vicinity WHERE VicinityID = ?", (farm_id,))
    farm = cursor.fetchone()

    if not farm:
        flash('Farm not found.', 'error')
        return redirect(url_for('flock.farms'))

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
    cities = cursor.fetchall()

    conn.close()

    farm_dict = {'VicinityID': farm[0], 'VicinityName': farm[1], 'CityID': farm[2], 'ContactPersonName': farm[3], 'ContactNumber': farm[4]}

    return render_template('add_farm.html', farm=farm_dict, cities=cities, view_mode=True)


@flock_bp.route('/farms/edit/<int:farm_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def edit_farm(farm_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT ParameterID FROM Parameter WHERE ParameterCategory = 'Vicinity Type' AND ParameterName = 'Farm House'")
    row = cursor.fetchone()
    if not row:
        conn.close()
        flash('"Farm House" VicinityType not found.', 'error')
        return redirect(url_for('flock.farms'))

    farm_type_id = row[0]

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
    cities = cursor.fetchall()

    if request.method == 'POST':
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

        return redirect(url_for('flock.farms'))

    cursor.execute("SELECT VicinityID, VicinityName, CityID, ContactPersonName, ContactNumber FROM Vicinity WHERE VicinityID = ? AND VicinityTypeID = ?", (farm_id, farm_type_id))
    farm = cursor.fetchone()
    conn.close()

    if not farm:
        flash('Farm not found.', 'error')
        return redirect(url_for('flock.farms'))

    farm_dict = {'VicinityID': farm[0], 'VicinityName': farm[1], 'CityID': farm[2], 'ContactPersonName': farm[3], 'ContactNumber': farm[4]}

    return render_template('add_farm.html', farm=farm_dict, cities=cities, is_edit_mode=True)


@flock_bp.route('/farms/add-ajax', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def add_farm_ajax():
    data = request.get_json() or {}
    name    = data.get('farm_name', '').strip()
    city_id = data.get('city_id')
    manager = data.get('manager_name', '').strip() or None
    contact = data.get('contact_number', '').strip() or None

    if not name or not city_id:
        return jsonify({'error': 'Name and City are required.'}), 400

    conn = get_db_connection()
    cur  = conn.cursor()

    cur.execute("SELECT ParameterID FROM Parameter WHERE ParameterCategory = 'Vicinity Type' AND ParameterName = 'Farm House'")
    row = cur.fetchone()
    if not row:
        conn.close()
        return jsonify({'error': '"Farm House" type is missing'}), 500

    farm_type_id = row[0]

    try:
        cur.execute("""
          INSERT INTO Vicinity (VicinityName, VicinityTypeID, CityID, ContactPersonName, ContactNumber)
          VALUES (?, ?, ?, ?, ?)
        """, (name, farm_type_id, city_id, manager, contact))
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

    return jsonify({'farm_id': new_id, 'farm_name': name}), 200


@flock_bp.route('/vicinities/add', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_vicinity():
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Vicinity Type' ORDER BY ParameterName")
    vicinity_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
    cities = cursor.fetchall()

    if request.method == 'POST':
        name    = request.form['VicinityName'].strip()
        type_id = int(request.form['VicinityTypeID'])
        city_id = int(request.form['CityID'])
        contact = request.form.get('ContactNumber', '').strip() or None
        person  = request.form.get('ContactPersonName', '').strip() or None

        try:
            cursor.execute("""
                INSERT INTO Vicinity (VicinityName, VicinityTypeID, CityID, ContactNumber, ContactPersonName)
                VALUES (?, ?, ?, ?, ?)
            """, (name, type_id, city_id, contact, person))
            conn.commit()
            flash('Vicinity added successfully!', 'success')
        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Error adding vicinity: {e}', 'error')

        cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Vicinity Type' ORDER BY ParameterName")
        vicinity_types = cursor.fetchall()
        cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
        cities = cursor.fetchall()

        conn.close()
        return render_template('add_vicinity.html', vicinity_types=vicinity_types, cities=cities)

    conn.close()
    return render_template('add_vicinity.html', vicinity_types=vicinity_types, cities=cities)


@flock_bp.route('/flock-types/add-ajax', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def add_flock_type_ajax():
    data = request.get_json() or {}
    name = data.get('name', '').strip()
    desc = data.get('description', '').strip() or None

    if not name:
        return jsonify({'error': 'Name is required.'}), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO Parameter (ParameterName, ParameterCategory, Description)
            VALUES (?, 'Flock Type', ?)
        """, (name, desc))
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

    return jsonify({'id': new_id, 'name': name}), 200
