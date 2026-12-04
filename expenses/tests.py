import csv
from datetime import date, datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
import io
import json
import re
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.core.cache import cache
from django.db import IntegrityError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Category, Expense
from .templatetags.currency_filters import inr
from .views import _format_csv_date, _format_csv_datetime

User = get_user_model()


class AuthenticationTests(TestCase):
    def setUp(self):
        cache.clear()
        self.password = 'LedgerOak-92!'
        self.user = User.objects.create_user(
            username='alice',
            password=self.password,
        )
        self.login_url = reverse('login')
        self.register_url = reverse('register')
        self.logout_url = reverse('logout')
        self.dashboard_url = reverse('dashboard')

    def test_successful_registration(self):
        response = self.client.post(self.register_url, {
            'username': 'bob',
            'password1': 'CedarTrail-47!',
            'password2': 'CedarTrail-47!',
        })
        self.assertRedirects(response, self.dashboard_url)
        user = User.objects.get(username='bob')
        self.assertTrue(user.check_password('CedarTrail-47!'))
        follow = self.client.get(self.dashboard_url)
        self.assertEqual(follow.status_code, 200)

    def test_duplicate_username_rejected(self):
        response = self.client.post(self.register_url, {
            'username': 'alice',
            'password1': 'CedarTrail-47!',
            'password2': 'CedarTrail-47!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'already exists')
        self.assertEqual(User.objects.filter(username='alice').count(), 1)

    def test_password_mismatch(self):
        response = self.client.post(self.register_url, {
            'username': 'carol',
            'password1': 'CedarTrail-47!',
            'password2': 'DifferentPass-88!',
        })
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username='carol').exists())
        self.assertTrue(response.context['form'].errors)

    def test_successful_login(self):
        response = self.client.post(self.login_url, {
            'username': 'alice',
            'password': self.password,
        })
        self.assertRedirects(response, self.dashboard_url)

    def test_invalid_login(self):
        response = self.client.post(self.login_url, {
            'username': 'alice',
            'password': 'not-the-right-password',
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Those credentials did not match')

    def test_successful_logout(self):
        self.client.login(username='alice', password=self.password)
        response = self.client.post(self.logout_url)
        self.assertRedirects(response, self.login_url)
        protected = self.client.get(self.dashboard_url)
        self.assertRedirects(protected, f'{self.login_url}?next={self.dashboard_url}')

    def test_logout_rejects_get(self):
        self.client.login(username='alice', password=self.password)
        response = self.client.get(self.logout_url)
        self.assertEqual(response.status_code, 405)

    def test_protected_page_redirects_anonymous_users(self):
        response = self.client.get(self.dashboard_url)
        self.assertRedirects(response, f'{self.login_url}?next={self.dashboard_url}')

    def test_authenticated_user_redirected_from_login(self):
        self.client.login(username='alice', password=self.password)
        response = self.client.get(self.login_url)
        self.assertRedirects(response, self.dashboard_url)

    def test_authenticated_user_redirected_from_register(self):
        self.client.login(username='alice', password=self.password)
        response = self.client.get(self.register_url)
        self.assertRedirects(response, self.dashboard_url)

    def test_login_honors_safe_next_parameter(self):
        response = self.client.post(
            f'{self.login_url}?next={self.dashboard_url}',
            {'username': 'alice', 'password': self.password, 'next': self.dashboard_url},
        )
        self.assertRedirects(response, self.dashboard_url)

    def test_login_rejects_unsafe_next_parameter(self):
        response = self.client.post(self.login_url, {
            'username': 'alice',
            'password': self.password,
            'next': 'https://evil.example/phish',
        })
        self.assertRedirects(response, self.dashboard_url)


class LayoutAndNavigationTests(TestCase):
    def setUp(self):
        self.password = 'LedgerOak-92!'
        self.user = User.objects.create_user(
            username='alice',
            password=self.password,
        )
        self.login_url = reverse('login')
        self.register_url = reverse('register')
        self.logout_url = reverse('logout')
        self.dashboard_url = reverse('dashboard')
        self.expense_list_url = reverse('expense_list')

    def test_expense_list_requires_authentication(self):
        response = self.client.get(self.expense_list_url)
        self.assertRedirects(
            response,
            f'{self.login_url}?next={self.expense_list_url}',
        )

    def test_authenticated_dashboard_renders_layout_and_active_nav(self):
        self.client.login(username='alice', password=self.password)
        response = self.client.get(self.dashboard_url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'base.html')
        self.assertTemplateUsed(response, 'includes/sidebar.html')
        self.assertTemplateUsed(response, 'includes/navbar.html')
        self.assertTemplateUsed(response, 'dashboard.html')
        self.assertContains(response, 'id="appSidebar"')
        self.assertContains(response, 'id="sidebarToggle"')
        self.assertContains(response, 'alice')
        self.assertContains(response, f'action="{self.logout_url}"')
        self.assertContains(response, 'csrfmiddlewaretoken')
        self.assertContains(response, f'href="{self.dashboard_url}"')
        self.assertContains(response, f'href="{self.expense_list_url}"')
        self.assertContains(response, 'sidebar-link is-active')
        self.assertContains(response, 'aria-current="page"')
        self.assertContains(response, '/static/css/style.css')
        self.assertContains(response, '/static/js/main.js')
        self.assertContains(response, 'bootstrap@5.3')
        self.assertContains(response, 'font-awesome/6.4')

    def test_authenticated_expense_list_renders_layout_and_active_nav(self):
        self.client.login(username='alice', password=self.password)
        response = self.client.get(self.expense_list_url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'base.html')
        self.assertTemplateUsed(response, 'includes/sidebar.html')
        self.assertTemplateUsed(response, 'includes/navbar.html')
        self.assertTemplateUsed(response, 'expenses/expense_list.html')
        self.assertContains(response, '<h1 class="topbar-title">Expenses</h1>', html=True)
        self.assertContains(response, 'aria-current="page"')

    def test_auth_pages_exclude_authenticated_sidebar_and_navbar(self):
        for url in (self.login_url, self.register_url):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            self.assertTemplateNotUsed(response, 'includes/sidebar.html')
            self.assertTemplateNotUsed(response, 'includes/navbar.html')
            self.assertNotContains(response, 'id="appSidebar"')
            self.assertNotContains(response, 'id="sidebarToggle"')

    def test_static_files_are_discoverable(self):
        self.assertIsNotNone(finders.find('css/style.css'))
        self.assertIsNotNone(finders.find('js/main.js'))
        favicon_path = finders.find('images/favicon.svg')
        self.assertIsNotNone(favicon_path)
        with open(favicon_path, encoding='utf-8') as f:
            svg_content = f.read()
        self.assertIn('<svg', svg_content)
        self.assertIn('>ET<', svg_content)

    def test_favicon_and_auth_password_toggle_rendered(self):
        login_resp = self.client.get(self.login_url)
        self.assertContains(login_resp, '/static/images/favicon.svg?v=2')
        self.assertContains(login_resp, 'data-toggle-password=')
        reg_resp = self.client.get(self.register_url)
        self.assertContains(reg_resp, '/static/images/favicon.svg?v=2')
        self.assertContains(reg_resp, 'data-toggle-password=')

    def test_expense_add_and_edit_forms_render_inline_validation_hooks(self):
        self.client.login(username='alice', password=self.password)
        add_resp = self.client.get(reverse('expense_create'))
        self.assertEqual(add_resp.status_code, 200)
        self.assertContains(add_resp, 'id="expenseForm"')
        for field_name in ('title', 'amount', 'date', 'category', 'note'):
            self.assertContains(add_resp, f'data-feedback-for="{field_name}"')
        self.assertNotContains(add_resp, 'field-error-msg')

        bad_resp = self.client.post(reverse('expense_create'), {
            'title': '   ',
            'amount': '-10',
            'category': '',
            'date': 'invalid',
            'note': '',
        })
        self.assertEqual(bad_resp.status_code, 200)
        self.assertContains(bad_resp, 'field-error-msg')

        food = Category.objects.get(name='Food')
        expense = Expense.objects.create(
            user=User.objects.get(username='alice'),
            title='Lunch',
            amount=Decimal('100.00'),
            category=food,
            date=timezone.localdate(),
        )
        edit_resp = self.client.get(reverse('expense_edit', args=[expense.pk]))
        self.assertEqual(edit_resp.status_code, 200)
        self.assertContains(edit_resp, 'id="expenseForm"')
        for field_name in ('title', 'amount', 'date', 'category', 'note'):
            self.assertContains(edit_resp, f'data-feedback-for="{field_name}"')


class ExpenseCRUDTests(TestCase):
    def setUp(self):
        self.password = 'LedgerOak-92!'
        self.alice = User.objects.create_user(username='alice', password=self.password)
        self.bob = User.objects.create_user(username='bob', password=self.password)
        self.food = Category.objects.get(name='Food')
        self.transport = Category.objects.get(name='Transport')
        self.login_url = reverse('login')
        self.list_url = reverse('expense_list')
        self.create_url = reverse('expense_create')

    def _create_expense(self, user, **overrides):
        data = {
            'user': user,
            'title': 'Lunch',
            'amount': Decimal('250.00'),
            'category': self.food,
            'date': timezone.localdate(),
            'note': '',
        }
        data.update(overrides)
        return Expense.objects.create(**data)

    def test_unauthenticated_access_redirects_to_login(self):
        expense = self._create_expense(self.alice)
        urls = [
            self.list_url,
            self.create_url,
            reverse('expense_edit', args=[expense.pk]),
            reverse('expense_delete', args=[expense.pk]),
        ]
        for url in urls:
            response = self.client.get(url)
            self.assertRedirects(response, f'{self.login_url}?next={url}')

    def test_create_expense_valid_historical_and_empty_note(self):
        self.client.login(username='alice', password=self.password)
        past_date = (timezone.localdate() - timedelta(days=10)).isoformat()
        response = self.client.post(self.create_url, {
            'title': '  Metro Card Recharge  ',
            'amount': '1500.50',
            'category': self.transport.pk,
            'date': past_date,
            'note': '   ',
            'user': self.bob.pk,
        })
        self.assertRedirects(response, self.list_url)
        expense = Expense.objects.get()
        self.assertEqual(expense.user, self.alice)
        self.assertEqual(expense.title, 'Metro Card Recharge')
        self.assertEqual(expense.amount, Decimal('1500.50'))
        self.assertEqual(expense.category, self.transport)
        self.assertEqual(expense.date.isoformat(), past_date)
        self.assertEqual(expense.note, '')

    def test_create_expense_default_date_is_today(self):
        self.client.login(username='alice', password=self.password)
        response = self.client.get(self.create_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['form'].initial['date'], timezone.localdate())

    def test_expense_list_shows_only_current_user_ordered_and_paginated(self):
        today = date(2026, 12, 4)
        yesterday = date(2026, 12, 3)
        self._create_expense(self.bob, title='Bob Secret Expense', date=today)
        first = self._create_expense(self.alice, title='Alice Older', date=yesterday)
        second = self._create_expense(self.alice, title='Alice Same Day First', date=today)
        third = self._create_expense(self.alice, title='Alice Same Day Second', date=today)

        self.client.login(username='alice', password=self.password)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Alice Same Day Second')
        self.assertNotContains(response, 'Bob Secret Expense')
        self.assertEqual(list(response.context['expenses']), [third, second, first])

        # Verify pagination at 15 items per page
        for idx in range(14):
            self._create_expense(self.alice, title=f'Extra {idx}', date=yesterday)
        page1 = self.client.get(self.list_url)
        page2 = self.client.get(f'{self.list_url}?page=2')
        self.assertEqual(len(page1.context['expenses']), 15)
        self.assertEqual(len(page2.context['expenses']), 2)
        self.assertContains(page1, 'Page 1 of 2')

    def test_expense_list_uses_select_related_without_n_plus_one(self):
        for idx in range(5):
            self._create_expense(
                self.alice,
                title=f'Item {idx}',
                category=self.food if idx % 2 == 0 else self.transport,
            )
        self.client.login(username='alice', password=self.password)
        # Session + user + count + expenses(join category) + category dropdown = 5 queries
        with self.assertNumQueries(5):
            response = self.client.get(self.list_url)
            self.assertEqual(response.status_code, 200)

    def test_expense_list_empty_state(self):
        self.client.login(username='alice', password=self.password)
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'No expenses recorded yet')

    def test_edit_expense(self):
        expense = self._create_expense(self.alice, title='Old Title', amount=Decimal('100.00'))
        self.client.login(username='alice', password=self.password)
        edit_url = reverse('expense_edit', args=[expense.pk])

        get_resp = self.client.get(edit_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'Old Title')

        post_resp = self.client.post(edit_url, {
            'title': 'Updated Dinner',
            'amount': '425.75',
            'category': self.transport.pk,
            'date': '2026-11-30',
            'note': 'Cab home',
            'user': self.bob.pk,
        })
        self.assertRedirects(post_resp, self.list_url)
        expense.refresh_from_db()
        self.assertEqual(expense.title, 'Updated Dinner')
        self.assertEqual(expense.amount, Decimal('425.75'))
        self.assertEqual(expense.category, self.transport)
        self.assertEqual(expense.date, date(2026, 11, 30))
        self.assertEqual(expense.note, 'Cab home')
        self.assertEqual(expense.user, self.alice)

    def test_delete_expense_requires_post_and_deletes_record(self):
        expense = self._create_expense(self.alice, title='To Delete')
        self.client.login(username='alice', password=self.password)
        delete_url = reverse('expense_delete', args=[expense.pk])

        get_resp = self.client.get(delete_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertTemplateUsed(get_resp, 'expenses/expense_confirm_delete.html')
        self.assertTrue(Expense.objects.filter(pk=expense.pk).exists())

        post_resp = self.client.post(delete_url)
        self.assertRedirects(post_resp, self.list_url)
        self.assertFalse(Expense.objects.filter(pk=expense.pk).exists())

    def test_cannot_access_other_users_or_nonexistent_expense(self):
        bobs_expense = self._create_expense(self.bob, title='Bob Only')
        self.client.login(username='alice', password=self.password)

        for url in (
            reverse('expense_edit', args=[bobs_expense.pk]),
            reverse('expense_delete', args=[bobs_expense.pk]),
            reverse('expense_edit', args=[999999]),
            reverse('expense_delete', args=[999999]),
        ):
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, {'title': 'Hack'}).status_code, 404)

        self.assertTrue(Expense.objects.filter(pk=bobs_expense.pk).exists())

    def test_validation_rejects_invalid_amounts(self):
        self.client.login(username='alice', password=self.password)
        today = timezone.localdate().isoformat()
        for bad_amount in ('0', '0.00', '-15.50', 'abc', '12.345'):
            response = self.client.post(self.create_url, {
                'title': 'Coffee',
                'amount': bad_amount,
                'category': self.food.pk,
                'date': today,
                'note': '',
            })
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors.get('amount'))
        self.assertEqual(Expense.objects.count(), 0)

    def test_validation_rejects_empty_and_whitespace_title(self):
        self.client.login(username='alice', password=self.password)
        today = timezone.localdate().isoformat()
        for bad_title in ('', '   ', '\t\n'):
            response = self.client.post(self.create_url, {
                'title': bad_title,
                'amount': '50.00',
                'category': self.food.pk,
                'date': today,
                'note': '',
            })
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors.get('title'))
        self.assertEqual(Expense.objects.count(), 0)

    def test_validation_rejects_missing_category_and_invalid_date(self):
        self.client.login(username='alice', password=self.password)
        response_no_cat = self.client.post(self.create_url, {
            'title': 'Lunch',
            'amount': '120.00',
            'category': '',
            'date': timezone.localdate().isoformat(),
            'note': '',
        })
        self.assertEqual(response_no_cat.status_code, 200)
        self.assertTrue(response_no_cat.context['form'].errors.get('category'))

        response_bad_date = self.client.post(self.create_url, {
            'title': 'Lunch',
            'amount': '120.00',
            'category': self.food.pk,
            'date': 'not-a-date',
            'note': '',
        })
        self.assertEqual(response_bad_date.status_code, 200)
        self.assertTrue(response_bad_date.context['form'].errors.get('date'))
        self.assertEqual(Expense.objects.count(), 0)

    def test_inr_currency_formatting(self):
        self.assertEqual(inr(Decimal('50')), '₹50.00')
        self.assertEqual(inr(Decimal('1500.5')), '₹1,500.50')
        self.assertEqual(inr(Decimal('123456.78')), '₹1,23,456.78')


class ExpenseSearchAndFilterTests(TestCase):
    def setUp(self):
        self.password = 'LedgerOak-92!'
        self.alice = User.objects.create_user(username='alice', password=self.password)
        self.bob = User.objects.create_user(username='bob', password=self.password)
        self.food = Category.objects.get(name='Food')
        self.transport = Category.objects.get(name='Transport')
        self.bills = Category.objects.get(name='Bills')
        self.list_url = reverse('expense_list')

        self.e1 = Expense.objects.create(
            user=self.alice,
            title='Food expenses',
            amount=Decimal('320.00'),
            category=self.food,
            date=date(2026, 12, 1),
        )
        self.e2 = Expense.objects.create(
            user=self.alice,
            title='Monthly food shopping',
            amount=Decimal('2450.00'),
            category=self.food,
            date=date(2026, 12, 10),
        )
        self.e3 = Expense.objects.create(
            user=self.alice,
            title='Metro pass',
            amount=Decimal('800.00'),
            category=self.transport,
            date=date(2026, 12, 15),
        )
        self.e4 = Expense.objects.create(
            user=self.alice,
            title='Electricity bill',
            amount=Decimal('1600.00'),
            category=self.bills,
            date=date(2026, 12, 20),
        )
        self.bob_food = Expense.objects.create(
            user=self.bob,
            title='Bob food delivery',
            amount=Decimal('450.00'),
            category=self.food,
            date=date(2026, 12, 10),
        )

        self.client.login(username='alice', password=self.password)

    def test_category_filtering(self):
        response = self.client.get(self.list_url, {'category': self.food.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['expenses']), [self.e2, self.e1])

        all_resp = self.client.get(self.list_url, {'category': ''})
        self.assertEqual(list(all_resp.context['expenses']), [self.e4, self.e3, self.e2, self.e1])

    def test_from_date_filtering(self):
        response = self.client.get(self.list_url, {'from_date': '2026-12-15'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['expenses']), [self.e4, self.e3])

    def test_to_date_filtering_inclusive(self):
        response = self.client.get(self.list_url, {'to_date': '2026-12-10'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['expenses']), [self.e2, self.e1])

    def test_combined_date_range_filtering(self):
        response = self.client.get(self.list_url, {
            'from_date': '2026-12-10',
            'to_date': '2026-12-15',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['expenses']), [self.e3, self.e2])

    def test_partial_and_case_insensitive_title_search_with_trimming(self):
        resp_lower = self.client.get(self.list_url, {'search': 'food'})
        self.assertEqual(list(resp_lower.context['expenses']), [self.e2, self.e1])

        resp_upper_trimmed = self.client.get(self.list_url, {'search': '  FOOD  '})
        self.assertEqual(list(resp_upper_trimmed.context['expenses']), [self.e2, self.e1])

        resp_empty = self.client.get(self.list_url, {'search': '   '})
        self.assertEqual(list(resp_empty.context['expenses']), [self.e4, self.e3, self.e2, self.e1])

    def test_combining_all_filters_and_user_isolation(self):
        response = self.client.get(self.list_url, {
            'search': 'food',
            'category': self.food.pk,
            'from_date': '2026-12-05',
            'to_date': '2026-12-15',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['expenses']), [self.e2])
        self.assertNotContains(response, 'Bob food delivery')
        self.assertContains(response, 'value="food"')
        self.assertContains(response, 'value="2026-12-05"')
        self.assertContains(response, 'value="2026-12-15"')

    def test_invalid_category_rejected_safely(self):
        for bad_category in ('abc', '999999'):
            response = self.client.get(self.list_url, {'category': bad_category})
            self.assertEqual(response.status_code, 200)
            self.assertEqual(list(response.context['expenses']), [])
            self.assertTrue(response.context['filter_form'].errors.get('category'))
            self.assertContains(response, 'Selected category does not exist.')

    def test_invalid_date_input_rejected_safely(self):
        response = self.client.get(self.list_url, {'from_date': 'not-a-date'})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['expenses']), [])
        self.assertTrue(response.context['filter_form'].errors.get('from_date'))
        self.assertContains(response, 'Enter a valid From Date.')

        response_to = self.client.get(self.list_url, {'to_date': '2026-99-99'})
        self.assertEqual(response_to.status_code, 200)
        self.assertEqual(list(response_to.context['expenses']), [])
        self.assertTrue(response_to.context['filter_form'].errors.get('to_date'))
        self.assertContains(response_to, 'Enter a valid To Date.')

    def test_from_date_greater_than_to_date_shows_validation_error(self):
        response = self.client.get(self.list_url, {
            'from_date': '2026-12-20',
            'to_date': '2026-12-01',
        })
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context['expenses']), [])
        self.assertContains(response, 'From Date cannot be later than To Date.')

    def test_filters_preserved_across_pagination(self):
        for idx in range(16):
            Expense.objects.create(
                user=self.alice,
                title=f'Food batch {idx}',
                amount=Decimal('50.00'),
                category=self.food,
                date=date(2026, 12, 5),
            )
        # Alice now has 18 Food items matching "food" (e1, e2 + 16 batch items)
        page1 = self.client.get(self.list_url, {
            'search': 'food',
            'category': self.food.pk,
        })
        self.assertEqual(page1.status_code, 200)
        self.assertEqual(len(page1.context['expenses']), 15)
        self.assertContains(page1, f'?search=food&amp;category={self.food.pk}&amp;page=2')

        page2 = self.client.get(self.list_url, {
            'search': 'food',
            'category': self.food.pk,
            'page': 2,
        })
        self.assertEqual(page2.status_code, 200)
        self.assertEqual(len(page2.context['expenses']), 3)
        self.assertContains(page2, f'?search=food&amp;category={self.food.pk}&amp;page=1')


class DashboardAnalyticsTests(TestCase):
    def setUp(self):
        self.password = 'LedgerOak-92!'
        self.alice = User.objects.create_user(username='alice', password=self.password)
        self.bob = User.objects.create_user(username='bob', password=self.password)
        self.food = Category.objects.get(name='Food')
        self.transport = Category.objects.get(name='Transport')
        self.bills = Category.objects.get(name='Bills')
        self.shopping = Category.objects.get(name='Shopping')
        self.dashboard_url = reverse('dashboard')
        self.client.login(username='alice', password=self.password)

    def test_zero_spending_dashboard(self):
        with patch('expenses.views.timezone.localdate', return_value=date(2026, 12, 4)):
            response = self.client.get(self.dashboard_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_spent'], Decimal('0.00'))
        self.assertEqual(response.context['expense_count'], 0)
        self.assertEqual(response.context['category_breakdown'], [])
        self.assertEqual(response.context['recent_expenses'], [])
        self.assertContains(response, '₹0.00')
        self.assertContains(response, 'No spending recorded this month')
        self.assertNotContains(response, 'id="categoryDoughnutChart"')
        self.assertNotContains(response, 'id="categoryBarChart"')
        self.assertNotContains(response, 'id="category-chart-data"')

    def test_monthly_total_count_category_aggregation_and_isolation(self):
        # Current month: Dec 2026
        Expense.objects.create(
            user=self.alice,
            title='Groceries 1',
            amount=Decimal('1200.50'),
            category=self.food,
            date=date(2026, 12, 1),
        )
        Expense.objects.create(
            user=self.alice,
            title='Groceries 2',
            amount=Decimal('800.25'),
            category=self.food,
            date=date(2026, 12, 4),
        )
        Expense.objects.create(
            user=self.alice,
            title='Rent & Power',
            amount=Decimal('15000.00'),
            category=self.bills,
            date=date(2026, 12, 2),
        )
        Expense.objects.create(
            user=self.alice,
            title='Cab Ride',
            amount=Decimal('350.00'),
            category=self.transport,
            date=date(2026, 12, 31),
        )
        # Previous month expense (must be excluded from Dec summary)
        Expense.objects.create(
            user=self.alice,
            title='November Shopping',
            amount=Decimal('5000.00'),
            category=self.shopping,
            date=date(2026, 11, 30),
        )
        # Other user's Dec expense (must be excluded completely)
        Expense.objects.create(
            user=self.bob,
            title='Bob Dec Expense',
            amount=Decimal('9999.00'),
            category=self.food,
            date=date(2026, 12, 3),
        )

        with patch('expenses.views.timezone.localdate', return_value=date(2026, 12, 4)):
            # Session + user + monthly aggregate + category breakdown + recent 5 = 5 queries
            with self.assertNumQueries(5):
                response = self.client.get(self.dashboard_url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['total_spent'], Decimal('17350.75'))
        self.assertEqual(response.context['expense_count'], 4)
        self.assertContains(response, '₹17,350.75')
        self.assertNotContains(response, 'Bob Dec Expense')

        breakdown = response.context['category_breakdown']
        self.assertEqual(
            breakdown,
            [
                {'category__name': 'Bills', 'total': Decimal('15000.00')},
                {'category__name': 'Food', 'total': Decimal('2000.75')},
                {'category__name': 'Transport', 'total': Decimal('350.00')},
            ],
        )
        # Categories without current-month expenses (Shopping, Entertainment, Other) are excluded
        self.assertNotIn('Shopping', [item['category__name'] for item in breakdown])

        # Verify json_script chart payload
        html = response.content.decode('utf-8')
        match = re.search(
            r'<script id="category-chart-data" type="application/json">(.*?)</script>',
            html,
            re.DOTALL,
        )
        self.assertIsNotNone(match)
        parsed_chart = json.loads(match.group(1))
        self.assertEqual(parsed_chart['labels'], ['Bills', 'Food', 'Transport'])
        self.assertEqual(parsed_chart['values'], [15000.0, 2000.75, 350.0])

    def test_recent_expenses_latest_five_ordering(self):
        created = []
        for idx in range(7):
            created.append(
                Expense.objects.create(
                    user=self.alice,
                    title=f'Expense {idx}',
                    amount=Decimal('100.00'),
                    category=self.food,
                    date=date(2026, 11, 25 + idx) if idx < 6 else date(2026, 12, 1),
                )
            )
        Expense.objects.create(
            user=self.bob,
            title='Bob Recent',
            amount=Decimal('200.00'),
            category=self.food,
            date=date(2026, 12, 4),
        )

        with patch('expenses.views.timezone.localdate', return_value=date(2026, 12, 4)):
            response = self.client.get(self.dashboard_url)

        recent = response.context['recent_expenses']
        self.assertEqual(len(recent), 5)
        self.assertEqual(
            recent,
            [created[6], created[5], created[4], created[3], created[2]],
        )
        self.assertNotContains(response, 'Bob Recent')

    def test_january_and_december_month_boundaries(self):
        Expense.objects.create(
            user=self.alice,
            title='Dec 31 Expense',
            amount=Decimal('400.00'),
            category=self.food,
            date=date(2025, 12, 31),
        )
        Expense.objects.create(
            user=self.alice,
            title='Jan 1 Expense',
            amount=Decimal('250.00'),
            category=self.food,
            date=date(2026, 1, 1),
        )
        Expense.objects.create(
            user=self.alice,
            title='Jan 31 Expense',
            amount=Decimal('150.00'),
            category=self.transport,
            date=date(2026, 1, 31),
        )
        Expense.objects.create(
            user=self.alice,
            title='Feb 1 Expense',
            amount=Decimal('900.00'),
            category=self.bills,
            date=date(2026, 2, 1),
        )

        with patch('expenses.views.timezone.localdate', return_value=date(2026, 1, 15)):
            jan_resp = self.client.get(self.dashboard_url)
        self.assertEqual(jan_resp.context['total_spent'], Decimal('400.00'))
        self.assertEqual(jan_resp.context['expense_count'], 2)

        with patch('expenses.views.timezone.localdate', return_value=date(2025, 12, 15)):
            dec_resp = self.client.get(self.dashboard_url)
        self.assertEqual(dec_resp.context['total_spent'], Decimal('400.00'))
        self.assertEqual(dec_resp.context['expense_count'], 1)


class SecurityAndEdgeCaseTests(TestCase):
    def setUp(self):
        self.password = 'LedgerOak-92!'
        self.alice = User.objects.create_user(username='alice', password=self.password)
        self.food = Category.objects.get(name='Food')
        self.list_url = reverse('expense_list')
        self.create_url = reverse('expense_create')
        self.dashboard_url = reverse('dashboard')
        self.client.login(username='alice', password=self.password)

    def test_title_and_note_max_length_enforced(self):
        today = timezone.localdate().isoformat()
        resp_title = self.client.post(self.create_url, {
            'title': 'A' * 201,
            'amount': '50.00',
            'category': self.food.pk,
            'date': today,
            'note': '',
        })
        self.assertEqual(resp_title.status_code, 200)
        self.assertTrue(resp_title.context['form'].errors.get('title'))

        resp_note = self.client.post(self.create_url, {
            'title': 'Valid Title',
            'amount': '50.00',
            'category': self.food.pk,
            'date': today,
            'note': 'N' * 1001,
        })
        self.assertEqual(resp_note.status_code, 200)
        self.assertTrue(resp_note.context['form'].errors.get('note'))
        self.assertEqual(Expense.objects.count(), 0)

    def test_amount_max_digits_and_non_finite_rejected(self):
        today = timezone.localdate().isoformat()
        for bad_amount in ('10000000000.00', 'NaN', 'Infinity', '-Infinity', '1e100'):
            response = self.client.post(self.create_url, {
                'title': 'Big Item',
                'amount': bad_amount,
                'category': self.food.pk,
                'date': today,
                'note': '',
            })
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.context['form'].errors.get('amount'))
        self.assertEqual(Expense.objects.count(), 0)

    def test_invalid_edit_does_not_modify_existing_record(self):
        expense = Expense.objects.create(
            user=self.alice,
            title='Original Title',
            amount=Decimal('250.00'),
            category=self.food,
            date=date(2026, 12, 1),
            note='Original Note',
        )
        edit_url = reverse('expense_edit', args=[expense.pk])
        response = self.client.post(edit_url, {
            'title': '   ',
            'amount': '-50.00',
            'category': self.food.pk,
            'date': '2026-12-01',
            'note': 'Attempted change',
        })
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context['form'].errors)
        expense.refresh_from_db()
        self.assertEqual(expense.title, 'Original Title')
        self.assertEqual(expense.amount, Decimal('250.00'))
        self.assertEqual(expense.note, 'Original Note')

    def test_search_special_characters_and_xss_escaping(self):
        xss_title = '<script>alert("xss")</script>'
        percent_title = '100% Cashback'
        e_xss = Expense.objects.create(
            user=self.alice,
            title=xss_title,
            amount=Decimal('100.00'),
            category=self.food,
            date=date(2026, 12, 2),
        )
        e_pct = Expense.objects.create(
            user=self.alice,
            title=percent_title,
            amount=Decimal('200.00'),
            category=self.food,
            date=date(2026, 12, 3),
        )

        # Wildcard '%' must match literal '%' only, not all rows
        pct_resp = self.client.get(self.list_url, {'search': '%'})
        self.assertEqual(pct_resp.status_code, 200)
        self.assertEqual(list(pct_resp.context['expenses']), [e_pct])

        xss_resp = self.client.get(self.list_url, {'search': '<script>'})
        self.assertEqual(xss_resp.status_code, 200)
        self.assertEqual(list(xss_resp.context['expenses']), [e_xss])
        self.assertNotContains(xss_resp, '<script>alert("xss")</script>')
        self.assertContains(xss_resp, '&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;')

    def test_invalid_pagination_parameters_handled_safely(self):
        Expense.objects.create(
            user=self.alice,
            title='Single Expense',
            amount=Decimal('75.00'),
            category=self.food,
            date=date(2026, 12, 4),
        )
        for bad_page in ('abc', '-1', '9999', ''):
            response = self.client.get(self.list_url, {'page': bad_page})
            self.assertEqual(response.status_code, 200)
            self.assertContains(response, 'Single Expense')

    def test_dashboard_json_script_escapes_html_characters(self):
        xss_cat = Category.objects.create(name='Food & <script>', slug='food-xss')
        Expense.objects.create(
            user=self.alice,
            title='Snack',
            amount=Decimal('50.00'),
            category=xss_cat,
            date=date(2026, 12, 4),
        )
        with patch('expenses.views.timezone.localdate', return_value=date(2026, 12, 4)):
            response = self.client.get(self.dashboard_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Food & <script>')
        self.assertContains(response, r'\u003Cscript\u003E')

    def test_integrity_error_on_save_shows_safe_message(self):
        today = timezone.localdate().isoformat()
        with patch.object(Expense, 'save', side_effect=IntegrityError('INTERNAL_SQLITE_DETAIL')):
            response = self.client.post(self.create_url, {
                'title': 'Lunch',
                'amount': '120.00',
                'category': self.food.pk,
                'date': today,
                'note': '',
            })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Unable to save this expense.')
        self.assertNotContains(response, 'INTERNAL_SQLITE_DETAIL')


class EndToEndWorkflowTests(TestCase):
    def setUp(self):
        cache.clear()
        self.food = Category.objects.get(name='Food')
        self.transport = Category.objects.get(name='Transport')
        self.login_url = reverse('login')
        self.logout_url = reverse('logout')
        self.register_url = reverse('register')
        self.dashboard_url = reverse('dashboard')
        self.list_url = reverse('expense_list')
        self.create_url = reverse('expense_create')

    def test_full_user_journey_and_multi_user_isolation(self):
        # 1. Register a new user
        reg_resp = self.client.post(self.register_url, {
            'username': 'priya',
            'password1': 'RiverStone-84!',
            'password2': 'RiverStone-84!',
        })
        self.assertRedirects(reg_resp, self.dashboard_url)

        # Log out and 2. Log back in explicitly
        self.assertRedirects(self.client.post(self.logout_url), self.login_url)
        login_resp = self.client.post(self.login_url, {
            'username': 'priya',
            'password': 'RiverStone-84!',
        })
        self.assertRedirects(login_resp, self.dashboard_url)

        # 3. Add expenses (including enough for pagination + different categories/dates)
        today = timezone.localdate()
        first_day = today.replace(day=1).isoformat()
        today_iso = today.isoformat()

        self.assertRedirects(
            self.client.post(self.create_url, {
                'title': 'Grocery Market',
                'amount': '1250.00',
                'category': self.food.pk,
                'date': today_iso,
                'note': 'Weekly vegetables',
            }),
            self.list_url,
        )
        self.assertRedirects(
            self.client.post(self.create_url, {
                'title': 'Office Metro',
                'amount': '180.00',
                'category': self.transport.pk,
                'date': first_day,
                'note': '',
            }),
            self.list_url,
        )
        for idx in range(15):
            self.assertRedirects(
                self.client.post(self.create_url, {
                    'title': f'Food Snack {idx}',
                    'amount': '50.00',
                    'category': self.food.pk,
                    'date': today_iso,
                    'note': '',
                }),
                self.list_url,
            )

        # 4. View expense list
        list_resp = self.client.get(self.list_url)
        self.assertEqual(list_resp.status_code, 200)
        self.assertEqual(list_resp.context['page_obj'].paginator.count, 17)

        # 5. Edit an expense
        metro = Expense.objects.get(title='Office Metro')
        edit_resp = self.client.post(reverse('expense_edit', args=[metro.pk]), {
            'title': 'Office Cab',
            'amount': '220.00',
            'category': self.transport.pk,
            'date': first_day,
            'note': 'Rainy day cab',
        })
        self.assertRedirects(edit_resp, self.list_url)
        metro.refresh_from_db()
        self.assertEqual(metro.title, 'Office Cab')
        self.assertEqual(metro.amount, Decimal('220.00'))

        # 6. Delete an expense
        snack0 = Expense.objects.get(title='Food Snack 0')
        del_resp = self.client.post(reverse('expense_delete', args=[snack0.pk]))
        self.assertRedirects(del_resp, self.list_url)
        self.assertFalse(Expense.objects.filter(pk=snack0.pk).exists())

        # 7-11. Filter by category, date range, partial title, combined, and paginate
        cat_resp = self.client.get(self.list_url, {'category': self.transport.pk})
        self.assertEqual(list(cat_resp.context['expenses']), [metro])

        # Add 2 more matching 'Food' items so combined filter spans 2 pages (16 items)
        for idx in range(2):
            self.client.post(self.create_url, {
                'title': f'Food Extra {idx}',
                'amount': '100.00',
                'category': self.food.pk,
                'date': today_iso,
                'note': '',
            })

        with self.assertNumQueries(6):
            filtered_p1 = self.client.get(self.list_url, {
                'search': 'food',
                'category': self.food.pk,
                'from_date': first_day,
                'to_date': today_iso,
            })
        self.assertEqual(filtered_p1.status_code, 200)
        self.assertEqual(len(filtered_p1.context['expenses']), 15)
        self.assertEqual(filtered_p1.context['page_obj'].paginator.count, 16)

        filtered_p2 = self.client.get(self.list_url, {
            'search': 'food',
            'category': self.food.pk,
            'from_date': first_day,
            'to_date': today_iso,
            'page': 2,
        })
        self.assertEqual(len(filtered_p2.context['expenses']), 1)

        # 12 & 13. View monthly dashboard analytics and category charts
        # Total = 1250 + 220 + (14 * 50) + (2 * 100) = 2370.00 across 18 expenses
        dash_resp = self.client.get(self.dashboard_url)
        self.assertEqual(dash_resp.status_code, 200)
        self.assertEqual(dash_resp.context['total_spent'], Decimal('2370.00'))
        self.assertEqual(dash_resp.context['expense_count'], 18)
        self.assertEqual(
            dash_resp.context['chart_data'],
            {'labels': ['Food', 'Transport'], 'values': [2150.0, 220.0]},
        )
        self.assertContains(dash_resp, 'id="categoryDoughnutChart"')
        self.assertContains(dash_resp, 'id="categoryBarChart"')

        # 14. Log out
        self.assertRedirects(self.client.post(self.logout_url), self.login_url)

        # Verify strict isolation with a second user
        self.client.post(self.register_url, {
            'username': 'rohan',
            'password1': 'CedarLake-73!',
            'password2': 'CedarLake-73!',
        })
        rohan_dash = self.client.get(self.dashboard_url)
        self.assertEqual(rohan_dash.context['total_spent'], Decimal('0.00'))
        self.assertEqual(rohan_dash.context['expense_count'], 0)
        rohan_list = self.client.get(self.list_url)
        self.assertEqual(rohan_list.context['page_obj'].paginator.count, 0)
        self.assertEqual(self.client.get(reverse('expense_edit', args=[metro.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('expense_delete', args=[metro.pk])).status_code, 404)


class LoginRateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.password = 'LedgerOak-92!'
        self.user = User.objects.create_user(username='alice', password=self.password)
        self.login_url = reverse('login')
        self.dashboard_url = reverse('dashboard')

    def test_first_ten_requests_allowed_eleventh_returns_429(self):
        for attempt in range(10):
            response = self.client.post(
                self.login_url,
                {'username': 'alice', 'password': 'wrong-password'},
                REMOTE_ADDR='192.0.2.10',
            )
            self.assertEqual(response.status_code, 200, msg=f'Attempt {attempt + 1} failed')

        blocked = self.client.post(
            self.login_url,
            {'username': 'alice', 'password': self.password},
            REMOTE_ADDR='192.0.2.10',
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertEqual(blocked['Retry-After'], '60')
        self.assertContains(
            blocked,
            'Too many login requests were made. Please try again after a minute.',
            status_code=429,
        )

    def test_rate_limit_is_isolated_by_client_ip(self):
        for _ in range(10):
            self.client.post(
                self.login_url,
                {'username': 'alice', 'password': 'wrong'},
                REMOTE_ADDR='192.0.2.11',
            )
        blocked = self.client.post(
            self.login_url,
            {'username': 'alice', 'password': self.password},
            REMOTE_ADDR='192.0.2.11',
        )
        self.assertEqual(blocked.status_code, 429)

        other_ip = self.client.post(
            self.login_url,
            {'username': 'alice', 'password': self.password},
            REMOTE_ADDR='192.0.2.12',
        )
        self.assertRedirects(other_ip, self.dashboard_url)

    def test_requests_allowed_again_after_window_expires(self):
        ip = '192.0.2.13'
        for _ in range(10):
            self.client.post(
                self.login_url,
                {'username': 'alice', 'password': 'wrong'},
                REMOTE_ADDR=ip,
            )
        blocked = self.client.post(
            self.login_url,
            {'username': 'alice', 'password': self.password},
            REMOTE_ADDR=ip,
        )
        self.assertEqual(blocked.status_code, 429)

        # Simulate expiration of the 1-minute cache key window
        cache.delete(f'login_rate_limit:{ip}')
        allowed_again = self.client.post(
            self.login_url,
            {'username': 'alice', 'password': self.password},
            REMOTE_ADDR=ip,
        )
        self.assertRedirects(allowed_again, self.dashboard_url)

    def test_authenticated_users_are_not_restricted_by_rate_limit(self):
        ip = '192.0.2.14'
        for _ in range(11):
            self.client.post(
                self.login_url,
                {'username': 'alice', 'password': 'wrong'},
                REMOTE_ADDR=ip,
            )

        self.client.login(username='alice', password=self.password)
        resp = self.client.post(self.login_url, {}, REMOTE_ADDR=ip)
        self.assertRedirects(resp, self.dashboard_url)


class DynamicExpenseFilterTests(TestCase):
    def setUp(self):
        cache.clear()
        self.password = 'LedgerOak-92!'
        self.alice = User.objects.create_user(username='alice', password=self.password)
        self.bob = User.objects.create_user(username='bob', password=self.password)
        self.food = Category.objects.get(name='Food')
        self.transport = Category.objects.get(name='Transport')
        self.list_url = reverse('expense_list')

        self.e_food = Expense.objects.create(
            user=self.alice,
            title='Food Market',
            amount=Decimal('500.00'),
            category=self.food,
            date=date(2026, 12, 3),
        )
        self.e_bus = Expense.objects.create(
            user=self.alice,
            title='City Bus',
            amount=Decimal('60.00'),
            category=self.transport,
            date=date(2026, 12, 4),
        )
        Expense.objects.create(
            user=self.bob,
            title='Bob Food',
            amount=Decimal('900.00'),
            category=self.food,
            date=date(2026, 12, 3),
        )
        self.client.login(username='alice', password=self.password)

    def test_expense_list_has_no_apply_button_and_renders_dynamic_hooks(self):
        response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'Apply Filters')
        self.assertContains(response, 'id="expenseFilterForm"')
        self.assertContains(response, 'id="expenseResults"')
        self.assertContains(response, 'id="clearFiltersBtn"')
        self.assertContains(response, 'id="expenseFilterLoading"')

    def test_ajax_request_returns_partial_only_with_combined_filters_and_vary(self):
        response = self.client.get(
            self.list_url,
            {
                'search': 'food',
                'category': self.food.pk,
                'from_date': '2026-12-01',
                'to_date': '2026-12-04',
            },
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn('X-Requested-With', response['Vary'])
        self.assertTemplateUsed(response, 'expenses/partials/expense_results.html')
        self.assertTemplateNotUsed(response, 'base.html')
        self.assertContains(response, 'Food Market')
        self.assertNotContains(response, 'City Bus')
        self.assertNotContains(response, 'Bob Food')
        self.assertContains(response, '1 matching expense')

    def test_ajax_invalid_filters_and_empty_results(self):
        bad_range = self.client.get(
            self.list_url,
            {'from_date': '2026-12-10', 'to_date': '2026-12-01'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(bad_range.status_code, 200)
        self.assertContains(bad_range, 'From Date cannot be later than To Date.')
        self.assertContains(bad_range, 'Invalid filter criteria')

        bad_cat = self.client.get(
            self.list_url,
            {'category': '999999'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(bad_cat.status_code, 200)
        self.assertContains(bad_cat, 'Selected category does not exist.')

        no_match = self.client.get(
            self.list_url,
            {'search': 'nonexistent-xyz'},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(no_match.status_code, 200)
        self.assertContains(no_match, 'No matching expenses found')

    def test_ajax_pagination_preserves_active_filters(self):
        for idx in range(16):
            Expense.objects.create(
                user=self.alice,
                title=f'Food Item {idx}',
                amount=Decimal('25.00'),
                category=self.food,
                date=date(2026, 12, 2),
            )
        p1 = self.client.get(
            self.list_url,
            {'search': 'food', 'category': self.food.pk},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(len(p1.context['expenses']), 15)
        self.assertContains(p1, f'?search=food&amp;category={self.food.pk}&amp;page=2')

        p2 = self.client.get(
            self.list_url,
            {'search': 'food', 'category': self.food.pk, 'page': 2},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertEqual(len(p2.context['expenses']), 2)
        self.assertContains(p2, f'?search=food&amp;category={self.food.pk}&amp;page=1')


class ExpenseCSVExportTests(TestCase):
    def setUp(self):
        cache.clear()
        self.password = 'LedgerOak-92!'
        self.alice = User.objects.create_user(username='alice', password=self.password)
        self.bob = User.objects.create_user(username='bob', password=self.password)
        self.food = Category.objects.get(name='Food')
        self.transport = Category.objects.get(name='Transport')
        self.login_url = reverse('login')
        self.list_url = reverse('expense_list')
        self.export_url = reverse('expense_export_csv')

    def _parse_csv(self, response):
        self.assertTrue(response.content.startswith(b'\xef\xbb\xbf'))
        decoded = response.content.decode('utf-8-sig')
        return list(csv.reader(io.StringIO(decoded)))

    def test_unauthenticated_user_cannot_download_csv(self):
        response = self.client.get(self.export_url)
        self.assertRedirects(response, f'{self.login_url}?next={self.export_url}')

    def test_authenticated_user_csv_headers_data_and_isolation(self):
        e1 = Expense.objects.create(
            user=self.alice,
            title='Lunch - Office',
            amount=Decimal('250.50'),
            category=self.food,
            date=date(2026, 12, 3),
            note='Team lunch',
        )
        Expense.objects.create(
            user=self.bob,
            title='Bob Private Expense',
            amount=Decimal('999.99'),
            category=self.transport,
            date=date(2026, 12, 3),
            note='Secret',
        )

        self.client.login(username='alice', password=self.password)
        with patch('expenses.views.timezone.localdate', return_value=date(2026, 12, 4)):
            response = self.client.get(self.export_url, {'user': self.bob.pk})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'text/csv; charset=utf-8')
        self.assertEqual(
            response['Content-Disposition'],
            'attachment; filename="expenses_2026-12-04.csv"',
        )

        rows = self._parse_csv(response)
        self.assertEqual(
            rows[0],
            ['Expense Title', 'Category', 'Amount', 'Date', 'Note', 'Created At'],
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][:5], ['Lunch - Office', 'Food', '250.50', '\t03-Dec-26', 'Team lunch'])
        self.assertEqual(
            rows[1][5],
            timezone.localtime(e1.created_at).strftime('%d %b %Y, %I:%M %p'),
        )
        self.assertRegex(rows[1][5], r'^\d{2} [A-Z][a-z]{2} \d{4}, \d{2}:\d{2} (AM|PM)$')

    def test_csv_date_timezone_and_empty_date_handling(self):
        # 05:00 UTC corresponds to 10:30 AM in Asia/Kolkata (+05:30)
        utc_dt = datetime(2026, 12, 4, 5, 0, tzinfo=dt_timezone.utc)
        expense = Expense.objects.create(
            user=self.alice,
            title='Morning Coffee',
            amount=Decimal('90.00'),
            category=self.food,
            date=date(2026, 12, 4),
        )
        Expense.objects.filter(pk=expense.pk).update(created_at=utc_dt)

        self.client.login(username='alice', password=self.password)
        rows = self._parse_csv(self.client.get(self.export_url))
        self.assertEqual(rows[1][3], '\t04-Dec-26')
        self.assertEqual(rows[1][5], '04 Dec 2026, 10:30 AM')

        self.assertEqual(_format_csv_date(None), '')
        self.assertEqual(_format_csv_datetime(None), '')

    def test_csv_respects_individual_and_combined_filters(self):
        Expense.objects.create(
            user=self.alice,
            title='Food Market',
            amount=Decimal('400.00'),
            category=self.food,
            date=date(2026, 12, 1),
        )
        Expense.objects.create(
            user=self.alice,
            title='Monthly Food Box',
            amount=Decimal('1200.00'),
            category=self.food,
            date=date(2026, 12, 10),
        )
        Expense.objects.create(
            user=self.alice,
            title='Food Snack Late',
            amount=Decimal('150.00'),
            category=self.food,
            date=date(2026, 12, 20),
        )
        Expense.objects.create(
            user=self.alice,
            title='Metro Ticket',
            amount=Decimal('60.00'),
            category=self.transport,
            date=date(2026, 12, 10),
        )

        self.client.login(username='alice', password=self.password)

        # Title search
        search_rows = self._parse_csv(self.client.get(self.export_url, {'search': 'food'}))
        self.assertEqual([r[0] for r in search_rows[1:]], ['Food Snack Late', 'Monthly Food Box', 'Food Market'])

        # Category filter
        cat_rows = self._parse_csv(self.client.get(self.export_url, {'category': self.transport.pk}))
        self.assertEqual([r[0] for r in cat_rows[1:]], ['Metro Ticket'])

        # Date range filter (both on 2026-12-10; ordered newest-created first)
        date_rows = self._parse_csv(
            self.client.get(self.export_url, {'from_date': '2026-12-05', 'to_date': '2026-12-15'})
        )
        self.assertEqual([r[0] for r in date_rows[1:]], ['Metro Ticket', 'Monthly Food Box'])

        # Combined filters
        combined_rows = self._parse_csv(
            self.client.get(self.export_url, {
                'search': 'food',
                'category': self.food.pk,
                'from_date': '2026-12-05',
                'to_date': '2026-12-15',
            })
        )
        self.assertEqual([r[0] for r in combined_rows[1:]], ['Monthly Food Box'])

    def test_csv_exports_all_matching_records_across_pagination_pages(self):
        for idx in range(18):
            Expense.objects.create(
                user=self.alice,
                title=f'Food Batch {idx}',
                amount=Decimal('50.00'),
                category=self.food,
                date=date(2026, 12, 4),
            )
        self.client.login(username='alice', password=self.password)
        response = self.client.get(self.export_url, {'search': 'food', 'page': 2})
        rows = self._parse_csv(response)
        self.assertEqual(len(rows), 19)  # 1 header + all 18 rows

        # Download CSV link on page 2 preserves filter without page param
        list_resp = self.client.get(self.list_url, {'search': 'food', 'page': 2})
        self.assertContains(list_resp, f'href="{self.export_url}?search=food"')

    def test_empty_results_produce_valid_csv_with_headers(self):
        self.client.login(username='alice', password=self.password)
        rows = self._parse_csv(self.client.get(self.export_url))
        self.assertEqual(
            rows,
            [['Expense Title', 'Category', 'Amount', 'Date', 'Note', 'Created At']],
        )

    def test_csv_formula_injection_protection(self):
        Expense.objects.create(
            user=self.alice,
            title='=SUM(A1:A2)',
            amount=Decimal('10.00'),
            category=self.food,
            date=date(2026, 12, 4),
            note='+cmd|calc',
        )
        Expense.objects.create(
            user=self.alice,
            title='-100+200',
            amount=Decimal('20.00'),
            category=self.food,
            date=date(2026, 12, 3),
            note='@SUM(1,1)',
        )
        Expense.objects.create(
            user=self.alice,
            title=' =1+1',
            amount=Decimal('30.00'),
            category=self.food,
            date=date(2026, 12, 2),
            note='Normal note - dash inside',
        )

        self.client.login(username='alice', password=self.password)
        rows = self._parse_csv(self.client.get(self.export_url))
        self.assertEqual(rows[1][0], "'=SUM(A1:A2)")
        self.assertEqual(rows[1][4], "'+cmd|calc")
        self.assertEqual(rows[2][0], "'-100+200")
        self.assertEqual(rows[2][4], "'@SUM(1,1)")
        self.assertEqual(rows[3][0], "' =1+1")
        self.assertEqual(rows[3][4], 'Normal note - dash inside')


class CategoryManagementTests(TestCase):
    def setUp(self):
        cache.clear()
        self.password = 'LedgerOak-92!'
        self.alice = User.objects.create_user(username='alice', password=self.password)
        self.bob = User.objects.create_user(username='bob', password=self.password)
        self.food = Category.objects.get(name='Food')
        self.login_url = reverse('login')
        self.list_url = reverse('category_list')
        self.create_url = reverse('category_create')

    def test_unauthenticated_users_cannot_access_category_management(self):
        urls = [
            self.list_url,
            self.create_url,
            reverse('category_edit', args=[self.food.pk]),
            reverse('category_delete', args=[self.food.pk]),
        ]
        for url in urls:
            response = self.client.get(url)
            self.assertRedirects(response, f'{self.login_url}?next={url}')

    def test_category_list_loads_with_counts_and_no_n_plus_one(self):
        Expense.objects.create(
            user=self.alice,
            title='Lunch',
            amount=Decimal('120.00'),
            category=self.food,
            date=date(2026, 12, 4),
        )
        self.client.login(username='alice', password=self.password)
        # Session + user + annotated category list = 3 queries
        with self.assertNumQueries(3):
            response = self.client.get(self.list_url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, 'expenses/category_list.html')
        self.assertContains(response, 'Categories')
        self.assertContains(response, 'Food')
        self.assertContains(response, 'aria-current="page"')

    def test_create_category_trims_whitespace_and_generates_unique_slug(self):
        self.client.login(username='alice', password=self.password)
        resp = self.client.post(self.create_url, {'name': '  Health & Care  '})
        self.assertRedirects(resp, self.list_url)
        created = Category.objects.get(name='Health & Care')
        self.assertEqual(created.slug, 'health-care')

        # Collision handling for identical slugified name
        resp2 = self.client.post(self.create_url, {'name': 'Health - Care'})
        self.assertRedirects(resp2, self.list_url)
        collided = Category.objects.get(name='Health - Care')
        self.assertEqual(collided.slug, 'health-care-2')

        # Long name (>50 chars) stays within SlugField max_length=50
        long_name = 'International Business Travel And Accommodation Expenses'
        resp3 = self.client.post(self.create_url, {'name': long_name})
        self.assertRedirects(resp3, self.list_url)
        long_cat = Category.objects.get(name=long_name)
        self.assertLessEqual(len(long_cat.slug), 50)

    def test_create_category_rejects_empty_whitespace_and_duplicates(self):
        self.client.login(username='alice', password=self.password)
        for bad_name in ('', '   ', '\t\n', 'Food', 'food', '  FOOD  '):
            resp = self.client.post(self.create_url, {'name': bad_name})
            self.assertEqual(resp.status_code, 200)
            self.assertTrue(resp.context['form'].errors.get('name'))
        self.assertEqual(Category.objects.filter(name__iexact='food').count(), 1)

    def test_edit_category_updates_slug_and_preserves_expenses_everywhere(self):
        expense = Expense.objects.create(
            user=self.alice,
            title='Dinner',
            amount=Decimal('350.00'),
            category=self.food,
            date=date(2026, 12, 4),
        )
        self.client.login(username='alice', password=self.password)
        edit_url = reverse('category_edit', args=[self.food.pk])

        # Duplicate check during edit
        dup_resp = self.client.post(edit_url, {'name': 'Transport'})
        self.assertEqual(dup_resp.status_code, 200)
        self.assertTrue(dup_resp.context['form'].errors.get('name'))

        # Rename Food -> Dining Out
        ok_resp = self.client.post(edit_url, {'name': 'Dining Out'})
        self.assertRedirects(ok_resp, self.list_url)

        self.food.refresh_from_db()
        expense.refresh_from_db()
        self.assertEqual(self.food.name, 'Dining Out')
        self.assertEqual(self.food.slug, 'dining-out')
        self.assertEqual(expense.category_id, self.food.pk)

        # Updated name appears in expense list, dashboard, and CSV export
        list_resp = self.client.get(reverse('expense_list'))
        self.assertContains(list_resp, 'Dining Out')
        with patch('expenses.views.timezone.localdate', return_value=date(2026, 12, 4)):
            dash_resp = self.client.get(reverse('dashboard'))
        self.assertContains(dash_resp, 'Dining Out')
        csv_resp = self.client.get(reverse('expense_export_csv'))
        self.assertContains(csv_resp, 'Dining Out')

    def test_delete_category_allowed_when_unused_and_rejects_get(self):
        temp_cat = Category.objects.create(name='Temporary', slug='temporary')
        self.client.login(username='alice', password=self.password)
        delete_url = reverse('category_delete', args=[temp_cat.pk])

        get_resp = self.client.get(delete_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertTemplateUsed(get_resp, 'expenses/category_confirm_delete.html')
        self.assertTrue(Category.objects.filter(pk=temp_cat.pk).exists())

        post_resp = self.client.post(delete_url)
        self.assertRedirects(post_resp, self.list_url)
        self.assertFalse(Category.objects.filter(pk=temp_cat.pk).exists())

    def test_delete_category_prevented_when_expenses_exist(self):
        Expense.objects.create(
            user=self.bob,
            title='Bus Fare',
            amount=Decimal('45.00'),
            category=self.food,
            date=date(2026, 12, 4),
        )
        self.client.login(username='alice', password=self.password)
        delete_url = reverse('category_delete', args=[self.food.pk])

        get_resp = self.client.get(delete_url)
        self.assertEqual(get_resp.status_code, 200)
        self.assertContains(get_resp, 'cannot be deleted')
        self.assertNotContains(get_resp, 'Delete category</button>')

        post_resp = self.client.post(delete_url, follow=True)
        self.assertRedirects(post_resp, self.list_url)
        self.assertContains(post_resp, 'Cannot delete')
        self.assertTrue(Category.objects.filter(pk=self.food.pk).exists())
        self.assertEqual(Expense.objects.filter(category=self.food).count(), 1)

    def test_newly_created_category_appears_in_expense_forms_and_filters(self):
        self.client.login(username='alice', password=self.password)
        self.client.post(self.create_url, {'name': 'Fitness'})
        fitness = Category.objects.get(name='Fitness')

        add_resp = self.client.get(reverse('expense_create'))
        self.assertContains(add_resp, 'Fitness')

        expense = Expense.objects.create(
            user=self.alice,
            title='Gym Membership',
            amount=Decimal('1200.00'),
            category=fitness,
            date=date(2026, 12, 4),
        )
        edit_resp = self.client.get(reverse('expense_edit', args=[expense.pk]))
        self.assertContains(edit_resp, 'Fitness')

        filter_resp = self.client.get(reverse('expense_list'), {'category': fitness.pk})
        self.assertContains(filter_resp, 'Fitness')
        self.assertEqual(list(filter_resp.context['expenses']), [expense])

    def test_category_list_empty_state(self):
        Category.objects.all().delete()
        self.client.login(username='alice', password=self.password)
        resp = self.client.get(self.list_url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'No categories yet')
