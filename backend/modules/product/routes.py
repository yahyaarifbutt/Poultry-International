"""
modules/product/routes.py
Product management: add, edit, view, delete, list, add_category, add_product_ajax.
"""

import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify

from extensions import get_db_connection, login_required, role_required, load_farms, paginate_query

product_bp = Blueprint('product', __name__)


@product_bp.route('/add_product', methods=['GET', 'POST'])
@login_required
def add_product():
    farms = load_farms()

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City' ORDER BY ParameterName")
    cities = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Type'")
    product_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Category'")
    product_categories = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Unit Of Measure'")
    uom_list = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Item Type'")
    item_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Egg Grade'")
    egg_grades = cursor.fetchall()

    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        WHERE AccountID IN (
            10002, 10014, 10011, 10017, 10016,
            10004, 10010, 10012, 80001, 10023
        )
        ORDER BY AccountName
    """)
    accounts = cursor.fetchall()

    conn.close()

    if request.method == 'POST':
        name = request.form['productName'].strip()
        desc = request.form.get('description', '').strip() or None

        try:
            type_id = int(request.form['productTypeID'])
        except (ValueError, KeyError):
            type_id = None

        try:
            category_id = int(request.form['productCategoryID'])
        except (ValueError, KeyError):
            category_id = None

        try:
            item_type_id = int(request.form['itemTypeID'])
        except (ValueError, KeyError):
            item_type_id = None

        egg_grade_raw = request.form.get('productGradeID', '')
        try:
            egg_grade_id = int(egg_grade_raw) if egg_grade_raw and egg_grade_raw != 'add-new' else None
        except ValueError:
            egg_grade_id = None

        try:
            account_id = int(request.form['accountID'])
        except (ValueError, KeyError):
            account_id = None

        errors = []
        if not name:
            errors.append("Product Name is required.")
        if type_id is None:
            errors.append("Product Type must be selected.")
        if category_id is None:
            errors.append("Product Category must be selected.")
        if item_type_id is None:
            errors.append("Item Type must be selected.")
        if account_id is None:
            errors.append("Account must be selected.")

        if errors:
            for err in errors:
                flash(err, 'error')
            return redirect(url_for('product.add_product'))

        conn = get_db_connection()
        cursor = conn.cursor()

        try:
            cursor.execute("""
                INSERT INTO Products (
                    ProductName, Description, ProductTypeID, ProductCategoryID,
                    ProductGradeID, AccountID
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (name, desc, type_id, category_id, egg_grade_id, account_id))

            conn.commit()
            flash('Product added successfully!', 'success')

        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Error adding product: {e}', 'error')

        finally:
            conn.close()

        return redirect(url_for('product.add_product'))

    return render_template(
        'add_product.html',
        farms=farms,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        egg_grades=egg_grades,
        cities=cities,
        accounts=accounts
    )


@product_bp.route('/add_product_ajax', methods=['POST'])
@login_required
def add_product_ajax():
    data = request.get_json() or {}
    try:
        name          = data['product_name'].strip()
        type_id       = int(data['product_type_id'])
        category_id   = int(data['product_category_id'])
        uom_id        = int(data['uom_id'])
        unit_price    = float(data.get('unit_price') or 0)
        selling_price = float(data.get('selling_price') or 0)
        min_stock     = int(data.get('min_stock_level') or 0)
        initial_qty   = int(data.get('initial_quantity') or 0)
        item_type_id  = int(data['item_type_id'])
        farm_id       = int(data['farm_id']) if data.get('farm_id') else None
        description   = data.get('description', '').strip() or ""
        egg_grade_id  = int(data.get('product_grade_id')) if data.get('product_grade_id') else None

    except (KeyError, ValueError):
        return jsonify(error="Missing or invalid data"), 400

    conn   = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            INSERT INTO Products (
            ProductName, Description, ProductTypeID, ProductCategoryID,
            UnitPrice, UnitOfMeasureID, SellingPrice, MinimumStockLevel,
            ProductGradeID, ProductItemTypeID
            )
            OUTPUT INSERTED.ProductID
            VALUES (?,?,?,?,?,?,?,?,?,?)
        """, (
            name, description, type_id, category_id,
            unit_price, uom_id, selling_price, min_stock,
            egg_grade_id, item_type_id
        ))

        product_id = cursor.fetchone()[0]

        cursor.execute("""
            INSERT INTO Inventory (
              ItemDescription, ItemType, UnitOfMeasureID, ProductID,
              TotalQty, SoldQty, RemainingQty, UnitPrice, VicinityID, LastUpdate
            ) VALUES (?,?,?,?,?,?,?,?,?,GETDATE())
        """, (
            name, item_type_id, uom_id, product_id,
            initial_qty, 0, initial_qty, unit_price, farm_id
        ))

        conn.commit()

    except Exception as e:
        conn.rollback()
        return jsonify(error=str(e)), 500

    finally:
        conn.close()

    return jsonify(
        product_id   = product_id,
        product_name = name,
        description  = description,
        unit_price   = unit_price
    ), 200


@product_bp.route('/edit_product/<int:product_id>', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def edit_product(product_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
    ProductID, ProductName, Description, ProductTypeID, ProductCategoryID,
    UnitPrice, UnitOfMeasureID, SellingPrice, MinimumStockLevel,
    ProductGradeID, NULL AS FarmID, ProductItemTypeID,
    AccountID
FROM Products
WHERE ProductID = ?
    """, (product_id,))
    product = cursor.fetchone()

    if not product:
        flash("Product not found", "error")
        return redirect(url_for('product.products'))

    farms = load_farms()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Type'")
    product_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Category'")
    product_categories = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Unit Of Measure'")
    uom_list = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Item Type'")
    item_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Egg Grade'")
    egg_grades = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()

    cursor.execute("""
        SELECT AccountID, AccountName
        FROM ChartOfAccounts
        WHERE AccountID IN (
            10002, 10014, 10011, 10017, 10016,
            10004, 10010, 10012, 80001, 10023
        )
        ORDER BY AccountName
    """)
    accounts = cursor.fetchall()

    if request.method == 'POST':
        name    = request.form['productName'].strip()
        desc    = request.form.get('description', '').strip() or None

        try: type_id = int(request.form['productTypeID'])
        except: type_id = None
        try: category_id = int(request.form['productCategoryID'])
        except: category_id = None
        try: unit_price = float(request.form.get('unitPrice', 0) or 0)
        except: unit_price = 0
        try: uom_id = int(request.form['unitOfMeasureID'])
        except: uom_id = None
        try: selling_price = float(request.form.get('sellingPrice', 0) or 0)
        except: selling_price = 0
        try: min_stock = int(request.form.get('minimumStockLevel', 0) or 0)
        except: min_stock = 0
        farm_raw = request.form.get('farm_id', '')
        try: farm_id = int(farm_raw) if farm_raw and farm_raw != 'add-new' else None
        except: farm_id = None
        try: item_type_id = int(request.form['itemTypeID'])
        except: item_type_id = None
        egg_grade_raw = request.form.get('productGradeID', '')
        try: egg_grade_id = int(egg_grade_raw) if egg_grade_raw and egg_grade_raw != 'add-new' else None
        except: egg_grade_id = None
        try: account_id = int(request.form['accountID'])
        except: account_id = None

        try:
            cursor.execute("""
                UPDATE Products
SET ProductName = ?, Description = ?, ProductTypeID = ?, ProductCategoryID = ?,
    UnitPrice = ?, UnitOfMeasureID = ?, SellingPrice = ?, MinimumStockLevel = ?,
    ProductGradeID = ?, ProductItemTypeID = ? , AccountID = ?
WHERE ProductID = ?
                    """, (
                name, desc, type_id, category_id, unit_price, uom_id,
                selling_price, min_stock, egg_grade_id, item_type_id, account_id, product_id
            ))
            conn.commit()
            flash('Product updated successfully!', 'success')
            return redirect(url_for('product.products'))
        except pyodbc.Error as e:
            conn.rollback()
            flash(f'Error updating product: {e}', 'error')
        finally:
            conn.close()

    return render_template(
        'add_product.html',
        product=product,
        farms=farms,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        egg_grades=egg_grades,
        cities=cities,
        accounts=accounts,
        is_edit=True
    )


@product_bp.route('/view_product/<int:product_id>')
@login_required
def view_product(product_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            ProductID, ProductName, Description, ProductTypeID, ProductCategoryID,
            UnitPrice, UnitOfMeasureID, SellingPrice, MinimumStockLevel,
            ProductGradeID, NULL AS FarmID, ProductItemTypeID
        FROM Products
        WHERE ProductID = ?
    """, (product_id,))
    product = cursor.fetchone()

    if not product:
        flash("Product not found", "error")
        return redirect(url_for('product.products'))

    farms = load_farms()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Type'")
    product_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Category'")
    product_categories = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Unit Of Measure'")
    uom_list = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Item Type'")
    item_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Egg Grade'")
    egg_grades = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()

    conn.close()

    return render_template(
        'add_product.html',
        product=product,
        is_edit=True,
        is_view=True,
        farms=farms,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        egg_grades=egg_grades,
        cities=cities
    )


@product_bp.route('/products/delete/<int:product_id>', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def delete_product(product_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute('SELECT ProductID FROM Products WHERE ProductID = ?', (product_id,))
    product = cursor.fetchone()

    if not product:
        conn.close()
        flash('Product not found.', 'error')
        return redirect(url_for('product.products'))

    try:
        cursor.execute('DELETE FROM Inventory WHERE ProductID = ?', (product_id,))
        cursor.execute('DELETE FROM Products WHERE ProductID = ?', (product_id,))
        conn.commit()
        flash('Product and its inventory deleted successfully!', 'success')

    except pyodbc.Error as e:
        conn.rollback()
        flash(f'Error: {str(e)}', 'error')

    finally:
        conn.close()
        return redirect(url_for('product.products'))


@product_bp.route('/products')
@login_required
@role_required(['admin', 'sales', 'management'])
def products():
    page = int(request.args.get('page', 1))
    per_page = 20

    selected_product_id = request.args.get('product_id', type=int)

    conn = get_db_connection()
    cursor = conn.cursor()

    where_clauses = []
    params = []

    if selected_product_id:
        where_clauses.append("p.ProductID = ?")
        params.append(selected_product_id)

    where_clause = "WHERE " + " AND ".join(where_clauses) if where_clauses else ""

    base_query = f"""
        SELECT
            p.ProductID,
            p.ProductName,
            um.ParameterName AS UnitOfMeasurName,
            pt.ParameterName AS ProductTypeName,
            pc.ParameterName AS ProductCategoryName,
            p.UnitPrice,
            p.SellingPrice,
            p.MinimumStockLevel,
            p.Description
        FROM Products p
        LEFT JOIN Parameter pt ON p.ProductTypeID = pt.ParameterID
        LEFT JOIN Parameter pc ON p.ProductCategoryID = pc.ParameterID
        LEFT JOIN Parameter um ON p.UnitOfMeasureID = um.ParameterID
        {where_clause}
        ORDER BY p.ProductName
    """

    count_query = f"""
        SELECT COUNT(*)
        FROM Products p
        LEFT JOIN Parameter pt ON p.ProductTypeID = pt.ParameterID
        LEFT JOIN Parameter pc ON p.ProductCategoryID = pc.ParameterID
        LEFT JOIN Parameter um ON p.UnitOfMeasureID = um.ParameterID
        {where_clause}
    """

    pagination = paginate_query(cursor, base_query, count_query, params=params, page=page, per_page=per_page)

    cursor.execute("SELECT ProductID, ProductName FROM Products ORDER BY ProductName")
    product_filter_list = cursor.fetchall()

    conn.close()

    return render_template('products.html',
                           products=pagination["results"],
                           page=page,
                           total_pages=pagination["total_pages"],
                           total_records=pagination["total_records"],
                           start_index=pagination["start_index"],
                           end_index=pagination["end_index"],
                           product_filter_list=product_filter_list)


@product_bp.route('/add_category', methods=['POST'])
@login_required
@role_required(['admin', 'management'])
def add_category():
    data = request.get_json() or {}
    name = data.get('category_name', '').strip()
    category_type = data.get('category_type', 'Product Category').strip()

    if not name:
        return jsonify({'error': 'Category name is required.'}), 400

    conn = get_db_connection()
    cur = conn.cursor()
    try:
        cur.execute("""
            INSERT INTO Parameter (ParameterName, ParameterCategory, Description)
            VALUES (?, ?, ?)
        """, (name, category_type, name))
        cur.execute("SELECT SCOPE_IDENTITY()")
        new_id = cur.fetchone()[0]
        conn.commit()
    except Exception as e:
        conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        conn.close()

    return jsonify({'category_id': new_id, 'category_name': name}), 200
