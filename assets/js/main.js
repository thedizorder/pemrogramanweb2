window.elibraryHasRole = (role) => window.elibraryApi.hasRole(role);

function showStatus(id, message, isError = true) {
  const status = document.getElementById(id);
  if (!status) return;
  status.textContent = message;
  status.style.color = isError ? '#b91c1c' : '#15803d';
}

function initLoginPage() {
  const tabs = document.querySelectorAll('[data-login-tab]');
  const panels = document.querySelectorAll('[data-login-panel]');

  if (window.elibraryApi.isSignedIn()) {
    const user = window.elibraryApi.currentUser();
    window.location.href = user?.role === 'member' ? 'pages/member.html' : 'pages/dashboard.html';
    return;
  }

  tabs.forEach((tab) => {
    tab.addEventListener('click', () => {
      tabs.forEach((item) => {
        const selected = item === tab;
        item.classList.toggle('active', selected);
        item.setAttribute('aria-selected', String(selected));
      });
      panels.forEach((panel) => {
        panel.hidden = panel.dataset.loginPanel !== tab.dataset.loginTab;
      });
    });
  });

  document.getElementById('loginForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const email = document.getElementById('email').value.trim();
    const password = document.getElementById('password').value;
    try {
      await window.elibraryApi.login(email, password, 'admin');
      window.location.href = 'pages/dashboard.html';
    } catch (error) {
      showStatus('loginStatus', error.message);
    }
  });

  document.getElementById('memberLoginForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const email = document.getElementById('memberLoginEmail').value.trim();
    const password = document.getElementById('memberLoginPassword').value;
    try {
      await window.elibraryApi.login(email, password, 'member');
      window.location.href = 'pages/member.html';
    } catch (error) {
      showStatus('memberLoginStatus', error.message);
    }
  });

  document.getElementById('memberRegisterForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const form = event.currentTarget;
    if (!form.reportValidity()) return;
    const payload = {
      name: document.getElementById('registerName').value.trim(),
      phone: document.getElementById('registerPhone').value.trim(),
      email: document.getElementById('registerEmail').value.trim(),
      address: document.getElementById('registerAddress').value.trim(),
      password: document.getElementById('registerPassword').value
    };
    try {
      const result = await window.elibraryApi.request('/api/auth/register', {
        method: 'POST',
        body: JSON.stringify(payload)
      });
      const message = `Pendaftaran berhasil. ID anggota: ${result.memberId}. Silakan masuk.`;
      showStatus('memberRegisterStatus', message, false);
      form.reset();
      document.querySelector('[data-login-tab="member"]').click();
      showStatus('memberLoginStatus', message, false);
    } catch (error) {
      showStatus('memberRegisterStatus', error.message);
    }
  });

  const mascots = document.querySelectorAll('.login-mascot');
  const passwordFields = document.querySelectorAll('#password, #memberLoginPassword, #registerPassword');
  const updateMascotPasswordAnimation = (activeField = document.activeElement) => {
    const isPasswordActive = Array.from(passwordFields).includes(activeField);
    const isPeeking = isPasswordActive && Boolean(activeField.value);
    document.querySelector('.login-mascots')?.classList.toggle('password-active', isPasswordActive);
    document.querySelector('.login-mascots')?.classList.toggle('password-peek', isPeeking);
  };
  passwordFields.forEach((field) => {
    field.addEventListener('focus', () => updateMascotPasswordAnimation(field));
    field.addEventListener('input', () => updateMascotPasswordAnimation(field));
    field.addEventListener('blur', () => updateMascotPasswordAnimation());
  });
  document.addEventListener('pointermove', (event) => {
    mascots.forEach((mascot) => {
      const bounds = mascot.getBoundingClientRect();
      const deltaX = event.clientX - (bounds.left + bounds.width / 2);
      const deltaY = event.clientY - (bounds.top + bounds.height / 2);
      const angle = Math.atan2(deltaY, deltaX);
      const distance = Math.min(3, Math.hypot(deltaX, deltaY) / 35);
      mascot.style.setProperty('--eye-x', `${Math.cos(angle) * distance}px`);
      mascot.style.setProperty('--eye-y', `${Math.sin(angle) * distance}px`);
    });
  });
}

async function initProtectedPages() {
  if (!window.elibraryApi.isSignedIn()) {
    window.location.href = '../index.html';
    return false;
  }

  let user;
  try {
    const result = await window.elibraryApi.request('/api/auth/me');
    user = result.user;
    window.elibraryApi.setUser(user);
  } catch (error) {
    window.elibraryApi.clearSession();
    window.location.href = '../index.html';
    return false;
  }

  const currentPage = document.body.dataset.page;
  if (currentPage === 'member-portal' && user.role !== 'member') {
    window.location.href = 'dashboard.html';
    return false;
  }
  if (currentPage !== 'member-portal' && user.role !== 'admin') {
    window.location.href = 'member.html';
    return false;
  }

  const userBadge = document.querySelector('[data-user-name]');
  if (userBadge) userBadge.textContent = user.name;

  const logoutButton = document.querySelector('[data-logout]');
  if (logoutButton) {
    logoutButton.addEventListener('click', async () => {
      try {
        await window.elibraryApi.logout();
      } catch (error) {
        window.alert(`Sesi lokal dihapus, tetapi server gagal logout: ${error.message}`);
      }
      window.location.href = '../index.html';
    });
  }
  return true;
}

function escapeCsvValue(value) {
  const normalized = value == null ? '' : String(value).trim();
  return `"${normalized.replace(/"/g, '""')}"`;
}

function downloadCsvFile(filename, csvContent) {
  const blob = new Blob([csvContent], { type: 'text/csv;charset=utf-8;' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  URL.revokeObjectURL(url);
}

window.exportTableToCsv = function(table, filename = 'export.csv') {
  if (!table) return;
  const rows = Array.from(table.querySelectorAll('tr'));
  const csv = rows.map((row) => {
    const cells = Array.from(row.querySelectorAll('th, td'));
    return cells.map((cell) => escapeCsvValue(cell.textContent)).join(',');
  }).join('\n');
  downloadCsvFile(filename, csv);
};

window.exportDataArrayToCsv = function(data, filename = 'export.csv') {
  if (!Array.isArray(data) || !data.length) return;
  const columns = Object.keys(data[0]);
  const csvRows = [
    columns.map((column) => escapeCsvValue(column)).join(','),
    ...data.map((row) => columns.map((column) => escapeCsvValue(row[column])).join(','))
  ];
  downloadCsvFile(filename, csvRows.join('\n'));
};

document.addEventListener('DOMContentLoaded', async () => {
  const currentPage = document.body.dataset.page;
  if (currentPage === 'login') {
    initLoginPage();
    return;
  }

  if (['dashboard', 'data-master', 'form', 'peminjam', 'anggota', 'laporan', 'member-portal'].includes(currentPage)) {
    if (!await initProtectedPages()) return;
  }

  const sidebar = document.querySelector('.sidebar');
  document.querySelectorAll('[data-sidebar-toggle]').forEach((button) => {
    button.addEventListener('click', () => sidebar?.classList.toggle('open'));
  });
  document.querySelectorAll('.nav-link').forEach((link) => {
    if (link.dataset.page === currentPage) link.classList.add('active');
  });

  const dashboardExportButton = document.querySelector('[data-download-report]');
  if (dashboardExportButton) {
    dashboardExportButton.addEventListener('click', async () => {
      try {
        const { reports } = await window.elibraryApi.request('/api/reports');
        window.exportDataArrayToCsv(reports, 'laporan-perpustakaan.csv');
      } catch (error) {
        window.alert(`Gagal mengunduh laporan: ${error.message}`);
      }
    });
  }
  const dashboardAddButton = document.querySelector('[data-add-transaction]');
  if (dashboardAddButton) {
    dashboardAddButton.addEventListener('click', () => {
      window.location.href = 'form.html';
    });
  }
});
