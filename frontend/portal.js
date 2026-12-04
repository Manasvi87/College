// Shared Portal Auth, Role Dashboard & Account Switching Client
(() => {
  const isDevLiveServer =
    window.location.protocol === "file:" ||
    (["localhost", "127.0.0.1"].includes(window.location.hostname) &&
      ["5173", "5500"].includes(window.location.port));
  const API_BASE = isDevLiveServer ? "http://127.0.0.1:8000" : "";

  function apiUrl(path) {
    return `${API_BASE}${path}`;
  }

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (const raw of cookies) {
      const item = raw.trim();
      if (item.startsWith(`${name}=`)) {
        return decodeURIComponent(item.slice(name.length + 1));
      }
    }
    return "";
  }

  async function ensureCsrf() {
    let token = getCookie("csrftoken");
    if (!token) {
      await fetch(apiUrl("/api/v1/auth/csrf/"), {
        method: "GET",
        credentials: "include",
      });
      token = getCookie("csrftoken");
    }
    return token;
  }

  async function apiFetch(path, options = {}) {
    const method = (options.method || "GET").toUpperCase();
    const headers = {
      Accept: "application/json",
      ...(options.headers || {}),
    };

    if (method !== "GET" && method !== "HEAD") {
      if (!(options.body instanceof FormData)) {
        headers["Content-Type"] = "application/json";
      }
      const csrf = await ensureCsrf();
      if (csrf) {
        headers["X-CSRFToken"] = csrf;
      }
    }

    const res = await fetch(apiUrl(path), {
      ...options,
      method,
      headers,
      credentials: "include",
    });

    let data = {};
    try {
      data = await res.json();
    } catch (_) {
      data = {};
    }

    if (!res.ok) {
      const err = new Error(data.detail || data.message || "Request failed.");
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }

  function escapeHtml(value) {
    if (value === null || value === undefined) return "";
    return String(value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatDate(iso) {
    if (!iso) return "—";
    try {
      return new Date(iso).toLocaleString();
    } catch (_) {
      return iso;
    }
  }

  // Bind all 3-section login forms (both on login.html and index.html modal)
  function initLoginForms() {
    const forms = document.querySelectorAll(".portal-login-form");
    if (!forms.length) return;

    forms.forEach((form) => {
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        const section = form.getAttribute("data-section") || "";
        const emailInput = form.querySelector('input[name="email"]');
        const passwordInput = form.querySelector('input[name="password"]');
        const submitBtn = form.querySelector('button[type="submit"]');
        const msgEl = form.querySelector(".login-status-msg");

        if (msgEl) {
          msgEl.textContent = "Verifying credentials...";
          msgEl.className = "login-status-msg text-xs font-semibold text-plum mt-2";
        }
        if (submitBtn) submitBtn.disabled = true;

        try {
          const data = await apiFetch("/api/v1/auth/login/", {
            method: "POST",
            body: JSON.stringify({
              identifier: emailInput.value.trim(),
              password: passwordInput.value,
              section,
            }),
          });

          if (msgEl) {
            msgEl.textContent = "Login verified! Redirecting to your portal...";
            msgEl.className = "login-status-msg text-xs font-bold text-emerald-700 mt-2";
          }
          if (passwordInput) passwordInput.value = "";
          window.location.href = data.redirect_url || "/";
        } catch (err) {
          if (msgEl) {
            msgEl.textContent = err.message || "Sign in failed.";
            msgEl.className = "login-status-msg text-xs font-bold text-red-700 mt-2";
          }
        } finally {
          if (submitBtn) submitBtn.disabled = false;
        }
      });
    });

    // Check if already logged in to offer quick navigation on /login/ or /
    apiFetch("/api/v1/auth/me/")
      .then((me) => {
        if (!me.authenticated || !me.user) return;
        const banner = document.getElementById("alreadyLoggedInBanner");
        if (banner) {
          banner.classList.remove("hidden");
          const nameEl = document.getElementById("loggedInBannerName");
          const roleEl = document.getElementById("loggedInBannerRole");
          const goBtn = document.getElementById("loggedInBannerGo");
          const logoutBtn = document.getElementById("loggedInBannerLogout");
          if (nameEl) nameEl.textContent = me.user.full_name || me.user.email;
          if (roleEl) roleEl.textContent = me.user.role_display;
          if (goBtn) goBtn.setAttribute("href", me.user.dashboard_url);
          if (logoutBtn) {
            logoutBtn.addEventListener("click", async () => {
              await apiFetch("/api/v1/auth/logout/", { method: "POST" });
              window.location.reload();
            });
          }
        }
      })
      .catch(() => {
        // Not logged in — normal state
      });
  }

  // Initialize authenticated role dashboard shell
  async function initRolePortal({ expectedRole, onReady }) {
    let me;
    try {
      me = await apiFetch("/api/v1/auth/me/");
    } catch (_) {
      window.location.href = `/login/?next=${encodeURIComponent(window.location.pathname)}`;
      return;
    }

    if (!me.authenticated || !me.user) {
      window.location.href = `/login/?next=${encodeURIComponent(window.location.pathname)}`;
      return;
    }

    if (expectedRole && me.user.role !== expectedRole) {
      window.location.href = me.user.dashboard_url || "/login/";
      return;
    }

    renderTopbarState(me);
    renderRecentLogs(me.recent_logs || []);
    bindCommonActions(me);
    bindProfileUpdateForm(me.user);

    if (typeof onReady === "function") {
      try {
        await onReady(me);
      } catch (err) {
        if (err && err.status === 401) {
          window.location.href = `/login/?next=${encodeURIComponent(window.location.pathname)}`;
          return;
        }
        if (err && err.status === 403) {
          window.location.reload();
          return;
        }
        console.error("Portal initialization error:", err);
        const banner = document.createElement("div");
        banner.className = "max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 pt-4";
        banner.innerHTML = `<div class="rounded-2xl bg-red-50 border border-red-200 px-4 py-3 text-xs font-bold text-red-700">${escapeHtml(err?.message || "Unable to load portal data.")}</div>`;
        const mainEl = document.querySelector("main");
        if (mainEl && mainEl.parentNode) {
          mainEl.parentNode.insertBefore(banner, mainEl);
        }
      }
    }
    if (window.lucide) window.lucide.createIcons();
  }

  function renderTopbarState(me) {
    const user = me.user;
    document.querySelectorAll("[data-user-name]").forEach((el) => {
      el.textContent = user.full_name || user.username;
    });
    document.querySelectorAll("[data-user-email]").forEach((el) => {
      el.textContent = user.email;
    });
    document.querySelectorAll("[data-user-role]").forEach((el) => {
      el.textContent = user.role_display;
    });
    document.querySelectorAll("[data-user-initials]").forEach((el) => {
      const parts = (user.full_name || user.username || "U").trim().split(/\s+/);
      el.textContent = parts
        .slice(0, 2)
        .map((p) => p[0]?.toUpperCase() || "")
        .join("");
    });
    document.querySelectorAll("[data-user-last-login]").forEach((el) => {
      el.textContent = formatDate(user.last_login);
    });

    const impBanner = document.getElementById("superadminImpersonationBanner");
    if (impBanner) {
      if (me.impersonating && me.original_superadmin) {
        impBanner.classList.remove("hidden");
        const saEmail = document.getElementById("originalSuperAdminEmail");
        if (saEmail) saEmail.textContent = me.original_superadmin.email;
      } else {
        impBanner.classList.add("hidden");
      }
    }
  }

  function renderRecentLogs(logs) {
    const container = document.getElementById("recentLoginLogsBody");
    if (!container) return;

    if (!logs.length) {
      container.innerHTML = `
        <tr>
          <td colspan="4" class="py-4 text-center text-xs text-plum-muted font-medium">
            No login activity recorded yet.
          </td>
        </tr>`;
      return;
    }

    container.innerHTML = logs
      .map(
        (log) => `
        <tr class="border-b border-paleblue-border last:border-0">
          <td class="py-2.5 pr-3 text-xs font-bold text-plum">${escapeHtml(log.event_label)}</td>
          <td class="py-2.5 pr-3 text-xs text-plum">${escapeHtml(log.login_section || "—")}</td>
          <td class="py-2.5 pr-3 text-xs font-mono text-plum-muted">${escapeHtml(log.acted_by_email || "Self")}</td>
          <td class="py-2.5 text-xs text-plum-muted">${escapeHtml(formatDate(log.created_at))}</td>
        </tr>`
      )
      .join("");
  }

  function bindCommonActions(me) {
    document.querySelectorAll(".logout-action-btn").forEach((btn) => {
      btn.addEventListener("click", async () => {
        await apiFetch("/api/v1/auth/logout/", { method: "POST" });
        window.location.href = "/login/";
      });
    });

    const returnBtn = document.getElementById("returnSuperAdminBtn");
    if (returnBtn) {
      returnBtn.addEventListener("click", async () => {
        returnBtn.disabled = true;
        try {
          const data = await apiFetch("/api/v1/auth/return-superadmin/", {
            method: "POST",
          });
          window.location.href = data.redirect_url || "/super-admin/";
        } catch (err) {
          alert(err.message);
          returnBtn.disabled = false;
        }
      });
    }

    // Password-required account switch modal for non-superadmin users
    const switchModal = document.getElementById("passwordSwitchModal");
    const openSwitchBtns = document.querySelectorAll(".open-password-switch-btn");
    const closeSwitchBtn = document.getElementById("closePasswordSwitchModal");
    const switchForm = document.getElementById("passwordSwitchForm");
    const switchMsg = document.getElementById("passwordSwitchMsg");

    if (switchModal) {
      openSwitchBtns.forEach((btn) => {
        btn.addEventListener("click", () => {
          switchModal.classList.remove("hidden");
        });
      });
      if (closeSwitchBtn) {
        closeSwitchBtn.addEventListener("click", () => {
          switchModal.classList.add("hidden");
        });
      }
    }

    if (switchForm) {
      switchForm.addEventListener("submit", async (e) => {
        e.preventDefault();
        const email = switchForm.querySelector('input[name="email"]').value.trim();
        const password = switchForm.querySelector('input[name="password"]').value;
        if (switchMsg) {
          switchMsg.textContent = "Verifying password...";
          switchMsg.className = "text-xs font-semibold text-plum";
        }
        try {
          const data = await apiFetch("/api/v1/auth/switch-with-password/", {
            method: "POST",
            body: JSON.stringify({ identifier: email, password }),
          });
          window.location.href = data.redirect_url || "/";
        } catch (err) {
          if (switchMsg) {
            switchMsg.textContent = err.message || "Password verification failed.";
            switchMsg.className = "text-xs font-bold text-red-700";
          }
        }
      });
    }
  }

  function bindProfileUpdateForm(user) {
    const form = document.getElementById("profileUpdateForm");
    if (!form) return;

    const setVal = (name, val) => {
      const input = form.querySelector(`[name="${name}"]`);
      if (input) input.value = val ?? "";
    };

    setVal("first_name", user.first_name);
    setVal("last_name", user.last_name);
    setVal("phone", user.phone);
    if (user.profile) {
      Object.entries(user.profile).forEach(([k, v]) => setVal(k, v));
    }

    const statusEl = document.getElementById("profileUpdateStatus");
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const formData = new FormData(form);
      const payload = {};
      formData.forEach((value, key) => {
        payload[key] = value;
      });
      if (statusEl) {
        statusEl.textContent = "Saving...";
        statusEl.className = "text-xs font-semibold text-plum";
      }
      try {
        const res = await apiFetch("/api/v1/portal/profile/", {
          method: "PATCH",
          body: JSON.stringify(payload),
        });
        if (statusEl) {
          statusEl.textContent = res.message || "Saved!";
          statusEl.className = "text-xs font-bold text-emerald-700";
        }
        renderTopbarState({ user: res.user, impersonating: false });
      } catch (err) {
        if (statusEl) {
          statusEl.textContent = err.message || "Could not save profile.";
          statusEl.className = "text-xs font-bold text-red-700";
        }
      }
    });
  }

  window.BrilliancePortal = {
    apiFetch,
    escapeHtml,
    formatDate,
    initLoginForms,
    initRolePortal,
  };

  document.addEventListener("DOMContentLoaded", () => {
    initLoginForms();
    if (window.lucide) window.lucide.createIcons();
  });
})();
