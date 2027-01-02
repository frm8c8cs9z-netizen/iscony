"""Count outside the public page cache, so each HTML response is counted."""
from .services.access_stats import record_response


class PublicAccessStatsMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        record_response(request, response)
        return response
