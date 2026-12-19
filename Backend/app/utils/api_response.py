from flask import jsonify


def success_response(data=None, message="", status_code=200, **metadata):
    return (
        jsonify(
            {
                "status": "success",
                "data": data if data is not None else {},
                "message": message,
                **metadata,
            }
        ),
        status_code,
    )


def error_response(message="", status_code=400, data=None):
    return (
        jsonify(
            {
                "status": "error",
                "data": data if data is not None else {},
                "message": message,
            }
        ),
        status_code,
    )
