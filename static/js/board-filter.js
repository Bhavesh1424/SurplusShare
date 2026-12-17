(function () {
  'use strict';

  var form = document.getElementById('board-filter-form');
  var grid = document.getElementById('board-grid');
  var emptyState = document.getElementById('board-empty');
  var countEl = document.getElementById('board-count');
  var resetBtn = document.getElementById('filter-reset');
  if (!form || !grid) return;

  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var csrfToken = csrfMeta ? csrfMeta.getAttribute('content') : '';
  var debounceTimer = null;

  function buildCard(item, isVerified) {
    var article = document.createElement('article');
    article.className = 'food-card';

    var top = document.createElement('div');
    top.className = 'food-card-top';

    var left = document.createElement('div');
    var badgeRow = document.createElement('div');
    badgeRow.className = 'badge-row';

    var statusPill = document.createElement('span');
    statusPill.className = 'status-pill status-available';
    statusPill.textContent = 'Available';

    var dietPill = document.createElement('span');
    var dietKey = (item.food_type || 'Veg').toLowerCase().replace('-', '');
    dietPill.className = 'diet-pill diet-' + dietKey;
    dietPill.textContent = item.food_type;

    badgeRow.appendChild(statusPill);
    badgeRow.appendChild(dietPill);

    var title = document.createElement('h3');
    title.textContent = item.food_name;

    var meta = document.createElement('p');
    meta.className = 'card-meta';
    meta.textContent = item.meals_count + ' meals' + (item.quantity_note ? ' · ' + item.quantity_note : '');

    left.appendChild(badgeRow);
    left.appendChild(title);
    left.appendChild(meta);

    var timer = document.createElement('span');
    timer.className = 'timer-pill';
    timer.setAttribute('data-expiry', item.expiry_iso);
    timer.textContent = 'Calculating...';

    top.appendChild(left);
    top.appendChild(timer);

    var details = document.createElement('div');
    details.className = 'card-details';

    var pArea = document.createElement('p');
    var bArea = document.createElement('strong');
    bArea.textContent = 'Area: ';
    pArea.appendChild(bArea);
    pArea.appendChild(document.createTextNode(item.area));

    var pDonor = document.createElement('p');
    var bDonor = document.createElement('strong');
    bDonor.textContent = 'Donor: ';
    pDonor.appendChild(bDonor);
    pDonor.appendChild(document.createTextNode(item.donor_label));

    var pTime = document.createElement('p');
    var bPrep = document.createElement('strong');
    bPrep.textContent = 'Prepared: ';
    var bBest = document.createElement('strong');
    bBest.textContent = 'Best before: ';
    pTime.appendChild(bPrep);
    pTime.appendChild(document.createTextNode(item.prepared_display + ' · '));
    pTime.appendChild(bBest);
    pTime.appendChild(document.createTextNode(item.expiry_display));

    var pNote = document.createElement('p');
    pNote.className = 'privacy-note';
    pNote.textContent = 'Exact pickup address is shared once you claim.';

    details.appendChild(pArea);
    details.appendChild(pDonor);
    details.appendChild(pTime);
    details.appendChild(pNote);

    var actions = document.createElement('div');
    actions.className = 'card-actions';

    if (isVerified) {
      var claimForm = document.createElement('form');
      claimForm.method = 'post';
      claimForm.action = item.claim_url;
      claimForm.style.margin = '0';
      claimForm.style.width = '100%';

      var csrfInput = document.createElement('input');
      csrfInput.type = 'hidden';
      csrfInput.name = 'csrf_token';
      csrfInput.value = csrfToken;

      var claimBtn = document.createElement('button');
      claimBtn.type = 'submit';
      claimBtn.className = 'btn btn-primary';
      claimBtn.style.width = '100%';
      claimBtn.textContent = 'Claim listing';

      claimForm.appendChild(csrfInput);
      claimForm.appendChild(claimBtn);
      actions.appendChild(claimForm);
    } else {
      var disabledBtn = document.createElement('button');
      disabledBtn.type = 'button';
      disabledBtn.className = 'btn btn-outline';
      disabledBtn.disabled = true;
      disabledBtn.style.width = '100%';
      disabledBtn.style.opacity = '0.6';
      disabledBtn.style.cursor = 'not-allowed';
      disabledBtn.textContent = 'Verification required to claim';
      actions.appendChild(disabledBtn);
    }

    article.appendChild(top);
    article.appendChild(details);
    article.appendChild(actions);
    return article;
  }

  function applyFilters() {
    var params = new URLSearchParams(new FormData(form));
    var query = params.toString();

    fetch('/api/listings' + (query ? '?' + query : ''), {
      headers: { 'Accept': 'application/json' }
    })
      .then(function (resp) {
        if (!resp.ok) throw new Error('Failed to load listings');
        return resp.json();
      })
      .then(function (data) {
        grid.innerHTML = '';
        var items = data.listings || [];
        if (countEl) {
          countEl.textContent = items.length + (items.length === 1 ? ' listing available' : ' listings available');
        }
        if (items.length === 0) {
          grid.style.display = 'none';
          if (emptyState) emptyState.style.display = 'flex';
        } else {
          grid.style.display = 'grid';
          if (emptyState) emptyState.style.display = 'none';
          items.forEach(function (item) {
            grid.appendChild(buildCard(item, data.is_verified));
          });
          if (typeof window.updateSurplusCountdowns === 'function') {
            window.updateSurplusCountdowns();
          }
        }
      })
      .catch(function () {
        // Leave existing rendered DOM intact on transient error
      });
  }

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    applyFilters();
  });

  form.querySelectorAll('select').forEach(function (sel) {
    sel.addEventListener('change', applyFilters);
  });

  var qInput = form.querySelector('input[name="q"]');
  if (qInput) {
    qInput.addEventListener('input', function () {
      clearTimeout(debounceTimer);
      debounceTimer = setTimeout(applyFilters, 220);
    });
  }

  if (resetBtn) {
    resetBtn.addEventListener('click', function () {
      form.reset();
      applyFilters();
    });
  }
})();
