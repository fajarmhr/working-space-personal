"""Loopback boundaries and CSRF apply to every API endpoint, including Ninja."""
from ipaddress import ip_address

from django.conf import settings
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware


def _is_api_path(path: str) -> bool:
    return path == "/api" or path.startswith("/api/")


def _protected_api_view(request):
    """Non-exempt callback used to bypass Ninja's blanket csrf_exempt wrapper."""
    return None


class ApiCsrfMiddleware(CsrfViewMiddleware):
    def process_view(self, request, callback, callback_args, callback_kwargs):
        if _is_api_path(request.path):
            callback = _protected_api_view
        return super().process_view(request, callback, callback_args, callback_kwargs)


class LocalAccessMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        host = request.get_host()  # Enforce ALLOWED_HOSTS for every path.
        try:
            loopback = ip_address(request.META.get("REMOTE_ADDR", "")).is_loopback
        except ValueError:
            loopback = False
        if not loopback:
            return JsonResponse({"detail": "Ruang hanya menerima koneksi lokal."}, status=403)
        is_api = _is_api_path(request.path)
        if is_api:
            # Vite preserves the browser's Host header when proxying /api.
            origin = request.headers.get("Origin")
            fetch_site = request.headers.get("Sec-Fetch-Site")
            if (
                (origin is not None and origin != f"{request.scheme}://{host}")
                or fetch_site not in (None, "same-origin", "none")
            ):
                return JsonResponse({"detail": "Permintaan lintas origin ditolak."}, status=403)

        response = self.get_response(request)
        response["Cross-Origin-Resource-Policy"] = "same-origin"
        if is_api:
            response["Cache-Control"] = "no-store"
        if not settings.DEBUG:
            response["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; worker-src 'self'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
            )
        return response

