# PQARM Smart Logo and Digital Office Profile

The public office profile is at `/pqarm`; the camera scanner is at `/pqarm/scan`. Open **Manage Office Profile** in the existing sidebar to edit office information or organizational structure. Existing document storage and document authorization routes are retained.

## What is implemented

- Database-backed office description, office name and approved logo, with a responsive organizational tree generated from self-referencing personnel records.
- Initial Director → Secretary → ISO / PAASCU hierarchy, using exactly the four supplied names, with Rachel's surname left unspecified. Default avatars appear until real photographs are uploaded, approved and published.
- Director and Secretary can create/edit personnel, choose supervisors, set order and visibility, search/filter, archive and restore. ISO and PAASCU have authenticated view access. Only the Director can approve photographs and publish the office profile.
- A draft working copy is separate from the last approved public snapshot. Secretary edits, removals, uploaded photographs and relationship changes do not change the public page until Director publication. Hiding a supervisor hides their branch; reassign reports if they should remain public. Supervisors with active direct reports cannot be archived.
- Actual image validation with Pillow, a 5 MB limit, unique storage names, square framing and positioning controls. Portraits are normalized and stripped of metadata; institutional logo uploads are retained byte for byte. Draft image routes require authentication. Public image routes serve only paths referenced by the current approved snapshot.
- CSRF protection, role checks, optimistic revision checks, serialized hierarchy edits, circular-reporting validation, a database self-reporting constraint, protected supervisor foreign keys and existing audit-log integration.
- MindAR 1.2.5 image recognition using a precompiled target extracted from the unchanged full original seal. Camera access is requested only after the visitor presses Start scanning. It stops after recognition, cancellation, errors, timeout or page departure. Recognition requires two consecutive geometric matches, redirects once, times out after 20 seconds, and offers Retry and a direct link.

The logo is an image target, not a conventional QR code. A visitor must open this web scanner to recognize it. The original uploaded `2.png` was copied unchanged to `frontend/static/images/pqarm-original.png`; its checksum is recorded with the target. Replacing the public branding logo does not silently change the original recognition target.

## Install or upgrade the existing Django application

From the backend directory:

```powershell
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe manage.py migrate
.\venv\Scripts\python.exe manage.py collectstatic --noinput
.\venv\Scripts\python.exe manage.py check
```

The existing Python environment already included Pillow when this feature was developed; it is now an explicit dependency. MindAR's verified browser distribution and MIT license are committed locally, so a CDN and Node process are not required at runtime. Bootstrap is reused from the existing local vendor assets. To restore MindAR vendor files, run:

```powershell
.\venv\Scripts\python.exe scripts\vendor_smart_logo.py
```

This downloader pins MindAR 1.2.5 and verifies its complete package SHA-256 before writing the selected runtime files. Do not regenerate the image target during routine deployment. The existing `pqarm-original.mind` target is ready to use.

### Migrations

- `officeprofile/0001_initial`: creates `office_profiles` and `office_personnel`, the reporting relationship and database constraints. The profile includes a revision number and approved JSON snapshot in addition to the requested draft fields.
- `officeprofile/0002_initial_office_profile`: seeds the exact supplied office description and four-person hierarchy as the initial published baseline, without photographs or fabricated personnel details.
- `auditlog/0004_alter_activitylog_action`: registers office-profile publication and personnel create/edit/archive/restore actions in the existing activity log.

Migration initialization publishes only the initial content explicitly supplied for this feature. Subsequent changes use Director approval. No existing users, credentials or private documents are imported into the public profile.

## Add a photograph for each person

1. Sign in as Director or Secretary, select **Manage Office Profile**, and select **Edit** beside the person's name.
2. Choose a real, approved JPG/JPEG, PNG or WebP photograph, no larger than 5 MB. A local preview appears before saving.
3. Use the horizontal and vertical photograph-position controls to frame the face consistently. Save the draft. Replacement photographs require renewed approval.
4. The Director checks **Photograph approved for public publication**, saves, previews the draft, then selects **Review and publish → Approve and publish**.

No photographs were provided with the original brief. Default avatars are intentional; stock or generated faces have not been substituted for the named people.

Replacing/removing an image schedules cleanup after the transaction commits. Files still used by an approved snapshot or any archived personnel record remain protected. For orphaned files left after an interrupted upload, use the conservative recovery command:

```powershell
.\venv\Scripts\python.exe manage.py cleanup_office_profile_images
.\venv\Scripts\python.exe manage.py cleanup_office_profile_images --delete
```

The first invocation is a dry run. Cleanup only examines generated office-image filenames older than 24 hours in the office-image directories. It never scans document storage, and it preserves current draft, archived and published references.

## Automated verification

From the backend directory:

```powershell
.\venv\Scripts\python.exe manage.py test --settings=records_system.test_settings --noinput
.\venv\Scripts\python.exe manage.py makemigrations --check --dry-run
```

The existing test configuration uses isolated SQLite and temporary test media, not the live PostgreSQL database. New backend tests cover CRUD, archive/restore, invalid reporting, draft/publication separation, role restrictions, CSRF, image spoofing and size checks, image approval, replacement/removal, public/draft asset isolation, stale submissions and conservative cleanup. The existing application regression suite also passes.

From the frontend directory, Node 18+ can run the scanner lifecycle tests without installing any packages:

```powershell
npm.cmd run test:smart-logo
```

These check permission denial, unsupported/insecure browsers, late permission grants after cancellation, single recognition/redirect, camera shutdown, target-loading failure, retry and the exact 20-second timeout.

### Browser image-recognition verification

With the local Django server running, open `/static/tools/test-pqarm-recognition.html` and select **Run image recognition checks**. This uses the real MindAR engine, not a mocked detector. It checks the original logo, 18-degree rotation, reduced brightness, an angled/sheared image and negative controls containing a different HNU seal and a blank frame. All six checks passed in the integrated Chromium browser during development.

The full scanner was also exercised in Chromium with an original-logo video stream substituted for a camera: recognition stopped the track and redirected to `/pqarm`. Permission denial and the archive confirmation dialog were checked in the browser. Public layouts were inspected at widths 320, 390, 768 and 1440 pixels with no page-level horizontal overflow.

Physical Android Chrome/iPhone Safari cameras, actual printed-logo sizes, oblique perspective, glare, poor lighting, focus and institutional network conditions still need device testing. Synthetic browser checks do not certify real-world detection accuracy.

### Regenerate the target only when intentionally changing its source

The maintenance tool `/static/tools/compile-pqarm-target.html` compiles the local original logo in the browser and offers a `.mind` download. Save the result in `frontend/static/targets/pqarm-original.mind`, update the target checksum manifest, and repeat the real-engine and physical-camera checks. Keep the original PNG unchanged.

## HTTPS and Vercel deployment

The local system continues to use its existing port 8081 and dedicated database. Production camera scanning requires a trusted HTTPS origin. On a conventional trusted TLS reverse proxy, configure Django's existing secure-cookie and HTTPS settings. `PQARM_TRUST_PROXY_SSL_HEADER=True` may be set only when that proxy overwrites `X-Forwarded-Proto` and direct access to the application is restricted.

The user requested Vercel hosting after the initial implementation. A Vercel deployment has not been claimed or published merely by creating these files. Deployment requires an authenticated Vercel connection and a decision about hosting the public pages alone or the whole IMIS.

Vercel supports Django and serves collected static assets from its CDN. Its function filesystem is not durable upload storage, and the workstation's localhost PostgreSQL database is not reachable from a hosted function. A dynamic deployment therefore needs a hosted PostgreSQL database and persistent image storage, or a public-facing service linked to the existing IMIS. Do not deploy a frozen copy of this page as a substitute for the approved database-backed workflow.

The default function request/response limit is 4.5 MB. That cannot transparently satisfy this feature's 5 MB photograph requirement. Direct uploads into private persistent storage, followed by server-side verification and Director publication, are the normal solution; do not reduce the advertised upload limit silently. Vercel documents a larger-body beta requiring performance memory, which must be checked against the chosen plan before use. Moving the full IMIS also needs its document storage, backups and recurring document-effectivity process addressed.

Sources checked on December 1, 2026:

- [Vercel Django deployment](https://vercel.com/docs/frameworks/full-stack/django)
- [Vercel function limits](https://vercel.com/docs/functions/limitations)
- [Larger request-body beta](https://vercel.com/changelog/vercel-functions-now-support-request-bodies-up-to-20mib)

## Files created and modified

The inventory below lists the feature's source changes, excluding test databases, compiled static output, virtual environments, existing unrelated edits and scratch verification files.
<!-- file-inventory -->

| File | Change |
| --- | --- |
| [backend/accounts/middleware.py](backend/accounts/middleware.py) | Modified |
| [backend/auditlog/migrations/0004_alter_activitylog_action.py](backend/auditlog/migrations/0004_alter_activitylog_action.py) | Created |
| [backend/auditlog/models.py](backend/auditlog/models.py) | Modified |
| [backend/officeprofile/__init__.py](backend/officeprofile/__init__.py) | Created |
| [backend/officeprofile/apps.py](backend/officeprofile/apps.py) | Created |
| [backend/officeprofile/forms.py](backend/officeprofile/forms.py) | Created |
| [backend/officeprofile/images.py](backend/officeprofile/images.py) | Created |
| [backend/officeprofile/management/__init__.py](backend/officeprofile/management/__init__.py) | Created |
| [backend/officeprofile/management/commands/__init__.py](backend/officeprofile/management/commands/__init__.py) | Created |
| [backend/officeprofile/management/commands/cleanup_office_profile_images.py](backend/officeprofile/management/commands/cleanup_office_profile_images.py) | Created |
| [backend/officeprofile/migrations/0001_initial.py](backend/officeprofile/migrations/0001_initial.py) | Created |
| [backend/officeprofile/migrations/0002_initial_office_profile.py](backend/officeprofile/migrations/0002_initial_office_profile.py) | Created |
| [backend/officeprofile/migrations/__init__.py](backend/officeprofile/migrations/__init__.py) | Created |
| [backend/officeprofile/models.py](backend/officeprofile/models.py) | Created |
| [backend/officeprofile/services.py](backend/officeprofile/services.py) | Created |
| [backend/officeprofile/tests.py](backend/officeprofile/tests.py) | Created |
| [backend/officeprofile/urls.py](backend/officeprofile/urls.py) | Created |
| [backend/officeprofile/views.py](backend/officeprofile/views.py) | Created |
| [backend/records_system/settings.py](backend/records_system/settings.py) | Modified |
| [backend/records_system/urls.py](backend/records_system/urls.py) | Modified |
| [backend/requirements.txt](backend/requirements.txt) | Modified |
| [backend/scripts/vendor_smart_logo.py](backend/scripts/vendor_smart_logo.py) | Created |
| [backend/workspace/navigation.py](backend/workspace/navigation.py) | Modified |
| [DEPLOYMENT.md](DEPLOYMENT.md) | Modified |
| [frontend/package.json](frontend/package.json) | Modified |
| [frontend/static/css/office-profile.css](frontend/static/css/office-profile.css) | Created |
| [frontend/static/images/person-avatar.svg](frontend/static/images/person-avatar.svg) | Created |
| [frontend/static/images/pqarm-original.png](frontend/static/images/pqarm-original.png) | Created |
| [frontend/static/js/office-logo-scanner.mjs](frontend/static/js/office-logo-scanner.mjs) | Created |
| [frontend/static/js/office-profile-admin.js](frontend/static/js/office-profile-admin.js) | Created |
| [frontend/static/targets/pqarm-original.json](frontend/static/targets/pqarm-original.json) | Created |
| [frontend/static/targets/pqarm-original.mind](frontend/static/targets/pqarm-original.mind) | Created |
| [frontend/static/tools/compile-pqarm-target.html](frontend/static/tools/compile-pqarm-target.html) | Created |
| [frontend/static/tools/test-pqarm-recognition.html](frontend/static/tools/test-pqarm-recognition.html) | Created |
| [frontend/static/vendor/mindar/controller-mGt1s8dJ.js](frontend/static/vendor/mindar/controller-mGt1s8dJ.js) | Created |
| [frontend/static/vendor/mindar/LICENSE](frontend/static/vendor/mindar/LICENSE) | Created |
| [frontend/static/vendor/mindar/mindar-image.prod.js](frontend/static/vendor/mindar/mindar-image.prod.js) | Created |
| [frontend/static/vendor/mindar/ui-fBadYuor.js](frontend/static/vendor/mindar/ui-fBadYuor.js) | Created |
| [frontend/templates/officeprofile/admin_header.html](frontend/templates/officeprofile/admin_header.html) | Created |
| [frontend/templates/officeprofile/edit.html](frontend/templates/officeprofile/edit.html) | Created |
| [frontend/templates/officeprofile/manage.html](frontend/templates/officeprofile/manage.html) | Created |
| [frontend/templates/officeprofile/public.html](frontend/templates/officeprofile/public.html) | Created |
| [frontend/templates/officeprofile/public_base.html](frontend/templates/officeprofile/public_base.html) | Created |
| [frontend/templates/officeprofile/scanner.html](frontend/templates/officeprofile/scanner.html) | Created |
| [frontend/templates/officeprofile/tree_node.html](frontend/templates/officeprofile/tree_node.html) | Created |
| [frontend/tests/office-logo-scanner.test.mjs](frontend/tests/office-logo-scanner.test.mjs) | Created |
| [README.md](README.md) | Modified |
| [SMART_LOGO.md](SMART_LOGO.md) | Created |
