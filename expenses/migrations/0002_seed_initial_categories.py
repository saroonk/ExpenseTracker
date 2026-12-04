from django.db import migrations
from django.db.models import Q
from django.utils.text import slugify


INITIAL_CATEGORIES = [
    'Food',
    'Transport',
    'Shopping',
    'Bills',
    'Entertainment',
    'Other',
]


def populate_categories(apps, schema_editor):
    Category = apps.get_model('expenses', 'Category')
    for name in INITIAL_CATEGORIES:
        slug = slugify(name)
        if not Category.objects.filter(Q(name=name) | Q(slug=slug)).exists():
            Category.objects.create(name=name, slug=slug)


def remove_categories(apps, schema_editor):
    Category = apps.get_model('expenses', 'Category')
    Category.objects.filter(name__in=INITIAL_CATEGORIES).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('expenses', '0001_initial'),
    ]

    operations = [
        migrations.RunPython(populate_categories, remove_categories),
    ]
