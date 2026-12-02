import hashlib
import logging
import mimetypes
from pathlib import PurePosixPath

from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from auditlog.services import log_action
from .models import OfficePersonnel, OfficeProfile

logger = logging.getLogger(__name__)


def check_revision(profile, expected):
    if expected != profile.revision:
        raise ValidationError('Someone changed the office profile while you were editing. Reload and review the latest draft before saving.')


def mark_draft(profile, request):
    profile.revision += 1
    profile.publication_status = 'draft'
    profile.updated_by = request.user
    profile.save()


def public_rows(personnel):
    """A hidden supervisor hides the entire branch instead of misrepresenting reports."""
    rows = {p.pk: p for p in personnel}
    visible = []
    for person in rows.values():
        chain, current = set(), person
        while current is not None:
            if current.pk in chain:
                raise ValidationError('Circular reporting relationship. Correct the hierarchy before publishing.')
            chain.add(current.pk)
            if not current.is_visible or current.deleted_at:
                break
            if current.reports_to_id is None:
                visible.append(person)
                break
            current = rows.get(current.reports_to_id)
    return visible


def snapshot(profile):
    personnel = list(OfficePersonnel.objects.filter(deleted_at__isnull=True))
    for person in personnel:
        person.clean()
    return {
        'office_name': profile.office_name,
        'office_description': profile.office_description,
        'logo_path': profile.logo_path.name,
        'revision': profile.revision,
        'personnel': [{
            'id': p.pk, 'full_name': p.full_name, 'designation': p.designation,
            'short_description': p.short_description, 'reports_to_id': p.reports_to_id,
            'display_order': p.display_order,
            'photo_path': p.profile_photo_path.name if p.photo_approved else '',
            'photo_position_x': p.photo_position_x, 'photo_position_y': p.photo_position_y,
        } for p in public_rows(personnel)],
    }


def referenced_paths(data):
    return {path for path in [data.get('logo_path', ''), *(p.get('photo_path', '') for p in data.get('personnel', []))] if path}


def cleanup_images(paths):
    """Delete generated, unreferenced files only after the caller's commit."""
    candidates = set(filter(None, paths))

    def cleanup():
        profile = OfficeProfile.objects.filter(pk=1).first()
        protected = referenced_paths(profile.published_data) if profile else set()
        if profile and profile.logo_path:
            protected.add(profile.logo_path.name)
        protected.update(OfficePersonnel.objects.exclude(profile_photo_path='').values_list('profile_photo_path', flat=True))
        storage = OfficePersonnel._meta.get_field('profile_photo_path').storage
        for path in candidates - protected:
            parts = PurePosixPath(path).parts
            if len(parts) == 3 and parts[0] == 'office-profile' and parts[1] in ('photos', 'logos') and '..' not in parts:
                try:
                    storage.delete(path)
                except OSError:
                    logger.warning('Could not remove an unused office profile image.', exc_info=True)
    transaction.on_commit(cleanup)


def publish(profile, request):
    """Caller holds the singleton row lock shared by every administrative edit."""
    if not request.user.is_director:
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied('Only the PQARM Director can publish.')
    old = referenced_paths(profile.published_data)
    profile.revision += 1
    profile.published_data = snapshot(profile)
    profile.publication_status = 'published'
    profile.published_by = request.user
    profile.published_at = timezone.now()
    profile.updated_by = request.user
    profile.save()
    log_action(request, 'office_profile_published', profile, f'Published revision {profile.revision}; {len(profile.published_data["personnel"])} visible personnel.')
    cleanup_images(old)


def asset_token(path):
    return hashlib.sha256(path.encode()).hexdigest()[:24]


def image_url(kind, pk, path, preview=False):
    if not path:
        return ''
    return reverse('officeprofile:draft_asset' if preview else 'officeprofile:public_asset', args=[kind, pk, asset_token(path)])


def presentation(data, preview=False):
    """Make a tree only from the already authorized, allowlisted snapshot."""
    profile = dict(data)
    profile['logo_url'] = image_url('logo', 1, profile.get('logo_path', ''), preview)
    nodes = {}
    for row in sorted(data.get('personnel', []), key=lambda p: (p['display_order'], p['id'])):
        node = dict(row)
        node['photo_url'] = image_url('personnel', node['id'], node.get('photo_path', ''), preview)
        node['children'] = []
        nodes[node['id']] = node
    roots = []
    for node in nodes.values():
        parent = nodes.get(node['reports_to_id'])
        if parent:
            parent['children'].append(node)
        else:
            roots.append(node)
    profile['tree'] = roots
    return profile


def image_content_type(path):
    return mimetypes.guess_type(path)[0] or 'application/octet-stream'
