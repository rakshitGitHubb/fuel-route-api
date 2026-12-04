import json
from urllib.parse import urlencode

from django.http import HttpRequest, JsonResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .services.errors import InvalidInput, RoutingError
from .services.trip import plan_trip


def _params(request: HttpRequest) -> dict:
    if request.method == "POST" and request.content_type == "application/json":
        try:
            body = json.loads(request.body or b"{}")
        except json.JSONDecodeError as exc:
            raise InvalidInput(f"Invalid JSON body: {exc.msg}") from exc
        if not isinstance(body, dict):
            raise InvalidInput("JSON body must be an object.")
        return body
    return request.POST if request.method == "POST" else request.GET


def _run(request: HttpRequest) -> dict:
    p = _params(request)
    tank = p.get("start_tank_percent")
    try:
        tank = None if tank in (None, "") else float(tank)
    except (TypeError, ValueError) as exc:
        raise InvalidInput("'start_tank_percent' must be a number.", field="start_tank_percent") from exc
    result = plan_trip(p.get("start"), p.get("finish"), tank)
    qs = {"start": p.get("start"), "finish": p.get("finish")}
    if tank is not None:
        qs["start_tank_percent"] = tank
    result["map_url"] = request.build_absolute_uri("/api/route/map/?" + urlencode(qs))
    return result


@csrf_exempt
@require_http_methods(["GET", "POST"])
def route_api(request: HttpRequest) -> JsonResponse:
    """GET /api/route/?start=...&finish=...   or   POST {"start": ..., "finish": ...}"""
    try:
        return JsonResponse(_run(request), json_dumps_params={"separators": (",", ":")})
    except RoutingError as exc:
        return JsonResponse({"error": exc.message, **exc.extra}, status=exc.status)


@require_http_methods(["GET"])
def route_map(request: HttpRequest):
    """Human-friendly Leaflet map of the same plan."""
    try:
        result = _run(request)
    except RoutingError as exc:
        return render(request, "routing/map.html", {"error": exc.message}, status=exc.status)
    return render(request, "routing/map.html", {"result": result, "result_json": result})


def index(request: HttpRequest):
    return render(request, "routing/index.html")
