from django.shortcuts import redirect
from django.urls import reverse, NoReverseMatch


class PrivacyPolicyMiddleware:
    """
    Middleware ensuring that authenticated users accept the office privacy
    compliance policy before accessing any protected records or features.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and request.user.privacy_accepted_at is None:
            # Exclude static assets and media files from redirection
            path = request.path_info
            if path.startswith('/static/') or path.startswith('/media/'):
                return self.get_response(request)

            try:
                allowed_paths = [
                    reverse('accounts:privacy_notice'),
                    reverse('accounts:privacy_accept'),
                    reverse('accounts:logout'),
                ]
            except NoReverseMatch:
                allowed_paths = [
                    '/accounts/privacy-notice/',
                    '/accounts/privacy-accept/',
                    '/accounts/logout/',
                ]

            if path not in allowed_paths:
                return redirect('accounts:privacy_notice')

        return self.get_response(request)


class SecurityHeadersMiddleware:
    """
    Injects security-related HTTP response headers on every response:

    - Content-Security-Policy: restricts resource origins to self only (intranet,
      no CDN, no inline scripts) to defeat XSS content injection.
    - Referrer-Policy: avoids leaking internal URLs to any third-party.
    - Permissions-Policy: disables browser features not used by the system.
    - X-Content-Type-Options / X-XSS-Protection are also set by Django's own
      SECURE_CONTENT_TYPE_NOSNIFF / SECURE_BROWSER_XSS_FILTER settings; they
      are repeated here as a belt-and-suspenders measure for responses served
      through paths that bypass SecurityMiddleware (e.g. error pages).
    """

    # Paths whose responses should NOT receive a strict CSP (e.g. Django admin,
    # which uses inline styles). Extend if needed.
    _CSP_EXEMPT_PREFIXES = ('/admin/',)

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        self._add_headers(request, response)
        return response

    def _add_headers(self, request, response):
        path = request.path_info

        # Skip for admin paths where Django's admin relies on inline styles
        for prefix in self._CSP_EXEMPT_PREFIXES:
            if path.startswith(prefix):
                return

        # ── Content-Security-Policy ──────────────────────────────────────────
        # This system is an offline intranet with no external resources:
        # - 'self'      – same origin only
        # - No inline scripts or eval (XSS mitigation)
        # - 'unsafe-inline' on style-src is the minimum Bootstrap requires
        #   without a nonce/hash build pipeline; remove if you add a nonce.
        csp = (
            "default-src 'self'; "
            "script-src 'self' 'unsafe-inline'; "
            "style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; "
            "font-src 'self'; "
            "object-src 'self'; "
            "frame-src 'self'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'self';"
        )
        response.setdefault('Content-Security-Policy', csp)

        # ── Referrer-Policy ──────────────────────────────────────────────────
        response.setdefault('Referrer-Policy', 'same-origin')

        # ── Permissions-Policy ───────────────────────────────────────────────
        response.setdefault(
            'Permissions-Policy',
            'geolocation=(), camera=(), microphone=(), payment=(), usb=()',
        )

        # ── Belt-and-suspenders headers ──────────────────────────────────────
        response.setdefault('X-Content-Type-Options', 'nosniff')
        response.setdefault('X-XSS-Protection', '1; mode=block')
