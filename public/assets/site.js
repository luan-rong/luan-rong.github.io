/* Small progressive enhancements. Works without npm, a backend, or external JS. */
(() => {
  // Academic publication search and category filters.
  const list = document.querySelector('#publication-list');
  if (list) {
    const cards = [...list.querySelectorAll('.paper')];
    const chips = [...document.querySelectorAll('[data-filter]')];
    const search = document.querySelector('#paper-search');
    const counter = document.querySelector('#results-counter');
    const empty = document.querySelector('#no-results');
    let category = 'all';

    const update = () => {
      const needle = (search?.value || '').toLocaleLowerCase().trim();
      let found = 0;
      for (const card of cards) {
        const matches = (category === 'all' || card.dataset.category === category) &&
          (!needle || (card.dataset.search || '').includes(needle));
        card.hidden = !matches;
        if (matches) found++;
      }
      counter.textContent = `Showing ${found} of ${cards.length} entries`;
      empty.hidden = found !== 0;
      chips.forEach(chip => {
        const selected = chip.dataset.filter === category;
        chip.classList.toggle('is-selected', selected);
        chip.setAttribute('aria-pressed', String(selected));
      });
    };
    chips.forEach(chip => chip.addEventListener('click', () => {
      category = chip.dataset.filter;
      update();
    }));
    search?.addEventListener('input', update);
    update();
  }

  // Photography: shuffle the complete gallery whenever a visitor loads the page.
  // Do this client-side (not at build time), so refreshes produce new photo orders.
  // Without JavaScript, photos remain ordinary links to their original files.
  const gallery = document.querySelector('#photo-gallery');
  if (!gallery) return;
  const cards = [...gallery.querySelectorAll('.photo-card')];

  // CSS columns fill top to bottom, so a random order can leave one column far
  // longer than the others. Deal each card to the shortest column instead.
  const columnCount = () => {
    const style = getComputedStyle(gallery);
    const gap = parseFloat(style.columnGap) || 0;
    const width = parseFloat(style.columnWidth);
    const most = parseInt(style.columnCount, 10) || 1;
    if (Number.isNaN(width)) return most;
    return Math.max(1, Math.min(most, Math.floor((gallery.clientWidth + gap) / (width + gap))));
  };
  const deal = (order, count, sizes) => {
    const heights = new Array(count).fill(0);
    const piles = heights.map(() => []);
    for (const card of order) {
      const shortest = heights.indexOf(Math.min(...heights));
      piles[shortest].push(card);
      heights[shortest] += sizes.get(card);
    }
    return { order: piles.flat(), spread: Math.max(...heights) - Math.min(...heights) };
  };
  let columns = 0;
  // Every visit (and every Shuffle) deals several random orders and shows the
  // one whose columns end most evenly: still random, but without a ragged end.
  const shuffle = () => {
    if (!cards.length) return;
    columns = columnCount();
    const spacing = parseFloat(getComputedStyle(cards[0]).marginBottom) || 0;
    const sizes = new Map(cards.map(card => [card, card.offsetHeight + spacing]));
    let best = null;
    for (let attempt = 0; attempt < 40; attempt++) {
      for (let i = cards.length - 1; i > 0; i--) {
        const j = Math.floor(Math.random() * (i + 1));
        [cards[i], cards[j]] = [cards[j], cards[i]];
      }
      const dealt = deal(cards, columns, sizes);
      if (!best || dealt.spread < best.spread) best = dealt;
    }
    cards.splice(0, cards.length, ...best.order);
    gallery.append(...cards);
  };
  shuffle();
  let resizeTimer;
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(() => { if (columnCount() !== columns) shuffle(); }, 150);
  });

  // The Shuffle button deals the prints again; it only appears when JavaScript runs.
  const shuffleButton = document.querySelector('#photo-shuffle');
  const status = document.querySelector('#photo-status');
  const calm = window.matchMedia('(prefers-reduced-motion: reduce)');
  if (shuffleButton) {
    shuffleButton.hidden = false;
    shuffleButton.addEventListener('click', () => {
      const redeal = () => {
        shuffle();
        gallery.classList.remove('is-shuffling');
        if (status) status.textContent = `Shuffled ${cards.length} photographs.`;
      };
      if (calm.matches) { redeal(); return; }
      gallery.classList.add('is-shuffling');
      setTimeout(redeal, 220);
    });
  }

  const dialog = document.querySelector('#photo-lightbox');
  const image = document.querySelector('#lightbox-image');
  const title = document.querySelector('#lightbox-title');
  const details = document.querySelector('#lightbox-details');
  const settings = document.querySelector('#lightbox-settings');
  const gear = document.querySelector('#lightbox-gear');
  const position = document.querySelector('#lightbox-position');
  const originalLink = document.querySelector('#lightbox-original');
  const closeButton = dialog?.querySelector('.lightbox-close');
  let current = null;
  let lastFocused = null;
  // The viewer steps through photos in page order (down each column in turn).
  const visibleLinks = () => [...gallery.querySelectorAll('.photo-card__link')];

  if (!dialog || typeof dialog.showModal !== 'function') return;

  const updateLightbox = link => {
    const visible = visibleLinks();
    current = link;
    image.src = link.dataset.photoPreview || link.href;
    if (originalLink) originalLink.href = link.href;
    const data = link.dataset;
    image.alt = data.photoAlt || data.photoTitle || 'Photograph';
    // Untitled photographs are headed by their date instead.
    title.textContent = data.photoTitle || data.photoDate || 'Photograph';
    details.textContent = [data.photoLocation, data.photoTitle ? data.photoDate : ''].filter(Boolean).join(' · ');
    if (settings) settings.textContent = data.photoSettings || '';
    if (gear) gear.textContent = data.photoGear || '';
    position.textContent = `${visible.indexOf(link) + 1} / ${visible.length}`;
  };
  const move = step => {
    const visible = visibleLinks();
    if (!visible.length) return;
    const index = visible.indexOf(current);
    updateLightbox(visible[(index + step + visible.length) % visible.length]);
  };

  gallery.addEventListener('click', event => {
    const link = event.target.closest('.photo-card__link');
    if (!link || !gallery.contains(link)) return;
    event.preventDefault();
    lastFocused = link;
    updateLightbox(link);
    dialog.showModal();
    closeButton?.focus();
  });
  closeButton?.addEventListener('click', () => dialog.close());
  dialog.querySelector('.lightbox-prev')?.addEventListener('click', () => move(-1));
  dialog.querySelector('.lightbox-next')?.addEventListener('click', () => move(1));
  dialog.addEventListener('click', event => {
    if (event.target === dialog) dialog.close();
  });
  dialog.addEventListener('close', () => {
    image.removeAttribute('src');
    lastFocused?.focus();
  });
  document.addEventListener('keydown', event => {
    if (!dialog.open) return;
    if (event.key === 'ArrowLeft') { event.preventDefault(); move(-1); }
    if (event.key === 'ArrowRight') { event.preventDefault(); move(1); }
  });
})();
