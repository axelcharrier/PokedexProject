/* Petites améliorations côté navigateur. Le site fonctionne aussi sans JavaScript. */
(function () {
  'use strict';

  const isTyping = () => ['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName);

  /* --- Fiche Pokémon : flèches du clavier pour passer au précédent / suivant --- */
  document.addEventListener('keydown', (event) => {
    if (isTyping() || event.altKey || event.ctrlKey || event.metaKey) return;
    const link = event.key === 'ArrowLeft' ? document.getElementById('prev-link')
      : event.key === 'ArrowRight' ? document.getElementById('next-link') : null;
    if (link) window.location.href = link.href;
  });

  /* --- Fiche Pokémon : version chromatique et cri --- */
  const shinyToggle = document.getElementById('shiny-toggle');
  const artwork = document.getElementById('artwork');
  if (shinyToggle && artwork) {
    shinyToggle.addEventListener('click', () => {
      const shiny = shinyToggle.getAttribute('aria-pressed') !== 'true';
      shinyToggle.setAttribute('aria-pressed', String(shiny));
      artwork.src = shiny ? artwork.dataset.shiny : artwork.dataset.normal;
    });
  }
  const cryButton = document.getElementById('cry-button');
  if (cryButton) {
    const audio = new Audio(cryButton.dataset.src);
    audio.volume = 0.4;
    cryButton.addEventListener('click', () => { audio.currentTime = 0; audio.play(); });
  }

  /* --- Formulaire d'équipe : aperçu des sprites + remplissage aléatoire --- */
  const spritesData = document.getElementById('sprites-data');
  if (spritesData) {
    const sprites = JSON.parse(spritesData.textContent);
    const slots = document.querySelectorAll('.slot');
    const refresh = (slot) => {
      const select = slot.querySelector('select');
      const img = slot.querySelector('.slot-preview');
      const src = sprites[select.value];
      img.src = src || 'data:image/gif;base64,R0lGODlhAQABAIAAAAAAAP///yH5BAEAAAAALAAAAAABAAEAAAIBRAA7';
      img.classList.toggle('empty', !src);
    };
    slots.forEach((slot) => {
      refresh(slot);
      slot.querySelector('select').addEventListener('change', () => refresh(slot));
    });
    document.getElementById('random-team')?.addEventListener('click', () => {
      const ids = Object.keys(sprites).sort(() => Math.random() - 0.5).slice(0, slots.length);
      slots.forEach((slot, i) => {
        slot.querySelector('select').value = ids[i];
        refresh(slot);
      });
    });
  }

  /* --- Combat : déroulé du tour, barres de vie animées --- */
  const log = document.querySelector('.battle-log');
  if (log) {
    const controls = document.getElementById('controls');
    const lines = Array.from(log.querySelectorAll('p'));
    const bars = document.querySelectorAll('.arena .hp-bar > span[data-from]');
    const counter = document.querySelector('[data-count-from]');

    // On repart des PV d'avant le tour, puis on anime vers la valeur actuelle.
    const targets = Array.from(bars).map((bar) => {
      const target = bar.style.width;
      bar.style.transition = 'none';
      bar.style.width = bar.dataset.from + '%';
      return target;
    });
    const finalHp = counter ? parseInt(counter.textContent, 10) : 0;
    const startHp = counter ? parseInt(counter.dataset.countFrom, 10) : 0;
    if (counter) counter.textContent = startHp;

    // Les animations « touché / K.O. » sont rejouées au moment des dégâts.
    const sprites = Array.from(document.querySelectorAll('.arena .sprite')).map((img) => {
      const anim = Array.from(img.classList).find((c) => c === 'anim-hit' || c === 'anim-ko');
      if (anim) img.classList.remove(anim);
      return [img, anim];
    });

    const delay = lines.length > 1 ? 650 : 0;
    if (delay) {
      lines.forEach((line) => line.classList.add('pending'));
      controls?.classList.add('busy');
    }
    lines.forEach((line, i) => {
      setTimeout(() => {
        line.classList.remove('pending');
        line.classList.add('reveal');
      }, i * delay);
    });

    // Les dégâts s'affichent à peu près au moment où la ligne « perd X PV » apparaît.
    const damageIndex = Math.max(0, lines.findIndex((l) => l.classList.contains('log-damage')));
    setTimeout(() => {
      bars.forEach((bar, i) => {
        bar.style.transition = '';
        bar.style.width = targets[i];
      });
      sprites.forEach(([img, anim]) => anim && img.classList.add(anim));
      if (counter && startHp !== finalHp) {
        const steps = 25;
        let step = 0;
        const timer = setInterval(() => {
          step += 1;
          counter.textContent = Math.round(startHp + (finalHp - startHp) * (step / steps));
          if (step >= steps) clearInterval(timer);
        }, 40);
      }
    }, damageIndex * delay + 50);

    setTimeout(() => controls?.classList.remove('busy'), lines.length * delay);

    // Évite le double-clic qui enverrait deux actions.
    document.querySelectorAll('.controls form').forEach((form) => {
      form.addEventListener('submit', () => controls?.classList.add('busy'));
    });
  }
})();
