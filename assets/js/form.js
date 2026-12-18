function setFormStatus(message, isError = false) {
  const status = document.querySelector('#formStatus');
  if (!status) return;
  status.textContent = message;
  status.style.color = isError ? '#b91c1c' : '#15803d';
}

document.addEventListener('DOMContentLoaded', () => {
  if (!window.elibraryHasRole('admin')) return;

  const form = document.querySelector('#loanForm');
  if (!form) return;
  const memberField = document.querySelector('#memberId');
  const memberDetails = document.querySelector('#memberDetails');
  const bookField = document.querySelector('#bookId');
  const categoryField = document.querySelector('#category');
  const loanDateField = document.querySelector('#loanDate');
  const loanDaysField = document.querySelector('#loanDays');
  const dueDateField = document.querySelector('#dueDate');
  const feeField = document.querySelector('#dendaValue');
  const requestTableBody = document.querySelector('#loanRequestTable tbody');
  const requestAdminStatus = document.querySelector('#requestAdminStatus');
  let members = [];
  let books = [];

  const localDateValue = (date) => {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    return `${year}-${month}-${day}`;
  };
  const updateDueDate = () => {
    if (!loanDateField.value || !loanDaysField.value) {
      dueDateField.value = '';
      return;
    }
    const [year, month, day] = loanDateField.value.split('-').map(Number);
    const dueDate = new Date(year, month - 1, day);
    dueDate.setDate(dueDate.getDate() + Number(loanDaysField.value));
    dueDateField.value = localDateValue(dueDate);
  };
  const updateFee = () => {
    feeField.textContent = `Rp ${(Number(loanDaysField.value || 0) * 2500).toLocaleString('id-ID')}`;
  };
  const populateSelections = (requests) => {
    memberField.replaceChildren(new Option('Pilih anggota terdaftar', ''));
    bookField.replaceChildren(new Option('Pilih buku dari Data Master', ''));
    members.forEach((member) => {
      memberField.add(new Option(`${member.id} — ${member.name}`, member.id));
    });
    books.forEach((book) => {
      const reserved = requests.filter((request) =>
        request.bookId === book.id && request.status === 'Menunggu'
      ).length;
      const availableStock = Number(book.stock) - reserved;
      const option = new Option(
        `${book.id} — ${book.title} (${book.status}; tersedia ${Math.max(availableStock, 0)} dari ${book.stock})`,
        book.id
      );
      option.disabled = availableStock <= 0 || book.status === 'Kosong';
      bookField.add(option);
    });
  };
  const renderLoanRequests = (requests) => {
    const fragment = document.createDocumentFragment();
    requests.forEach((request) => {
      const row = document.createElement('tr');
      [
        request.memberName,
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

      const actionCell = document.createElement('td');
      actionCell.className = 'row-actions';
      if (request.status === 'Menunggu') {
        const approveButton = document.createElement('button');
        approveButton.className = 'text-btn';
        approveButton.type = 'button';
        approveButton.dataset.requestStatus = 'Disetujui';
        approveButton.dataset.requestId = request.id;
        approveButton.textContent = 'Konfirmasi';
        const rejectButton = document.createElement('button');
        rejectButton.className = 'text-btn danger';
        rejectButton.type = 'button';
        rejectButton.dataset.requestStatus = 'Ditolak';
        rejectButton.dataset.requestId = request.id;
        rejectButton.textContent = 'Tolak';
        actionCell.append(approveButton, rejectButton);
      } else {
        actionCell.textContent = '—';
      }
      row.appendChild(actionCell);
      fragment.appendChild(row);
    });
    requestTableBody.replaceChildren(fragment);
  };
  const loadData = async () => {
    const [memberResult, bookResult, requestResult] = await Promise.all([
      window.elibraryApi.request('/api/members'),
      window.elibraryApi.request('/api/books'),
      window.elibraryApi.request('/api/requests')
    ]);
    members = memberResult.members;
    books = bookResult.books;
    populateSelections(requestResult.requests);
    renderLoanRequests(requestResult.requests);
  };

  loadData().catch((error) => {
    setFormStatus(`Gagal memuat data peminjaman: ${error.message}`, true);
    requestAdminStatus.textContent = `Gagal memuat permintaan: ${error.message}`;
    requestAdminStatus.style.color = '#b91c1c';
  });

  requestTableBody.addEventListener('click', async (event) => {
    const button = event.target instanceof Element
      ? event.target.closest('[data-request-status]')
      : null;
    if (!button) return;
    try {
      await window.elibraryApi.request(`/api/requests/${encodeURIComponent(button.dataset.requestId)}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: button.dataset.requestStatus })
      });
      await loadData();
      requestAdminStatus.textContent = `Permintaan berhasil ${button.dataset.requestStatus === 'Disetujui' ? 'dikonfirmasi' : 'ditolak'}.`;
      requestAdminStatus.style.color = '#15803d';
    } catch (error) {
      requestAdminStatus.textContent = `Gagal memproses permintaan: ${error.message}`;
      requestAdminStatus.style.color = '#b91c1c';
    }
  });

  memberField.addEventListener('change', () => {
    const member = members.find((item) => item.id === memberField.value);
    memberDetails.textContent = member ? `${member.phone} · ${member.email}` : 'Belum ada anggota terpilih.';
  });
  bookField.addEventListener('change', () => {
    const book = books.find((item) => item.id === bookField.value);
    categoryField.value = book ? book.category : '';
  });
  loanDateField.value = localDateValue(new Date());
  updateDueDate();
  updateFee();
  loanDateField.addEventListener('input', updateDueDate);
  loanDaysField.addEventListener('input', () => {
    updateDueDate();
    updateFee();
  });
  form.addEventListener('reset', () => {
    window.setTimeout(() => {
      memberDetails.textContent = 'Belum ada anggota terpilih.';
      categoryField.value = '';
      loanDateField.value = localDateValue(new Date());
      updateDueDate();
      updateFee();
    });
  });
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const member = members.find((item) => item.id === memberField.value);
    const book = books.find((item) => item.id === bookField.value);
    if (!member || !book) {
      setFormStatus('Pilih anggota terdaftar dan buku yang masih tersedia.', true);
      return;
    }
    try {
      const result = await window.elibraryApi.request('/api/loans', {
        method: 'POST',
        body: JSON.stringify({
          memberId: member.id,
          bookId: book.id,
          loanDate: loanDateField.value,
          dueDate: dueDateField.value,
          loanDays: Number(loanDaysField.value)
        })
      });
      setFormStatus(`Peminjaman ${result.loanId} berhasil disimpan.`);
      await loadData();
      form.reset();
    } catch (error) {
      setFormStatus(`Peminjaman gagal disimpan: ${error.message}`, true);
    }
  });
});
