from django.db import models


class Office(models.Model):
    code = models.CharField(max_length=30, unique=True)
    name = models.CharField(max_length=180, unique=True)
    contact_person = models.CharField(max_length=120, blank=True)
    email = models.EmailField(blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.code} · {self.name}'
