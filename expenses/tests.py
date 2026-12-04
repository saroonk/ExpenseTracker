from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

User = get_user_model()


class AuthenticationTests(TestCase):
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
