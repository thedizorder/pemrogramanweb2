document.addEventListener('DOMContentLoaded', async () => {
  if (!window.elibraryHasRole('admin')) return;
  try {
    const data = await window.elibraryApi.request('/api/dashboard');
    document.getElementById('dashboardTotalBooks').textContent = data.totalBooks.toLocaleString('id-ID');
    document.getElementById('dashboardBookTitles').textContent = `${data.totalTitles} judul buku`;
    document.getElementById('dashboardMembers').textContent = data.activeMembers.toLocaleString('id-ID');
    document.getElementById('dashboardLoans').textContent = data.activeLoans.toLocaleString('id-ID');
    document.getElementById('dashboardDueSoon').textContent = data.dueSoon.toLocaleString('id-ID');
    document.getElementById('dashboardOverdue').textContent = data.overdue.toLocaleString('id-ID');

    const monthLabels = data.monthly.map((item) => {
      const [year, month] = item.month.split('-').map(Number);
      return new Intl.DateTimeFormat('id-ID', { month: 'short', year: 'numeric' })
        .format(new Date(year, month - 1, 1));
    });
    document.getElementById('dashboardMonth').textContent = monthLabels.at(-1) || 'Belum ada transaksi';

    const totalByCategory = data.categories.reduce((total, item) => total + item.count, 0);
    const categoryNames = data.categories.map((item) => item.category);
    const categoryValues = data.categories.map((item) => item.count);
    const topCategory = data.categories[0];
    document.getElementById('dashboardCategoryPercent').textContent = totalByCategory
      ? `${Math.round(topCategory.count / totalByCategory * 100)}%`
      : '0%';
    document.getElementById('dashboardCategoryName').textContent = topCategory?.category || 'Kategori';
    const categoryList = document.querySelector('.category-list');
    const colors = ['#2563eb', '#14b8a7', '#f59e0b', '#cbd5e1'];
    const categoryItems = data.categories.slice(0, 4).map((item, index) => {
      const row = document.createElement('div');
      row.className = 'category-item';
      const label = document.createElement('div');
      label.className = 'category-left';
      const dot = document.createElement('span');
      dot.className = 'legend-dot';
      dot.style.backgroundColor = colors[index % colors.length];
      const name = document.createElement('span');
      name.textContent = item.category;
      const count = document.createElement('strong');
      count.textContent = item.count.toLocaleString('id-ID');
      label.append(dot, name);
      row.append(label, count);
      return row;
    });
    categoryList.replaceChildren(...categoryItems);

    if (typeof Chart !== 'undefined') {
      const trendCanvas = document.getElementById('trendChart');
      new Chart(trendCanvas, {
        type: 'line',
        data: {
          labels: monthLabels,
          datasets: [
            {
              label: 'Dipinjam',
              data: data.monthly.map((item) => item.borrowed),
              borderColor: '#2563eb',
              backgroundColor: 'rgba(37, 99, 235, 0.1)',
              fill: true,
              tension: 0.35
            },
            {
              label: 'Dikembalikan',
              data: data.monthly.map((item) => item.returned),
              borderColor: '#14b8a7',
              backgroundColor: 'rgba(20, 184, 167, 0.08)',
              fill: true,
              tension: 0.35
            }
          ]
        },
        options: {
          maintainAspectRatio: false,
          responsive: true,
          plugins: { legend: { display: false } },
          scales: { y: { beginAtZero: true } }
        }
      });

      new Chart(document.getElementById('categoryChart'), {
        type: 'doughnut',
        data: {
          labels: categoryNames,
          datasets: [{ data: categoryValues, backgroundColor: colors, borderWidth: 0 }]
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: '65%',
          plugins: { legend: { display: false } }
        }
      });
    }
  } catch (error) {
    window.alert(`Gagal memuat ringkasan dashboard: ${error.message}`);
  }
});
