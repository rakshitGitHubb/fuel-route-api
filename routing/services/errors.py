class RoutingError(Exception):
    """Base class; ``status`` is the HTTP status the API maps it to."""

    status = 400

    def __init__(self, message: str, **extra):
        super().__init__(message)
        self.message = message
        self.extra = extra


class InvalidInput(RoutingError):
    status = 400


class LocationNotFound(RoutingError):
    status = 404


class NoRouteFound(RoutingError):
    status = 404


class NoFeasiblePlan(RoutingError):
    """The route has a stretch longer than the vehicle range with no fuel."""

    status = 422


class UpstreamError(RoutingError):
    status = 502
