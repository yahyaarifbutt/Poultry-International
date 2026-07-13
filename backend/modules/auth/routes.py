"""
modules/auth/routes.py
Authentication routes: home, login, logout, register.
"""

from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import get_db_connection

auth_bp = Blueprint('auth', __name__)


@auth_bp.route('/')
def home():
    if 'user_id' in session:
        return redirect(url_for('dashboard.dashboard'))
    return redirect(url_for('auth.login'))


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    if 'user_id' in session:
        return redirect(url_for('dashboard.dashboard'))

    if request.method == 'POST':
        username = request.form['username'].strip().lower()
        email = request.form['email'].strip().lower()
        password = request.form['password']
        confirm_password = request.form['confirm_password']

        if not username or not email or not password or not confirm_password:
            flash('Please fill out all fields.', 'error')
            return redirect(url_for('auth.register'))

        if password != confirm_password:
            flash('Passwords do not match.', 'error')
            return redirect(url_for('auth.register'))

        if len(password) < 6:
            flash('Password must be at least 6 characters long.', 'error')
            return redirect(url_for('auth.register'))

        hashed_password = generate_password_hash(password)
        role = 'viewer'

        try:
            conn = get_db_connection()
            cursor = conn.cursor()

            cursor.execute(
                'SELECT id FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?',
                (username, email)
            )
            if cursor.fetchone():
                flash('Username or email already exists.', 'error')
                conn.close()
                return redirect(url_for('auth.register'))

            cursor.execute(
                'INSERT INTO users (username, email, password, role) VALUES (?, ?, ?, ?)',
                (username, email, hashed_password, role)
            )
            conn.commit()
            conn.close()

            flash('Registration successful! Please log in.', 'success')
            return redirect(url_for('auth.login'))

        except Exception as e:
            flash(f'An error occurred: {str(e)}', 'error')
            return redirect(url_for('auth.register'))

    return render_template('register.html')


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if 'user_id' in session:
        return redirect(url_for('dashboard.dashboard'))
    if request.method == 'POST':
        username_or_email = request.form['username_or_email'].strip()
        password = request.form['password']

        conn = get_db_connection()
        cursor = conn.cursor()
        cursor.execute(
            'SELECT id, username, email, password, role FROM users WHERE username = ? OR email = ?',
            (username_or_email, username_or_email)
        )
        user = cursor.fetchone()
        conn.close()

        if not user:
            flash('User not found. Please check your username or email.', 'error')
            return redirect(url_for('auth.login'))
        elif not check_password_hash(user[3], password):
            flash('Incorrect password.', 'error')
            return redirect(url_for('auth.login'))
        else:
            session['user_id'] = user[0]
            session['username'] = user[1]
            session['role'] = user[4].strip().lower()
            flash('Logged in successfully!', 'success')
            return redirect(url_for('dashboard.dashboard'))

    return render_template('login.html')


@auth_bp.route('/logout', methods=['GET', 'POST'])
def logout():
    session.clear()
    flash('You have been logged out.', 'success')
    return redirect(url_for('auth.login'))
