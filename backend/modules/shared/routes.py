"""
modules/shared/routes.py
Shared/utility routes: form drafts, attachments, partner lookup.
"""

import json
from flask import Blueprint, request, jsonify, session, redirect, url_for, flash, Response, send_file, abort
import mimetypes
import io

from extensions import get_db_connection, login_required, save_attachments_for

shared_bp = Blueprint('shared', __name__)


# ─────────────────────────────────────────────────────────────────────────────
# Draft Routes
# ─────────────────────────────────────────────────────────────────────────────

@shared_bp.route('/draft/save', methods=['POST'])
@login_required
def save_form_draft():
    data = request.get_json(silent=True)

    if not data:
        return jsonify({
            'success': False,
            'message': 'Invalid JSON data'
        }), 400

    form_name = data.get('form_name')
    draft_data = data.get('draft_data')

    if not form_name or draft_data is None:
        return jsonify({
            'success': False,
            'message': 'Form name or draft data missing'
        }), 400

    user_id = session.get('user_id')

    if not user_id:
        return jsonify({
            'success': False,
            'message': 'User session not found'
        }), 401

    draft_json = json.dumps(draft_data)

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT TOP 1 DraftID
            FROM FormDrafts WITH (UPDLOCK, HOLDLOCK)
            WHERE UserID = ?
              AND FormName = ?
              AND IsSubmitted = 0
            ORDER BY UpdatedAt DESC, DraftID DESC
        """, (user_id, form_name))

        existing = cursor.fetchone()

        if existing:
            draft_id = existing[0]

            cursor.execute("""
                UPDATE FormDrafts
                SET DraftData = ?,
                    UpdatedAt = GETDATE()
                WHERE DraftID = ?
            """, (draft_json, draft_id))

            cursor.execute("""
                UPDATE FormDrafts
                SET IsSubmitted = 1,
                    UpdatedAt = GETDATE()
                WHERE UserID = ?
                  AND FormName = ?
                  AND IsSubmitted = 0
                  AND DraftID <> ?
            """, (user_id, form_name, draft_id))

        else:
            cursor.execute("""
                INSERT INTO FormDrafts
                    (UserID, FormName, DraftData, IsSubmitted, CreatedAt, UpdatedAt)
                VALUES
                    (?, ?, ?, 0, GETDATE(), GETDATE())
            """, (user_id, form_name, draft_json))

        conn.commit()

        return jsonify({
            'success': True,
            'message': 'Draft saved'
        })

    except Exception as e:
        conn.rollback()
        return jsonify({
            'success': False,
            'message': str(e)
        }), 500

    finally:
        conn.close()


@shared_bp.route('/draft/load/<form_name>', methods=['GET'])
@login_required
def load_form_draft(form_name):
    user_id = session.get('user_id')

    if not user_id:
        return jsonify({
            'success': False,
            'has_draft': False,
            'message': 'User session not found'
        }), 401

    conn = get_db_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            SELECT TOP 1 DraftID, DraftData, UpdatedAt
            FROM FormDrafts
            WHERE UserID = ?
              AND FormName = ?
              AND IsSubmitted = 0
            ORDER BY UpdatedAt DESC, DraftID DESC
        """, (user_id, form_name))

        row = cursor.fetchone()

        if not row:
            return jsonify({
                'success': True,
                'has_draft': False
            })

        return jsonify({
            'success': True,
            'has_draft': True,
            'draft_id': row[0],
            'draft_data': json.loads(row[1]),
            'updated_at': row[2].strftime('%d/%m/%Y %I:%M %p')
        })

    except Exception as e:
        return jsonify({
            'success': False,
            'has_draft': False,
            'message': str(e)
        }), 500

    finally:
        conn.close()


@shared_bp.route('/draft/clear/<form_name>', methods=['POST'])
@login_required
def clear_form_draft(form_name):
    user_id = session.get('user_id')

    if not user_id:
        return jsonify({
            'success': False,
            'message': 'User session not found'
        }), 401

    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE FormDrafts
        SET IsSubmitted = 1,
            UpdatedAt = GETDATE()
        WHERE UserID = ?
          AND FormName = ?
          AND IsSubmitted = 0
    """, (user_id, form_name))

    conn.commit()
    conn.close()

    return jsonify({
        'success': True,
        'message': 'Draft cleared'
    })


# ─────────────────────────────────────────────────────────────────────────────
# Attachment Routes
# ─────────────────────────────────────────────────────────────────────────────

@shared_bp.route('/attachment/<int:attachment_id>/inline')
@login_required
def attachment_inline(attachment_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT AttachmentID, ImageBytes, FilePath, MimeType, FileName
            FROM Attachment
            WHERE AttachmentID = ?
        """, (attachment_id,))
        row = cursor.fetchone()
        if not row:
            abort(404)

        AttachmentID, ImageBytes, FilePath, MimeType, FileName = row

        mt = MimeType
        if not mt and FileName:
            guessed, _ = mimetypes.guess_type(FileName)
            mt = guessed or 'application/octet-stream'
        if not mt:
            mt = 'application/octet-stream'

        if ImageBytes is not None:
            resp = Response(ImageBytes, mimetype=mt)
            resp.headers["Content-Disposition"] = f'inline; filename="{FileName or "file"}"'
            return resp

        if FilePath:
            return send_file(
                FilePath,
                mimetype=mt,
                as_attachment=False,
                download_name=(FileName or "file"),
                conditional=True
            )

        abort(404)

    finally:
        conn.close()


@shared_bp.route('/attachment/<int:attachment_id>/download')
@login_required
def attachment_download(attachment_id):
    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        cursor.execute("""
            SELECT ImageBytes, FilePath, MimeType, FileName
            FROM Attachment
            WHERE AttachmentID = ?
        """, (attachment_id,))
        row = cursor.fetchone()
        if not row:
            abort(404)

        ImageBytes, FilePath, MimeType, FileName = row

        mt = MimeType
        if not mt and FileName:
            guessed, _ = mimetypes.guess_type(FileName)
            mt = guessed or 'application/octet-stream'
        if not mt:
            mt = 'application/octet-stream'

        if ImageBytes is not None:
            return send_file(
                io.BytesIO(ImageBytes),
                mimetype=mt,
                as_attachment=True,
                download_name=(FileName or "file")
            )

        if FilePath:
            return send_file(
                FilePath,
                mimetype=mt,
                as_attachment=True,
                download_name=(FileName or "file"),
                conditional=True
            )

        abort(404)

    finally:
        conn.close()


# ─────────────────────────────────────────────────────────────────────────────
# Partner Lookup API
# ─────────────────────────────────────────────────────────────────────────────

@shared_bp.route('/get_partners/<partner_type>')
@login_required
def get_partners(partner_type):
    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("""
        SELECT p.PartnerID, p.PartnerName
        FROM Partners p
        JOIN Parameter par ON p.PartnerTypeID = par.ParameterID
        WHERE par.ParameterName = ?
          AND par.ParameterCategory = 'Partner Type'
        ORDER BY p.PartnerName
    """, (partner_type,))
    rows = cursor.fetchall()
    conn.close()
    return jsonify([{'id': r[0], 'name': r[1]} for r in rows])
