from django.conf import settings
from django.db import connection, models, transaction
from django.utils import timezone
from pathlib import PurePath
from uuid import uuid4


def attachment_upload_to(instance, filename):
    """Keep private uploads grouped by month with an unguessable storage name."""
    return f"documents/{timezone.now():%Y/%m}/{uuid4().hex}{PurePath(filename).suffix.lower()}"


class DocumentQuerySet(models.QuerySet):
    """Custom queryset providing role-based visibility and soft-deletion filters."""

    def visible_for_user(self, user):
        """
        Approved documents are visible to every signed-in role. A non-Head
        author can also see their own submission while it awaits approval.
        """
        if not user or not user.is_authenticated:
            return self.none()
        if getattr(user, 'is_head', False):
            return self
        scope = models.Q(access_scope='office')
        if user.is_secretary:
            scope |= models.Q(access_scope='registry')
        if user.is_iso:
            scope |= models.Q(access_scope='iso')
        if user.is_paascu:
            scope |= models.Q(access_scope='paascu')
        return self.filter(models.Q(created_by=user) | models.Q(assigned_to=user) | models.Q(authorized_personnel=user) | (models.Q(is_approved=True) & scope)).distinct()

    def active(self):
        """Returns non-deleted documents only."""
        return self.filter(is_deleted=False)

    def deleted(self):
        """Returns soft-deleted documents only."""
        return self.filter(is_deleted=True)


class Document(models.Model):
    """
    Official office document record model with sequential reference numbering
    and soft-deletion capability. Legacy direction fields remain for old records.
    """

    # Document Types
    TYPE_LETTER = 'letter'
    TYPE_MEMO = 'memo'
    TYPE_OFFICE_ORDER = 'office_order'
    TYPE_RESOLUTION = 'resolution'
    TYPE_REQUEST = 'request'
    TYPE_REPORT = 'report'
    TYPE_NOTICE = 'notice'
    TYPE_OTHER = 'other'

    DOC_TYPE_CHOICES = [
        (TYPE_LETTER, 'Letter'),
        (TYPE_MEMO, 'Memorandum'),
        (TYPE_OFFICE_ORDER, 'Office Order'),
        (TYPE_RESOLUTION, 'Resolution'),
        (TYPE_REPORT, 'Report'),
        (TYPE_NOTICE, 'Notice'),
        (TYPE_REQUEST, 'Request'),
        (TYPE_OTHER, 'Others'),
    ]

    # Directions
    DIR_INCOMING = 'incoming'
    DIR_OUTGOING = 'outgoing'

    DIRECTION_CHOICES = [
        (DIR_INCOMING, 'Incoming'),
        (DIR_OUTGOING, 'Outgoing'),
    ]

    # Statuses
    STATUS_PENDING = 'Pending'
    STATUS_PROCESSING = 'Processing'
    STATUS_COMPLETED = 'Completed'
    STATUS_ARCHIVED = 'Archived'

    # Compatibility aliases for code and integrations using the previous labels.
    STATUS_RECEIVED = STATUS_PENDING
    STATUS_IN_PROGRESS = STATUS_PROCESSING
    STATUS_FORWARDED = STATUS_PROCESSING

    STATUS_CHOICES = [
        (STATUS_PENDING, 'Pending'),
        (STATUS_PROCESSING, 'Processing'),
        (STATUS_COMPLETED, 'Completed'),
        (STATUS_ARCHIVED, 'Archived'),
    ]

    reference_number = models.CharField(
        max_length=50,
        unique=True,
        editable=False,
        db_index=True,
        help_text="Unique official reference number formatted as DOC-YYYY-0001"
    )
    title = models.CharField(
        max_length=255,
        help_text="Concise title or subject matter of the document"
    )
    doc_type = models.CharField(
        max_length=20,
        choices=DOC_TYPE_CHOICES,
        default=TYPE_LETTER,
        verbose_name="Document Type"
    )
    direction = models.CharField(
        max_length=20,
        choices=DIRECTION_CHOICES,
        blank=True,
        default='',
        help_text="Incoming from external entity or outgoing from office"
    )
    party = models.CharField(
        max_length=255,
        blank=True,
        help_text="Originating sender (if Incoming) or intended recipient (if Outgoing)"
    )
    date_received_sent = models.DateField(
        verbose_name="Date Registered",
        help_text="Date this document was registered (YYYY-MM-DD)"
    )
    due_date = models.DateField(
        null=True,
        blank=True,
        verbose_name="Due Date",
        help_text="Action deadline date (optional)"
    )
    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default=STATUS_PENDING
    )
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='assigned_documents',
        verbose_name="Assigned Personnel",
        help_text="Office staff member assigned to take action"
    )
    remarks = models.TextField(
        blank=True,
        help_text="Supplementary internal office notes or instructions"
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='created_documents',
        editable=False
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    # Existing records remain approved; new non-Head submissions wait for review.
    is_approved = models.BooleanField(default=True, db_index=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='approved_documents',
        editable=False,
    )
    approved_at = models.DateTimeField(null=True, blank=True, editable=False)

    # Soft delete fields
    archived_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Timestamp when the document status was set to Archived."
    )
    is_deleted = models.BooleanField(
        default=False,
        db_index=True,
        help_text="Flag indicating whether document was soft-deleted"
    )
    deleted_at = models.DateTimeField(
        null=True,
        blank=True,
        editable=False
    )
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='deleted_documents',
        editable=False
    )

    objects = DocumentQuerySet.as_manager()

    controlled_code = models.CharField(max_length=60, unique=True, null=True, blank=True, verbose_name='Controlled document code')
    office = models.ForeignKey('offices.Office', on_delete=models.PROTECT, null=True, blank=True, related_name='documents')
    access_scope = models.CharField(max_length=20, choices=[('registry', 'Director, Secretary and assigned personnel'), ('office', 'All PQARM personnel'), ('iso', 'Director and ISO'), ('paascu', 'Director and PAASCU'), ('restricted', 'Director and assigned personnel')], default='registry')
    current_version = models.ForeignKey('DocumentVersion', on_delete=models.PROTECT, null=True, blank=True, related_name='+')
    authorized_personnel = models.ManyToManyField(settings.AUTH_USER_MODEL, blank=True, related_name='authorized_documents')

    class Meta:
        ordering = ['-date_received_sent', '-id']
        verbose_name = "Document"
        verbose_name_plural = "Documents"

    def __str__(self):
        return f"{self.reference_number}: {self.title}"

    @property
    def is_overdue(self):
        """
        True when due_date has passed, and status is not Completed or Archived,
        regardless of whether the record is active or soft-deleted.
        """
        if not self.due_date:
            return False
        if self.status in [self.STATUS_COMPLETED, self.STATUS_ARCHIVED]:
            return False
        return self.due_date < timezone.localdate()

    def soft_delete(self, user):
        """Soft-deletes the document record."""
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.deleted_by = user
        self.save(update_fields=['is_deleted', 'deleted_at', 'deleted_by', 'updated_at'])

    def restore(self):
        """Restores a soft-deleted document back to active status."""
        self.is_deleted = False
        self.deleted_at = None
        self.deleted_by = None
        self.save(update_fields=['is_deleted', 'deleted_at', 'deleted_by', 'updated_at'])

    @classmethod
    @transaction.atomic
    def generate_reference_number(cls, target_year=None):
        """
        Generates the next sequential reference number (DOC-YYYY-0001) for the target year.
        Uses row-level locking via select_for_update() inside transaction.atomic() to ensure
        numbers never duplicate under concurrency.
        """
        if target_year is None:
            target_year = timezone.localdate().year

        prefix = f"DOC-{target_year}-"

        # A row lock cannot protect an empty year (two first inserts could race).
        # PostgreSQL transaction advisory locks serialize number generation per year.
        if connection.vendor == 'postgresql':
            with connection.cursor() as cursor:
                cursor.execute(
                    'SELECT pg_advisory_xact_lock(hashtext(%s))',
                    [f'document-reference-{target_year}'],
                )

        # Keep the latest row locked as an additional guard while reading its sequence.
        last_doc = (
            cls.objects.select_for_update()
            .filter(reference_number__startswith=prefix)
            .order_by('-reference_number')
            .first()
        )

        if last_doc:
            try:
                last_seq = int(last_doc.reference_number.split('-')[-1])
                seq = last_seq + 1
            except (ValueError, IndexError):
                seq = 1
        else:
            seq = 1

        return f"{prefix}{seq:04d}"


class DocumentHistory(models.Model):
    ACTION_CREATED = 'created'
    ACTION_STATUS_CHANGED = 'status changed'
    ACTION_ASSIGNED = 'assigned'
    ACTION_ATTACHMENT_ADDED = 'attachment added'
    ACTION_CHOICES = [(v, v.replace('_', ' ').title()) for v in (
        ACTION_CREATED, ACTION_STATUS_CHANGED, ACTION_ASSIGNED, ACTION_ATTACHMENT_ADDED,
    )]

    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='history')
    action = models.CharField(max_length=30, choices=ACTION_CHOICES)
    old_value = models.TextField(blank=True)
    new_value = models.TextField(blank=True)
    note = models.TextField(blank=True)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='document_history')
    changed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-changed_at', '-pk']


class AttachmentQuerySet(models.QuerySet):
    def visible_for_user(self, user):
        qs = self.filter(document__in=Document.objects.visible_for_user(user).active())
        if user.is_director:
            return qs
        return qs.filter(models.Q(versions__isnull=True) | models.Q(versions__status__in=['approved', 'effective', 'superseded']) | models.Q(versions__created_by=user)).distinct()


class DocumentAttachment(models.Model):
    document = models.ForeignKey(Document, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to=attachment_upload_to)
    original_name = models.CharField(max_length=255)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='document_attachments')
    uploaded_at = models.DateTimeField(auto_now_add=True)
    objects = AttachmentQuerySet.as_manager()

    class Meta:
        ordering = ['-uploaded_at', '-pk']

    @property
    def is_image(self):
        ext = PurePath(self.original_name).suffix.lower()
        return ext in ['.png', '.jpg', '.jpeg', '.gif', '.webp']

    @property
    def is_pdf(self):
        ext = PurePath(self.original_name).suffix.lower()
        return ext == '.pdf'

    @property
    def is_docx(self):
        ext = PurePath(self.original_name).suffix.lower()
        return ext == '.docx'

    @property
    def is_txt(self):
        ext = PurePath(self.original_name).suffix.lower()
        return ext == '.txt'

    @property
    def is_csv(self):
        ext = PurePath(self.original_name).suffix.lower()
        return ext == '.csv'

    @property
    def is_doc(self):
        ext = PurePath(self.original_name).suffix.lower()
        return ext == '.doc'

    @property
    def is_previewable(self):
        return self.is_image or self.is_pdf or self.is_docx or self.is_txt or self.is_csv


class DocumentVersion(models.Model):
    STATUS = [('draft', 'Draft'), ('review', 'For review'), ('approved', 'Approved, awaiting effectivity'), ('effective', 'Effective'), ('superseded', 'Superseded'), ('archived', 'Archived')]
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name='versions')
    revision = models.CharField(max_length=30, help_text='Use the office-approved revision label, for example 00 or Rev 01.')
    attachment = models.ForeignKey(DocumentAttachment, on_delete=models.PROTECT, related_name='versions')
    change_summary = models.TextField()
    status = models.CharField(max_length=20, choices=STATUS, default='draft', db_index=True)
    approved_on = models.DateField(null=True, blank=True)
    effective_on = models.DateField(null=True, blank=True, db_index=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='approved_versions')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='document_versions')
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
        constraints = [models.UniqueConstraint(fields=['document', 'revision'], name='unique_document_revision')]

    def __str__(self):
        return f'{self.document.controlled_code or self.document.reference_number} · Revision {self.revision}'


class DocumentReview(models.Model):
    version = models.ForeignKey(DocumentVersion, on_delete=models.PROTECT, related_name='reviews')
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    decision = models.CharField(max_length=20, choices=[('review', 'Submitted for review'), ('approve', 'Approved'), ('return', 'Returned to draft')])
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'pk']


class ChangeRequestQuerySet(models.QuerySet):
    def visible_to(self, user):
        if not user.is_authenticated:
            return self.none()
        if user.is_director:
            return self
        if user.is_secretary:
            return self.filter(models.Q(document__isnull=True) | models.Q(document__in=Document.objects.visible_for_user(user).active()))
        return self.filter(models.Q(created_by=user) | models.Q(controller=user)).filter(
            models.Q(document__isnull=True) | models.Q(document__in=Document.objects.visible_for_user(user).active()))


class ChangeRequest(models.Model):
    STATUS = [('received', 'Received'), ('assigned', 'Assigned'), ('in_progress', 'In progress'), ('review', 'For review'), ('completed', 'Completed'), ('returned', 'Returned'), ('cancelled', 'Cancelled')]
    title = models.CharField(max_length=220)
    description = models.TextField()
    document = models.ForeignKey(Document, on_delete=models.PROTECT, null=True, blank=True, related_name='change_requests')
    office = models.ForeignKey('offices.Office', on_delete=models.PROTECT, related_name='change_requests')
    received_on = models.DateField(default=timezone.localdate)
    due_date = models.DateField(null=True, blank=True)
    controller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='controlled_requests')
    status = models.CharField(max_length=20, choices=STATUS, default='received', db_index=True)
    resulting_version = models.ForeignKey(DocumentVersion, on_delete=models.PROTECT, null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='created_change_requests')
    created_at = models.DateTimeField(auto_now_add=True)
    objects = ChangeRequestQuerySet.as_manager()

    class Meta:
        ordering = ['-received_on', '-pk']

    def __str__(self):
        return f'DCR-{self.pk or "NEW":>04}: {self.title}'

    @property
    def is_overdue(self):
        return self.due_date is not None and self.due_date < timezone.localdate() and self.status not in ('completed', 'cancelled')


class ChangeRequestUpdate(models.Model):
    request = models.ForeignKey(ChangeRequest, on_delete=models.PROTECT, related_name='updates')
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    old_status = models.CharField(max_length=20, blank=True)
    new_status = models.CharField(max_length=20)
    note = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-pk']
