"""
modules/inventory/routes.py
Inventory list route.
"""

import pyodbc
from flask import Blueprint, render_template

from extensions import get_db_connection, login_required, role_required

inventory_bp = Blueprint('inventory', __name__)


@inventory_bp.route('/inventory')
@login_required
@role_required(['admin', 'management'])
def inventory():
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute('SELECT * FROM Products')
        products = cursor.fetchall()
    except pyodbc.Error:
        products = []
    conn.close()
    return render_template('inventory.html', products=products)
