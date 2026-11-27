(() => {
  'use strict';

  const password = document.getElementById('id_password');
  const visibilityToggle = document.querySelector('[data-password-toggle]');
  const capsLockNote = document.getElementById('caps-lock-note');

  const hidePassword = () => {
    if (!password || !visibilityToggle) return;
    password.type = 'password';
    visibilityToggle.setAttribute('aria-pressed', 'false');
    visibilityToggle.setAttribute('aria-label', 'Show password');
  };

  if (password && visibilityToggle) {
    visibilityToggle.hidden = false;
    visibilityToggle.addEventListener('click', () => {
      const show = password.type === 'password';
      password.type = show ? 'text' : 'password';
      visibilityToggle.setAttribute('aria-pressed', String(show));
      visibilityToggle.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
    });

    const updateCapsLock = (event) => {
      if (capsLockNote && event.getModifierState) capsLockNote.hidden = !event.getModifierState('CapsLock');
    };
    password.addEventListener('keydown', updateCapsLock);
    password.addEventListener('keyup', updateCapsLock);
    password.addEventListener('blur', () => { if (capsLockNote) capsLockNote.hidden = true; });
    // Returning to this tab always masks any password that was revealed.
    document.addEventListener('visibilitychange', () => { if (document.hidden) hidePassword(); });
  }

  const loginForm = document.querySelector('[data-login-form]');
  const submit = loginForm?.querySelector('button[type="submit"]');
  const submitLabel = loginForm?.querySelector('[data-submit-label]');
  if (loginForm && submit && submitLabel) {
    loginForm.addEventListener('submit', () => {
      hidePassword();
      submit.disabled = true;
      submit.setAttribute('aria-busy', 'true');
      submitLabel.textContent = 'Signing in…';
    });
    window.addEventListener('pageshow', () => {
      hidePassword();
      submit.disabled = false;
      submit.removeAttribute('aria-busy');
      submitLabel.textContent = 'Sign In';
    });
  }
})();
