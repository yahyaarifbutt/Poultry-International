// flask_login_system/static/js/scripts.js

document.addEventListener('DOMContentLoaded', () => {
    const registerForm = document.getElementById('registerForm');
    if (registerForm) {
        registerForm.addEventListener('submit', (e) => {
            const password = document.getElementById('password').value;
            const confirmPassword = document.getElementById('confirm_password').value;
            const role = document.getElementById('role').value;

            if (password !== confirmPassword) {
                e.preventDefault();
                alert('Passwords do not match.');
            }

            if (!role) {
                e.preventDefault();
                alert('Please select a role.');
            }
        });
    }

    const loginForm = document.getElementById('loginForm');
    if (loginForm) {
        loginForm.addEventListener('submit', (e) => {
            const usernameOrEmail = document.getElementById('username_or_email').value.trim();
            const password = document.getElementById('password').value;

            if (!usernameOrEmail || !password) {
                e.preventDefault();
                alert('Please fill out all fields.');
            }
        });
    }
    const settingsButton = document.getElementById('settingsButton');
    const settingsModal = document.getElementById('settingsSection');
    const closeSettings = document.getElementById('closeSettings');

    // Open modal
    settingsButton.addEventListener('click', () => {
        settingsModal.classList.add('show');
        document.body.style.overflow = 'hidden';
    });

    // Close modal
    closeSettings.addEventListener('click', () => {
        settingsModal.classList.remove('show');
        document.body.style.overflow = '';
    });

    // Close modal if user clicks outside of it
    document.addEventListener('click', (event) => {
        if (!settingsModal.contains(event.target) && event.target !== settingsButton) {
            settingsModal.classList.remove('show');
            document.body.style.overflow = '';
        }
    });

    // Close modal on Escape key press
    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape') {
            settingsModal.classList.remove('show');
            document.body.style.overflow = '';
        }
    });
});
// static/js/scripts.js

document.addEventListener('DOMContentLoaded', function() {
    const alerts = document.querySelectorAll('.alert');
    alerts.forEach(function(alert) {
        setTimeout(function() {
            alert.style.opacity = '0';
            // Remove the element after the transition (0.5s)
            setTimeout(function() {
                alert.remove();
            }, 500);
        }, 1000); // 1 second delay before starting fade out
    });
});




document.addEventListener('DOMContentLoaded', () => {
    // === Existing code for forms, settings, alerts etc ===

    // ===== Date Input Handling =====
    // Apply to all date-related text inputs
    const dateInputs = document.querySelectorAll('.date-input');

    function formatDDMMYY(input) {
        // only digits & exactly 6 characters
        if (!/^\d{6}$/.test(input)) return input;
        const dd = input.substring(0, 2);
        const mm = input.substring(2, 4);
        const yy = input.substring(4, 6);
        return `${dd}/${mm}/20${yy}`;
    }

    dateInputs.forEach(el => {
        // Select all text on focus
        el.addEventListener('focus', function () {
            this.select();
        });

        // Format on blur (Tab)
        el.addEventListener('blur', function () {
            const formatted = formatDDMMYY(this.value.trim());
            if (formatted !== this.value) this.value = formatted;
        });

        // Format on Enter key
        el.addEventListener('keydown', function (e) {
            if (e.key === 'Enter') {
                e.preventDefault(); // prevent premature form submission
                const formatted = formatDDMMYY(this.value.trim());
                if (formatted !== this.value) this.value = formatted;

                // Move focus to next input
                const formElements = Array.from(this.form.elements).filter(f => f.type !== 'hidden');
                const index = formElements.indexOf(this);
                if (index > -1 && index < formElements.length - 1) {
                    formElements[index + 1].focus();
                }
            }
        });
    });
});


function formatDDMMYY(input) {
    if (!/^\d{6}$/.test(input)) return input;
    const dd = input.substring(0, 2);
    const mm = input.substring(2, 4);
    const yy = input.substring(4, 6);
    return `${dd}/${mm}/20${yy}`;
}

function initDateInputs(selector = ".date-input") {
    document.querySelectorAll(selector).forEach(el => {

        // Skip readonly fields (view mode)
        if (el.hasAttribute('readonly')) return;

        flatpickr(el, {
            dateFormat: "d/m/Y",
            allowInput: true
        });

        el.addEventListener('focus', () => el.select());

        el.addEventListener('blur', () => {
            el.value = formatDDMMYY(el.value.trim());
        });

        el.addEventListener('keydown', e => {
            if (e.key === 'Enter') {
                e.preventDefault();
                el.value = formatDDMMYY(el.value.trim());
            }
        });
    });
}




document.addEventListener("DOMContentLoaded", function () {

    function convertToDisplayFormat(input) {

        let raw = input.value.trim();
        if (!raw) return;

        let numbers = raw.replace(/\D/g, '');

        let day, month, year;

        if (numbers.length === 6) {

            day = numbers.substring(0,2);
            month = numbers.substring(2,4);
            year = numbers.substring(4,6);

            year = parseInt(year) > 50 ? "19"+year : "20"+year;
        }

        else if (numbers.length === 8) {

            day = numbers.substring(0,2);
            month = numbers.substring(2,4);
            year = numbers.substring(4,8);
        }

        else {
            return;
        }

        input.value = day + "/" + month + "/" + year;
    }


    // 🔥 Attach to ALL auto date fields
    document.addEventListener("keydown", function(e) {

        if (!e.target.classList.contains("auto-date")) return;

        if (e.key === "Enter" || e.key === "Tab") {
            convertToDisplayFormat(e.target);
        }
    });

    document.addEventListener("blur", function(e) {

        if (!e.target.classList.contains("auto-date")) return;

        convertToDisplayFormat(e.target);

    }, true);

});



// ─────────────────────────────────────────────────────────────────────────────
// Global Fiscal-Year Validator (Jul 1 -> Jun 30) for NON-ADMIN
// Works on any page that marks date inputs with: data-fy-date="1"
// Optional priority: data-fy-priority="1" (lower = higher priority)
// ─────────────────────────────────────────────────────────────────────────────
(function () {
  const role = window.USER_ROLE || '';
  const isAdmin = (role === 'admin');
  if (isAdmin) return;

  function fyWindowJulToJun(today) {
    const y = today.getFullYear();
    const m = today.getMonth() + 1; // 1..12
    let start, end;

    if (m >= 7) { // Jul..Dec
      start = new Date(y, 6, 1);      // July 1
      end   = new Date(y + 1, 5, 30); // June 30
    } else {      // Jan..Jun
      start = new Date(y - 1, 6, 1);
      end   = new Date(y, 5, 30);
    }

    start.setHours(0,0,0,0);
    end.setHours(23,59,59,999);
    return { start, end };
  }

  function parseYYYYMMDD(s) {
    if (!s) return null;
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec((s||'').trim());
    if (!m) return null;
    const d = new Date(+m[1], +m[2]-1, +m[3]);
    d.setHours(12,0,0,0);
    return isNaN(d.getTime()) ? null : d;
  }

  function parseDDMMYYYY(s) {
    if (!s) return null;
    const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec((s||'').trim());
    if (!m) return null;
    const d = new Date(+m[3], +m[2]-1, +m[1]);
    d.setHours(12,0,0,0);
    return isNaN(d.getTime()) ? null : d;
  }

  function formatISO(d) {
    const y = d.getFullYear();
    const m = String(d.getMonth()+1).padStart(2,'0');
    const day = String(d.getDate()).padStart(2,'0');
    return `${y}-${m}-${day}`;
  }
function formatDDMMYY(d) {
  const dd = String(d.getDate()).padStart(2, '0');
  const mm = String(d.getMonth() + 1).padStart(2, '0');
  const yy = String(d.getFullYear()).slice(-2);
  return `${dd}-${mm}-${yy}`;
}

function ensureErrorDiv(inputEl) {
  let err = inputEl.parentNode.querySelector('.fy-inline-error');
  if (!err) {
    err = document.createElement('div');
    err.className = 'fy-inline-error';
    err.style.color = 'red';
    err.style.marginTop = '5px';
    err.style.display = 'none';
    inputEl.parentNode.insertBefore(err, inputEl.nextSibling);
  }
  return err;
}

  function setSubmitDisabled(formEl, disabled) {
    // Only touch submit buttons inside same form
    const btns = formEl.querySelectorAll('button[type="submit"], input[type="submit"]');
    btns.forEach(b => b.disabled = !!disabled);
  }

  function getFyInputs(formEl) {
    const els = Array.from(formEl.querySelectorAll('[data-fy-date="1"]'));
    els.sort((a,b) => (+a.getAttribute('data-fy-priority') || 999) - (+b.getAttribute('data-fy-priority') || 999));
    return els;
  }

  function getEffectiveDateFromInputs(inputs) {
    // first valid date wins (priority order)
    for (const el of inputs) {
      const v = (el.value || '').trim();
      if (!v) continue;

      let parsed = null;
      if (el.type === 'date') parsed = parseYYYYMMDD(v);
      else parsed = parseDDMMYYYY(v) || parseYYYYMMDD(v);

      if (parsed) return { date: parsed, sourceEl: el };
      // If user typed something but invalid format -> treat as invalid date on that field
      return { date: null, sourceEl: el, invalid: true };
    }
    return { date: null, sourceEl: null };
  }

  function attachFyValidatorToForm(formEl) {
    const fyInputs = getFyInputs(formEl);
    if (fyInputs.length === 0) return;

    const { start, end } = fyWindowJulToJun(new Date());

    // Optional: set min/max for type="date" FY inputs
    fyInputs.forEach(el => {
      if (el.type === 'date') {
        el.setAttribute('min', formatISO(start));
        el.setAttribute('max', formatISO(end));
      }
    });

    function clearAllErrors() {
      fyInputs.forEach(el => {
        const err = el.parentNode ? el.parentNode.querySelector('.fy-inline-error') : null;
        if (err) { err.style.display = 'none'; err.textContent=''; }
      });
    }

    function validateNow() {
      clearAllErrors();

      const { date: chosen, sourceEl, invalid } = getEffectiveDateFromInputs(fyInputs);

      // If user hasn't filled anything yet, don't block them
      if (!sourceEl && !chosen) {
        setSubmitDisabled(formEl, false);
        return;
      }

      // If invalid format typed in the highest-priority field
      if (invalid) {
        const err = ensureErrorDiv(sourceEl);
        err.textContent = "Invalid date format.";
        err.style.display = 'block';
        setSubmitDisabled(formEl, true);
        return;
      }

      if (!chosen) {
        setSubmitDisabled(formEl, false);
        return;
      }

      if (chosen < start || chosen > end) {
        const err = ensureErrorDiv(sourceEl);
        err.textContent = `Previous fiscal year entry is restricted. Allowed range: ${formatDDMMYY(start)} to ${formatDDMMYY(end)}.`;        err.style.display = 'block';
        setSubmitDisabled(formEl, true);
      } else {
        setSubmitDisabled(formEl, false);
      }
    }

    // Hook all FY fields
    fyInputs.forEach(el => {
      el.addEventListener('input', validateNow);
      el.addEventListener('change', validateNow);
      el.addEventListener('blur', validateNow);
    });

    // Also validate on submit (extra safety UX)
    formEl.addEventListener('submit', function (e) {
      validateNow();
      const anyErrShown = !!formEl.querySelector('.fy-inline-error[style*="block"]');
      if (anyErrShown) e.preventDefault();
    });

    // Run once on load
    validateNow();
  }

  document.addEventListener('DOMContentLoaded', function () {
    document.querySelectorAll('form').forEach(attachFyValidatorToForm);
  });
})();


// ================================
// FORMAT DISPLAY DATES (SAFE)
// ================================
document.addEventListener("DOMContentLoaded", function () {

    function formatToDDMMYYYY(dateStr) {
    if (!dateStr) return dateStr;

    // Match only YYYY-MM-DD
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(dateStr.trim());
    if (!match) return dateStr;

    const year = match[1];
    const monthNum = parseInt(match[2], 10);
    const day = match[3];

    const months = [
        "Jan","Feb","Mar","Apr","May","Jun",
        "Jul","Aug","Sep","Oct","Nov","Dec"
    ];

    const monthName = months[monthNum - 1] || match[2];

    return `${day}-${monthName}-${year}`;
}

    // Apply ONLY to elements with this class
    document.querySelectorAll('.display-date').forEach(el => {
        const original = el.textContent.trim();
        const formatted = formatToDDMMYYYY(original);

        if (formatted !== original) {
            el.textContent = formatted;
        }
    });

});

/// =====================================================================
// GLOBAL COMMA FORMATTER (Real-time formatting, Centered, Safe Backend)
// =====================================================================
(function() {
    // 1. SAFE PARSE-FLOAT OVERRIDE
    const originalParseFloat = window.parseFloat;
    window.parseFloat = function(val) {
        if (typeof val === 'string') {
            val = val.replace(/,/g, ''); 
        }
        return originalParseFloat(val);
    };

    // 2. REAL-TIME FORMATTER
    function formatForInput(val) {
        if (val === null || val === undefined || val === '') return '';
        
        let str = String(val).replace(/[^0-9.\-]/g, '');
        let isNegative = str.startsWith('-');
        str = str.replace(/\-/g, '');
        if (isNegative) str = '-' + str;

        let parts = str.split('.');
        if (parts.length > 2) {
            parts[1] = parts.slice(1).join('');
            parts = [parts[0], parts[1]];
        }

        if (parts[0].length > 1) {
            parts[0] = parts[0].replace(/^0+/, '');
            if (parts[0] === '') parts[0] = '0';
        }

        parts[0] = parts[0].replace(/\B(?=(\d{3})+(?!\d))/g, ",");

        if (parts[1] !== undefined) {
            parts[1] = parts[1].substring(0, 4);
            return parts[0] + '.' + parts[1];
        }
        return parts[0];
    }

    function unformatNumber(val) {
        if (!val) return '';
        return String(val).replace(/,/g, '');
    }

    // 3. INTERCEPT JS VALUE SETTERS
    const originalValueSetter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    Object.defineProperty(HTMLInputElement.prototype, 'value', {
        set: function(val) {
            if (this.classList.contains('comma-formatted')) {
                val = formatForInput(val);
            }
            originalValueSetter.call(this, val);
        }
    });

    // 4. ATTACH REAL-TIME FORMATTING TO INPUTS
    function setupCommaInput(el) {
        // ⭐ THE FIX: Use a JS property instead of the CSS class. 
        // When HTML is cloned, classes copy over, but JS properties do not.
        if (el._comma_attached) return; 
        el._comma_attached = true; 

        if (el.type === 'number') {
            el.type = 'text';
            el.inputMode = 'decimal'; 
        }

        if (!el.classList.contains('comma-formatted')) {
            el.classList.add('comma-formatted');
        }
        
        // Supports your custom center-align class
        if (el.classList.contains('center-align') || el.classList.contains('text-center')) {
            el.style.textAlign = 'center';
        } else {
            el.style.textAlign = 'left';
        }

        // Bypass watcher for initial load
        originalValueSetter.call(el, formatForInput(el.value));

        el.addEventListener('input', function(e) {
            let cursor = this.selectionStart;
            let val = this.value;

            let leftSide = val.substring(0, cursor);
            let digitsBefore = leftSide.replace(/[^0-9.\-]/g, '').length;

            let formatted = formatForInput(val);
            
            // Bypass watcher on user typing
            originalValueSetter.call(this, formatted);

            let newCursor = formatted.length;
            let digitsSeen = 0;
            
            for (let i = 0; i <= formatted.length; i++) {
                if (digitsSeen === digitsBefore) {
                    newCursor = i;
                    break;
                }
                if (i < formatted.length && /[0-9.\-]/.test(formatted[i])) {
                    digitsSeen++;
                }
            }
            this.setSelectionRange(newCursor, newCursor);
        });

        el.addEventListener('blur', function() {
            let val = this.value;
            if (val.endsWith('.')) {
                originalValueSetter.call(this, val.slice(0, -1));
            }
        });
    }

    // 5. INITIALIZE ON LOAD AND WATCH FOR DYNAMIC ROWS
    document.addEventListener('DOMContentLoaded', () => {
        // ⭐ Added amount[] and paymentGrandTotal for your receipt_purchase page
        const selector = 'input[type="number"], input[name="quantity[]"], input[name="rate[]"], input[name="amount[]"], input[name="subtotal[]"], input[name="tax_amount[]"], #total, #grandTotal, #subtotal, #tax, #paidAmount, #balanceAmount, #paymentGrandTotal';
        
        document.querySelectorAll(selector).forEach(setupCommaInput);

        const observer = new MutationObserver(mutations => {
            mutations.forEach(mutation => {
                mutation.addedNodes.forEach(node => {
                    if (node.nodeType === 1) { 
                        if (node.matches && node.matches(selector)) {
                            setupCommaInput(node);
                        }
                        node.querySelectorAll(selector).forEach(setupCommaInput);
                    }
                });
            });
        });

        observer.observe(document.body, { childList: true, subtree: true });
    });

    // 6. FORM SUBMISSION STRIPPER
    function stripCommasForSubmit(form) {
        form.querySelectorAll('.comma-formatted').forEach(el => {
            el.dataset.piRestoreVal = el.value; 
            originalValueSetter.call(el, unformatNumber(el.value));
        });
    }

    function restoreCommasAfterSubmit(form) {
        setTimeout(() => {
            form.querySelectorAll('.comma-formatted').forEach(el => {
                if (el.dataset.piRestoreVal !== undefined) {
                    originalValueSetter.call(el, el.dataset.piRestoreVal); 
                    delete el.dataset.piRestoreVal;
                }
            });
        }, 1000); 
    }

    // Catch Standard Form submits
    window.addEventListener('submit', function(e) {
        stripCommasForSubmit(e.target);
        restoreCommasAfterSubmit(e.target);
    }, true); 

    // Catch Programmatic submits
    const originalSubmit = HTMLFormElement.prototype.submit;
    HTMLFormElement.prototype.submit = function() {
        stripCommasForSubmit(this);
        try {
            originalSubmit.call(this); 
        } finally {
            restoreCommasAfterSubmit(this);
        }
    };
})();