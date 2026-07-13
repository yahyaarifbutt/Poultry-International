"""
modules/employee/routes.py
Employee management routes.
"""

import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify

from extensions import get_db_connection, login_required, role_required

employee_bp = Blueprint('employee', __name__)


@employee_bp.route('/add_employee', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_employee():
    conn = get_db_connection()
    if not conn:
        flash('Database connection failed.', 'error')
        return redirect(url_for('dashboard.dashboard'))

    cursor = conn.cursor()

    if request.method == 'POST':
        try:
            employee_name = request.form['employeeName'].strip()
            position = request.form.get('position', '').strip().upper()
            hire_date = request.form['hireDate']
            nic_no = request.form['nicNo'].strip() or None
            address = request.form['address'].strip() or None
            city_id = int(request.form['cityID'])
            religion = request.form['religion'].strip() or None
            vicinity_id = int(request.form['vicinityID']) if request.form.get('vicinityID') else None
            job_id = int(request.form['jobID'])

            if not employee_name or not position or not hire_date or not city_id or not job_id:
                flash('Please fill out all required fields.', 'error')
                return redirect(url_for('employee.add_employee'))

            if len(position) != 1 or position < 'A' or position > 'Z':
                flash('Position must be a single letter from A to Z.', 'error')
                return redirect(url_for('employee.add_employee'))

            cursor.execute("""
                SELECT COUNT(*)
                FROM Employees
                WHERE UPPER(LTRIM(RTRIM(Position))) = ?
            """, (position,))

            duplicate_count = cursor.fetchone()[0]

            if duplicate_count > 0:
                flash(f'Position "{position}" is already assigned to another employee.', 'error')
                return redirect(url_for('employee.add_employee'))

            cursor.execute(
                """
                INSERT INTO Employees (
                    EmployeeName,
                    Position,
                    Salary,
                    HireDate,
                    NICNo,
                    Address,
                    CityID,
                    Religion,
                    VicinityID,
                    JobID
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    employee_name,
                    position,
                    None,
                    hire_date,
                    nic_no,
                    address,
                    city_id,
                    religion,
                    vicinity_id,
                    job_id
                )
            )

            conn.commit()
            flash('Employee added successfully!', 'success')
            return redirect(url_for('employee.add_employee'))

        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Database error: {e}', 'error')
            return redirect(url_for('employee.add_employee'))

        except Exception as e:
            conn.rollback()
            flash(f'Error: {e}', 'error')
            return redirect(url_for('employee.add_employee'))

        finally:
            conn.close()

    try:
        cursor.execute("""
            SELECT ParameterID, ParameterName
            FROM Parameter
            WHERE ParameterCategory = 'City'
            ORDER BY ParameterName
        """)
        cities = cursor.fetchall()

        cursor.execute("""
            SELECT v.VicinityID,
                   v.VicinityName,
                   pt.ParameterName AS VicinityType,
                   pc.ParameterName AS CityName
            FROM Vicinity v
            JOIN Parameter pt ON v.VicinityTypeID = pt.ParameterID
            JOIN Parameter pc ON v.CityID = pc.ParameterID
            ORDER BY v.VicinityName
        """)
        vicinities = cursor.fetchall()

        cursor.execute("""
            SELECT j.JobID,
                   p.ParameterName AS JobTitle,
                   j.MinSalary,
                   j.MaxSalary
            FROM Job j
            JOIN Parameter p ON j.JobTitleID = p.ParameterID
            ORDER BY p.ParameterName
        """)
        jobs = cursor.fetchall()

        cursor.execute("""
            SELECT DISTINCT UPPER(LTRIM(RTRIM(Position))) AS Position
            FROM Employees
            WHERE Position IS NOT NULL
              AND LTRIM(RTRIM(Position)) <> ''
        """)
        used_positions = [row.Position for row in cursor.fetchall()]

        all_positions = [chr(i) for i in range(ord('A'), ord('Z') + 1)]

    except pyodbc.Error as e:
        flash(f'Database error fetching dropdown data: {e}', 'error')
        cities = []
        vicinities = []
        jobs = []
        used_positions = []
        all_positions = []

    finally:
        conn.close()

    return render_template(
        'add_employee.html',
        cities=cities,
        vicinities=vicinities,
        jobs=jobs,
        all_positions=all_positions,
        used_positions=used_positions
    )


@employee_bp.route('/add_salesman_ajax', methods=['POST'])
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
