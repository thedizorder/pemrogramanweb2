document.addEventListener('DOMContentLoaded', () => {
  if (!window.elibraryHasRole('member')) return;
  const form = document.getElementById('memberLoanRequestForm');
  const bookSelect = document.getElementById('requestBook');
  const status = document.getElementById('memberRequestStatus');
  const tableBody = document.querySelector('#memberRequestTable tbody');
  let books = [];
  let requests = [];

  const setStatus = (message, isError = false) => {
    status.textContent = message;
    status.style.color = isError ? '#b91c1c' : '#15803d';
  };
  const renderBooks = () => {
    bookSelect.replaceChildren(new Option('Pilih buku', ''));
    books.forEach((book) => {
      const waiting = requests.filter((request) =>
        request.bookId === book.id && request.status === 'Menunggu'
      ).length;
      const available = Number(book.stock) - waiting;
      const option = new Option(
        `${book.title} — ${book.category} (stok tersedia: ${Math.max(available, 0)})`,
        book.id
      );
      option.disabled = !Number.isInteger(Number(book.stock)) || available <= 0 || book.status === 'Kosong';
      bookSelect.add(option);
    });
  };
  const renderRequests = () => {
    const fragment = document.createDocumentFragment();
    requests.forEach((request) => {
      const row = document.createElement('tr');
      [
        request.bookTitle,
        request.requestedAt ? new Date(request.requestedAt).toLocaleDateString('id-ID') : '',
        `${request.loanDays} hari`
      ].forEach((value) => {
        const cell = document.createElement('td');
        cell.textContent = value;
        row.appendChild(cell);
      });
      const statusCell = document.createElement('td');
      const badge = document.createElement('span');
      badge.className = `badge ${request.status === 'Menunggu' ? 'warning' : request.status === 'Disetujui' ? 'success' : 'danger'}`;
      badge.textContent = request.status;
      statusCell.appendChild(badge);
      row.appendChild(statusCell);
      fragment.appendChild(row);
    });
    tableBody.replaceChildren(fragment);
  };
  const loadData = async () => {
    const [bookResult, requestResult] = await Promise.all([
      window.elibraryApi.request('/api/books'),
      window.elibraryApi.request('/api/requests')
    ]);
    books = bookResult.books;
    requests = requestResult.requests;
    renderBooks();
    renderRequests();
  };
  loadData().catch((error) => {
    setStatus(`Tidak dapat memuat portal anggota: ${error.message}`, true);
    form.querySelector('button[type="submit"]').disabled = true;
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    try {
      await window.elibraryApi.request('/api/requests', {
        method: 'POST',
        body: JSON.stringify({
          bookId: bookSelect.value,
          loanDays: Number(document.getElementById('requestLoanDays').value)
        })
      });
      form.reset();
      await loadData();
      setStatus('Permintaan terkirim dan sedang menunggu konfirmasi admin.');
    } catch (error) {
      setStatus(`Permintaan gagal disimpan: ${error.message}`, true);
    }
  });
});
