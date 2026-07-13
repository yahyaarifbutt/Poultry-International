"""
modules/job/routes.py
Job management routes.
"""

import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash

from extensions import get_db_connection, login_required, role_required

job_bp = Blueprint('job', __name__)


@job_bp.route('/jobs', methods=['GET', 'POST'])
@login_required
@role_required(['admin'])
def manage_jobs():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        title_id   = int(request.form['jobTitleID'])
        min_salary = float(request.form['minSalary'])
        max_salary = float(request.form['maxSalary'])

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

    cursor.execute("""
        SELECT ParameterID, ParameterName
          FROM Parameter
         WHERE ParameterCategory = 'Job Title'
         ORDER BY ParameterName
    """)
    job_titles = cursor.fetchall()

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
    jobs = cursor.fetchall()

    conn.close()
    return render_template('job.html', job_titles=job_titles, jobs=jobs)
