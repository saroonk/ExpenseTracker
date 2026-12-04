document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('.helptext, .form-text ul').forEach((el) => {
        el.classList.add('small');
    });

    const sidebar = document.getElementById('appSidebar');
    const toggleBtn = document.getElementById('sidebarToggle');
    const closeBtn = document.getElementById('sidebarClose');
    const backdrop = document.getElementById('sidebarBackdrop');

    if (!sidebar || !toggleBtn || !backdrop) {
        return;
    }

    const desktopQuery = window.matchMedia('(min-width: 768px)');

    const setSidebarState = (open) => {
        const isOpen = Boolean(open) && !desktopQuery.matches;
        sidebar.classList.toggle('is-open', isOpen);
        backdrop.classList.toggle('is-open', isOpen);
        document.body.classList.toggle('sidebar-open', isOpen);
        toggleBtn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
    };

    toggleBtn.addEventListener('click', () => {
        const isCurrentlyOpen = sidebar.classList.contains('is-open');
        setSidebarState(!isCurrentlyOpen);
    });

    if (closeBtn) {
        closeBtn.addEventListener('click', () => {
            setSidebarState(false);
            toggleBtn.focus();
        });
    }

    backdrop.addEventListener('click', () => {
        setSidebarState(false);
    });

    sidebar.querySelectorAll('.sidebar-link[href]').forEach((link) => {
        link.addEventListener('click', () => {
            setSidebarState(false);
        });
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && sidebar.classList.contains('is-open')) {
            setSidebarState(false);
            toggleBtn.focus();
        }
    });

    desktopQuery.addEventListener('change', (event) => {
        if (event.matches) {
            setSidebarState(false);
        }
    });

    document.querySelectorAll('form[data-prevent-double-submit="true"]').forEach((form) => {
        form.addEventListener('submit', (event) => {
            if (form.dataset.submitted === 'true') {
                event.preventDefault();
                return;
            }
            form.dataset.submitted = 'true';
            const submitBtn = form.querySelector('button[type="submit"]');
            if (submitBtn) {
                submitBtn.disabled = true;
            }
        });
    });

    window.addEventListener('pageshow', (event) => {
        if (!event.persisted) {
            return;
        }
        document.querySelectorAll('form[data-prevent-double-submit="true"]').forEach((form) => {
            delete form.dataset.submitted;
            const submitBtn = form.querySelector('button[type="submit"]');
            if (submitBtn) {
                submitBtn.disabled = false;
            }
        });
    });

    initDashboardCharts();
});

function initDashboardCharts() {
    const dataEl = document.getElementById('category-chart-data');
    if (!dataEl || typeof Chart === 'undefined') {
        return;
    }

    let chartData;
    try {
        chartData = JSON.parse(dataEl.textContent);
    } catch {
        return;
    }

    const labels = Array.isArray(chartData.labels) ? chartData.labels : [];
    const values = Array.isArray(chartData.values) ? chartData.values : [];
    if (labels.length === 0 || values.length === 0) {
        return;
    }

    const palette = [
        '#1f4e79',
        '#2f6ea2',
        '#4c8cbf',
        '#76a9d4',
        '#9ec2e2',
        '#64748b',
    ];
    const colors = labels.map((_, index) => palette[index % palette.length]);

    const formatINR = (amount) =>
        new Intl.NumberFormat('en-IN', {
            style: 'currency',
            currency: 'INR',
            minimumFractionDigits: 2,
            maximumFractionDigits: 2,
        }).format(amount);

    const doughnutCanvas = document.getElementById('categoryDoughnutChart');
    if (doughnutCanvas) {
        new Chart(doughnutCanvas, {
            type: 'doughnut',
            data: {
                labels,
                datasets: [
                    {
                        data: values,
                        backgroundColor: colors,
                        borderColor: '#ffffff',
                        borderWidth: 2,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '62%',
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            boxWidth: 12,
                            padding: 14,
                            color: '#111827',
                        },
                    },
                    tooltip: {
                        callbacks: {
                            label: (context) => `${context.label}: ${formatINR(context.parsed)}`,
                        },
                    },
                },
            },
        });
    }

    const barCanvas = document.getElementById('categoryBarChart');
    if (barCanvas) {
        new Chart(barCanvas, {
            type: 'bar',
            data: {
                labels,
                datasets: [
                    {
                        label: 'Amount Spent',
                        data: values,
                        backgroundColor: '#1f4e79',
                        borderRadius: 4,
                        maxBarThickness: 44,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                plugins: {
                    legend: {
                        display: false,
                    },
                    tooltip: {
                        callbacks: {
                            label: (context) => formatINR(context.parsed.y),
                        },
                    },
                },
                scales: {
                    x: {
                        grid: {
                            display: false,
                        },
                        ticks: {
                            color: '#5c6676',
                        },
                    },
                    y: {
                        beginAtZero: true,
                        grid: {
                            color: '#e2e6ec',
                        },
                        ticks: {
                            color: '#5c6676',
                            callback: (value) => formatINR(value),
                        },
                    },
                },
            },
        });
    }
}
