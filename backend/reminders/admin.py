from django.contrib import admin

from .models import Reminder


@admin.register(Reminder)
class ReminderAdmin(admin.ModelAdmin):
    list_display = ['message', 'user', 'document', 'remind_on', 'is_done', 'created_at']
    list_filter = ['is_done', 'remind_on']
    search_fields = ['message', 'user__username']
    readonly_fields = ['user', 'created_at']
