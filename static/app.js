document.addEventListener('DOMContentLoaded', () => {
  const tg = window.Telegram?.WebApp;
  if (tg) {
    tg.ready();
    tg.expand();
  }

  // Check URL query parameters for auto-login
  const urlParams = new URLSearchParams(window.location.search);
  const urlToken = urlParams.get('token');
  const urlInitData = urlParams.get('init_data');

  if (urlToken) {
    localStorage.setItem('yougile_admin_token', urlToken.trim());
    // Clean URL without refreshing page
    urlParams.delete('token');
    const newQuery = urlParams.toString();
    const newUrl = window.location.pathname + (newQuery ? `?${newQuery}` : '');
    window.history.replaceState({}, document.title, newUrl);
  }
  if (urlInitData) {
    localStorage.setItem('yougile_tg_init_data', urlInitData.trim());
  }

  // DOM Elements
  const tabButtons = document.querySelectorAll('.tab-btn');
  const tabContents = document.querySelectorAll('.tab-content');
  const usersList = document.getElementById('usersList');
  const auditList = document.getElementById('auditList');
  const adminName = document.getElementById('adminName');
  const btnLogout = document.getElementById('btnLogout');

  // Modal Auth Elements
  const modalAuth = document.getElementById('modalAuth');
  const inputAdminToken = document.getElementById('inputAdminToken');
  const btnSubmitToken = document.getElementById('btnSubmitToken');
  const authErrorMsg = document.getElementById('authErrorMsg');

  // Modal Add User Elements
  const modalAddUser = document.getElementById('modalAddUser');
  const btnOpenAddModal = document.getElementById('btnOpenAddModal');
  const btnCloseAddModal = document.getElementById('btnCloseAddModal');
  const btnCancelAdd = document.getElementById('btnCancelAdd');
  const btnSaveUser = document.getElementById('btnSaveUser');
  const modalBackdrop = document.getElementById('modalBackdrop');

  // Invite Elements
  const btnGenerateInvite = document.getElementById('btnGenerateInvite');
  const generatedInviteBox = document.getElementById('generatedInviteBox');
  const inviteUrlInput = document.getElementById('inviteUrlInput');
  const btnCopyInvite = document.getElementById('btnCopyInvite');

  const btnRefreshAudit = document.getElementById('btnRefreshAudit');

  let currentBotUsername = '';

  // Tab switching
  function switchTab(targetTab) {
    tabButtons.forEach(b => b.classList.remove('active'));
    tabContents.forEach(c => c.classList.remove('active'));

    const activeBtn = Array.from(tabButtons).find(b => b.dataset.tab === targetTab);
    if (activeBtn) activeBtn.classList.add('active');
    document.getElementById(targetTab)?.classList.add('active');

    if (targetTab === 'tabAudit') {
      loadAudit();
    } else if (targetTab === 'tabBroadcast') {
      loadUserbotStatus();
      loadBroadcastSegments();
      loadBroadcastCampaigns();
    }
  }

  tabButtons.forEach(btn => {
    btn.addEventListener('click', () => {
      switchTab(btn.dataset.tab);
    });
  });

  // Auth Header Builder
  function getAuthHeaders() {
    const headers = {};
    const tgInitData = tg?.initData || localStorage.getItem('yougile_tg_init_data') || '';
    const storedToken = localStorage.getItem('yougile_admin_token') || '';

    if (tgInitData) {
      headers['X-Telegram-Init-Data'] = tgInitData;
    }
    if (storedToken) {
      headers['X-Admin-Token'] = storedToken;
    }
    return headers;
  }

  function showAuthModal(message = '') {
    if (modalAuth) {
      modalAuth.classList.remove('hidden');
      if (message && authErrorMsg) {
        authErrorMsg.textContent = message;
        authErrorMsg.style.display = 'block';
      }
    }
  }

  function hideAuthModal() {
    if (modalAuth) {
      modalAuth.classList.add('hidden');
      if (authErrorMsg) authErrorMsg.style.display = 'none';
    }
  }

  // API Helper
  async function apiFetch(path, options = {}) {
    options.headers = options.headers || {};
    const authHeaders = getAuthHeaders();
    Object.assign(options.headers, authHeaders);

    if (options.body && typeof options.body === 'object') {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(options.body);
    }

    const res = await fetch(path, options);

    if (res.status === 401 || res.status === 403) {
      const err = await res.json().catch(() => ({ detail: 'Требуется авторизация' }));
      showAuthModal(err.detail || 'Требуется токен администратора или Telegram WebApp');
      throw new Error(err.detail || 'Авторизация отклонена');
    }

    if (!res.ok) {
      const err = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(err.detail || 'API Request failed');
    }

    return res.json();
  }

  // Check Session & Profile
  async function initSession() {
    const tgInit = tg?.initData || localStorage.getItem('yougile_tg_init_data');
    const token = localStorage.getItem('yougile_admin_token');

    if (!tgInit && !token) {
      showAuthModal();
      return false;
    }

    try {
      const me = await apiFetch('/api/me');
      if (me.user) {
        if (adminName) {
          adminName.textContent = me.user.full_name || me.user.username || 'Владелец';
        }
        if (me.bot_username) {
          currentBotUsername = me.bot_username;
        }
        hideAuthModal();
        if (btnLogout && token) {
          btnLogout.style.display = 'inline-block';
        }
        return true;
      }
    } catch (e) {
      showAuthModal(e.message);
      return false;
    }
    return false;
  }

  // Handle Token Submit
  async function handleTokenLogin() {
    const tokenVal = inputAdminToken?.value.trim();
    if (!tokenVal) {
      if (authErrorMsg) {
        authErrorMsg.textContent = 'Пожалуйста, введите Admin Token';
        authErrorMsg.style.display = 'block';
      }
      return;
    }

    localStorage.setItem('yougile_admin_token', tokenVal);
    if (btnSubmitToken) {
      btnSubmitToken.disabled = true;
      btnSubmitToken.textContent = 'Проверка...';
    }

    try {
      const ok = await initSession();
      if (ok) {
        loadUsers();
      }
    } catch (err) {
      if (authErrorMsg) {
        authErrorMsg.textContent = 'Неверный токен администратора';
        authErrorMsg.style.display = 'block';
      }
    } finally {
      if (btnSubmitToken) {
        btnSubmitToken.disabled = false;
        btnSubmitToken.textContent = 'Войти в админку';
      }
    }
  }

  btnSubmitToken?.addEventListener('click', handleTokenLogin);
  inputAdminToken?.addEventListener('keyup', (e) => {
    if (e.key === 'Enter') handleTokenLogin();
  });

  // Logout handler
  btnLogout?.addEventListener('click', () => {
    localStorage.removeItem('yougile_admin_token');
    localStorage.removeItem('yougile_tg_init_data');
    btnLogout.style.display = 'none';
    if (adminName) adminName.textContent = 'Владелец';
    showAuthModal('Вы вышли из сессии');
  });

  // Load Users
  async function loadUsers() {
    try {
      usersList.innerHTML = '<div class="loading-spinner">Загрузка данных...</div>';
      const data = await apiFetch('/api/users');
      renderUsers(data.users || []);
    } catch (e) {
      usersList.innerHTML = `<div class="card"><p style="color:var(--danger-text)">Ошибка загрузки: ${escapeHtml(e.message)}</p></div>`;
    }
  }

  function renderUsers(users) {
    if (users.length === 0) {
      usersList.innerHTML = '<div class="card"><p>Сотрудники пока не добавлены.</p></div>';
      return;
    }

    usersList.innerHTML = users.map(user => {
      const initials = (user.full_name || 'U').split(' ').map(n => n[0]).join('').slice(0, 2).toUpperCase();
      const isOwner = user.role === 'owner';
      const isActive = user.is_active === 1;

      return `
        <div class="user-card" data-tg-id="${user.telegram_id}">
          <div class="user-main">
            <div class="user-avatar">${initials}</div>
            <div class="user-details">
              <h4>${escapeHtml(user.full_name)}</h4>
              <div class="user-meta">
                <span>@${escapeHtml(user.username || '—')}</span>
                <span>ID: ${user.telegram_id}</span>
                <span class="badge-role role-${user.role}">${user.role}</span>
              </div>
            </div>
          </div>
          <div class="user-actions">
            ${isOwner ? '<span class="badge-role role-owner">Владелец</span>' : `
              <select class="role-select" data-user-id="${user.telegram_id}">
                <option value="manager" ${user.role === 'manager' ? 'selected' : ''}>Manager</option>
                <option value="intern" ${user.role === 'intern' ? 'selected' : ''}>Intern</option>
              </select>
              <label class="toggle-switch">
                <input type="checkbox" class="status-toggle" data-user-id="${user.telegram_id}" ${isActive ? 'checked' : ''}>
                <span class="toggle-slider"></span>
              </label>
            `}
          </div>
        </div>
      `;
    }).join('');

    // Attach event listeners for role changes
    document.querySelectorAll('.role-select').forEach(select => {
      select.addEventListener('change', async (e) => {
        const tgId = parseInt(e.target.dataset.userId, 10);
        const newRole = e.target.value;
        try {
          await apiFetch('/api/users/role', {
            method: 'POST',
            body: { telegram_id: tgId, role: newRole }
          });
          loadUsers();
        } catch (err) {
          alert(`Ошибка смены роли: ${err.message}`);
          loadUsers();
        }
      });
    });

    // Attach status toggle listeners
    document.querySelectorAll('.status-toggle').forEach(toggle => {
      toggle.addEventListener('change', async (e) => {
        const tgId = parseInt(e.target.dataset.userId, 10);
        const isActive = e.target.checked;
        try {
          await apiFetch('/api/users/status', {
            method: 'POST',
            body: { telegram_id: tgId, is_active: isActive }
          });
        } catch (err) {
          alert(`Ошибка обновления статуса: ${err.message}`);
          loadUsers();
        }
      });
    });
  }

  // Add User Modal
  btnOpenAddModal?.addEventListener('click', () => {
    modalAddUser.classList.remove('hidden');
  });

  const closeModal = () => modalAddUser.classList.add('hidden');
  btnCloseAddModal?.addEventListener('click', closeModal);
  btnCancelAdd?.addEventListener('click', closeModal);
  modalBackdrop?.addEventListener('click', closeModal);

  btnSaveUser?.addEventListener('click', async () => {
    const tgId = parseInt(document.getElementById('inputTgId').value.trim(), 10);
    const fullName = document.getElementById('inputFullName').value.trim();
    const username = document.getElementById('inputUsername').value.trim();
    const role = document.getElementById('selectRole').value;

    if (!tgId || isNaN(tgId)) {
      alert('Пожалуйста, введите корректный Telegram ID');
      return;
    }
    if (!fullName) {
      alert('Пожалуйста, введите имя сотрудника');
      return;
    }

    try {
      await apiFetch('/api/users/add', {
        method: 'POST',
        body: {
          telegram_id: tgId,
          full_name: fullName,
          username: username || null,
          role: role
        }
      });
      closeModal();
      document.getElementById('inputTgId').value = '';
      document.getElementById('inputFullName').value = '';
      document.getElementById('inputUsername').value = '';
      loadUsers();
    } catch (err) {
      alert(`Ошибка добавления: ${err.message}`);
    }
  });

  // Invites Generator
  btnGenerateInvite?.addEventListener('click', async () => {
    const selectedRole = document.querySelector('input[name="inviteRole"]:checked')?.value || 'manager';
    try {
      btnGenerateInvite.textContent = 'Генерация...';
      const data = await apiFetch('/api/invites', {
        method: 'POST',
        body: { role: selectedRole, duration_hours: 48 }
      });
      
      const inviteUrl = data.invite_url || `https://t.me/${currentBotUsername}?start=${data.invite_param}`;
      inviteUrlInput.value = inviteUrl;
      generatedInviteBox.classList.remove('hidden');
      btnGenerateInvite.textContent = 'Сгенерировать ссылку';
    } catch (err) {
      alert(`Ошибка генерации: ${err.message}`);
      btnGenerateInvite.textContent = 'Сгенерировать ссылку';
    }
  });

  btnCopyInvite?.addEventListener('click', () => {
    inviteUrlInput.select();
    navigator.clipboard?.writeText(inviteUrlInput.value) || document.execCommand('copy');
    btnCopyInvite.textContent = 'Скопировано!';
    setTimeout(() => { btnCopyInvite.textContent = 'Копировать'; }, 2000);
  });

  // INN Search (DaData)
  const inputInnSearch = document.getElementById('inputInnSearch');
  const btnSearchInn = document.getElementById('btnSearchInn');
  const innResultBox = document.getElementById('innResultBox');
  const innDetails = document.getElementById('innDetails');

  async function handleInnSearch() {
    const query = inputInnSearch?.value.trim();
    if (!query) {
      alert('Пожалуйста, введите ИНН или ОГРН');
      return;
    }

    btnSearchInn.disabled = true;
    btnSearchInn.textContent = 'Поиск...';
    innResultBox.classList.remove('hidden');
    innDetails.innerHTML = '<div class="loading-spinner">Запрос данных в DaData...</div>';

    try {
      const res = await apiFetch(`/api/dadata/party?query=${encodeURIComponent(query)}`);
      if (!res.found || !res.party) {
        innDetails.innerHTML = `
          <p style="color:var(--danger-text)">Организация или ИП по запросу «${escapeHtml(query)}» не найдена в DaData.</p>
        `;
        return;
      }

      const p = res.party;
      innDetails.innerHTML = `
        <div style="display:flex; justify-content:space-between; align-items:flex-start; margin-bottom:12px;">
          <div>
            <h3 style="font-size:16px; font-weight:600; margin-bottom:4px; color:var(--text-primary);">${escapeHtml(p.value)}</h3>
            <p style="font-size:12px; color:var(--text-muted);">${escapeHtml(p.full_name || '')}</p>
          </div>
          <span class="badge" style="font-size:11px;">${escapeHtml(p.status)}</span>
        </div>

        <div style="display:grid; grid-template-columns:1fr 1fr; gap:12px; margin-bottom:12px; font-size:13px;">
          <div>
            <span style="color:var(--text-muted); display:block; font-size:11px;">ИНН / КПП</span>
            <strong class="tabular-nums">${escapeHtml(p.inn || '—')}</strong> ${p.kpp ? `/ <span class="tabular-nums">${escapeHtml(p.kpp)}</span>` : ''}
          </div>
          <div>
            <span style="color:var(--text-muted); display:block; font-size:11px;">ОГРН</span>
            <strong class="tabular-nums">${escapeHtml(p.ogrn || '—')}</strong>
          </div>
          <div style="grid-column: span 2;">
            <span style="color:var(--text-muted); display:block; font-size:11px;">Руководитель</span>
            <strong>${escapeHtml(p.leader_name || 'Не указан')}</strong> ${p.leader_post ? `<span style="color:var(--text-muted)">(${escapeHtml(p.leader_post)})</span>` : ''}
          </div>
          <div style="grid-column: span 2;">
            <span style="color:var(--text-muted); display:block; font-size:11px;">Юридический адрес</span>
            <span style="color:var(--text-secondary);">${escapeHtml(p.address || 'Не указан')}</span>
          </div>
          ${p.okved ? `
          <div style="grid-column: span 2;">
            <span style="color:var(--text-muted); display:block; font-size:11px;">Основной ОКВЭД</span>
            <code style="font-size:12px; background:var(--bg-surface-raised); padding:2px 6px; border-radius:4px; border:1px solid var(--border-subtle);">${escapeHtml(p.okved)}</code>
          </div>
          ` : ''}
        </div>
      `;
    } catch (e) {
      innDetails.innerHTML = `<p style="color:var(--danger-text)">Ошибка запроса: ${escapeHtml(e.message)}</p>`;
    } finally {
      btnSearchInn.disabled = false;
      btnSearchInn.textContent = 'Найти';
    }
  }

  btnSearchInn?.addEventListener('click', handleInnSearch);
  inputInnSearch?.addEventListener('keyup', (e) => {
    if (e.key === 'Enter') handleInnSearch();
  });

  // Audit Logs
  async function loadAudit() {
    try {
      auditList.innerHTML = '<div class="loading-spinner">Загрузка...</div>';
      const data = await apiFetch('/api/audit');
      const logs = data.logs || [];
      if (logs.length === 0) {
        auditList.innerHTML = '<div class="card"><p>Лента аудита пуста.</p></div>';
        return;
      }
      auditList.innerHTML = logs.map(log => `
        <div class="audit-item">
          <div class="audit-header">
            <span><strong>${escapeHtml(log.full_name || 'ID ' + log.telegram_id)}</strong> (${escapeHtml(log.role || '—')})</span>
            <span>${new Date(log.timestamp).toLocaleTimeString()}</span>
          </div>
          <div class="audit-payload">${escapeHtml(log.payload || log.action)}</div>
        </div>
      `).join('');
    } catch (err) {
      auditList.innerHTML = `<div class="card"><p style="color:var(--danger-text)">${escapeHtml(err.message)}</p></div>`;
    }
  }

  btnRefreshAudit?.addEventListener('click', loadAudit);

  // ---------------------------------------------------------------------------
  // Userbot Auth & Management
  // ---------------------------------------------------------------------------
  const userbotBadge = document.getElementById('userbotBadge');
  const userbotAuthBox = document.getElementById('userbotAuthBox');
  const userbotProfileBox = document.getElementById('userbotProfileBox');
  const userbotFullName = document.getElementById('userbotFullName');
  const userbotUsername = document.getElementById('userbotUsername');
  const userbotPhone = document.getElementById('userbotPhone');
  const userbotAvatar = document.getElementById('userbotAvatar');

  const inputUserbotPhone = document.getElementById('inputUserbotPhone');
  const btnSendUserbotCode = document.getElementById('btnSendUserbotCode');
  const userbotCodeForm = document.getElementById('userbotCodeForm');
  const inputUserbotCode = document.getElementById('inputUserbotCode');
  const userbot2faGroup = document.getElementById('userbot2faGroup');
  const inputUserbotPassword = document.getElementById('inputUserbotPassword');
  const btnConfirmUserbotAuth = document.getElementById('btnConfirmUserbotAuth');
  const userbotAuthMsg = document.getElementById('userbotAuthMsg');
  const btnDisconnectUserbot = document.getElementById('btnDisconnectUserbot');

  // API Settings Modal Elements
  const btnOpenApiSettings = document.getElementById('btnOpenApiSettings');
  const modalApiSettings = document.getElementById('modalApiSettings');
  const modalApiBackdrop = document.getElementById('modalApiBackdrop');
  const btnCloseApiModal = document.getElementById('btnCloseApiModal');
  const btnCancelApiModal = document.getElementById('btnCancelApiModal');
  const btnSaveApiSettings = document.getElementById('btnSaveApiSettings');
  const inputApiId = document.getElementById('inputApiId');
  const inputApiHash = document.getElementById('inputApiHash');

  // Broadcast Setup Elements
  const selectBroadcastStage = document.getElementById('selectBroadcastStage');
  const segmentStatsHint = document.getElementById('segmentStatsHint');
  const inputBroadcastTemplate = document.getElementById('inputBroadcastTemplate');
  const selectBroadcastDelay = document.getElementById('selectBroadcastDelay');
  const selectBroadcastLimit = document.getElementById('selectBroadcastLimit');
  const btnPreviewBroadcast = document.getElementById('btnPreviewBroadcast');
  const btnStartBroadcast = document.getElementById('btnStartBroadcast');
  const broadcastPreviewBox = document.getElementById('broadcastPreviewBox');
  const previewCountBadge = document.getElementById('previewCountBadge');
  const previewSampleText = document.getElementById('previewSampleText');
  const previewRecipientsList = document.getElementById('previewRecipientsList');

  // Live Progress Card Elements
  const broadcastProgressCard = document.getElementById('broadcastProgressCard');
  const progressCampaignTitle = document.getElementById('progressCampaignTitle');
  const progressCampaignSub = document.getElementById('progressCampaignSub');
  const progressBarFill = document.getElementById('progressBarFill');
  const progressSentCount = document.getElementById('progressSentCount');
  const progressFailedCount = document.getElementById('progressFailedCount');
  const progressTotalCount = document.getElementById('progressTotalCount');
  const btnCancelActiveCampaign = document.getElementById('btnCancelActiveCampaign');

  // History & Logs Modal Elements
  const campaignsHistoryList = document.getElementById('campaignsHistoryList');
  const btnRefreshCampaigns = document.getElementById('btnRefreshCampaigns');
  const modalCampaignLogs = document.getElementById('modalCampaignLogs');
  const modalLogsBackdrop = document.getElementById('modalLogsBackdrop');
  const logsModalTitle = document.getElementById('logsModalTitle');
  const campaignLogsTable = document.getElementById('campaignLogsTable');
  const btnCloseLogsModal = document.getElementById('btnCloseLogsModal');
  const btnCloseLogsModalBtn = document.getElementById('btnCloseLogsModalBtn');

  let currentPendingPhone = '';
  let currentPhoneCodeHash = '';
  let activeCampaignPollTimer = null;
  let activeCampaignId = null;

  async function loadUserbotStatus() {
    try {
      const status = await apiFetch('/api/userbot/status');
      if (status.connected) {
        if (userbotBadge) {
          userbotBadge.className = 'badge badge-success';
          userbotBadge.innerHTML = '<span class="status-dot dot-success"></span> Подключен';
          userbotBadge.style.background = '';
          userbotBadge.style.color = '';
          userbotBadge.style.borderColor = '';
        }
        userbotAuthBox?.classList.add('hidden');
        userbotProfileBox?.classList.remove('hidden');

        if (userbotFullName) userbotFullName.textContent = status.first_name || 'Telegram User';
        if (userbotUsername) userbotUsername.textContent = status.username ? `@${status.username}` : '—';
        if (userbotPhone) userbotPhone.textContent = status.phone || '—';
        if (userbotAvatar) {
          const initials = (status.first_name || 'TG').slice(0, 2).toUpperCase();
          userbotAvatar.textContent = initials;
        }
      } else {
        if (userbotBadge) {
          userbotBadge.className = 'badge badge-muted';
          userbotBadge.innerHTML = '<span class="status-dot dot-muted"></span> Не подключен';
          userbotBadge.style.background = '';
          userbotBadge.style.color = '';
          userbotBadge.style.borderColor = '';
        }
        userbotAuthBox?.classList.remove('hidden');
        userbotProfileBox?.classList.add('hidden');
      }

      if (btnOpenApiSettings) {
        if (!status.credentials_configured) {
          btnOpenApiSettings.style.borderColor = 'var(--warning)';
          btnOpenApiSettings.textContent = 'Настроить API (требуется)';
        } else {
          btnOpenApiSettings.style.borderColor = '';
          btnOpenApiSettings.textContent = 'Параметры API';
        }
      }
    } catch (err) {
      console.error('Failed to load userbot status:', err);
    }
  }

  // Send Code Handler
  btnSendUserbotCode?.addEventListener('click', async () => {
    const phone = inputUserbotPhone?.value.trim();
    if (!phone) {
      showUserbotMsg('Пожалуйста, введите номер телефона', 'error');
      return;
    }

    btnSendUserbotCode.disabled = true;
    btnSendUserbotCode.textContent = 'Отправка...';
    hideUserbotMsg();

    try {
      const res = await apiFetch('/api/userbot/send-code', {
        method: 'POST',
        body: { phone: phone }
      });

      currentPendingPhone = res.phone;
      currentPhoneCodeHash = res.phone_code_hash;

      userbotCodeForm?.classList.remove('hidden');
      inputUserbotCode?.focus();
      showUserbotMsg(res.message || 'Код отправлен в Telegram!', 'success');
    } catch (err) {
      showUserbotMsg(err.message, 'error');
    } finally {
      btnSendUserbotCode.disabled = false;
      btnSendUserbotCode.textContent = 'Получить код';
    }
  });

  // Confirm Sign In Handler
  btnConfirmUserbotAuth?.addEventListener('click', async () => {
    const code = inputUserbotCode?.value.trim();
    const password = inputUserbotPassword?.value.trim();

    if (!code) {
      showUserbotMsg('Введите проверочный код из Telegram', 'error');
      return;
    }

    btnConfirmUserbotAuth.disabled = true;
    btnConfirmUserbotAuth.textContent = 'Вход...';

    try {
      const res = await apiFetch('/api/userbot/sign-in', {
        method: 'POST',
        body: {
          phone: currentPendingPhone,
          code: code,
          phone_code_hash: currentPhoneCodeHash,
          password: password || null
        }
      });

      if (res.needs_2fa) {
        if (userbot2faGroup) userbot2faGroup.style.display = 'block';
        inputUserbotPassword?.focus();
        showUserbotMsg(res.message, 'warning');
        return;
      }

      showUserbotMsg(res.message, 'success');
      userbotCodeForm?.classList.add('hidden');
      loadUserbotStatus();
    } catch (err) {
      showUserbotMsg(err.message, 'error');
    } finally {
      btnConfirmUserbotAuth.disabled = false;
      btnConfirmUserbotAuth.textContent = 'Войти и сохранить сессию';
    }
  });

  // Disconnect Userbot Handler
  btnDisconnectUserbot?.addEventListener('click', async () => {
    if (!confirm('Вы действительно хотите отключить личный аккаунт?')) return;

    try {
      await apiFetch('/api/userbot/disconnect', { method: 'POST' });
      loadUserbotStatus();
    } catch (err) {
      alert(`Ошибка отключения: ${err.message}`);
    }
  });

  function showUserbotMsg(text, type = 'info') {
    if (!userbotAuthMsg) return;
    userbotAuthMsg.textContent = text;
    userbotAuthMsg.style.display = 'block';

    if (type === 'error') {
      userbotAuthMsg.style.background = 'var(--danger-subtle)';
      userbotAuthMsg.style.color = 'var(--danger-text)';
    } else if (type === 'warning') {
      userbotAuthMsg.style.background = 'var(--warning-subtle)';
      userbotAuthMsg.style.color = 'var(--warning-text)';
    } else {
      userbotAuthMsg.style.background = 'var(--success-subtle)';
      userbotAuthMsg.style.color = 'var(--success-text)';
    }
  }

  function hideUserbotMsg() {
    if (userbotAuthMsg) userbotAuthMsg.style.display = 'none';
  }

  // API Settings Modal Handlers
  btnOpenApiSettings?.addEventListener('click', async () => {
    try {
      const s = await apiFetch('/api/userbot/settings');
      if (inputApiId) inputApiId.value = s.api_id || '';
      if (inputApiHash) inputApiHash.value = s.api_hash_configured ? '********' : '';
      modalApiSettings?.classList.remove('hidden');
    } catch (e) {
      modalApiSettings?.classList.remove('hidden');
    }
  });

  const closeApiModal = () => modalApiSettings?.classList.add('hidden');
  btnCloseApiModal?.addEventListener('click', closeApiModal);
  btnCancelApiModal?.addEventListener('click', closeApiModal);
  modalApiBackdrop?.addEventListener('click', closeApiModal);

  btnSaveApiSettings?.addEventListener('click', async () => {
    const rawId = inputApiId?.value.trim();
    const rawHash = inputApiHash?.value.trim();

    const apiId = rawId ? parseInt(rawId, 10) : null;
    const apiHash = rawHash && !rawHash.includes('*') ? rawHash : null;

    try {
      await apiFetch('/api/userbot/settings', {
        method: 'POST',
        body: { api_id: apiId, api_hash: apiHash }
      });
      closeApiModal();
      loadUserbotStatus();
      alert('Ключи Telegram API сохранены!');
    } catch (err) {
      alert(`Ошибка сохранения: ${err.message}`);
    }
  });

  // ---------------------------------------------------------------------------
  // Broadcast Segments & Templates
  // ---------------------------------------------------------------------------
  async function loadBroadcastSegments() {
    try {
      if (segmentStatsHint) segmentStatsHint.textContent = 'Загрузка контактов из YouGile...';
      const data = await apiFetch('/api/broadcast/segments');
      const segments = data.segments || [];

      let totalTasks = 0;
      let totalValid = 0;

      selectBroadcastStage.innerHTML = '';
      const allOption = document.createElement('option');
      allOption.value = 'all';
      allOption.textContent = 'Все этапы воронки';
      selectBroadcastStage.appendChild(allOption);

      segments.forEach(seg => {
        totalTasks += seg.total_tasks;
        totalValid += seg.valid_contacts;

        const opt = document.createElement('option');
        opt.value = seg.id;
        opt.textContent = `${seg.display_name} (${seg.valid_contacts} контактов)`;
        selectBroadcastStage.appendChild(opt);
      });

      allOption.textContent = `Все этапы воронки (${totalValid} контактов)`;
      if (segmentStatsHint) {
        segmentStatsHint.innerHTML = `Доступно для отправки: <strong>${totalValid}</strong> контактов (всего карточек: ${totalTasks})`;
      }
    } catch (err) {
      if (segmentStatsHint) segmentStatsHint.textContent = 'Не удалось загрузить сегменты YouGile';
    }
  }

  // Tag helper buttons
  document.querySelectorAll('.btn-tag').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.preventDefault();
      const tag = btn.dataset.tag;
      if (!inputBroadcastTemplate) return;
      const start = inputBroadcastTemplate.selectionStart || inputBroadcastTemplate.value.length;
      const end = inputBroadcastTemplate.selectionEnd || inputBroadcastTemplate.value.length;
      const text = inputBroadcastTemplate.value;
      inputBroadcastTemplate.value = text.slice(0, start) + tag + text.slice(end);
      inputBroadcastTemplate.focus();
    });
  });

  // Preview Broadcast
  btnPreviewBroadcast?.addEventListener('click', async () => {
    const stageId = selectBroadcastStage?.value;
    const template = inputBroadcastTemplate?.value.trim();

    if (!template) {
      alert('Пожалуйста, напишите текст шаблона');
      return;
    }

    btnPreviewBroadcast.disabled = true;
    btnPreviewBroadcast.textContent = 'Загрузка...';

    try {
      const res = await apiFetch('/api/broadcast/preview', {
        method: 'POST',
        body: { stage_id: stageId, template: template }
      });

      if (previewCountBadge) previewCountBadge.textContent = `${res.total_count} получателей`;
      if (previewSampleText) previewSampleText.textContent = res.sample_message;

      if (previewRecipientsList) {
        previewRecipientsList.innerHTML = (res.recipients || []).slice(0, 5).map(r => `
          <div style="display:flex; justify-content:space-between; align-items:center; padding:6px 10px; background:var(--bg-surface); border:1px solid var(--border-subtle); border-radius:var(--radius-sm);">
            <span>${escapeHtml(r.name)}</span>
            <span style="color:var(--text-muted); font-variant-numeric:tabular-nums; font-size:11px;">${escapeHtml(r.target)} (${r.target_type})</span>
          </div>
        `).join('') + (res.total_count > 5 ? `<div style="color:var(--text-muted); font-size:11px; text-align:center; padding-top:4px;">... и еще ${res.total_count - 5} контактов</div>` : '');
      }

      broadcastPreviewBox?.classList.remove('hidden');
    } catch (err) {
      alert(`Ошибка предпросмотра: ${err.message}`);
    } finally {
      btnPreviewBroadcast.disabled = false;
      btnPreviewBroadcast.textContent = 'Предпросмотр';
    }
  });

  // Start Broadcast Handler
  btnStartBroadcast?.addEventListener('click', async () => {
    const stageId = selectBroadcastStage?.value;
    const template = inputBroadcastTemplate?.value.trim();
    const delayParts = (selectBroadcastDelay?.value || '15-30').split('-');
    const delayMin = parseInt(delayParts[0], 10) || 15;
    const delayMax = parseInt(delayParts[1], 10) || 30;
    const maxBatchSize = parseInt(selectBroadcastLimit?.value || '20', 10);

    if (!template) {
      alert('Пожалуйста, напишите текст шаблона');
      return;
    }

    if (!confirm(`Вы действительно хотите запустить рассылку (пачка до ${maxBatchSize} контактов, пауза ${delayMin}-${delayMax}с)?`)) {
      return;
    }

    btnStartBroadcast.disabled = true;
    btnStartBroadcast.textContent = 'Запуск...';

    try {
      const res = await apiFetch('/api/broadcast/start', {
        method: 'POST',
        body: {
          stage_id: stageId,
          template: template,
          delay_min: delayMin,
          delay_max: delayMax,
          max_batch_size: maxBatchSize
        }
      });

      activeCampaignId = res.campaign_id;
      if (progressCampaignTitle) progressCampaignTitle.textContent = res.title;
      if (progressTotalCount) progressTotalCount.textContent = res.total_recipients;

      broadcastProgressCard?.classList.remove('hidden');
      startCampaignPolling(activeCampaignId);
      loadBroadcastCampaigns();
    } catch (err) {
      alert(`Не удалось запустить: ${err.message}`);
    } finally {
      btnStartBroadcast.disabled = false;
      btnStartBroadcast.textContent = 'Запустить отправку';
    }
  });

  // Live Polling of Active Campaign
  function startCampaignPolling(campaignId) {
    if (activeCampaignPollTimer) clearInterval(activeCampaignPollTimer);

    activeCampaignPollTimer = setInterval(async () => {
      try {
        const res = await apiFetch(`/api/broadcast/campaigns/${campaignId}/logs`);
        const c = res.campaign;

        if (progressSentCount) progressSentCount.textContent = c.sent_count;
        if (progressFailedCount) progressFailedCount.textContent = c.failed_count;
        if (progressTotalCount) progressTotalCount.textContent = c.total_count;

        const total = c.total_count || 1;
        const currentDone = c.sent_count + c.failed_count + (c.skipped_count || 0);
        const pct = Math.min(100, Math.round((currentDone / total) * 100));

        if (progressBarFill) progressBarFill.style.width = `${pct}%`;
        if (progressCampaignSub) {
          progressCampaignSub.textContent = `Статус: ${c.status.toUpperCase()} • Прогресс: ${currentDone}/${total} (${pct}%)`;
        }

        if (c.status === 'completed' || c.status === 'cancelled' || c.status === 'failed' || c.status.startsWith('stopped')) {
          clearInterval(activeCampaignPollTimer);
          activeCampaignPollTimer = null;
          loadBroadcastCampaigns();
          if (btnCancelActiveCampaign) btnCancelActiveCampaign.style.display = 'none';
        } else {
          if (btnCancelActiveCampaign) btnCancelActiveCampaign.style.display = 'inline-block';
        }
      } catch (err) {
        console.error('Polling error:', err);
      }
    }, 2000);
  }

  // Cancel Active Campaign
  btnCancelActiveCampaign?.addEventListener('click', async () => {
    if (!activeCampaignId) return;
    if (!confirm('Остановить текущую рассылку?')) return;

    try {
      await apiFetch(`/api/broadcast/campaigns/${activeCampaignId}/cancel`, { method: 'POST' });
      if (progressCampaignSub) progressCampaignSub.textContent = 'Остановка кампании...';
    } catch (err) {
      alert(`Ошибка остановки: ${err.message}`);
    }
  });

  // Load Campaigns History
  async function loadBroadcastCampaigns() {
    try {
      if (campaignsHistoryList) {
        campaignsHistoryList.innerHTML = '<div class="loading-spinner">Загрузка истории...</div>';
      }
      const data = await apiFetch('/api/broadcast/campaigns');
      const camps = data.campaigns || [];

      if (camps.length === 0) {
        campaignsHistoryList.innerHTML = '<p style="color:var(--text-muted); font-size:13px;">Рассылки еще не запускались.</p>';
        return;
      }

      campaignsHistoryList.innerHTML = camps.map(c => {
        const dateStr = new Date(c.created_at).toLocaleString();
        let statusBadgeClass = 'badge-muted';
        if (c.status === 'completed') statusBadgeClass = 'badge-success';
        if (c.status === 'in_progress') statusBadgeClass = 'badge-warning';
        if (c.status === 'cancelled') statusBadgeClass = 'badge-muted';
        if (c.status === 'failed' || c.status.startsWith('stopped')) statusBadgeClass = 'badge-danger';

        return `
          <div class="user-card" style="padding:10px 14px;">
            <div style="flex:1;">
              <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:4px;">
                <strong style="font-size:13px; font-weight:600; color:var(--text-primary);">${escapeHtml(c.title)}</strong>
                <span class="badge ${statusBadgeClass}">${escapeHtml(c.status)}</span>
              </div>
              <div style="font-size:12px; color:var(--text-muted); display:flex; gap:12px; align-items:center;" class="tabular-nums">
                <span>${dateStr}</span>
                <span>Отправлено: <strong style="color:var(--text-primary);">${c.sent_count}</strong>/${c.total_count}</span>
                ${c.failed_count > 0 ? `<span>Ошибок: <strong style="color:var(--danger-text);">${c.failed_count}</strong></span>` : ''}
              </div>
            </div>
            <button class="btn btn-secondary btn-sm btn-view-logs" data-campaign-id="${c.id}" style="margin-left:8px;">
              Детали
            </button>
          </div>
        `;
      }).join('');

      document.querySelectorAll('.btn-view-logs').forEach(btn => {
        btn.addEventListener('click', () => {
          showCampaignLogs(btn.dataset.campaignId);
        });
      });
    } catch (err) {
      if (campaignsHistoryList) {
        campaignsHistoryList.innerHTML = `<p style="color:var(--danger-text)">Ошибка: ${escapeHtml(err.message)}</p>`;
      }
    }
  }

  btnRefreshCampaigns?.addEventListener('click', loadBroadcastCampaigns);

  // Show Detailed Logs Modal
  async function showCampaignLogs(campaignId) {
    modalCampaignLogs?.classList.remove('hidden');
    if (campaignLogsTable) {
      campaignLogsTable.innerHTML = '<div class="loading-spinner">Загрузка журнала доставки...</div>';
    }

    try {
      const data = await apiFetch(`/api/broadcast/campaigns/${campaignId}/logs`);
      const camp = data.campaign;
      const logs = data.logs || [];

      if (logsModalTitle) logsModalTitle.textContent = `Лог: ${camp.title}`;

      if (logs.length === 0) {
        campaignLogsTable.innerHTML = '<p style="color:var(--text-muted)">Нет записей об отправке.</p>';
        return;
      }

      campaignLogsTable.innerHTML = logs.map(l => {
        const timeStr = new Date(l.sent_at).toLocaleTimeString();
        let badgeClass = 'badge-muted';
        let statusLabel = 'В очереди';
        let dotClass = 'dot-muted';

        if (l.status === 'sent') {
          badgeClass = 'badge-success';
          statusLabel = 'Доставлено';
          dotClass = 'dot-success';
        } else if (l.status === 'failed') {
          badgeClass = 'badge-danger';
          statusLabel = 'Ошибка';
          dotClass = 'dot-danger';
        } else if (l.status === 'skipped') {
          badgeClass = 'badge-warning';
          statusLabel = 'Пропущено';
          dotClass = 'dot-warning';
        }

        return `
          <div style="display:flex; justify-content:space-between; align-items:flex-start; padding:8px 10px; background:var(--bg-surface-raised); border:1px solid var(--border-subtle); border-radius:var(--radius-card);">
            <div>
              <div style="font-size:13px; font-weight:500; color:var(--text-primary);">${escapeHtml(l.recipient_name || 'Без имени')} <span class="tabular-nums" style="color:var(--text-muted); font-size:11px;">(${escapeHtml(l.recipient_target)})</span></div>
              ${l.error_text ? `<div style="color:var(--danger-text); font-size:11px; margin-top:3px;">${escapeHtml(l.error_text)}</div>` : ''}
            </div>
            <div style="text-align:right; font-size:11px; color:var(--text-muted);" class="tabular-nums">
              <span class="badge ${badgeClass}" style="margin-bottom:2px;"><span class="status-dot ${dotClass}"></span> ${statusLabel}</span>
              <div>${timeStr}</div>
            </div>
          </div>
        `;
      }).join('');
    } catch (err) {
      if (campaignLogsTable) {
        campaignLogsTable.innerHTML = `<p style="color:var(--danger-text)">Ошибка загрузки: ${escapeHtml(err.message)}</p>`;
      }
    }
  }

  const closeLogsModal = () => modalCampaignLogs?.classList.add('hidden');
  btnCloseLogsModal?.addEventListener('click', closeLogsModal);
  btnCloseLogsModalBtn?.addEventListener('click', closeLogsModal);
  modalLogsBackdrop?.addEventListener('click', closeLogsModal);

  function escapeHtml(str) {

    if (!str) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  }

  // Startup: verify auth and load initial tab
  initSession().then(authenticated => {
    if (authenticated) {
      if (window.location.hash === '#tabBroadcast' || window.location.search.includes('tab=broadcast')) {
        switchTab('tabBroadcast');
      } else {
        loadUsers();
      }
    }
  });
});
