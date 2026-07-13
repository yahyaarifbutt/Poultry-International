"""
modules/chart_of_accounts/routes.py
Chart of Accounts: list, create/edit account, ajax create.
"""

import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify

from extensions import get_db_connection, login_required, role_required, generate_account_no, paginate_query

chart_of_accounts_bp = Blueprint('chart_of_accounts', __name__)


@chart_of_accounts_bp.route('/chart_of_accounts')
@login_required
def chart_of_accounts():
    conn = get_db_connection()
    cur  = conn.cursor()

    page = request.args.get('page', default=1, type=int)
    per_page = 20

    base_query = """
        SELECT
            c.AccountID,
            c.AccountName,
            pt.ParameterName AS AccountType,
            c.Description,
            c.ParentAccountID,
            ISNULL(p.Description, '') AS ParentDescription
        FROM ChartOfAccounts AS c
        JOIN Parameter AS pt
          ON c.AccountTypeID = pt.ParameterID
         AND pt.ParameterCategory = 'Account Type'
        LEFT JOIN ChartOfAccounts AS p
          ON c.ParentAccountID = p.AccountID
        ORDER BY c.AccountID
    """

    count_query = """
        SELECT COUNT(*)
        FROM ChartOfAccounts AS c
        JOIN Parameter AS pt
          ON c.AccountTypeID = pt.ParameterID
         AND pt.ParameterCategory = 'Account Type'
    """

    data = paginate_query(
        cursor=cur,
        base_query=base_query,
        count_query=count_query,
        params=[],
        page=page,
        per_page=per_page
    )

    conn.close()

    return render_template(
        'chart_of_accounts.html',
        accounts=data["results"],
        page=page,
        total_pages=data["total_pages"],
        total_records=data["total_records"],
        start_index=data["start_index"],
        end_index=data["end_index"]
    )


@chart_of_accounts_bp.route('/create_account', methods=['GET', 'POST'])
@login_required
def create_account():
    conn = get_db_connection()
    cur  = conn.cursor()
    view_mode = request.args.get('view') == '1'
    edit_mode = request.args.get('edit') == '1'
    account_id = request.args.get('id')

    account_data = None
    if (view_mode or edit_mode) and account_id:
        cur.execute("""
            SELECT AccountID, AccountName, AccountTypeID, Description, ParentAccountID
            FROM ChartOfAccounts
            WHERE AccountID = ?
        """, (account_id,))
        account_data = cur.fetchone()
        if not account_data:
            flash("Account not found", "error")
            return redirect(url_for('chart_of_accounts.create_account'))

    if request.method == 'POST':
        name         = request.form.get('AccountName', '').strip()
        acct_type_id = request.form.get('AccountTypeID', '').strip()
        description  = request.form.get('Description', '').strip()
        parent_id    = request.form.get('ParentAccountID') or None

        if not name or not acct_type_id:
            flash("Account Name & Group are required", 'error')
            conn.close()
            return redirect(url_for('chart_of_accounts.create_account'))

        cur.execute("""
            SELECT ParameterName
              FROM Parameter
             WHERE ParameterID = ?
               AND ParameterCategory = 'Account Type'
        """, (acct_type_id,))
        row = cur.fetchone()
        if not row:
            flash("Invalid Account Group", 'error')
            conn.close()
            return redirect(url_for('chart_of_accounts.create_account'))
        acct_type_name = row[0]

        if edit_mode and account_id:
            try:
                cur.execute("""
                    UPDATE ChartOfAccounts
                    SET AccountName = ?,
                        AccountTypeID = ?,
                        [Description] = ?,
                        ParentAccountID = ?
                    WHERE AccountID = ?
                """, (name, int(acct_type_id), description, parent_id, account_id))
                conn.commit()
                flash(f'Updated account "{name}" (#{account_id})', 'success')
            except Exception as e:
                conn.rollback()
                flash(f"Error updating account: {e}", 'error')
            finally:
                conn.close()

            return redirect(url_for('chart_of_accounts.create_account'))

        else:
            new_id = generate_account_no(acct_type_name)
            if new_id is None:
                flash(f"Could not generate account number for {acct_type_name}", 'error')
                conn.close()
                return redirect(url_for('chart_of_accounts.create_account'))

            try:
                cur.execute("SET IDENTITY_INSERT ChartOfAccounts ON")
                cur.execute("""
                    INSERT INTO ChartOfAccounts
                    (AccountID, AccountName, AccountTypeID, [Description], ParentAccountID)
                    VALUES (?, ?, ?, ?, ?)
                """, (new_id, name, int(acct_type_id), description, parent_id))
                cur.execute("SET IDENTITY_INSERT ChartOfAccounts OFF")
                conn.commit()
                flash(f'Created account "{name}" (#{new_id})', 'success')
            except Exception as e:
                conn.rollback()
                flash(f"Error creating account: {e}", 'error')
            finally:
                conn.close()

            return redirect(url_for('chart_of_accounts.create_account'))

    cur.execute("""
      SELECT ParameterID, ParameterName
      FROM   Parameter
      WHERE  ParameterCategory = 'Account Type'
      ORDER  BY ParameterName
    """)
    account_types = cur.fetchall()

    cur.execute("""
      SELECT ca.AccountID,
             ca.AccountName,
             pt.ParameterName AS TypeName,
             ca.Description
        FROM ChartOfAccounts ca
        JOIN Parameter pt
          ON pt.ParameterID = ca.AccountTypeID
       WHERE pt.ParameterCategory = 'Account Type'
       ORDER  BY ca.AccountName
    """)
    parent_accounts = cur.fetchall()

    conn.close()
    return render_template(
        'account_creation_form.html',
        account_types=account_types,
        parent_accounts=parent_accounts,
        account_data=account_data,
        view_mode=view_mode,
        edit_mode=edit_mode
    )


@chart_of_accounts_bp.route('/add_account_ajax', methods=['POST'])
@login_required
def add_account_ajax():
    conn = get_db_connection()
    cur  = conn.cursor()

    try:
        data = request.get_json()
        name         = (data.get("account_name") or "").strip()
        acct_type_id = (data.get("account_group") or "").strip()
        description  = (data.get("account_description") or "").strip()
        parent_id    = data.get("parent_account") or None

        if not name or not acct_type_id:
            return jsonify({"error": "Account Name & Group are required"}), 400

        cur.execute("""
            SELECT ParameterName
            FROM   Parameter
            WHERE  ParameterID = ?
              AND  ParameterCategory = 'Account Type'
        """, (acct_type_id,))
        row = cur.fetchone()
        if not row:
            return jsonify({"error": "Invalid Account Group"}), 400

        acct_type_name = row[0]

        new_id = generate_account_no(acct_type_name)
        if new_id is None:
            return jsonify({"error": f"Could not generate account number for {acct_type_name}"}), 500

        cur.execute("SET IDENTITY_INSERT ChartOfAccounts ON")
        cur.execute("""
            INSERT INTO ChartOfAccounts
                   (AccountID, AccountName, AccountTypeID, [Description], ParentAccountID)
            VALUES (?, ?, ?, ?, ?)
        """, (new_id, name, int(acct_type_id), description, parent_id))
        cur.execute("SET IDENTITY_INSERT ChartOfAccounts OFF")
        conn.commit()

        return jsonify({
            "success": True,
            "account_id": new_id,
            "account_name": name
        })

    except Exception as e:
        conn.rollback()
        return jsonify({"error": str(e)}), 500

    finally:
        conn.close()


@chart_of_accounts_bp.route('/account_groups')
@login_required
def account_groups():
    conn = get_db_connection()
    cur = conn.cursor()
    cur.execute("""
        SELECT ParameterID, ParameterName, Description
        FROM Parameter
        WHERE ParameterCategory = 'Account Type'
        ORDER BY ParameterName
    """)
    groups = cur.fetchall()
    conn.close()
    return render_template('account_groups.html', groups=groups)


@chart_of_accounts_bp.route('/account_group/add', methods=['GET', 'POST'])
@login_required
@role_required(['admin', 'management'])
def add_account_group():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        desc = request.form.get('description', '').strip()

        if not name:
            flash('Group name is required.', 'error')
            return redirect(url_for('chart_of_accounts.add_account_group'))

        conn = get_db_connection()
        cur = conn.cursor()
        try:
            cur.execute("""
                INSERT INTO Parameter (ParameterName, ParameterCategory, Description)
                VALUES (?, 'Account Type', ?)
            """, (name, desc))
            conn.commit()
            flash(f'Account group "{name}" added.', 'success')
        except Exception as e:
            conn.rollback()
            flash(f'Error: {e}', 'error')
        finally:
            conn.close()

        return redirect(url_for('chart_of_accounts.account_groups'))

    return render_template('account_group_form.html')
