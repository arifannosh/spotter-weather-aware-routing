from apps.core.exceptions import UnprocessableRequestError


class LocationNotFoundError(UnprocessableRequestError):
    """The geocoder found nothing for an address the user typed."""

    code = "location_not_found"
    default_message = "No location could be found for the address you entered."


class RouteNotFoundError(UnprocessableRequestError):
    """The routing provider reports no drivable route between the two locations."""

    code = "route_not_found"
    default_message = "No drivable route was found between these locations."


class SameLocationError(UnprocessableRequestError):
    """Origin and destination resolve to (almost) the same place."""

    code = "same_origin_destination"
    default_message = "The origin and destination are the same location."
