import os
import subprocess

from datetime import datetime, timedelta
from pathlib import Path, PurePath

from django.conf import settings
from .service import create_backup
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.http import JsonResponse
from django.shortcuts import redirect
from django.views import View
from django.views.generic import ListView


def _get_backup_dir():
    """Return the validated backup directory path from environment."""
    return str(settings.BACKUP_DIR)


def _safe_backup_filename(raw_name, backup_dir):
    """
    Validate that *raw_name* is a simple filename (no path separators or
    directory-traversal sequences) and that the resolved path stays inside
    *backup_dir*.  Returns the resolved Path on success or None on failure.
    """
    # Reject anything that isn't a plain filename
    if not raw_name or raw_name != PurePath(raw_name).name:
        return None
    resolved = Path(backup_dir).resolve() / raw_name
    # Confirm the resolved path is still inside the backup directory
    try:
        resolved.relative_to(Path(backup_dir).resolve())
    except ValueError:
        return None
    return resolved


class BackupNowView(LoginRequiredMixin, View):
    """Run pg_dump backup (Head role only)."""

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.is_head:
            messages.error(request, "Only the Head of Office can run backups.")
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        try:
            result = create_backup()
            messages.success(request, f'Backup created: {result.name}')
        except Exception:
            messages.error(request, 'Backup failed. Check PostgreSQL tool access and the dedicated database configuration.')

        return redirect("backups:backup_list")


class BackupListView(LoginRequiredMixin, ListView):
    """List existing backup files with size and date."""

    template_name = "backups/backup_list.html"
    context_object_name = "backups"
    paginate_by = 20

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.is_head:
            messages.error(request, "Only the Head of Office can view backup lists.")
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        backups = []
        backup_dir = _get_backup_dir()

        if os.path.isdir(backup_dir):
            for fname in sorted(os.listdir(backup_dir), reverse=True):
                fpath = os.path.join(backup_dir, fname)
                if os.path.isfile(fpath) and fname.startswith("pqarm_imis_") and fname.endswith((".sql", ".dump")):
                    fsize = os.path.getsize(fpath)
                    ftime = datetime.fromtimestamp(os.path.getmtime(fpath))
                    age = datetime.now() - ftime
                    backups.append({
                        "filename": fname,
                        "filepath": fpath,
                        "size": fsize,
                        "size_formatted": self._format_size(fsize),
                        "date": ftime.strftime("%Y-%m-%d %H:%M"),
                        "age_hours": int(age.total_seconds() / 3600),
                    })

        backups.sort(key=lambda x: x["date"], reverse=True)
        return backups

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        db = settings.DATABASES['default']
        context['backup_dir'] = _get_backup_dir()
        context['db_name'] = db['NAME']
        context['db_user'] = db['USER']
        context['db_host'] = db['HOST']
        context['db_port'] = db['PORT']
        return context

    def _format_size(self, size_bytes):
        if size_bytes < 1024:
            return f"{size_bytes} B"
        elif size_bytes < 1024 * 1024:
            return f"{size_bytes / 1024:.1f} KB"
        else:
            return f"{size_bytes / (1024 * 1024):.2f} MB"


class DeleteBackupView(LoginRequiredMixin, View):
    """Delete a specific backup file (Head only). Guards against path traversal."""

    def post(self, request, backup_filename, *args, **kwargs):
        if not request.user.is_authenticated:
            return self.handle_no_permission()
        if not request.user.is_head:
            return JsonResponse({"status": "error", "message": "Permission denied"}, status=403)

        backup_dir = _get_backup_dir()
        fpath = _safe_backup_filename(backup_filename, backup_dir)

        if fpath is None:
            return JsonResponse({"status": "error", "message": "Invalid filename."}, status=400)

        if not fpath.name.startswith('pqarm_imis_') or fpath.suffix not in ('.sql', '.dump'):
            return JsonResponse({"status": "error", "message": "Only PQARM backup files may be deleted."}, status=400)

        if fpath.exists():
            try:
                fpath.unlink()
                return JsonResponse({"status": "ok", "message": f"Deleted {backup_filename}"})
            except OSError:
                return JsonResponse({"status": "error", "message": "Could not delete the file."}, status=500)
        else:
            return JsonResponse({"status": "error", "message": "File not found"}, status=404)
