function getBadgeClass(status) {
  if (status === 'Tersedia') return 'success';
  if (status === 'Dipinjam') return 'warning';
  if (status === 'Kosong') return 'danger';
  return 'info';
}

function openBookModal(mode = 'create', book = null) {
  const modal = document.querySelector('.modal');
  const title = document.getElementById('bookModalTitle');
  const form = document.getElementById('bookForm');
  if (!modal || !title || !form) return;

  title.textContent = mode === 'edit' ? 'Edit Buku' : 'Tambah Buku Baru';
  document.getElementById('bookId').value = book?.id || '';
  document.getElementById('bookIsbn').value = book?.isbn || '';
  document.getElementById('bookTitle').value = book?.title || '';
  document.getElementById('bookAuthor').value = book?.author || '';
  document.getElementById('bookCategory').value = book?.category || '';
  document.getElementById('bookStatus').value = book?.status || '';
  document.getElementById('bookStock').value = book?.stock ?? 0;
  document.getElementById('bookFormStatus').textContent = '';
  form.dataset.mode = mode;
  modal.classList.add('open');
}

function closeBookModal() {
  document.querySelector('.modal')?.classList.remove('open');
  document.getElementById('bookForm')?.reset();
  document.getElementById('bookId').value = '';
}

document.addEventListener('DOMContentLoaded', () => {
  if (!window.elibraryHasRole('admin')) return;

  const searchInput = document.getElementById('bookSearch');
  const modal = document.querySelector('.modal');
  const form = document.getElementById('bookForm');
  const bookTableBody = document.querySelector('#bookTable tbody');
  let books = [];

  const renderBookTable = () => {
    const keyword = searchInput.value.trim().toLocaleLowerCase('id-ID');
    const filteredBooks = books.filter((book) =>
      [book.title, book.author, book.category, book.isbn, book.id]
        .some((value) => String(value).toLocaleLowerCase('id-ID').includes(keyword))
    );
    const fragment = document.createDocumentFragment();
    filteredBooks.forEach((book) => {
      const row = document.createElement('tr');
      row.dataset.row = '';
      [book.id, book.isbn, book.title, book.author, book.category].forEach((value) => {
        const cell = document.createElement('td');
        cell.textContent = value;
        row.appendChild(cell);
      });
      const statusCell = document.createElement('td');
      const badge = document.createElement('span');
      badge.className = `badge ${getBadgeClass(book.status)}`;
      badge.textContent = book.status;
      statusCell.appendChild(badge);
      row.appendChild(statusCell);

      const stockCell = document.createElement('td');
      stockCell.textContent = book.stock;
      row.appendChild(stockCell);

      const actionsCell = document.createElement('td');
      actionsCell.className = 'row-actions';
      const editButton = document.createElement('button');
      editButton.className = 'text-btn';
      editButton.type = 'button';
      editButton.dataset.bookEdit = book.id;
      editButton.textContent = 'Edit';
      const deleteButton = document.createElement('button');
      deleteButton.className = 'text-btn danger';
      deleteButton.type = 'button';
      deleteButton.dataset.bookDelete = book.id;
      deleteButton.textContent = 'Hapus';
      actionsCell.append(editButton, deleteButton);
      row.appendChild(actionsCell);
      fragment.appendChild(row);
    });
    bookTableBody.replaceChildren(fragment);
  };

  const loadBooks = async () => {
    try {
      const result = await window.elibraryApi.request('/api/books');
      books = result.books;
      renderBookTable();
    } catch (error) {
      window.alert(`Gagal memuat data buku: ${error.message}`);
    }
  };

  loadBooks();
  document.querySelector('[data-open-modal]')?.addEventListener('click', () => openBookModal());
  document.querySelector('[data-close-modal]')?.addEventListener('click', closeBookModal);
  modal?.addEventListener('click', (event) => {
    if (event.target === modal) closeBookModal();
  });
  searchInput?.addEventListener('input', renderBookTable);

  bookTableBody.addEventListener('click', async (event) => {
    const button = event.target instanceof Element
      ? event.target.closest('[data-book-edit], [data-book-delete]')
      : null;
    if (!button) return;

    if (button.hasAttribute('data-book-edit')) {
      const book = books.find((item) => item.id === button.dataset.bookEdit);
      if (book) openBookModal('edit', book);
      return;
    }

    const book = books.find((item) => item.id === button.dataset.bookDelete);
    if (!book || !window.confirm(`Hapus buku ${book.title}?`)) return;
    try {
      await window.elibraryApi.request(`/api/books/${encodeURIComponent(book.id)}`, { method: 'DELETE' });
      await loadBooks();
    } catch (error) {
      window.alert(`Buku gagal dihapus: ${error.message}`);
    }
  });

  document.getElementById('exportBookTable')?.addEventListener('click', () => {
    window.exportTableToCsv(document.getElementById('bookTable'), 'data-master-buku.csv');
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const id = document.getElementById('bookId').value.trim();
    const payload = {
      isbn: document.getElementById('bookIsbn').value.trim(),
      title: document.getElementById('bookTitle').value.trim(),
      author: document.getElementById('bookAuthor').value.trim(),
      category: document.getElementById('bookCategory').value.trim(),
      status: document.getElementById('bookStatus').value.trim(),
      stock: Number(document.getElementById('bookStock').value)
    };
    const status = document.getElementById('bookFormStatus');
    try {
      await window.elibraryApi.request(
        id ? `/api/books/${encodeURIComponent(id)}` : '/api/books',
        { method: id ? 'PUT' : 'POST', body: JSON.stringify(payload) }
      );
      await loadBooks();
      closeBookModal();
    } catch (error) {
      status.textContent = error.message;
      status.style.color = '#b91c1c';
    }
  });
});
