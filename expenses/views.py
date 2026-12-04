import calendar
import csv
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.core.cache import cache
from django.core.paginator import Paginator
from django.db import IntegrityError
from django.db.models import Count, ProtectedError, Sum
from django.db.models.functions import Coalesce
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods, require_POST
from django.views.decorators.vary import vary_on_headers

from .forms import (
    CategoryForm,
    ExpenseFilterForm,
    ExpenseForm,
    LoginForm,
    RegisterForm,
)
from .models import Category, Expense

LOGIN_RATE_LIMIT = 10
LOGIN_RATE_WINDOW_SECONDS = 60
CSV_FORMULA_PREFIXES = ('=', '+', '-', '@', '\t', '\r')


def _sanitize_csv_cell(value):
    text = '' if value is None else str(value)
    if text and (text[0] in CSV_FORMULA_PREFIXES or text.lstrip(' ').startswith(CSV_FORMULA_PREFIXES)):
        return f"'{text}"
    return text


def _format_csv_date(value):
    return f"\t{value.strftime('%d-%b-%y')}" if value else ''


def _format_csv_datetime(value):
    if not value:
        return ''
    dt = timezone.localtime(value) if timezone.is_aware(value) else value
    return dt.strftime('%d %b %Y, %I:%M %p')


def _get_filtered_expenses(request):
    filter_form = ExpenseFilterForm(request.GET)
    active_filters = []

    if filter_form.is_valid():
        expenses_qs = (
            Expense.objects.filter(user=request.user)
            .select_related('category')
            .order_by('-date', '-created_at')
        )
        search = filter_form.cleaned_data.get('search')
        category = filter_form.cleaned_data.get('category')
        from_date = filter_form.cleaned_data.get('from_date')
        to_date = filter_form.cleaned_data.get('to_date')

        if search:
            expenses_qs = expenses_qs.filter(title__icontains=search)
            active_filters.append({'label': 'Search', 'value': search})
        if category is not None:
            expenses_qs = expenses_qs.filter(category_id=category.pk)
            active_filters.append({'label': 'Category', 'value': category.name})
        if from_date is not None:
            expenses_qs = expenses_qs.filter(date__gte=from_date)
            active_filters.append({'label': 'From', 'value': from_date.strftime('%d %b %Y')})
        if to_date is not None:
            expenses_qs = expenses_qs.filter(date__lte=to_date)
            active_filters.append({'label': 'To', 'value': to_date.strftime('%d %b %Y')})
    else:
        expenses_qs = Expense.objects.none()

    return expenses_qs, filter_form, active_filters


def _get_client_ip(request):
    return request.META.get('REMOTE_ADDR') or 'unknown'


def _is_login_rate_limited(request):
    cache_key = f'login_rate_limit:{_get_client_ip(request)}'
    if cache.add(cache_key, 1, timeout=LOGIN_RATE_WINDOW_SECONDS):
        return False
    try:
        request_count = cache.incr(cache_key)
    except ValueError:
        cache.set(cache_key, 1, timeout=LOGIN_RATE_WINDOW_SECONDS)
        return False
    return request_count > LOGIN_RATE_LIMIT


def _safe_next_url(request, candidate):
    if candidate and url_has_allowed_host_and_scheme(
        url=candidate,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return candidate
    return None


def register(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            return redirect('dashboard')
    else:
        form = RegisterForm()

    return render(request, 'registration/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')

    next_url = request.POST.get('next') or request.GET.get('next') or ''

    if request.method == 'POST':
        if _is_login_rate_limited(request):
            form = LoginForm(request)
            response = render(
                request,
                'registration/login.html',
                {
                    'form': form,
                    'next': next_url,
                    'rate_limit_error': (
                        'Too many login requests were made. '
                        'Please try again after a minute.'
                    ),
                },
                status=429,
            )
            response['Retry-After'] = str(LOGIN_RATE_WINDOW_SECONDS)
            return response

        form = LoginForm(request, data=request.POST)
        if form.is_valid():
            user = authenticate(
                request,
                username=form.cleaned_data['username'],
                password=form.cleaned_data['password'],
            )
            if user is not None:
                login(request, user)
                redirect_to = _safe_next_url(request, next_url)
                return redirect(redirect_to or 'dashboard')
    else:
        form = LoginForm(request)

    return render(
        request,
        'registration/login.html',
        {'form': form, 'next': next_url},
    )


@require_POST
def logout_view(request):
    logout(request)
    return redirect('login')


@login_required
def dashboard(request):
    today = timezone.localdate()
    month_start = today.replace(day=1)
    _, last_day = calendar.monthrange(today.year, today.month)
    month_end = today.replace(day=last_day)

    monthly_expenses = Expense.objects.filter(
        user=request.user,
        date__gte=month_start,
        date__lte=month_end,
    )

    monthly_summary = monthly_expenses.aggregate(
        total_spent=Coalesce(Sum('amount'), Decimal('0.00')),
        expense_count=Count('id'),
    )

    category_breakdown = list(
        monthly_expenses.values('category__name')
        .annotate(total=Sum('amount'))
        .order_by('-total', 'category__name')
    )

    recent_expenses = list(
        Expense.objects.filter(user=request.user)
        .select_related('category')
        .order_by('-date', '-created_at')[:5]
    )

    chart_data = {
        'labels': [item['category__name'] for item in category_breakdown],
        'values': [float(item['total']) for item in category_breakdown],
    }

    return render(
        request,
        'dashboard.html',
        {
            'page_title': 'Dashboard',
            'current_month_label': today.strftime('%B %Y'),
            'total_spent': monthly_summary['total_spent'],
            'expense_count': monthly_summary['expense_count'],
            'category_breakdown': category_breakdown,
            'recent_expenses': recent_expenses,
            'chart_data': chart_data,
        },
    )


@login_required
@vary_on_headers('X-Requested-With')
def expense_list(request):
    expenses_qs, filter_form, active_filters = _get_filtered_expenses(request)

    paginator = Paginator(expenses_qs, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    query_params = request.GET.copy()
    query_params.pop('page', None)
    filter_query = query_params.urlencode()

    template_name = (
        'expenses/partials/expense_results.html'
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        else 'expenses/expense_list.html'
    )

    return render(
        request,
        template_name,
        {
            'page_title': 'Expenses',
            'page_obj': page_obj,
            'expenses': page_obj,
            'filter_form': filter_form,
            'active_filters': active_filters,
            'has_active_filters': bool(active_filters),
            'filter_query': filter_query,
        },
    )


@login_required
def expense_export_csv(request):
    expenses_qs, _, _ = _get_filtered_expenses(request)
    today_str = timezone.localdate().strftime('%Y-%m-%d')
    filename = f'expenses_{today_str}.csv'

    response = HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    response['X-Content-Type-Options'] = 'nosniff'
    response.write('\ufeff')

    writer = csv.writer(response)
    writer.writerow(['Expense Title', 'Category', 'Amount', 'Date', 'Note', 'Created At'])

    for expense in expenses_qs.iterator(chunk_size=500):
        writer.writerow([
            _sanitize_csv_cell(expense.title),
            _sanitize_csv_cell(expense.category.name),
            f'{expense.amount:.2f}',
            _format_csv_date(expense.date),
            _sanitize_csv_cell(expense.note),
            _format_csv_datetime(expense.created_at),
        ])

    return response


def _handle_expense_form(request, expense=None):
    is_edit = expense is not None
    if request.method == 'POST':
        form = ExpenseForm(request.POST, instance=expense)
        if form.is_valid():
            saved_expense = form.save(commit=False)
            saved_expense.user = request.user
            try:
                saved_expense.save()
            except IntegrityError:
                form.add_error(
                    None,
                    'Unable to save this expense. Please verify your entries and try again.',
                )
            else:
                action = 'updated' if is_edit else 'added'
                messages.success(request, f'Expense {action} successfully.')
                return redirect('expense_list')
        messages.error(request, 'Please correct the errors below.')
    else:
        form = ExpenseForm(instance=expense)

    return render(
        request,
        'expenses/expense_form.html',
        {
            'form': form,
            'expense': expense,
            'page_title': 'Edit Expense' if is_edit else 'Add Expense',
            'is_edit': is_edit,
        },
    )


@login_required
def expense_create(request):
    return _handle_expense_form(request)


@login_required
def expense_edit(request, pk):
    expense = get_object_or_404(Expense, pk=pk, user=request.user)
    return _handle_expense_form(request, expense=expense)


@login_required
@require_http_methods(['GET', 'POST'])
def expense_delete(request, pk):
    expense = get_object_or_404(Expense, pk=pk, user=request.user)
    if request.method == 'POST':
        try:
            expense.delete()
        except IntegrityError:
            messages.error(request, 'This expense could not be deleted right now.')
            return redirect('expense_list')
        messages.success(request, 'Expense deleted successfully.')
        return redirect('expense_list')

    return render(
        request,
        'expenses/expense_confirm_delete.html',
        {
            'expense': expense,
            'page_title': 'Delete Expense',
        },
    )


@login_required
def category_list(request):
    categories = (
        Category.objects.annotate(expense_count=Count('expenses'))
        .order_by('name')
    )
    return render(
        request,
        'expenses/category_list.html',
        {
            'page_title': 'Categories',
            'categories': categories,
        },
    )


def _handle_category_form(request, category=None):
    is_edit = category is not None
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            try:
                form.save()
            except IntegrityError:
                form.add_error(
                    None,
                    'Unable to save this category. Please check the name and try again.',
                )
            else:
                action = 'updated' if is_edit else 'added'
                messages.success(request, f'Category {action} successfully.')
                return redirect('category_list')
        messages.error(request, 'Please correct the errors below.')
    else:
        form = CategoryForm(instance=category)

    return render(
        request,
        'expenses/category_form.html',
        {
            'form': form,
            'category': category,
            'page_title': 'Edit Category' if is_edit else 'Add Category',
            'is_edit': is_edit,
        },
    )


@login_required
def category_create(request):
    return _handle_category_form(request)


@login_required
def category_edit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    return _handle_category_form(request, category=category)


@login_required
@require_http_methods(['GET', 'POST'])
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    expense_count = category.expenses.count()

    if request.method == 'POST':
        if expense_count > 0:
            messages.error(
                request,
                f'Cannot delete "{category.name}" while {expense_count} expense(s) are using it.',
            )
            return redirect('category_list')
        try:
            category.delete()
        except ProtectedError:
            messages.error(
                request,
                f'Cannot delete "{category.name}" while expenses are using it.',
            )
            return redirect('category_list')
        messages.success(request, 'Category deleted successfully.')
        return redirect('category_list')

    return render(
        request,
        'expenses/category_confirm_delete.html',
        {
            'category': category,
            'expense_count': expense_count,
            'page_title': 'Delete Category',
        },
    )
