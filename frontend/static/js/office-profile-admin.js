(() => {
  'use strict';
  const archiveModal = document.getElementById('archive-modal');
  archiveModal?.addEventListener('show.bs.modal', event => {
    const trigger = event.relatedTarget;
    document.getElementById('archive-form').action = trigger.dataset.archiveUrl;
    document.getElementById('archive-person-name').textContent = trigger.dataset.personName;
  });
  const preview = document.getElementById('image-preview');
  const input = document.querySelector('[data-image-input]');
  const error = document.getElementById('image-preview-error');
  input?.addEventListener('change', () => {
    const file = input.files[0];
    if (!file) return;
    if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type) || file.size > 5 * 1024 * 1024) {
      error.textContent = 'Select a JPG, PNG or WebP image no larger than 5 MB.';
      error.hidden = false;
      input.value = '';
      return;
    }
    error.hidden = true;
    // Data URLs work under the existing workspace image policy and remain local.
    const reader = new FileReader();
    reader.addEventListener('load', () => { preview.src = reader.result; });
    reader.readAsDataURL(file);
    const approval = document.getElementById('id_photo_approved');
    if (approval) approval.checked = false;
  });
  const position = () => {
    if (preview && document.getElementById('id_photo_position_x')) {
      preview.style.objectPosition = `${document.getElementById('id_photo_position_x').value}% ${document.getElementById('id_photo_position_y').value}%`;
    }
  };
  document.querySelectorAll('[data-photo-position]').forEach(field => field.addEventListener('input', position));
  position();
  document.getElementById('id_remove_photo')?.addEventListener('change', event => {
    if (event.target.checked) preview.src = preview.dataset.defaultAvatar;
  });
  document.querySelectorAll('[data-image-form]').forEach(form => form.addEventListener('submit', () => {
    form.setAttribute('aria-busy', 'true');
    // Keep the clicked button enabled until its action value is serialized.
    setTimeout(() => form.querySelectorAll('button[type="submit"]').forEach(button => { button.disabled = true; }), 0);
  }));
})();
