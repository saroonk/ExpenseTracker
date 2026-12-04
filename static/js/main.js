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

    const desktopQuery = window.matchMedia('(min-width: 992px)');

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
    initDynamicExpenseFilters();
    initPasswordToggles();
    initAutoDismissAlerts();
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
        '#38594E',
        '#78968A',
        '#9BB3A9',
        '#C0CFC8',
        '#526D64',
        '#858A87',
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
                        borderColor: '#FFFFFF',
                        borderWidth: 2,
                    },
                ],
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: '64%',
                plugins: {
                    legend: {
                        position: 'bottom',
                        labels: {
                            boxWidth: 11,
                            usePointStyle: true,
                            pointStyle: 'circle',
                            padding: 14,
                            color: '#202321',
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
                        backgroundColor: '#78968A',
                        hoverBackgroundColor: '#38594E',
                        borderRadius: 8,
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
                            color: '#858A87',
                        },
                    },
                    y: {
                        beginAtZero: true,
                        grid: {
                            color: '#ECEBE6',
                        },
                        ticks: {
                            color: '#858A87',
                            callback: (value) => formatINR(value),
                        },
                    },
                },
            },
        });
    }
}

function initDynamicExpenseFilters() {
    const filterForm = document.getElementById('expenseFilterForm');
    const resultsContainer = document.getElementById('expenseResults');
    if (!filterForm || !resultsContainer) {
        return;
    }

    const searchInput = document.getElementById('id_search');
    const categorySelect = document.getElementById('id_category');
    const fromDateInput = document.getElementById('id_from_date');
    const toDateInput = document.getElementById('id_to_date');
    const subtitleEl = document.getElementById('expenseListSubtitle');
    const loadingEl = document.getElementById('expenseFilterLoading');
    const networkErrorEl = document.getElementById('expenseFilterNetworkError');

    const endpoint =
        resultsContainer.dataset.endpoint ||
        filterForm.getAttribute('action') ||
        window.location.pathname;

    let debounceTimer = null;
    let activeController = null;
    let latestRequestSeq = 0;

    const buildFilterQuery = (pageNumber = null) => {
        const params = new URLSearchParams();
        const searchVal = searchInput ? searchInput.value.trim() : '';
        const categoryVal = categorySelect ? categorySelect.value : '';
        const fromDateVal = fromDateInput ? fromDateInput.value : '';
        const toDateVal = toDateInput ? toDateInput.value : '';

        if (searchVal) {
            params.set('search', searchVal);
        }
        if (categoryVal) {
            params.set('category', categoryVal);
        }
        if (fromDateVal) {
            params.set('from_date', fromDateVal);
        }
        if (toDateVal) {
            params.set('to_date', toDateVal);
        }
        if (pageNumber) {
            params.set('page', pageNumber);
        }
        return params.toString();
    };

    const setLoading = (isLoading) => {
        resultsContainer.classList.toggle('is-loading', isLoading);
        if (loadingEl) {
            loadingEl.classList.toggle('d-none', !isLoading);
        }
    };

    const fetchAndUpdate = async (queryString, historyMode = 'replace') => {
        latestRequestSeq += 1;
        const requestSeq = latestRequestSeq;

        if (activeController) {
            activeController.abort();
        }
        activeController = new AbortController();

        const targetUrl = queryString ? `${endpoint}?${queryString}` : endpoint;
        if (historyMode === 'push') {
            window.history.pushState({ query: queryString }, '', targetUrl);
        } else if (historyMode === 'replace') {
            window.history.replaceState({ query: queryString }, '', targetUrl);
        }

        if (networkErrorEl) {
            networkErrorEl.classList.add('d-none');
        }
        setLoading(true);

        try {
            const response = await fetch(targetUrl, {
                method: 'GET',
                headers: { 'X-Requested-With': 'XMLHttpRequest' },
                credentials: 'same-origin',
                signal: activeController.signal,
            });

            if (response.redirected && response.url.includes('/accounts/login/')) {
                window.location.assign(response.url);
                return;
            }
            if (!response.ok) {
                throw new Error(`HTTP ${response.status}`);
            }

            const html = await response.text();
            if (requestSeq !== latestRequestSeq) {
                return;
            }

            resultsContainer.innerHTML = html;
            const inner = resultsContainer.querySelector('.expense-results-inner');
            if (inner && subtitleEl && inner.dataset.subtitle) {
                subtitleEl.textContent = inner.dataset.subtitle;
            }
        } catch (error) {
            if (error.name === 'AbortError') {
                return;
            }
            if (requestSeq === latestRequestSeq && networkErrorEl) {
                networkErrorEl.classList.remove('d-none');
            }
        } finally {
            if (requestSeq === latestRequestSeq) {
                setLoading(false);
            }
        }
    };

    filterForm.addEventListener('submit', (event) => {
        event.preventDefault();
        clearTimeout(debounceTimer);
        fetchAndUpdate(buildFilterQuery(), 'replace');
    });

    if (searchInput) {
        searchInput.addEventListener('input', () => {
            clearTimeout(debounceTimer);
            debounceTimer = setTimeout(() => {
                fetchAndUpdate(buildFilterQuery(), 'replace');
            }, 350);
        });
    }

    [categorySelect, fromDateInput, toDateInput].forEach((input) => {
        if (input) {
            input.addEventListener('change', () => {
                clearTimeout(debounceTimer);
                fetchAndUpdate(buildFilterQuery(), 'replace');
            });
        }
    });

    document.addEventListener('click', (event) => {
        const clearLink = event.target.closest('.js-clear-filters');
        if (clearLink) {
            event.preventDefault();
            clearTimeout(debounceTimer);
            if (searchInput) {
                searchInput.value = '';
            }
            if (categorySelect) {
                categorySelect.value = '';
            }
            if (fromDateInput) {
                fromDateInput.value = '';
            }
            if (toDateInput) {
                toDateInput.value = '';
            }
            fetchAndUpdate('', 'push');
            return;
        }

        const pageLink = event.target.closest('#expenseResults .pagination a.page-link');
        if (pageLink) {
            event.preventDefault();
            clearTimeout(debounceTimer);
            const url = new URL(pageLink.href, window.location.origin);
            const query = url.search.replace(/^\?/, '');
            fetchAndUpdate(query, 'push');
        }
    });

    window.addEventListener('popstate', () => {
        const params = new URLSearchParams(window.location.search);
        if (searchInput) {
            searchInput.value = params.get('search') || '';
        }
        if (categorySelect) {
            categorySelect.value = params.get('category') || '';
        }
        if (fromDateInput) {
            fromDateInput.value = params.get('from_date') || '';
        }
        if (toDateInput) {
            toDateInput.value = params.get('to_date') || '';
        }
        fetchAndUpdate(params.toString(), 'none');
    });
}

function initPasswordToggles() {
    document.querySelectorAll('[data-toggle-password]').forEach((button) => {
        button.addEventListener('click', () => {
            const targetId = button.getAttribute('data-toggle-password');
            const input = targetId ? document.getElementById(targetId) : null;
            if (!input) {
                return;
            }
            const show = input.type === 'password';
            input.type = show ? 'text' : 'password';
            button.setAttribute('aria-pressed', show ? 'true' : 'false');
            button.setAttribute('aria-label', show ? 'Hide password' : 'Show password');
            const icon = button.querySelector('i');
            if (icon) {
                icon.classList.toggle('fa-eye', !show);
                icon.classList.toggle('fa-eye-slash', show);
            }
        });
    });
}

function initAutoDismissAlerts() {
    if (typeof bootstrap === 'undefined' || !bootstrap.Alert) {
        return;
    }
    document.querySelectorAll('.app-alert[data-auto-dismiss="true"]').forEach((alertEl) => {
        window.setTimeout(() => {
            bootstrap.Alert.getOrCreateInstance(alertEl).close();
        }, 4500);
    });
}
