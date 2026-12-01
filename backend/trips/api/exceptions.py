"""Consistent JSON error shape: {"error": "...", "details": {...}}."""

import logging

from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import exception_handler

from ..services.http import UpstreamError

log = logging.getLogger(__name__)


def api_exception_handler(exc, context):
    if isinstance(exc, UpstreamError):
        log.warning("upstream failure: %s", exc)
        return Response(
            {"error": f"{exc.service} is temporarily unavailable. Please try again in a moment.", "details": {"reason": exc.message}},
            status=status.HTTP_502_BAD_GATEWAY,
        )
    response = exception_handler(exc, context)
    if response is None:
        log.exception("unhandled API error", exc_info=exc)
        return Response({"error": "Unexpected server error."}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)
    data = response.data
    if isinstance(data, dict) and "detail" in data and len(data) == 1:
        response.data = {"error": str(data["detail"])}
    else:
        response.data = {"error": "Invalid request.", "details": data}
    return response
