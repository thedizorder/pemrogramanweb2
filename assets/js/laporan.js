document.addEventListener('DOMContentLoaded', async () => {
  if (!window.elibraryHasRole('admin')) return;
  const printButton = document.querySelector('#printButton');
  const exportButton = document.querySelector('#exportButton');
  const filterButton = document.querySelector('#filterPeriodButton');
  const reportTable = document.querySelector('#reportTable');
  let reports = [];
  let reportData;
  let monthIndex = 0;

  const formatMonth = (value) => {
    const [year, month] = value.split('-').map(Number);
    return new Intl.DateTimeFormat('id-ID', { month: 'long', year: 'numeric' })
      .format(new Date(year, month - 1, 1));
  };
  const renderReportTable = () => {
    const month = reports[monthIndex];
    const body = reportTable.querySelector('tbody');
    const fragment = document.createDocumentFragment();
    if (month) {
      [
        ['Rekap Peminjaman', `${month.loans} transaksi`, 'Tuntas', 'success'],
        ['Pengembalian', `${month.returned} transaksi`, 'Tercatat', 'info'],
        ['Peminjaman Terlambat', `${month.overdue} transaksi`, month.overdue ? 'Perlu fokus' : 'Baik', month.overdue ? 'warning' : 'success']
      ].forEach(([type, value, state, badgeClass]) => {
        const row = document.createElement('tr');
        row.dataset.row = '';
        [type, formatMonth(month.month), value].forEach((text) => {
          const cell = document.createElement('td');
          cell.textContent = text;
          row.appendChild(cell);
        });
        const statusCell = document.createElement('td');
        const badge = document.createElement('span');
        badge.className = `badge ${badgeClass}`;
        badge.textContent = state;
        statusCell.appendChild(badge);
        row.appendChild(statusCell);
        fragment.appendChild(row);
      });
    }
    body.replaceChildren(fragment);
    filterButton.textContent = month ? `Filter Bulan (${formatMonth(month.month)})` : 'Belum ada transaksi';
    filterButton.disabled = reports.length < 2;
  };

  try {
    reportData = await window.elibraryApi.request('/api/reports');
    reports = reportData.reports;
    document.getElementById('reportTotalLoans').textContent = reportData.totalLoans.toLocaleString('id-ID');
    document.getElementById('reportReturned').textContent = reportData.totalReturned.toLocaleString('id-ID');
    document.getElementById('reportOverdue').textContent = reportData.overdue.toLocaleString('id-ID');
    document.getElementById('reportTopCategory').textContent = reportData.categories[0]?.category || '—';
    renderReportTable();
  } catch (error) {
    window.alert(`Gagal memuat laporan: ${error.message}`);
  }

  if (filterButton) {
    filterButton.addEventListener('click', () => {
      if (!reports.length) return;
      monthIndex = (monthIndex + 1) % reports.length;
      renderReportTable();
    });
  }
  printButton?.addEventListener('click', () => window.print());
  exportButton?.addEventListener('click', () => {
    window.exportTableToCsv(reportTable, `laporan-${reports[monthIndex]?.month || 'perpustakaan'}.csv`);
  });
});
