function renderMemberTable(members) {
  const tbody = document.querySelector('#memberTable tbody');
  const fragment = document.createDocumentFragment();
  members.forEach((member) => {
    const row = document.createElement('tr');
    row.dataset.row = '';
    [member.id, member.name, member.phone, member.email, member.address].forEach((value) => {
      const cell = document.createElement('td');
      cell.textContent = value;
      row.appendChild(cell);
    });
    fragment.appendChild(row);
  });
  tbody.replaceChildren(fragment);
}

document.addEventListener('DOMContentLoaded', () => {
  if (!window.elibraryHasRole('admin')) return;
  const form = document.querySelector('#memberForm');
  const status = document.querySelector('#memberFormStatus');
  const search = document.querySelector('[data-table-search]');
  let members = [];

  const render = () => {
    const keyword = search.value.trim().toLocaleLowerCase('id-ID');
    renderMemberTable(members.filter((member) =>
      [member.id, member.name, member.phone, member.email, member.address]
        .some((value) => String(value).toLocaleLowerCase('id-ID').includes(keyword))
    ));
  };
  const loadMembers = async () => {
    try {
      const result = await window.elibraryApi.request('/api/members');
      members = result.members;
      render();
    } catch (error) {
      status.textContent = `Gagal memuat daftar anggota: ${error.message}`;
      status.style.color = '#b91c1c';
    }
  };
  loadMembers();
  search.addEventListener('input', render);

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    const payload = {
      name: document.querySelector('#memberName').value.trim(),
      phone: document.querySelector('#memberPhone').value.trim(),
      email: document.querySelector('#memberEmail').value.trim(),
      address: document.querySelector('#memberAddress').value.trim()
    };
    try {
      const result = await window.elibraryApi.request('/api/members', {
        method: 'POST',
        body: JSON.stringify(payload)
      });
      await loadMembers();
      form.reset();
      status.textContent = `Pendaftaran berhasil. ID anggota: ${result.memberId}`;
      status.style.color = '#15803d';
    } catch (error) {
      status.textContent = `Pendaftaran gagal: ${error.message}`;
      status.style.color = '#b91c1c';
    }
  });
});
