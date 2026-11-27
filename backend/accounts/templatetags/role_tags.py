from django import template

register = template.Library()


@register.filter(name='has_role')
def has_role(user, roles_string):
    """
    Template filter to verify if the user possesses one of the comma-delimited roles.

    Usage:
        {% load role_tags %}
        {% if user|has_role:'head' %}
            ...
        {% elif user|has_role:'head,secretary' %}
            ...
        {% endif %}
    """
    if not user or not getattr(user, 'is_authenticated', False):
        return False

    roles = [r.strip() for r in roles_string.split(',') if r.strip()]
    return getattr(user, 'role', None) in roles
