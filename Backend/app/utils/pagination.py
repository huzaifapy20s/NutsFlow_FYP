"""Bound listing responses without restricting lookup data or transaction lines."""
from flask import request
from sqlalchemy import String, cast, func, or_

from app.utils.api_response import success_response
from app.utils.validators import parse_int
from decimal import Decimal
from app.utils.api_response import error_response

MAX_PAGE_SIZE = 10


def page_options(total):
    size = parse_int(request.args.get("per_page", request.args.get("limit", MAX_PAGE_SIZE)), "per_page")
    page = parse_int(request.args.get("page", 1), "page")
    if size < 1 or page < 1:
        raise ValueError("page and per_page must be positive integers.")
    size = min(size, MAX_PAGE_SIZE)
    pages = (total + size - 1) // size
    page = min(page, pages or 1)
    return {"page": page, "per_page": size, "total_records": total, "total_pages": pages,
            "has_next": page < pages, "has_previous": page > 1}


def search_query(query, columns, term=None):
    term = (term if term is not None else request.args.get("search", request.args.get("q", ""))).strip().lower()
    return query.filter(or_(*[func.lower(cast(column, String)).contains(term, autoescape=True) for column in columns])) if term else query


def sort_query(query, columns, default="id"):
    key = request.args.get("sort_by", default)
    direction = request.args.get("sort_order", "desc" if key == "id" else "asc")
    if key not in columns or direction not in ("asc", "desc"):
        raise ValueError("Choose a supported sort_by and sort_order (asc or desc).")
    column = columns[key]
    ordering = column.desc() if direction == "desc" else column.asc()
    return query.order_by(None).order_by(ordering, columns["id"].desc() if direction == "desc" or key == "parent" else columns["id"].asc())


def query_response(query, serializer, *, sorts, summary=None, message="Records fetched successfully."):
    query = sort_query(query, sorts)
    pagination = page_options(query.order_by(None).count())
    offset = (pagination["page"] - 1) * pagination["per_page"]
    rows = query.offset(offset).limit(pagination["per_page"]).all()
    return success_response([serializer(row) for row in rows], message,
                            pagination=pagination, summary=summary or {})


def paginate_records(rows, *, summary=None, search=True, sorts=None):
    """For already aggregated reports/ledgers; calculations precede slicing."""
    term = request.args.get("search", request.args.get("q", "")).strip().casefold()
    if search and term:
        rows = [row for row in rows if term in " ".join(str(value) for value in row.values() if value is not None).casefold()]
    if request.args.get("sort_by"):
        key, direction = request.args["sort_by"], request.args.get("sort_order", "asc")
        if not sorts or key not in sorts or direction not in ("asc", "desc"):
            raise ValueError("Unsupported report sorting.")
        rows = sorted(rows, key=lambda row: (sorts[key](row), str(row.get("id", row.get("period", "")))), reverse=direction == "desc")
    pagination = page_options(len(rows))
    offset = (pagination["page"] - 1) * pagination["per_page"]
    result_summary = summary(rows) if callable(summary) else summary or {}
    return rows[offset:offset + pagination["per_page"]], pagination, result_summary


def ledger_response(data, message=""):
    """Retain complete running balances and totals before filtering/pagination."""
    try:
        original = data["ledger_entries"]
        positions = {row["id"]: index for index, row in enumerate(original)}
        totals = lambda rows: {"total_debit": str(sum((Decimal(row["debit"]) for row in rows), Decimal("0"))),
            "total_credit": str(sum((Decimal(row["credit"]) for row in rows), Decimal("0"))),
            "closing_balance": max(rows, key=lambda row: positions[row["id"]])["balance"] if rows else "0", "records": len(rows)}
        all_totals = totals(original)
        # Balances are calculated chronologically by the ledger services.
        # Reverse only presentation, before slicing pages, so the newest entry
        # appears first without changing any historical running balance.
        display_rows = list(reversed(original)) if not request.args.get("sort_by") else original
        rows, pagination, filtered = paginate_records(display_rows, summary=totals,
            sorts={"date": lambda row: str(row.get("date", "")), "debit": lambda row: Decimal(row["debit"]), "credit": lambda row: Decimal(row["credit"])})
        result = {**data, **all_totals, "ledger_entries": rows, "filtered_debit": filtered["total_debit"],
            "filtered_credit": filtered["total_credit"], "filtered_closing_balance": filtered["closing_balance"]}
        return success_response(result, message, pagination=pagination)
    except ValueError as exc:
        return error_response(str(exc), 400)
