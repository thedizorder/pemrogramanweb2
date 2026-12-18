(function() {
  const TOKEN_KEY = 'elibrary_api_token';
  const USER_KEY = 'elibrary_api_user';

  async function request(path, options = {}) {
    const headers = new Headers(options.headers || {});
    headers.set('Accept', 'application/json');
    if (options.body !== undefined) headers.set('Content-Type', 'application/json');
    const token = localStorage.getItem(TOKEN_KEY);
    if (token) headers.set('Authorization', `Bearer ${token}`);

    let response;
    try {
      response = await fetch(path, { ...options, headers });
    } catch (error) {
      throw new Error('Backend tidak dapat dihubungi. Jalankan server dengan python server.py.');
    }

    const contentType = response.headers.get('content-type') || '';
    const responseBody = await response.text();
    let payload;
    try {
      payload = JSON.parse(responseBody);
    } catch (error) {
      if (contentType.includes('text/html') || /^\s*</.test(responseBody)) {
        throw new Error(
          `Backend mengembalikan halaman HTML (HTTP ${response.status}), bukan JSON. ` +
          'Jalankan python server.py dan buka http://localhost:8000; jangan gunakan Live Server.'
        );
      }
      throw new Error(`Respons backend tidak valid (HTTP ${response.status}, ${contentType || 'tipe konten tidak diketahui'}).`);
    }
    if (!response.ok) {
      const backendError = payload && payload.error;
      const message = typeof backendError === 'string'
        ? backendError
        : backendError && typeof backendError.message === 'string'
          ? backendError.message
          : backendError
            ? JSON.stringify(backendError)
            : 'Permintaan gagal diproses.';
      throw new Error(message);
    }
    return payload;
  }

  window.elibraryApi = {
    request,
    login: async (email, password, role) => {
      const result = await request('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify({ email, password, role })
      });
      localStorage.setItem(TOKEN_KEY, result.token);
      localStorage.setItem(USER_KEY, JSON.stringify(result.user));
      return result.user;
    },
    logout: async () => {
      try {
        await request('/api/auth/logout', { method: 'POST', body: '{}' });
      } finally {
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(USER_KEY);
      }
    },
    currentUser: () => {
      try {
        return JSON.parse(localStorage.getItem(USER_KEY) || 'null');
      } catch (error) {
        return null;
      }
    },
    hasRole: (role) => {
      const user = window.elibraryApi.currentUser();
      return Boolean(localStorage.getItem(TOKEN_KEY) && user && user.role === role);
    },
    isSignedIn: () => Boolean(localStorage.getItem(TOKEN_KEY)),
    setUser: (user) => localStorage.setItem(USER_KEY, JSON.stringify(user)),
    clearSession: () => {
      localStorage.removeItem(TOKEN_KEY);
      localStorage.removeItem(USER_KEY);
    }
  };
})();
