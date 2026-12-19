from flask import Blueprint, request
from flask_jwt_extended import jwt_required

from app.auth.decorators import role_required
from app.models import db
from app.services.catalog_service import CatalogService, MODELS
from app.utils.api_response import success_response, error_response
from app.services.listing_service import listing_response

catalog_bp = Blueprint("catalog_bp", __name__)


@catalog_bp.get("/lookup")
@jwt_required()
def lookup_catalog():
    return success_response(CatalogService.lookup())


@catalog_bp.get("/<kind>")
@jwt_required()
def list_catalog(kind):
    if kind not in MODELS: return error_response("Unknown catalog type.", 404)
    if request.args.get("lookup") != "true": return listing_response(kind)
    records = CatalogService.lookup()[kind]
    term = request.args.get("q", "").strip().casefold()
    return success_response([row for row in records if not term or term in (row["name"] + " " + row.get("code", "")).casefold()])


@catalog_bp.post("/<kind>")
@role_required("admin")
def create_catalog(kind):
    return save_catalog(kind)


@catalog_bp.put("/<kind>/<int:record_id>")
@role_required("admin")
def update_catalog(kind, record_id):
    return save_catalog(kind, record_id)


def save_catalog(kind, record_id=None):
    if kind not in MODELS: return error_response("Unknown catalog type.", 404)
    try:
        return success_response(CatalogService.save(kind, request.get_json() or {}, record_id),
            "Catalog record saved.", 200 if record_id else 201)
    except (ValueError, LookupError) as exc:
        db.session.rollback()
        return error_response(str(exc), 404 if isinstance(exc, LookupError) else 400)


@catalog_bp.delete("/<kind>/<int:record_id>")
@role_required("admin")
def delete_catalog(kind, record_id):
    if kind not in MODELS: return error_response("Unknown catalog type.", 404)
    try:
        CatalogService.delete(kind, record_id)
        return success_response({"id": record_id}, "Catalog record deleted.")
    except (ValueError, LookupError) as exc:
        return error_response(str(exc), 404 if isinstance(exc, LookupError) else 400)
