
(function() {
    // 1. Slider Hero
    const heroSection = document.getElementById('hero-slider');
    const slides = document.querySelectorAll('.hero-slide');
    const dots = document.querySelectorAll('.hero-dot');
    const prevBtn = document.getElementById('hero-prev');
    const nextBtn = document.getElementById('hero-next');
    if (slides.length) {
        let current = 0;
        let autoTimer = null;

        function restartCurrentProgress() {
            if (!dots.length || !dots[current]) return;
            const fill = dots[current].querySelector('.hero-dot-fill');
            if (fill) {
                fill.style.animation = 'none';
                void fill.offsetWidth;
                fill.style.animation = '';
            }
        }

        function goToSlide(idx) {
            slides[current].classList.remove('active');
            if (dots[current]) dots[current].classList.remove('active');
            current = (idx + slides.length) % slides.length;
            slides[current].classList.add('active');
            if (dots[current]) {
                dots[current].classList.add('active');
                restartCurrentProgress();
            }
        }

        function nextSlide() { goToSlide(current + 1); }
        function prevSlide() { goToSlide(current - 1); }

        if (nextBtn) nextBtn.addEventListener('click', () => { nextSlide(); resetAuto(); });
        if (prevBtn) prevBtn.addEventListener('click', () => { prevSlide(); resetAuto(); });

        dots.forEach((dot, i) => {
            dot.addEventListener('click', () => { goToSlide(i); resetAuto(); });
        });

        // Accessibilité : pas de rotation automatique si l'utilisateur
        // préfère réduire les animations (les contrôles manuels restent).
        const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)');

        function startAuto() {
            if (autoTimer || reduceMotion.matches) return;
            autoTimer = setInterval(nextSlide, 7000);
        }
        function stopAuto() {
            clearInterval(autoTimer);
            autoTimer = null;
        }
        function resetAuto() {
            stopAuto();
            restartCurrentProgress();
            startAuto();
        }

        function handlePause() {
            if (heroSection) heroSection.classList.add('is-paused');
            stopAuto();
        }
        function handleResume() {
            if (heroSection) heroSection.classList.remove('is-paused');
            resetAuto();
        }

        // Mise en pause de la rotation pendant la lecture du slide
        // (survol souris, navigation clavier, onglet en arrière-plan)
        if (heroSection) {
            heroSection.addEventListener('mouseenter', handlePause);
            heroSection.addEventListener('mouseleave', handleResume);
            heroSection.addEventListener('focusin', handlePause);
            heroSection.addEventListener('focusout', handleResume);

            // Support navigation clavier gauche / droite
            heroSection.addEventListener('keydown', (e) => {
                if (e.key === 'ArrowRight') {
                    e.preventDefault();
                    nextSlide();
                    resetAuto();
                } else if (e.key === 'ArrowLeft') {
                    e.preventDefault();
                    prevSlide();
                    resetAuto();
                }
            });

            // Support swipe tactile mobile (gestes horizontaux)
            let touchStartX = 0;
            let touchStartY = 0;
            let touchEndX = 0;
            let touchEndY = 0;
            let isTouching = false;

            heroSection.addEventListener('touchstart', (e) => {
                if (e.touches.length !== 1) return;
                touchStartX = e.touches[0].clientX;
                touchStartY = e.touches[0].clientY;
                touchEndX = touchStartX;
                touchEndY = touchStartY;
                isTouching = true;
                handlePause();
            }, { passive: true });

            heroSection.addEventListener('touchmove', (e) => {
                if (!isTouching || e.touches.length !== 1) return;
                touchEndX = e.touches[0].clientX;
                touchEndY = e.touches[0].clientY;
            }, { passive: true });

            heroSection.addEventListener('touchend', () => {
                if (!isTouching) return;
                isTouching = false;
                const deltaX = touchEndX - touchStartX;
                const deltaY = touchEndY - touchStartY;
                const absX = Math.abs(deltaX);
                const absY = Math.abs(deltaY);

                if (absX > 40 && absX > absY * 1.3) {
                    if (deltaX < 0) {
                        nextSlide();
                    } else {
                        prevSlide();
                    }
                }
                handleResume();
            });

            heroSection.addEventListener('touchcancel', () => {
                isTouching = false;
                handleResume();
            });
        }

        document.addEventListener('visibilitychange', () => {
            if (document.hidden) { handlePause(); } else { handleResume(); }
        });

        startAuto();
    }

    // 1 bis. Repli d'image du Hero (w780 -> w500) : la source ne garantit
    // pas la taille supérieure ; si la HD dérivée du mécanisme existant est
    // indisponible, on rebascule silencieusement sur le w500. Aucune requête
    // supplémentaire dans le cas nominal : l'URL sondée est celle déjà
    // chargée par le fond CSS (cache navigateur partagé).
    document.querySelectorAll('.hero-slide-backdrop[data-fallback]').forEach(el => {
        const probe = new Image();
        probe.onerror = () => { el.style.backgroundImage = `url('${el.dataset.fallback}')`; };
        probe.src = el.dataset.src;
    });

    })();