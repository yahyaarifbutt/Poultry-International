"""
modules/assets/routes.py
Asset management: add, list, view, edit assets.
"""

from flask import Blueprint, render_template, request, redirect, url_for, flash

from extensions import get_db_connection, login_required, role_required, paginate_query

assets_bp = Blueprint('assets', __name__)


@assets_bp.route('/add_asset', methods=['GET', 'POST'])
@login_required
def add_asset():
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        data = {
            'AssetName': request.form['AssetName'],
            'AssetTypeID': request.form['AssetTypeID'],
            'CityID': request.form.get('CityID') or None,
            'PurchaseDate': request.form.get('PurchaseDate') or None,
            'PurchaseValue': request.form.get('PurchaValue') or 0,
            'DepreciationRate': request.form.get('DepreciationRate') or 0,
            'CurrentValue': request.form.get('CurrentValue') or 0,
            'Description': request.form.get('Description') or '',
            'VicinityID': request.form['VicinityID']
        }

        cursor.execute("""
            INSERT INTO Assets (
                AssetName, AssetTypeID, PurchaseDate, PurchaseValue, DepreciationRate,
                CurrentValue, Description, CityID, VicinityID
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            data['AssetName'], data['AssetTypeID'], data['PurchaseDate'],
            data['PurchaseValue'], data['DepreciationRate'], data['CurrentValue'],
            data['Description'], data['CityID'], data['VicinityID']
        ))

        conn.commit()
        conn.close()
        flash("Asset saved successfully!", "success")
        return redirect(url_for('assets.add_asset'))

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Asset Type'")
    asset_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()
    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity")
    farms = cursor.fetchall()

    conn.close()
    return render_template("add_asset.html", asset_types=asset_types, cities=cities, farms=farms)


@assets_bp.route('/asset_list')
@login_required
def asset_list():
    conn = get_db_connection()
    cursor = conn.cursor()

    page = int(request.args.get('page', 1))
    asset_type = request.args.get('asset_type')
    farm_id = request.args.get('farm_id')
    per_page = 20

    where_clauses = []
    params = []

    if asset_type:
        where_clauses.append("A.AssetTypeID = ?")
        params.append(asset_type)

    if farm_id:
        where_clauses.append("A.VicinityID = ?")
        params.append(farm_id)

    where_sql = ""
    if where_clauses:
        where_sql = "WHERE " + " AND ".join(where_clauses)

    base_query = f"""
        SELECT
            A.AssetID,
            A.AssetName,
            AT.ParameterName AS AssetType,
            A.PurchaseDate,
            A.PurchaseValue,
            C.ParameterName AS City,
            V.VicinityName AS Farm
        FROM Assets A
        LEFT JOIN Parameter AT ON A.AssetTypeID = AT.ParameterID
        LEFT JOIN Parameter C ON A.CityID = C.ParameterID
        LEFT JOIN Vicinity V ON A.VicinityID = V.VicinityID
        {where_sql}
        ORDER BY A.AssetID DESC
    """

    count_query = f"""
        SELECT COUNT(*)
        FROM Assets A
        LEFT JOIN Parameter AT ON A.AssetTypeID = AT.ParameterID
        LEFT JOIN Parameter C ON A.CityID = C.ParameterID
        LEFT JOIN Vicinity V ON A.VicinityID = V.VicinityID
        {where_sql}
    """

    pagination_data = paginate_query(cursor, base_query, count_query, params, page, per_page)

    cursor.execute("""
        SELECT DISTINCT P.ParameterID, P.ParameterName
        FROM Assets A
        INNER JOIN Parameter P ON A.AssetTypeID = P.ParameterID
    """)
    asset_types = cursor.fetchall()

    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity")
    farms = cursor.fetchall()

    conn.close()

    return render_template(
        'asset_list.html',
        assets=pagination_data['results'],
        total_pages=pagination_data['total_pages'],
        total_records=pagination_data['total_records'],
        start_index=pagination_data['start_index'],
        end_index=pagination_data['end_index'],
        page=page,
        asset_types=asset_types,
        farms=farms,
        selected_asset_type=asset_type,
        selected_farm_id=farm_id
    )


@assets_bp.route('/view_asset/<int:asset_id>')
@login_required
def view_asset(asset_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            A.AssetID, A.AssetName, A.AssetTypeID, A.CityID,
            A.PurchaseDate, A.PurchaseValue, A.DepreciationRate,
            A.CurrentValue, A.Description, A.VicinityID,
            AT.ParameterName AS AssetType,
            C.ParameterName AS City,
            V.VicinityName AS Vicinity
        FROM Assets A
        LEFT JOIN Parameter AT ON A.AssetTypeID = AT.ParameterID
        LEFT JOIN Parameter C ON A.CityID = C.ParameterID
        LEFT JOIN Vicinity V ON A.VicinityID = V.VicinityID
        WHERE A.AssetID = ?
    """, (asset_id,))
    asset = cursor.fetchone()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Asset Type'")
    asset_types = cursor.fetchall()

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()

    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity")
    farms = cursor.fetchall()

    conn.close()

    if not asset:
        flash("Asset not found", "error")
        return redirect(url_for('assets.asset_list'))

    return render_template('add_asset.html',
        asset=asset,
        asset_types=asset_types,
        cities=cities,
        farms=farms,
        view_mode=True
    )


@assets_bp.route('/edit_asset/<int:asset_id>', methods=['GET', 'POST'])
@login_required
def edit_asset(asset_id):
    conn = get_db_connection()
    cursor = conn.cursor()

    if request.method == 'POST':
        data = {
            'AssetName': request.form['AssetName'],
            'AssetTypeID': request.form['AssetTypeID'],
            'CityID': request.form.get('CityID') or None,
            'PurchaseDate': request.form.get('PurchaseDate') or None,
            'PurchaseValue': request.form.get('PurchaseValue') or 0,
            'DepreciationRate': request.form.get('DepreciationRate') or 0,
            'CurrentValue': request.form.get('CurrentValue') or 0,
            'Description': request.form.get('Description') or '',
            'VicinityID': request.form['VicinityID']
        }

        cursor.execute("""
            UPDATE Assets
            SET AssetName = ?, AssetTypeID = ?, PurchaseDate = ?, PurchaseValue = ?,
                DepreciationRate = ?, CurrentValue = ?, Description = ?, CityID = ?, VicinityID = ?
            WHERE AssetID = ?
        """, (
            data['AssetName'], data['AssetTypeID'], data['PurchaseDate'], data['PurchaseValue'],
            data['DepreciationRate'], data['CurrentValue'], data['Description'],
            data['CityID'], data['VicinityID'], asset_id
        ))

        conn.commit()
        conn.close()
        flash("Asset updated successfully!", "success")
        return redirect(url_for('assets.asset_list'))

    cursor.execute("SELECT * FROM Assets WHERE AssetID = ?", (asset_id,))
    asset = cursor.fetchone()

    if not asset:
        flash("Asset not found", "error")
        return redirect(url_for('assets.asset_list'))

    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Asset Type'")
    asset_types = cursor.fetchall()
    cursor.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'City'")
    cities = cursor.fetchall()
    cursor.execute("SELECT VicinityID, VicinityName FROM Vicinity")
    farms = cursor.fetchall()

    conn.close()

    return render_template("add_asset.html", asset=asset, asset_types=asset_types, cities=cities, farms=farms, view_mode=False)
