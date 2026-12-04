from decimal import Decimal

from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.validators import MaxLengthValidator
from django.utils import timezone
from django.utils.text import slugify

from .models import Category, Expense


class RegisterForm(UserCreationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'username',
        })
        self.fields['password1'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'new-password',
        })
        self.fields['password2'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'new-password',
        })


class LoginForm(AuthenticationForm):
    error_messages = {
        **AuthenticationForm.error_messages,
        'invalid_login': (
            'Those credentials did not match. Check your username and password.'
        ),
    }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['username'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'username',
        })
        self.fields['password'].widget.attrs.update({
            'class': 'form-control',
            'autocomplete': 'current-password',
        })


def _mark_invalid_fields(form):
    if form.is_bound:
        for field_name in form.errors:
            if field_name in form.fields:
                existing = form.fields[field_name].widget.attrs.get('class', '')
                if 'is-invalid' not in existing:
                    form.fields[field_name].widget.attrs['class'] = f'{existing} is-invalid'.strip()


class ExpenseForm(forms.ModelForm):
    """Form for creating and editing user expenses."""

    class Meta:
        model = Expense
        fields = ['title', 'amount', 'category', 'date', 'note']
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Grocery shopping',
                'maxlength': '200',
            }),
            'amount': forms.NumberInput(attrs={
                'class': 'form-control',
                'step': '0.01',
                'min': '0.01',
                'placeholder': '0.00',
            }),
            'category': forms.Select(attrs={
                'class': 'form-select',
            }),
            'date': forms.DateInput(
                format='%Y-%m-%d',
                attrs={
                    'type': 'date',
                    'class': 'form-control',
                },
            ),
            'note': forms.Textarea(attrs={
                'class': 'form-control',
                'rows': 3,
                'maxlength': '1000',
                'placeholder': 'Optional details about this expense',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = Category.objects.all()
        self.fields['category'].empty_label = 'Select a category'
        self.fields['note'].validators.append(
            MaxLengthValidator(1000, message='Note cannot exceed 1000 characters.')
        )
        if not self.instance.pk and not self.is_bound:
            self.initial.setdefault('date', timezone.localdate())
        _mark_invalid_fields(self)

    def clean_title(self):
        title = (self.cleaned_data.get('title') or '').strip()
        if not title:
            raise forms.ValidationError('Title cannot be empty or whitespace only.')
        return title

    def clean_amount(self):
        amount = self.cleaned_data.get('amount')
        if amount is not None and amount <= Decimal('0'):
            raise forms.ValidationError('Amount must be greater than zero.')
        return amount

    def clean_note(self):
        return (self.cleaned_data.get('note') or '').strip()


class ExpenseFilterForm(forms.Form):
    """GET filter form for searching and filtering user expenses."""

    search = forms.CharField(
        required=False,
        max_length=200,
        widget=forms.TextInput(attrs={
            'type': 'search',
            'class': 'form-control form-control-sm',
            'maxlength': '200',
            'placeholder': 'Search title...',
            'aria-label': 'Search expense title',
        }),
    )
    category = forms.ModelChoiceField(
        queryset=Category.objects.all(),
        required=False,
        empty_label='All Categories',
        widget=forms.Select(attrs={
            'class': 'form-select form-select-sm',
            'aria-label': 'Filter by category',
        }),
        error_messages={
            'invalid_choice': 'Selected category does not exist.',
        },
    )
    from_date = forms.DateField(
        required=False,
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={
                'type': 'date',
                'class': 'form-control form-control-sm',
                'aria-label': 'From date',
            },
        ),
        error_messages={
            'invalid': 'Enter a valid From Date.',
        },
    )
    to_date = forms.DateField(
        required=False,
        widget=forms.DateInput(
            format='%Y-%m-%d',
            attrs={
                'type': 'date',
                'class': 'form-control form-control-sm',
                'aria-label': 'To date',
            },
        ),
        error_messages={
            'invalid': 'Enter a valid To Date.',
        },
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['category'].queryset = Category.objects.all()
        _mark_invalid_fields(self)

    def clean(self):
        cleaned_data = super().clean()
        from_date = cleaned_data.get('from_date')
        to_date = cleaned_data.get('to_date')
        if from_date and to_date and from_date > to_date:
            raise forms.ValidationError('From Date cannot be later than To Date.')
        return cleaned_data


class CategoryForm(forms.ModelForm):
    """Form for creating and renaming expense categories."""

    class Meta:
        model = Category
        fields = ['name']
        widgets = {
            'name': forms.TextInput(attrs={
                'class': 'form-control',
                'placeholder': 'e.g. Healthcare',
                'maxlength': '100',
            }),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _mark_invalid_fields(self)

    def clean_name(self):
        name = (self.cleaned_data.get('name') or '').strip()
        if not name:
            raise forms.ValidationError('Category name cannot be empty or whitespace only.')
        duplicate_qs = Category.objects.filter(name__iexact=name)
        if self.instance.pk:
            duplicate_qs = duplicate_qs.exclude(pk=self.instance.pk)
        if duplicate_qs.exists():
            raise forms.ValidationError('A category with this name already exists.')
        return name

    def _build_unique_slug(self, name):
        max_len = Category._meta.get_field('slug').max_length
        base_slug = (slugify(name)[:max_len].strip('-')) or 'category'
        candidate = base_slug
        counter = 2

        while True:
            conflict_qs = Category.objects.filter(slug=candidate)
            if self.instance.pk:
                conflict_qs = conflict_qs.exclude(pk=self.instance.pk)
            if not conflict_qs.exists():
                return candidate
            suffix = f'-{counter}'
            candidate = f'{base_slug[:max_len - len(suffix)].rstrip("-")}{suffix}'
            counter += 1

    def save(self, commit=True):
        category = super().save(commit=False)
        category.slug = self._build_unique_slug(category.name)
        if commit:
            category.save()
        return category
