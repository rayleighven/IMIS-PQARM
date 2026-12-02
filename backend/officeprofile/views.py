import hmac

from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.permissions import role_required
from auditlog.services import log_action
from .forms import OfficeInformationForm, PersonnelForm
from .images import portrait_file
from .models import OfficePersonnel, OfficeProfile
from .services import (asset_token, check_revision, cleanup_images, image_content_type,
                       image_url, mark_draft, presentation, publish, snapshot)

READ_ROLES = ['head', 'secretary', 'iso', 'paascu']
EDIT_ROLES = ['head', 'secretary']


def profile_record(lock=False):
    queryset = OfficeProfile.objects.select_for_update() if lock else OfficeProfile.objects.all()
    return get_object_or_404(queryset, pk=1)


def public_data():
    data = profile_record().published_data
    if not data:
        raise Http404('The office profile has not been published yet.')
    return data


@require_safe
@never_cache
def public_profile(request):
    return render(request, 'officeprofile/public.html', {'office': presentation(public_data())})


@require_safe
def scanner(request):
    return render(request, 'officeprofile/scanner.html')


def serve_image(path):
    storage = OfficePersonnel._meta.get_field('profile_photo_path').storage
    try:
        response = FileResponse(storage.open(path, 'rb'), content_type=image_content_type(path))
    except (FileNotFoundError, OSError):
        raise Http404('Image unavailable.')
    response['Cache-Control'] = 'private, no-store'
    response['X-Content-Type-Options'] = 'nosniff'
    response['Content-Disposition'] = 'inline'
    return response


@require_safe
def public_asset(request, kind, pk, token):
    data = public_data()
    path = ''
    if kind == 'logo' and pk == 1:
        path = data.get('logo_path', '')
    elif kind == 'personnel':
        path = next((row.get('photo_path', '') for row in data.get('personnel', []) if row['id'] == pk), '')
    if not path or not hmac.compare_digest(asset_token(path), token):
        raise Http404
    return serve_image(path)


@role_required(READ_ROLES)
@require_safe
@never_cache
def draft_asset(request, kind, pk, token):
    if kind == 'logo' and pk == 1:
        path = profile_record().logo_path.name
    elif kind == 'personnel':
        path = get_object_or_404(OfficePersonnel, pk=pk).profile_photo_path.name
    else:
        raise Http404
    if not path or not hmac.compare_digest(asset_token(path), token):
        raise Http404
    return serve_image(path)


def admin_context(request, profile):
    return {'profile': profile, 'can_edit': request.user.role in EDIT_ROLES, 'can_publish': request.user.is_director}


@role_required(READ_ROLES)
@require_safe
@never_cache
def manage(request):
    profile = profile_record()
    rows = OfficePersonnel.objects.select_related('reports_to')
    query = request.GET.get('q', '').strip()[:150]
    state = request.GET.get('state', 'active')
    designation = request.GET.get('designation', '').strip()[:180]
    visibility = request.GET.get('visibility', '')
    if state == 'archived':
        rows = rows.filter(deleted_at__isnull=False)
    elif state != 'all':
        state = 'active'
        rows = rows.filter(deleted_at__isnull=True)
    if query:
        rows = rows.filter(Q(full_name__icontains=query) | Q(designation__icontains=query))
    if designation:
        rows = rows.filter(designation=designation)
    if visibility in ('visible', 'hidden'):
        rows = rows.filter(is_visible=visibility == 'visible')
    page = Paginator(rows, 20).get_page(request.GET.get('page'))
    for row in page:
        row.photo_url = image_url('personnel', row.pk, row.profile_photo_path.name, preview=True)
    context = admin_context(request, profile)
    context.update(page_obj=page, paginator=page.paginator, is_paginated=page.has_other_pages(), q=query, state=state, designation=designation, visibility=visibility,
                   designations=OfficePersonnel.objects.order_by('designation').values_list('designation', flat=True).distinct())
    return render(request, 'officeprofile/manage.html', context)


@role_required(READ_ROLES)
@require_http_methods(['GET', 'POST'])
@never_cache
def information(request):
    if request.method == 'POST' and request.user.role not in EDIT_ROLES:
        raise PermissionDenied
    if request.method == 'POST' and request.POST.get('action') == 'publish' and not request.user.is_director:
        raise PermissionDenied
    with transaction.atomic():
        profile = profile_record(lock=request.method == 'POST')
        old_logo = profile.logo_path.name
        form = OfficeInformationForm(request.POST or None, request.FILES or None, instance=profile, revision=profile.revision)
        if request.method == 'POST' and form.is_valid():
            try:
                check_revision(profile, form.cleaned_data['expected_revision'])
                if request.POST.get('action') == 'publish':
                    # Validate the hierarchy before writing a replacement logo.
                    snapshot(profile)
                form.save(commit=False)
                mark_draft(profile, request)
                log_action(request, 'office_profile_updated', profile, 'Updated office information: ' + ', '.join(f for f in form.changed_data if f != 'expected_revision'))
                if request.POST.get('action') == 'publish':
                    publish(profile, request)
                cleanup_images([old_logo])
                messages.success(request, 'Office profile published.' if request.POST.get('action') == 'publish' else 'Draft saved for Director review. The public profile retains the last approved version.')
                return redirect('officeprofile:information')
            except ValidationError as exc:
                form.add_error(None, ValidationError(exc.messages))
                transaction.set_rollback(True)
        context = admin_context(request, profile)
        context.update(form=form, page_title='Office information', image_preview=image_url('logo', 1, old_logo, preview=True), image_kind='logo')
    return render(request, 'officeprofile/edit.html', context)


@role_required(EDIT_ROLES)
@require_http_methods(['GET', 'POST'])
@never_cache
def personnel_edit(request, pk=None):
    with transaction.atomic():
        profile = profile_record(lock=request.method == 'POST')
        person = get_object_or_404(OfficePersonnel, pk=pk, deleted_at__isnull=True) if pk else OfficePersonnel()
        old_photo = person.profile_photo_path.name
        form = PersonnelForm(request.POST or None, request.FILES or None, instance=person, revision=profile.revision, user=request.user)
        if request.method == 'POST' and form.is_valid():
            try:
                check_revision(profile, form.cleaned_data['expected_revision'])
                record = form.save(commit=False)
                if 'profile_photo_path' in request.FILES:
                    record.profile_photo_path = portrait_file(request.FILES['profile_photo_path'])
                    if not request.user.is_director:
                        record.photo_approved = False
                if form.cleaned_data.get('remove_photo'):
                    record.profile_photo_path = ''
                    record.photo_approved = False
                if not record.profile_photo_path:
                    record.photo_approved = False
                if not record.pk:
                    record.created_by = request.user
                record.updated_by = request.user
                record.full_clean()
                record.save()
                mark_draft(profile, request)
                log_action(request, 'office_personnel_edited' if pk else 'office_personnel_created', record,
                           'Saved draft personnel record; public publication requires Director approval.')
                cleanup_images([old_photo])
                messages.success(request, 'Personnel draft saved. Preview and publish after Director review.')
                return redirect('officeprofile:manage')
            except ValidationError as exc:
                # Relationship errors belong to the form; no draft is committed.
                if hasattr(exc, 'error_dict'):
                    for field, errors in exc.error_dict.items():
                        form.add_error(field if field in form.fields else None, errors)
                else:
                    form.add_error(None, exc)
                transaction.set_rollback(True)
        context = admin_context(request, profile)
        context.update(form=form, person=person, page_title='Edit personnel' if pk else 'Add personnel',
                       image_preview=image_url('personnel', pk, old_photo, preview=True) if pk else '', image_kind='portrait')
    return render(request, 'officeprofile/edit.html', context)


def expected_revision(request):
    try:
        return int(request.POST.get('expected_revision', ''))
    except (ValueError, TypeError):
        raise ValidationError('The draft version is missing. Reload the page and try again.')


@role_required(EDIT_ROLES)
@require_POST
def personnel_archive(request, pk, restore=False):
    with transaction.atomic():
        profile = profile_record(lock=True)
        person = get_object_or_404(OfficePersonnel, pk=pk)
        try:
            check_revision(profile, expected_revision(request))
            restoring = restore
            if restoring == (person.deleted_at is None):
                raise ValidationError('This personnel record has already changed. Reload the page and try again.')
            if not restoring and person.direct_reports.filter(deleted_at__isnull=True).exists():
                raise ValidationError('Reassign or archive this supervisor\'s active direct reports before archiving the supervisor.')
            if restoring:
                person.deleted_at = None
                person.clean()
            else:
                person.deleted_at = timezone.now()
            person.updated_by = request.user
            person.save(update_fields=['deleted_at', 'updated_by', 'updated_at'])
            mark_draft(profile, request)
            log_action(request, 'office_personnel_restored' if restoring else 'office_personnel_archived', person, 'Changed draft hierarchy; requires Director publication.')
            messages.success(request, 'Personnel restored to the draft.' if restoring else 'Personnel archived in the draft. Published content changes after Director approval.')
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
    return redirect('officeprofile:manage')


@role_required(['head'])
@require_POST
def publish_profile(request):
    with transaction.atomic():
        profile = profile_record(lock=True)
        try:
            check_revision(profile, expected_revision(request))
            publish(profile, request)
            messages.success(request, 'Approved office information and visible personnel are now published.')
        except ValidationError as exc:
            messages.error(request, ' '.join(exc.messages))
    return redirect('officeprofile:manage')


@role_required(READ_ROLES)
@require_safe
@never_cache
def preview(request):
    try:
        data = snapshot(profile_record())
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return redirect('officeprofile:manage')
    return render(request, 'officeprofile/public.html', {'office': presentation(data, preview=True), 'is_preview': True})
