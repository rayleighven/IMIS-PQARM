from django.urls import reverse


def sidebar_context(request):
    user = request.user
    if not user.is_authenticated or user.must_change_password:
        return {'sidebar_sections': []}
    sections = []

    def section(label, items):
        links = []
        for title, route, icon in items:
            url = reverse(route)
            active = request.path == url if url == '/' else request.path.startswith(url)
            links.append({'label': title, 'url': url, 'icon': icon, 'active': active})
        sections.append({'label': label, 'links': links})

    section('WORKSPACE', [('Overview', 'home', 'grid'), ('My work', 'workspace:my_work', 'check'),
                          ('Notifications', 'workspace:notifications', 'bell')])
    documents = [('Repository', 'documents:document_list', 'folder'), ('Document masterlist', 'documents:masterlist', 'list')]
    if not user.is_paascu:
        documents.append(('Change requests', 'documents:request_list', 'repeat'))
    section('DOCUMENT CONTROL', documents)
    if not user.is_paascu:
        section('OPERATIONS', [('Activities & projects', 'activities:list', 'calendar'),
                               ('Corrective actions', 'internalaudit:actions', 'check')])
    if user.is_director or user.is_iso:
        section('ISO ASSURANCE', [('Internal audits', 'internalaudit:audits', 'shield'), ('Audit findings', 'internalaudit:findings', 'flag')])
    support = [('Reports & exports', 'workspace:reports', 'chart'), ('Announcements', 'announcements:announcement_list', 'bell'),
               ('Personal reminders', 'reminders:reminder_list', 'calendar')]
    if user.is_director or user.is_secretary:
        support.append(('Office directory', 'offices:list', 'building'))
    section('RESOURCES', support)
    section('OFFICE PROFILE', [('Manage Office Profile', 'officeprofile:manage', 'building')])
    if user.is_director:
        section('ADMINISTRATION', [('User management', 'accounts:user_list', 'users'),
                                    ('System activity log', 'auditlog:activity_log_list', 'history'),
                                    ('Privacy & retention', 'compliance:request_list', 'shield'),
                                    ('Database backups', 'backups:backup_list', 'database')])
    # Prefer the longest matching link (repository prefix must not mask masterlist).
    active = [link for group in sections for link in group['links'] if link['active']]
    if active:
        longest = max(active, key=lambda link: len(link['url']))
        for link in active:
            link['active'] = link is longest
    return {'sidebar_sections': sections, 'workspace_role': user.get_role_display()}
