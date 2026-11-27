// Records Management System - Custom JavaScript
document.addEventListener('DOMContentLoaded', function () {
  // Initialize Bootstrap tooltips and popovers if any exist
  const tooltipTriggerList = [].slice.call(document.querySelectorAll('[data-bs-toggle="tooltip"]'));
  tooltipTriggerList.map(function (tooltipTriggerEl) {
    return new bootstrap.Tooltip(tooltipTriggerEl);
  });

  // Auto-dismiss alert notifications after 6 seconds
  const alerts = document.querySelectorAll('.alert-dismissible');
  alerts.forEach(function (alert) {
    setTimeout(function () {
      const bsAlert = bootstrap.Alert.getOrCreateInstance(alert);
      if (bsAlert) {
        bsAlert.close();
      }
    }, 6000);
  });

  // Keep the mobile navbar from trapping keyboard focus after navigation clicks
  const navCollapse = document.getElementById('navbarMain');
  if (navCollapse && window.bootstrap) {
    navCollapse.querySelectorAll('.nav-link:not(.dropdown-toggle), .dropdown-item').forEach(function (link) {
      link.addEventListener('click', function () {
        if (window.getComputedStyle(document.querySelector('.navbar-toggler')).display === 'none') {
          return;
        }
        const instance = bootstrap.Collapse.getInstance(navCollapse);
        if (instance) {
          instance.hide();
        }
      });
    });
  }

  // Uploaded Official Document Preview & Print Modal Handler
  const modalEl = document.getElementById('uploadedFilePreviewModal');
  let currentFileUrl = '';
  let currentPreviewUrl = '';
  let currentFileIsImage = false;
  let currentFileIsPdf = false;
  let currentFileIsDocx = false;

  function fileExtension(fileName) {
    const match = /\.([a-z0-9]+)$/i.exec(fileName || '');
    return match ? match[1].toLowerCase() : '';
  }

  function updateModalPreview(fileName, contentUrl, isPdf, isImage, downloadUrl, previewUrl) {
    currentFileUrl = contentUrl;
    currentPreviewUrl = previewUrl || contentUrl;
    currentFileIsImage = isImage === true || isImage === 'true';
    currentFileIsPdf = isPdf === true || isPdf === 'true';
    currentFileIsDocx = fileExtension(fileName) === 'docx';

    const label = document.getElementById('uploadedFilePreviewModalLabel');
    if (label) label.textContent = fileName || 'Official Document';

    const sub = document.getElementById('uploadedFilePreviewSub');
    if (sub) {
      let kind = 'Attached File';
      if (currentFileIsImage) kind = 'Image Scan';
      else if (currentFileIsPdf) kind = 'PDF Document';
      else if (currentFileIsDocx) kind = 'Word Document';
      sub.textContent = 'Official Uploaded Document · ' + kind;
    }

    const downloadBtn = document.getElementById('btnModalDownloadFile');
    if (downloadBtn) downloadBtn.href = downloadUrl || '#';

    const downloadFallback = document.getElementById('btnModalDownloadFallback');
    if (downloadFallback) downloadFallback.href = downloadUrl || '#';

    const fullPageBtn = document.getElementById('btnModalFullPage');
    if (fullPageBtn) fullPageBtn.href = currentPreviewUrl || '#';

    const embed = document.getElementById('modalFileEmbed');
    const imgContainer = document.getElementById('modalImageContainer');
    const img = document.getElementById('modalFileImg');
    const docxContainer = document.getElementById('modalDocxContainer');
    const docxFrame = document.getElementById('modalDocxFrame');
    const fallback = document.getElementById('modalPreviewFallback');
    const openNewTabBtn = document.getElementById('btnModalOpenNewTab');

    // Reset all preview areas
    if (embed) { embed.classList.add('d-none'); embed.removeAttribute('src'); }
    if (imgContainer) { imgContainer.classList.add('d-none'); }
    if (img) { img.src = ''; }
    if (docxContainer) { docxContainer.classList.add('d-none'); }
    if (docxFrame) { docxFrame.src = 'about:blank'; }
    if (fallback) { fallback.classList.add('d-none'); }
    if (openNewTabBtn) { openNewTabBtn.href = contentUrl || '#'; }

    if (currentFileIsImage) {
      if (img && imgContainer) {
        img.src = contentUrl;
        imgContainer.classList.remove('d-none');
      }
    } else if (currentFileIsPdf) {
      // Use <embed> for PDFs: more reliable inline rendering than <iframe>
      if (embed) {
        embed.src = contentUrl;
        embed.classList.remove('d-none');
      }
    } else if (currentFileIsDocx) {
      // Word documents are converted to HTML server-side, then loaded in a
      // same-origin iframe so they keep their own printable document layout.
      if (docxFrame && docxContainer) {
        const url = currentPreviewUrl || contentUrl;
        docxFrame.src = url + (url.indexOf('?') === -1 ? '?' : '&') + 'embed=1';
        docxContainer.classList.remove('d-none');
      }
    } else {
      // Non-PDF, non-image, non-Word files: cannot preview inline reliably
      if (fallback) { fallback.classList.remove('d-none'); }
    }
  }

  // Global helper available for onclick handlers or event delegation
  window.openUploadedFilePreview = function (fileName, contentUrl, isPdf, isImage, downloadUrl, previewUrl) {
    updateModalPreview(fileName, contentUrl, isPdf, isImage, downloadUrl, previewUrl);
    if (modalEl && window.bootstrap && bootstrap.Modal) {
      const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
      modal.show();
    }
  };

  // Click handler for data-file-preview-trigger elements
  document.addEventListener('click', function (e) {
    const trigger = e.target.closest('[data-file-preview-trigger]');
    if (!trigger) return;

    const fileName = trigger.getAttribute('data-file-name') || '';
    const contentUrl = trigger.getAttribute('data-content-url') || '';
    const isPdf = trigger.getAttribute('data-is-pdf') === 'true';
    const isImage = trigger.getAttribute('data-is-image') === 'true';
    const downloadUrl = trigger.getAttribute('data-download-url') || '';
    const previewUrl = trigger.getAttribute('data-preview-url') || '';

    updateModalPreview(fileName, contentUrl, isPdf, isImage, downloadUrl, previewUrl);

    if (modalEl && window.bootstrap && bootstrap.Modal) {
      const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
      modal.show();
    }
  });

  function printDocxFrame() {
    const frame = document.getElementById('modalDocxFrame');
    if (!frame) return false;
    const doPrint = function () {
      try {
        frame.contentWindow.focus();
        frame.contentWindow.print();
      } catch (e) { /* ignore */ }
    };
    try {
      const isBlank = !frame.contentWindow || frame.contentWindow.location.href === 'about:blank';
      if (isBlank || !frame.contentDocument || frame.contentDocument.readyState !== 'complete') {
        frame.addEventListener('load', doPrint, { once: true });
      } else {
        doPrint();
      }
      return true;
    } catch (e) {
      return false;
    }
  }

  // Modal Print Button Click Handler
  window.printModalUploadedFile = function () {
    if (currentFileIsDocx) {
      // The iframe contains the rendered Word document; printing it prints
      // the document contents (with the preview chrome hidden by print CSS).
      if (printDocxFrame()) return;
      if (currentPreviewUrl) {
        const printUrl = currentPreviewUrl + (currentPreviewUrl.indexOf('?') === -1 ? '?' : '&') + 'print=1';
        const win = window.open(printUrl, '_blank');
        if (win) win.focus();
        return;
      }
    }
    if (currentFileIsImage) {
      const img = document.getElementById('modalFileImg');
      if (img && img.src) {
        const win = window.open('', '_blank');
        if (win) {
          win.document.write('<!DOCTYPE html><html><head><title>Print Document</title><style>@page{size:auto;margin:1cm;}body{margin:0;display:flex;justify-content:center;align-items:center;background:#fff;}img{max-width:100%;height:auto;}</style></head><body><img src="' + img.src + '" onload="window.print();" /></body></html>');
          win.document.close();
          return;
        }
      }
    }
    // Print PDFs and other files by opening them in a new tab.
    // The browser's native viewer/print dialog handles this far more
    // reliably than printing from an inline <iframe> or <embed>.
    if (currentFileUrl) {
      const win = window.open(currentFileUrl, '_blank');
      if (win) {
        win.focus();
        win.onload = function () {
          try { win.print(); } catch (e) { /* ignore */ }
        };
        // Fallback timeout in case onload does not fire (e.g. PDF viewer)
        setTimeout(function () {
          try { win.print(); } catch (e) { /* ignore */ }
        }, 1500);
      }
    }
  };

  if (modalEl) {
    // Re-apply the PDF source once the modal is visible. Some browsers refuse
    // to initialise the embedded PDF viewer while the modal is still hidden.
    modalEl.addEventListener('shown.bs.modal', function () {
      if (currentFileIsPdf) {
        const embed = document.getElementById('modalFileEmbed');
        if (embed && currentFileUrl) embed.src = currentFileUrl;
      }
    });
    // Release viewers/iframes when the modal closes.
    modalEl.addEventListener('hidden.bs.modal', function () {
      const embed = document.getElementById('modalFileEmbed');
      if (embed) embed.removeAttribute('src');
      const docxFrame = document.getElementById('modalDocxFrame');
      if (docxFrame) docxFrame.src = 'about:blank';
    });
  }

  const printBtn = document.getElementById('btnModalPrintFile');
  if (printBtn) {
    printBtn.addEventListener('click', window.printModalUploadedFile);
  }
});
