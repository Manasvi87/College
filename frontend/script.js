// Brilliance Academy Portal - Interactive Engine (Cloud White, Soft Lavender, Dusty Blue, Muted Lilac, Midnight Plum, Pale Blue)
document.addEventListener('DOMContentLoaded', () => {
  // Initialize Lucide Icons
  if (window.lucide) {
    window.lucide.createIcons();
  }

  // 1. Time-of-Day Greeting
  initGreeting();

  // 2. Anthropomorphic Mascot Eye-Tracking & Interactions
  initMascotTracking();
  initMascotSpeech();

  // 3. Student Portal Modal System
  initStudentPortalModal();

  // 4. Campus Directory Search Modal (Ctrl/Cmd + K)
  initSearchModal();

  // 5. Notice Board Filtering
  initNoticeBoard();

  // 6. Academic Programs Tab System
  initProgramTabs();

  // 7. Interactive Campus Life Pill Tags
  initCampusLifePills();

  // 8. Mobile Menu Toggle
  initMobileMenu();

  // 9. Toast System
  initToasts();
});

/* ============================================================
   1. Time-of-Day Greeting
   ============================================================ */
function initGreeting() {
  const greetingEl = document.getElementById('dynamicGreeting');
  if (!greetingEl) return;
  const hour = new Date().getHours();
  let greetingText = 'Good day';
  if (hour >= 4 && hour < 12) {
    greetingText = 'Good morning';
  } else if (hour >= 12 && hour < 17) {
    greetingText = 'Good afternoon';
  } else if (hour >= 17 && hour < 22) {
    greetingText = 'Good evening';
  } else {
    greetingText = 'Welcome';
  }
  greetingEl.textContent = `${greetingText}, Scholar`;
}

/* ============================================================
   2. Anthropomorphic Mascot Eye-Tracking & Animation
   ============================================================ */
function initMascotTracking() {
  const leftPupil = document.getElementById('mascotLeftPupil');
  const rightPupil = document.getElementById('mascotRightPupil');
  const leftEye = document.getElementById('mascotLeftEye');
  const rightEye = document.getElementById('mascotRightEye');

  if (!leftPupil || !rightPupil || !leftEye || !rightEye) return;

  const maxOffset = 4.2; // Maximum eye movement radius in SVG pixels

  window.addEventListener('mousemove', (e) => {
    // Left Eye Tracking
    const leftRect = leftEye.getBoundingClientRect();
    const leftCenterX = leftRect.left + leftRect.width / 2;
    const leftCenterY = leftRect.top + leftRect.height / 2;
    const dxL = e.clientX - leftCenterX;
    const dyL = e.clientY - leftCenterY;
    const distL = Math.hypot(dxL, dyL);
    const angleL = Math.atan2(dyL, dxL);
    const clampedDistL = Math.min(distL / 35, maxOffset);
    const offsetX_L = Math.cos(angleL) * clampedDistL;
    const offsetY_L = Math.sin(angleL) * clampedDistL;

    leftPupil.setAttribute('transform', `translate(${offsetX_L.toFixed(2)}, ${offsetY_L.toFixed(2)})`);

    // Right Eye Tracking
    const rightRect = rightEye.getBoundingClientRect();
    const rightCenterX = rightRect.left + rightRect.width / 2;
    const rightCenterY = rightRect.top + rightRect.height / 2;
    const dxR = e.clientX - rightCenterX;
    const dyR = e.clientY - rightCenterY;
    const distR = Math.hypot(dxR, dyR);
    const angleR = Math.atan2(dyR, dxR);
    const clampedDistR = Math.min(distR / 35, maxOffset);
    const offsetX_R = Math.cos(angleR) * clampedDistR;
    const offsetY_R = Math.sin(angleR) * clampedDistR;

    rightPupil.setAttribute('transform', `translate(${offsetX_R.toFixed(2)}, ${offsetY_R.toFixed(2)})`);
  });

  // Mascot click response
  const mascotContainers = document.querySelectorAll('.mascot-interactive-trigger');
  mascotContainers.forEach((container) => {
    container.addEventListener('click', () => {
      cycleMascotSpeech(true);
      showToast('Professor Atlas', 'The owl bows gracefully! "Wisdom illuminates every horizon."');
    });
  });
}

// Cycling speech bubble quotes
const mascotTips = [
  "Welcome to Brilliance Academy! Click 'Login' to sign in to your dedicated campus dashboard.",
  "Fall 2026 Admissions are currently open for 68+ degree programmes.",
  "Academic notice: Examination hall tickets are now available on the portal.",
  "Visit our smart library — open 24/7 with over 450,000 digital archives.",
  "Need assistance finding a course or faculty? Press Ctrl + K or click Search!"
];
let currentTipIdx = 0;

function initMascotSpeech() {
  const speechBubble = document.getElementById('mascotSpeechBubble');
  if (!speechBubble) return;

  // Auto-cycle speech every 8 seconds
  setInterval(() => {
    cycleMascotSpeech(false);
  }, 8000);
}

function cycleMascotSpeech(userTriggered = false) {
  const speechBubble = document.getElementById('mascotSpeechBubble');
  if (!speechBubble) return;

  currentTipIdx = (currentTipIdx + 1) % mascotTips.length;
  speechBubble.style.opacity = '0';
  speechBubble.style.transform = 'translateY(4px)';

  setTimeout(() => {
    speechBubble.textContent = mascotTips[currentTipIdx];
    speechBubble.style.transition = 'all 0.3s ease';
    speechBubble.style.opacity = '1';
    speechBubble.style.transform = 'translateY(0)';
  }, 250);
}

/* ============================================================
   3. Student Portal Modal System
   ============================================================ */
function initStudentPortalModal() {
  const modal = document.getElementById('studentPortalModal');
  const openButtons = document.querySelectorAll('.open-portal-trigger');
  const closeButton = document.getElementById('closePortalModal');
  const backdrop = document.getElementById('portalModalBackdrop');

  if (!modal) return;

  function openPortal() {
    modal.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    if (window.lucide) window.lucide.createIcons();
  }

  function closePortal() {
    modal.classList.add('hidden');
    document.body.style.overflow = '';
  }

  openButtons.forEach((btn) => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      openPortal();
    });
  });

  if (closeButton) closeButton.addEventListener('click', closePortal);
  if (backdrop) backdrop.addEventListener('click', closePortal);

  // Esc key closes modal
  window.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && !modal.classList.contains('hidden')) {
      closePortal();
    }
  });

  // Action links inside portal
  const portalActions = modal.querySelectorAll('.portal-action-btn');
  portalActions.forEach((btn) => {
    btn.addEventListener('click', () => {
      const actionName = btn.getAttribute('data-action') || 'Action';
      showToast('Portal Service', `${actionName} initiated successfully.`);
    });
  });
}

/* ============================================================
   4. Campus Directory Search Modal (Ctrl/Cmd + K)
   ============================================================ */
function initSearchModal() {
  const searchModal = document.getElementById('searchModal');
  const searchTriggers = document.querySelectorAll('.open-search-trigger');
  const closeSearchBtn = document.getElementById('closeSearchModal');
  const searchInput = document.getElementById('campusSearchInput');
  const searchResults = document.getElementById('searchResultsContainer');

  if (!searchModal) return;

  function openSearch() {
    searchModal.classList.remove('hidden');
    document.body.style.overflow = 'hidden';
    if (searchInput) {
      setTimeout(() => searchInput.focus(), 100);
    }
  }

  function closeSearch() {
    searchModal.classList.add('hidden');
    document.body.style.overflow = '';
  }

  searchTriggers.forEach((trigger) => {
    trigger.addEventListener('click', (e) => {
      e.preventDefault();
      openSearch();
    });
  });

  if (closeSearchBtn) closeSearchBtn.addEventListener('click', closeSearch);

  // Keyboard shortcut Ctrl+K or Cmd+K
  window.addEventListener('keydown', (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'k') {
      e.preventDefault();
      if (searchModal.classList.contains('hidden')) {
        openSearch();
      } else {
        closeSearch();
      }
    }
    if (e.key === 'Escape' && !searchModal.classList.contains('hidden')) {
      closeSearch();
    }
  });

  // Simple quick filter in search
  const searchableItems = [
    { title: 'B.Tech in Artificial Intelligence & Data Science', cat: 'Program · School of Computing', link: '#academics' },
    { title: 'M.B.A. in Global Leadership & Strategy', cat: 'Program · School of Business', link: '#academics' },
    { title: 'Undergraduate Admissions Guidelines 2026', cat: 'Admissions · Office of the Registrar', link: '#admissions' },
    { title: 'Semester V Final Examination Schedule', cat: 'Notice · Controller of Exams', link: '#notices' },
    { title: 'Alexander Central Library Digital Repository', cat: 'Facility · Academic Resources', link: '#campus' },
    { title: 'Merit-Based Scholarships & Financial Aid', cat: 'Finance · Student Affairs', link: '#admissions' },
    { title: 'Campus Health & Wellness Center', cat: 'Services · Student Welfare', link: '#campus' },
    { title: 'Student ERP & Attendance Portal', cat: 'Portal · Academic Dashboard', link: '#portal' }
  ];

  if (searchInput && searchResults) {
    searchInput.addEventListener('input', (e) => {
      const q = e.target.value.toLowerCase().trim();
      const filtered = searchableItems.filter(item => 
        item.title.toLowerCase().includes(q) || item.cat.toLowerCase().includes(q)
      );

      if (filtered.length === 0) {
        searchResults.innerHTML = `
          <div class="py-8 text-center text-plum/70">
            <p class="font-bold">No results found for "${e.target.value}".</p>
            <p class="text-xs text-plum/60 mt-1">Try searching for "Admissions", "AI", "Exam", or "Library".</p>
          </div>
        `;
      } else {
        searchResults.innerHTML = filtered.map(item => `
          <a href="${item.link}" class="search-result-item flex items-center justify-between p-3 rounded-xl hover:bg-paleblue border border-transparent hover:border-paleblue-border transition-colors">
            <div>
              <p class="text-sm font-bold text-plum">${item.title}</p>
              <p class="text-xs text-dusty font-bold">${item.cat}</p>
            </div>
            <span class="text-xs text-plum font-semibold flex items-center gap-1">Jump to <i data-lucide="arrow-right" class="w-3.5 h-3.5 text-dusty"></i></span>
          </a>
        `).join('');
        if (window.lucide) window.lucide.createIcons();
      }
    });
  }
}

/* ============================================================
   5. Notice Board Filtering (Solid Colours)
   ============================================================ */
function initNoticeBoard() {
  const filterButtons = document.querySelectorAll('.notice-filter-btn');
  const noticeItems = document.querySelectorAll('.notice-item');

  if (!filterButtons.length || !noticeItems.length) return;

  filterButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      const category = btn.getAttribute('data-category');

      // Update button active styles (Solid Dusty Blue vs Solid Pale Blue)
      filterButtons.forEach(b => {
        b.classList.remove('bg-dusty', 'text-cloud', 'border-dusty');
        b.classList.add('bg-paleblue', 'text-plum', 'border-paleblue-border');
      });
      btn.classList.remove('bg-paleblue', 'text-plum', 'border-paleblue-border');
      btn.classList.add('bg-dusty', 'text-cloud', 'border-dusty');

      // Filter notice items
      noticeItems.forEach(item => {
        const itemCategory = item.getAttribute('data-category');
        if (category === 'all' || itemCategory === category) {
          item.style.display = 'flex';
        } else {
          item.style.display = 'none';
        }
      });
    });
  });

  // Circular download clicks
  const downloadBtns = document.querySelectorAll('.download-circular-btn');
  downloadBtns.forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      const title = btn.getAttribute('data-doc') || 'Circular PDF';
      showToast('Document Download', `Downloading "${title}" official bulletin.`);
    });
  });
}

/* ============================================================
   6. Academic Programs Tab System (Solid Colours)
   ============================================================ */
function initProgramTabs() {
  const tabs = document.querySelectorAll('.program-tab-btn');
  const panels = document.querySelectorAll('.program-tab-panel');

  if (!tabs.length || !panels.length) return;

  tabs.forEach(tab => {
    tab.addEventListener('click', () => {
      const targetId = tab.getAttribute('data-target');

      tabs.forEach(t => {
        t.classList.remove('active', 'bg-dusty', 'text-cloud', 'border-dusty');
        t.classList.add('text-plum', 'bg-paleblue', 'border-paleblue-border');
      });
      tab.classList.add('active', 'bg-dusty', 'text-cloud', 'border-dusty');
      tab.classList.remove('text-plum', 'bg-paleblue', 'border-paleblue-border');

      panels.forEach(panel => {
        if (panel.id === targetId) {
          panel.classList.remove('hidden');
        } else {
          panel.classList.add('hidden');
        }
      });
    });
  });
}

/* ============================================================
   7. Campus Life Pill Tags Interactivity (Solid Colours)
   ============================================================ */
function initCampusLifePills() {
  const pills = document.querySelectorAll('.campus-life-pill');
  const previewText = document.getElementById('campusLifeDynamicText');

  if (!pills.length || !previewText) return;

  const pillDescriptions = {
    knowledge: "Unlocking intellectual rigor across 14 state-of-the-art research laboratories and world-class faculty mentors.",
    innovation: "Accelerating student-led startup incubators, patent registrations, and cross-disciplinary AI sandboxes.",
    community: "Empowering 70+ student societies, collegiate sports leagues, and global exchange programmes across 24 nations."
  };

  pills.forEach(pill => {
    pill.addEventListener('click', () => {
      pills.forEach(p => {
        p.classList.remove('bg-lilac', 'text-cloud', 'border-lilac-dark');
        p.classList.add('bg-cloud', 'text-plum', 'border-paleblue-border');
      });
      pill.classList.add('bg-lilac', 'text-cloud', 'border-lilac-dark');
      pill.classList.remove('bg-cloud', 'text-plum', 'border-paleblue-border');

      const key = pill.getAttribute('data-key');
      if (pillDescriptions[key]) {
        previewText.style.opacity = '0';
        setTimeout(() => {
          previewText.textContent = pillDescriptions[key];
          previewText.style.opacity = '1';
        }, 150);
      }
    });
  });
}

/* ============================================================
   8. Mobile Navigation Menu
   ============================================================ */
function initMobileMenu() {
  const toggleBtn = document.getElementById('mobileMenuToggle');
  const menu = document.getElementById('mobileNavMenu');

  if (!toggleBtn || !menu) return;

  toggleBtn.addEventListener('click', () => {
    menu.classList.toggle('hidden');
  });

  const links = menu.querySelectorAll('a');
  links.forEach(l => {
    l.addEventListener('click', () => {
      menu.classList.add('hidden');
    });
  });
}

/* ============================================================
   9. Notification Toast System (Solid Colours)
   ============================================================ */
function initToasts() {
  // ready
}

function showToast(title, message) {
  let container = document.getElementById('toastContainer');
  if (!container) {
    container = document.createElement('div');
    container.id = 'toastContainer';
    container.className = 'fixed bottom-6 right-6 z-50 flex flex-col gap-3 max-w-sm w-full pointer-events-none px-4';
    document.body.appendChild(container);
  }

  const toast = document.createElement('div');
  toast.className = 'pointer-events-auto bg-paleblue border-2 border-lilac text-plum p-4 rounded-xl shadow-lg flex items-start gap-3 transform translate-y-4 opacity-0 transition-all duration-300';
  toast.innerHTML = `
    <div class="w-8 h-8 rounded-lg bg-dusty text-cloud flex items-center justify-center shrink-0 mt-0.5">
      <i data-lucide="bell" class="w-4 h-4 text-lilac-light"></i>
    </div>
    <div class="flex-1 min-w-0">
      <h4 class="text-xs font-bold uppercase tracking-wider text-dusty-dark">${title}</h4>
      <p class="text-xs text-plum font-medium mt-0.5 leading-relaxed">${message}</p>
    </div>
    <button class="text-plum hover:text-dusty-dark transition-colors toast-close-btn p-1">
      <i data-lucide="x" class="w-3.5 h-3.5"></i>
    </button>
  `;

  container.appendChild(toast);
  if (window.lucide) window.lucide.createIcons();

  // Entrance
  requestAnimationFrame(() => {
    toast.classList.remove('translate-y-4', 'opacity-0');
  });

  // Close handler
  const closeBtn = toast.querySelector('.toast-close-btn');
  closeBtn.addEventListener('click', () => {
    removeToast(toast);
  });

  // Auto dismiss after 4.5s
  setTimeout(() => {
    removeToast(toast);
  }, 4500);
}

function removeToast(toast) {
  toast.classList.add('opacity-0', 'translate-x-8');
  setTimeout(() => {
    toast.remove();
  }, 300);
}
