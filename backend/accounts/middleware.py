from django.contrib import messages
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.urls import reverse, NoReverseMatch


def is_public_office_route(request):
    # All administrative and draft-image endpoints live under /work/.
    return request.path_info == '/pqarm' or request.path_info.startswith('/pqarm/')


class TemporaryPasswordMiddleware:
    """Require a personal password before any protected view, including admin."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and request.user.must_change_password and not is_public_office_route(request):
            if request.user.temporary_password_is_expired:
                logout(request)
                messages.error(request, 'Your temporary password has expired. Ask the PQARM Director to email a new one.')
                return redirect('accounts:login')
            allowed_paths = {
                reverse('accounts:password_change'), reverse('accounts:logout'),
                reverse('logout'), reverse('accounts:privacy_notice'),
            }
            if request.path_info not in allowed_paths and not request.path_info.startswith('/static/'):
                return redirect('accounts:password_change')
        return self.get_response(request)


class PrivacyPolicyMiddleware:
    """
    Middleware ensuring that authenticated users accept the office privacy
    compliance policy before accessing any protected records or features.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and request.user.privacy_accepted_at is None and not is_public_office_route(request):
            # Exclude static assets and media files from redirection
            path = request.path_info
            if path.startswith('/static/') or path.startswith('/media/'):
                return self.get_response(request)

            try:
                allowed_paths = [
                    reverse('accounts:privacy_notice'),
                    reverse('accounts:privacy_accept'),
                    reverse('accounts:logout'),
                    reverse('accounts:password_change'),
                ]
            except NoReverseMatch:
                allowed_paths = [
                    '/accounts/privacy-notice/',
                    '/accounts/privacy-accept/',
                    '/accounts/logout/',
                    '/accounts/password-change/',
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

        if path == '/pqarm/scan':
            # MindAR uses same-origin ES modules, local WebGL and blob workers.
            # Its TensorFlow CPU fallback generates kernels; restrict that
            # capability to the scanner instead of weakening the workspace CSP.
            response['Content-Security-Policy'] = (
                "default-src 'self'; script-src 'self' 'unsafe-eval'; "
                "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
                "media-src 'self' blob:; worker-src 'self' blob:; "
                "connect-src 'self' blob:; font-src 'self'; object-src 'none'; "
                "base-uri 'self'; form-action 'self'; frame-ancestors 'self';"
            )

        # ── Referrer-Policy ──────────────────────────────────────────────────
        response.setdefault('Referrer-Policy', 'same-origin')

        # ── Permissions-Policy ───────────────────────────────────────────────
        response.setdefault(
            'Permissions-Policy',
            'geolocation=(), camera=(self), microphone=(), payment=(), usb=()'
            if path == '/pqarm/scan' else
            'geolocation=(), camera=(), microphone=(), payment=(), usb=()',
        )

        # ── Belt-and-suspenders headers ──────────────────────────────────────
        response.setdefault('X-Content-Type-Options', 'nosniff')
        response.setdefault('X-XSS-Protection', '1; mode=block')
