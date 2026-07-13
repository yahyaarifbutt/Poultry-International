"""
modules/hatchery/routes.py
Hatchery blueprint for hatchery logs and inventory.
"""
import pyodbc
from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, session
from extensions import get_db_connection, login_required, role_required, paginate_query, load_farms, save_attachments_for
from datetime import datetime
hatchery_bp = Blueprint('hatchery', __name__)

def _load_attachments_for_ui(cursor, ref_type, ref_id):
    if not ref_id:
        return []
    cursor.execute("""
        SELECT AttachmentID, FileName, MimeType
        FROM Attachment
        WHERE ReferenceType = ?
          AND ReferenceID = ?
        ORDER BY ISNULL(SortOrder, 999999), AttachmentID
    """, (ref_type, ref_id))
    attachments = []
    for (aid, fname, mt) in cursor.fetchall():
        attachments.append({
            "AttachmentID": aid,
            "FileName": fname,
            "MimeType": mt,
            "inline_url": url_for("attachment_inline", attachment_id=aid),
            "download_url": url_for("attachment_download", attachment_id=aid),
        })
    return attachments

def _delete_attachments_by_ids(cursor, ids):
    if not ids:
        return
    placeholders = ",".join(["?"] * len(ids))
    cursor.execute(f"DELETE FROM dbo.Attachment WHERE AttachmentID IN ({placeholders})", tuple(ids))

def _parse_hatch_date(s):
    """Parse date from DD/MM/YYYY, DD/MM/YY, DD-MM-YYYY, DD-MM-YY, DDMMYY, DDMMYYYY, or YYYY-MM-DD.
    Returns a date string in YYYY-MM-DD format for SQL, or None on failure."""
    if not s:
        return None
    s = s.strip()
    for fmt in ("%d/%m/%Y", "%d/%m/%y", "%d-%m-%Y", "%d-%m-%y", "%d%m%y", "%d%m%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    return None


@hatchery_bp.route('/hatchery', methods=['GET', 'POST'])
@login_required
def hatchery():
    locked = False

    # ─── pull any in-progress values out of session ─────────────────────────
    hatchery_data = session.get('hatchery_data', {
        "hatchId":   "",
        "flockId":   "",
        "capacity":  "",
        "cityId":    "",
        "hatchDate": "",
        "statusId": 9101
    })

    # ─── FETCH ALL LOVs ───────────────────────────────────────────────────────
    conn = get_db_connection()
    cur  = conn.cursor()

    # 1) flocks (with VicinityID) for main form
    cur.execute("SELECT FlockID, FlockNo, VicinityID FROM Flocks")
    flocks = cur.fetchall()

    # 2) products for main form (Grade A/B/S/Cull)
    cur.execute("""
        SELECT p.ProductID,
               p.ProductName,
               g.ParameterName AS GradeName
        FROM Products p
        JOIN Parameter g
          ON p.ProductGradeID = g.ParameterID
        WHERE g.ParameterCategory = 'Product Grade'
          AND p.ProductGradeID IN (8035, 8036, 8037, 8038)
        ORDER BY p.ProductName
    """)
    products = cur.fetchall()

    # 3) cities for Location dropdown
    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cur.fetchall()

    # 4) farms for “Assign to Farm” in Add New Product modal
    farms = [(f[0], f[1]) for f in load_farms()]

    # LOVs for Partner Type modal
    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Partner Type'
        ORDER BY ParameterName
    """)
    partner_types = cur.fetchall()

    # LOVs for Add New Product modal
    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Type'
        ORDER BY ParameterName
    """)
    product_types = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Category'
        ORDER BY ParameterName
    """)
    product_categories = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Unit Of Measure'
        ORDER BY ParameterName
    """)
    uom_list = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Item Type'
        ORDER BY ParameterName
    """)
    item_types = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Product Egg Grade'
        ORDER BY ParameterName
    """)
    egg_grades = cur.fetchall()

    # LOVs for Add New Flock modal
    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'Flock Type'
        ORDER BY ParameterName
    """)
    flock_types = cur.fetchall()

    # Farm Houses (vicinities of type 'Farm House')
    cur.execute("""
        SELECT ParameterID
        FROM Parameter
        WHERE ParameterCategory = 'Vicinity Type'
          AND ParameterName   = 'Farm House'
    """)
    row = cur.fetchone()
    if row:
        farm_house_type_id = row[0]
        cur.execute("""
            SELECT VicinityID, VicinityName
            FROM Vicinity
            WHERE VicinityTypeID = ?
            ORDER BY VicinityName
        """, (farm_house_type_id,))
        vicinities = cur.fetchall()
    else:
        vicinities = []

    conn.close()

    # ─── helper: render page (keeps code DRY) ────────────────────────────────
    def render_page(hatchery_data_local, hatchery_details_local=None):
        if hatchery_details_local is None:
            hatchery_details_local = session.get('hatchery_details', [])
            if not hatchery_details_local:
                hatchery_details_local = [
                    {"ProductID": None, "GradeQTY": None},
                    {"ProductID": None, "GradeQTY": None},
                    {"ProductID": None, "GradeQTY": None},
                    {"ProductID": None, "GradeQTY": None},
                ]

        return render_template(
            'hatchery.html',
            locked=locked,
            hatchery_data=hatchery_data_local,
            flocks=flocks,
            products=products,
            cities=cities,
            partner_types=partner_types,
            product_types=product_types,
            product_categories=product_categories,
            uom_list=uom_list,
            item_types=item_types,
            egg_grades=egg_grades,
            flock_types=flock_types,
            vicinities=vicinities,
            farms=farms,
            hatchery_details=hatchery_details_local
        )

    # ─── helper: insert header (unchanged) ───────────────────────────────────
    def insert_header(data, vic_id, status_id):
        conn2 = get_db_connection()
        c2    = conn2.cursor()
        try:
            c2.execute('''
                INSERT INTO Hatchery (
                    Capacity,
                    Location,
                    VicinityID,
                    FlockID,
                    HatchNo,
                    HatchDate,
                    StatusID
                )
                OUTPUT INSERTED.HatcheryID
                VALUES (?, ?, ?, ?, ?, ?, ?)
            ''', (
                int(data['capacity']),
                data['cityId'],        # Location (your schema)
                vic_id,
                int(data['flockId']),
                data['hatchId'],       # HatchNo
                data['hatchDate'],
                int(status_id)
            ))
            new_id = c2.fetchone()[0]
            conn2.commit()
            flash("Hatchery header saved.", 'success')
            return new_id
        except Exception as ex:
            conn2.rollback()
            flash(f"Error saving header: {ex}", 'error')
            return None
        finally:
            conn2.close()

    # ======================================================
    #                      POST
    # ======================================================
    if request.method == 'POST':
        action = request.form.get('action')

        if action != 'finalSubmit':
            # If you later add other actions, keep safe fallback
            return render_page(hatchery_data)

        # ── VALIDATION ────────────────────────────────────────────────
        errs = []
        hatch_id = (request.form.get('hatchId', '') or '').strip()
        flock_id = (request.form.get('flockId', '') or '').strip()
        cap      = (request.form.get('capacity', '') or '').strip()
        city_id  = (request.form.get('cityId', '') or '').strip()
        hatch_dt = (request.form.get('hatchDate', '') or '').strip()

        if not hatch_id:
            errs.append("Hatch No is required.")
        if not flock_id.isdigit():
            errs.append("Flock must be selected.")
        if not cap.isdigit() or int(cap) <= 0:
            errs.append("Capacity must be a positive integer.")
        if not city_id.isdigit():
            errs.append("City (Location) must be selected.")
        if not hatch_dt:
            errs.append("Hatch Date is required.")
        else:
            parsed_dt = _parse_hatch_date(hatch_dt)
            if not parsed_dt:
                errs.append("Invalid Hatch Date format. Use DD/MM/YYYY, DD-MM-YYYY, DDMMYY, DDMMYYYY, or YYYY-MM-DD.")
            else:
                hatch_dt = parsed_dt

        hatchery_data = {
            "hatchId":   hatch_id,
            "flockId":   flock_id,
            "capacity":  cap,
            "cityId":    city_id,
            "hatchDate": hatch_dt
        }

        status_id = int(request.form.get('receipt_status', '9101') or 9101)  # default Hold

        if errs:
            for e in errs:
                flash(e, 'error')
            return render_page(hatchery_data)

        # look up VicinityID from selected flock
        selected = next((f for f in flocks if str(f.FlockID) == str(flock_id)), None)
        if not selected:
            flash("Selected flock not found.", 'error')
            return render_page(hatchery_data)
        vic_id = selected.VicinityID

        # insert header
        new_header_id = insert_header(hatchery_data, vic_id, status_id)
        if not new_header_id:
            return render_page(hatchery_data)

        # ✅ attachments list (requires enctype=multipart/form-data + name="attachments" in template)
        files = request.files.getlist('attachments')

        # ── INSERT DETAILS + INVENTORY + ATTACHMENTS IN ONE TX ────────────────
        conn3 = get_db_connection()
        c3    = conn3.cursor()
        try:
            # ✅ Save attachments FIRST (keeps SortOrder in UI order)
            # NOTE: you must have added 'H' to _REF mapping in attachments helper.
            if files:
                save_attachments_for(
                    cursor=c3,
                    ref_type='H',
                    ref_id=new_header_id,
                    request_files=files,
                    doc_date=hatch_dt,
                    ref_code=hatch_id,          # folder name
                    attach_column_name='AttachID'
                )

            # details
            pids = request.form.getlist('productId[]')
            qtys = request.form.getlist('quantity[]')

            for pid_s, qty_s in zip(pids, qtys):
                pid_s = (pid_s or '').strip()
                qty_s = (qty_s or '').strip()

                if not pid_s.isdigit():
                    continue

                # allow 0 quantities? (you were allowing min=0 in UI)
                # if you want to skip zeros:
                try:
                    qty = float(qty_s) if qty_s != '' else 0.0
                except ValueError:
                    qty = 0.0

                pid = int(pid_s)

                # insert detail row
                c3.execute('''
                    INSERT INTO HatcheryDetails
                      (HatcheryID, ProductID, GradeQTY, FlockID)
                    VALUES (?, ?, ?, ?)
                ''', (new_header_id, pid, qty, int(flock_id)))

                # only non-cull into Inventory
                c3.execute('''
                    SELECT param.ParameterName
                    FROM Products p
                    JOIN Parameter param
                      ON p.ProductGradeID = param.ParameterID
                    WHERE p.ProductID = ?
                ''', (pid,))
                grade = (c3.fetchone() or [''])[0].lower()

                if grade != 'cull':
                    c3.execute('SELECT ProductTypeID FROM Products WHERE ProductID = ?', (pid,))
                    item_type_row = c3.fetchone()
                    item_type = item_type_row[0] if item_type_row else None

                    c3.execute('''
                        INSERT INTO Inventory
                          (HatcheryID, ProductID, ItemType, TotalQty, RemainingQty, SoldQty, LastUpdate)
                        VALUES (?, ?, ?, ?, ?, ?, GETDATE())
                    ''', (new_header_id, pid, item_type, qty, qty, 0))

            conn3.commit()
            flash("Hatchery + details + attachments saved successfully.", 'success')
            return redirect(url_for('hatchery'))

        except Exception as ex:
            conn3.rollback()
            flash(f"Error saving hatchery/details/attachments: {ex}", 'error')
            # header is already inserted in a separate connection; you can optionally delete it here if you want rollback behavior
            return render_page(hatchery_data)

        finally:
            conn3.close()

    # ======================================================
    #                      GET
    # ======================================================
    hatchery_details = session.get('hatchery_details', [])
    if not hatchery_details:
        hatchery_details = [
            {"ProductID": None, "GradeQTY": None},
            {"ProductID": None, "GradeQTY": None},
            {"ProductID": None, "GradeQTY": None},
            {"ProductID": None, "GradeQTY": None},
        ]

    return render_page(hatchery_data, hatchery_details)


@hatchery_bp.route('/hatchery/edit/<int:hatchery_id>', methods=['GET', 'POST'])
@login_required
def edit_hatchery(hatchery_id):
    locked = False

    conn = get_db_connection()
    cur = conn.cursor()

    # ✅ Always load current attachments for edit screen
    attachments = _load_attachments_for_ui(cur, 'H', hatchery_id)

    if request.method == 'POST':
        action = request.form.get('action')
        if action == 'finalSubmit':
            status_id = int(request.form.get('receipt_status', 9101))

            hatchery_data = {
                "hatchId": request.form.get('hatchId', '').strip(),
                "flockId": request.form.get('flockId', '').strip(),
                "capacity": request.form.get('capacity', '').strip(),
                "cityId": request.form.get('cityId', '').strip(),
                "hatchDate": request.form.get('hatchDate', '').strip(),
                "statusId": status_id
            }

            # Normalize hatchDate to YYYY-MM-DD for SQL
            raw_date = hatchery_data["hatchDate"]
            parsed_date = _parse_hatch_date(raw_date)
            if not parsed_date:
                flash(f"Invalid Hatch Date format '{raw_date}'. Use DD/MM/YYYY, DD-MM-YYYY, DDMMYY, DDMMYYYY, or YYYY-MM-DD.", "error")
                conn.close()
                return redirect(url_for('edit_hatchery', hatchery_id=hatchery_id))
            hatchery_data["hatchDate"] = parsed_date

            cur.execute("SELECT VicinityID FROM Flocks WHERE FlockID = ?", (hatchery_data['flockId'],))
            row = cur.fetchone()
            vic_id = row[0] if row else None

            try:
                conn.autocommit = False

                # ✅ Update main record
                cur.execute("""
                    UPDATE Hatchery
                    SET Capacity   = ?,
                        Location   = ?,
                        VicinityID = ?,
                        FlockID    = ?,
                        HatchNo    = ?,
                        HatchDate  = ?,
                        StatusID   = ?
                    WHERE HatcheryID = ?
                """, (
                    int(hatchery_data['capacity']),
                    hatchery_data['cityId'],
                    vic_id,
                    int(hatchery_data['flockId']),
                    hatchery_data['hatchId'],
                    hatchery_data['hatchDate'],
                    hatchery_data['statusId'],
                    hatchery_id
                ))

                # ✅ Replace details (your existing behavior)
                cur.execute("DELETE FROM HatcheryDetails WHERE HatcheryID = ?", (hatchery_id,))
                cur.execute("DELETE FROM Inventory WHERE HatcheryID = ?", (hatchery_id,))

                pids = request.form.getlist('productId[]')
                qtys = request.form.getlist('quantity[]')

                for pid_s, qty_s in zip(pids, qtys):
                    if pid_s.isdigit() and qty_s.strip():
                        pid = int(pid_s)
                        qty = float(qty_s)

                        cur.execute("""
                            INSERT INTO HatcheryDetails (HatcheryID, ProductID, GradeQTY, FlockID)
                            VALUES (?, ?, ?, ?)
                        """, (hatchery_id, pid, qty, int(hatchery_data['flockId'])))

                        cur.execute("""
                            SELECT param.ParameterName
                            FROM Products p
                            JOIN Parameter param ON p.ProductGradeID = param.ParameterID
                            WHERE p.ProductID = ?
                        """, (pid,))
                        grade = (cur.fetchone() or [''])[0].lower()

                        if grade != 'cull':
                            cur.execute("SELECT ProductTypeID FROM Products WHERE ProductID = ?", (pid,))
                            item_type = cur.fetchone()[0]
                            cur.execute("""
                                INSERT INTO Inventory
                                  (HatcheryID, ProductID, ItemType, TotalQty, RemainingQty, SoldQty, LastUpdate)
                                VALUES (?, ?, ?, ?, ?, ?, GETDATE())
                            """, (hatchery_id, pid, item_type, qty, qty, 0))

                # ==========================================================
                # ✅ ATTACHMENTS: delete selected + add new uploads
                # ==========================================================
                delete_ids = []
                for x in request.form.getlist("delete_attachment_ids[]"):
                    if str(x).isdigit():
                        delete_ids.append(int(x))

                if delete_ids:
                    _delete_attachments_by_ids(cur, delete_ids)

                new_files = request.files.getlist("attachments")
                if new_files:
                    save_attachments_for(
                        cur,
                        ref_type='H',
                        ref_id=hatchery_id,
                        request_files=new_files,
                        doc_date=hatchery_data["hatchDate"],
                        ref_code=hatchery_data["hatchId"],   # folder name
                        attach_column_name='AttachID'        # ignored if column not present
                    )

                conn.commit()
                flash("Hatchery updated successfully.", "success")
                return redirect(url_for('hatchery'))

            except Exception as ex:
                conn.rollback()
                flash(f"Error while updating: {ex}", "error")

            finally:
                try:
                    conn.autocommit = True
                except:
                    pass

            # reload attachments after failure
            attachments = _load_attachments_for_ui(cur, 'H', hatchery_id)

    # ---------------- GET DATA (your existing) ----------------
    cur.execute("""
        SELECT HatchNo, HatchDate, Capacity, FlockID, Location, StatusID
        FROM Hatchery
        WHERE HatcheryID = ?
    """, (hatchery_id,))
    row = cur.fetchone()
    if not row:
        flash("Hatchery record not found.", "error")
        return redirect(url_for('hatchery'))

    hatchery_data = {
        "hatchId": row.HatchNo,
        "hatchDate": row.HatchDate.strftime('%Y-%m-%d'),
        "capacity": row.Capacity,
        "flockId": str(row.FlockID),
        "cityId": str(row.Location),
        "statusId": row.StatusID
    }

    cur.execute("""
        SELECT d.ProductID, d.GradeQTY, p.ProductName, g.ParameterName AS GradeName
        FROM HatcheryDetails d
        JOIN Products p ON d.ProductID = p.ProductID
        JOIN Parameter g ON p.ProductGradeID = g.ParameterID
        WHERE d.HatcheryID = ?
    """, (hatchery_id,))
    hatchery_details = cur.fetchall()

    # dropdown LOVs (unchanged from your code)
    cur.execute("SELECT FlockID, FlockNo, VicinityID FROM Flocks")
    flocks = cur.fetchall()

    cur.execute("""
        SELECT p.ProductID, p.ProductName, g.ParameterName AS GradeName
        FROM Products p
        JOIN Parameter g ON p.ProductGradeID = g.ParameterID
        WHERE g.ParameterCategory = 'Product Grade'
          AND p.ProductGradeID IN (8035,8036,8037,8038)
        ORDER BY p.ProductName
    """)
    products = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cur.fetchall()

    farms = [(f[0], f[1]) for f in load_farms()]

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Partner Type'")
    partner_types = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Type'")
    product_types = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Category'")
    product_categories = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Unit Of Measure'")
    uom_list = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Item Type'")
    item_types = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Product Egg Grade'")
    egg_grades = cur.fetchall()

    cur.execute("SELECT ParameterID, ParameterName FROM Parameter WHERE ParameterCategory = 'Flock Type'")
    flock_types = cur.fetchall()

    cur.execute("""
        SELECT ParameterID FROM Parameter
        WHERE ParameterCategory = 'Vicinity Type' AND ParameterName = 'Farm House'
    """)
    row2 = cur.fetchone()
    if row2:
        cur.execute("""
            SELECT VicinityID, VicinityName
            FROM Vicinity
            WHERE VicinityTypeID = ?
            ORDER BY VicinityName
        """, (row2[0],))
        vicinities = cur.fetchall()
    else:
        vicinities = []

    conn.close()

    return render_template(
        'hatchery.html',
        locked=locked,
        is_edit=True,
        hatchery_id=hatchery_id,
        hatchery_data=hatchery_data,
        hatchery_details=hatchery_details,
        flocks=flocks,
        products=products,
        cities=cities,
        partner_types=partner_types,
        product_types=product_types,
        product_categories=product_categories,
        uom_list=uom_list,
        item_types=item_types,
        egg_grades=egg_grades,
        flock_types=flock_types,
        vicinities=vicinities,
        farms=farms,
        attachments=attachments,   # ✅ IMPORTANT
    )


@hatchery_bp.route('/hatchery/view/<int:hatchery_id>')
@login_required
def view_hatchery(hatchery_id):
    locked = True

    conn = get_db_connection()
    cur = conn.cursor()

    # --- Check if Attachment.ReferenceType exists ---
    cur.execute("""
        SELECT 1
        FROM sys.columns
        WHERE object_id = OBJECT_ID('dbo.Attachment')
          AND name = 'ReferenceType'
    """)
    has_ref_type = cur.fetchone() is not None

    # --- Fetch main hatchery data ---
    cur.execute("""
        SELECT HatchNo, HatchDate, Capacity, FlockID, Location, StatusID
        FROM Hatchery
        WHERE HatcheryID = ?
    """, (hatchery_id,))
    row = cur.fetchone()

    if not row:
        conn.close()
        flash("Hatchery record not found.", "error")
        return redirect(url_for('hatchery'))

    hatchery_data = {
        "hatchId": row.HatchNo,
        "hatchDate": row.HatchDate.strftime('%Y-%m-%d') if row.HatchDate else '',
        "capacity": row.Capacity,
        "flockId": str(row.FlockID),
        "cityId": str(row.Location),
        "statusId": row.StatusID
    }

    # --- Fetch hatchery details ---
    cur.execute("""
        SELECT d.ProductID, d.GradeQTY, p.ProductName, g.ParameterName AS GradeName
        FROM HatcheryDetails d
        JOIN Products p ON d.ProductID = p.ProductID
        JOIN Parameter g ON p.ProductGradeID = g.ParameterID
        WHERE d.HatcheryID = ?
    """, (hatchery_id,))
    columns = [c[0] for c in cur.description]
    hatchery_details = [dict(zip(columns, r)) for r in cur.fetchall()]

    # --- Fetch attachments for this hatchery ---
    if has_ref_type:
        cur.execute("""
            SELECT AttachmentID, FileName, MimeType, FilePath, SortOrder, CreatedAt
            FROM dbo.Attachment
            WHERE ReferenceType = 'H' AND ReferenceID = ?
            ORDER BY ISNULL(SortOrder, 999999), ISNULL(CreatedAt, GETDATE()), AttachmentID
        """, (hatchery_id,))
    else:
        # fallback (less safe if IDs overlap across modules)
        cur.execute("""
            SELECT AttachmentID, FileName, MimeType, FilePath, SortOrder, CreatedAt
            FROM dbo.Attachment
            WHERE ReferenceID = ?
            ORDER BY ISNULL(SortOrder, 999999), ISNULL(CreatedAt, GETDATE()), AttachmentID
        """, (hatchery_id,))

    attachments = []
    for a in cur.fetchall():
        attachments.append({
            "AttachmentID": a.AttachmentID,
            "FileName": a.FileName,
            "MimeType": a.MimeType,
            "inline_url": url_for('attachment_inline', attachment_id=a.AttachmentID),
            "download_url": url_for('attachment_download', attachment_id=a.AttachmentID),
        })

    # --- LOVs for display ---
    cur.execute("SELECT FlockID, FlockNo, VicinityID FROM Flocks")
    flocks = cur.fetchall()

    cur.execute("""
        SELECT p.ProductID, p.ProductName, g.ParameterName AS GradeName
        FROM Products p
        JOIN Parameter g ON p.ProductGradeID = g.ParameterID
        WHERE g.ParameterCategory = 'Product Grade'
        ORDER BY p.ProductName
    """)
    products = cur.fetchall()

    cur.execute("""
        SELECT ParameterID, ParameterName
        FROM Parameter
        WHERE ParameterCategory = 'City'
        ORDER BY ParameterName
    """)
    cities = cur.fetchall()

    conn.close()

    return render_template(
        'hatchery.html',
        locked=locked,
        hatchery_data=hatchery_data,
        hatchery_details=hatchery_details,
        attachments=attachments,          # ✅ IMPORTANT
        flocks=flocks,
        products=products,
        cities=cities,
        partner_types=[],
        product_types=[],
        product_categories=[],
        uom_list=[],
        item_types=[],
        egg_grades=[],
        flock_types=[],
        vicinities=[],
        farms=[]
    )


@hatchery_bp.route('/hatch_inventory')
@login_required
def hatch_inventory():
    conn = get_db_connection()
    cursor = conn.cursor()

    page = int(request.args.get('page', 1))
    per_page = 21

    # Get filters from request
    hatch_no = request.args.get('hatch_no')
    date_from = request.args.get('dateFrom')
    date_to = request.args.get('dateTo')

    where_clauses = []
    params = []

    if hatch_no:
        where_clauses.append("h.HatchNo = ?")
        params.append(hatch_no)

    if date_from:
        where_clauses.append("CAST(h.HatchDate AS DATE) >= ?")
        params.append(date_from)

    if date_to:
        where_clauses.append("CAST(h.HatchDate AS DATE) <= ?")
        params.append(date_to)

    where_sql = ""
    if where_clauses:
        where_sql = "WHERE " + " AND ".join(where_clauses)

    base_query = f"""
        SELECT
            h.HatcheryID,
            h.HatchNo,
            CONVERT(varchar(10), h.HatchDate, 105) AS HatchDate,
            h.Capacity,
            p.ProductName AS ProductName,
            inv.TotalQty AS Total,
            inv.SoldQty AS Sold,
            inv.RemainingQty AS Remaining,
            ps.ParameterName AS Status
        FROM Inventory inv
        JOIN Products p ON p.ProductID = inv.ProductID
        JOIN Hatchery h ON h.HatcheryID = inv.HatcheryID
        LEFT JOIN Parameter ps ON ps.ParameterID = h.StatusID   -- ✅ ADD THIS
        {where_sql}
        ORDER BY h.HatchDate DESC

    """

    count_query = f"""
        SELECT COUNT(*)
        FROM Inventory inv
        JOIN Products p ON p.ProductID = inv.ProductID
        LEFT JOIN Parameter param ON p.ProductGradeID = param.ParameterID
        JOIN Hatchery h ON h.HatcheryID = inv.HatcheryID
        {where_sql}
    """

    pagination = paginate_query(cursor, base_query, count_query, params, page, per_page=per_page)

    # Get distinct hatch numbers for the filter dropdown
    cursor.execute("SELECT DISTINCT HatchNo FROM Hatchery ORDER BY HatchNo")
    hatch_nos = [row for row in cursor.execute("SELECT DISTINCT HatchNo FROM Hatchery ORDER BY HatchNo").fetchall()]


    return render_template(
        'hatch_inventory.html',
        hatch_data=pagination['results'],
        total_pages=pagination['total_pages'],
        total_records=pagination['total_records'],
        start_index=pagination['start_index'],
        end_index=pagination['end_index'],
        page=page,
        hatch_no=hatch_no,
        date_from=date_from,
        date_to=date_to,
        hatch_nos=hatch_nos  
    )


