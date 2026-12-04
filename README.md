# Django Expense Tracker

A personal expense management application built using Python and Django. Users can manage expenses, organize categories, monitor monthly spending, filter transactions, and export records as CSV files.

## Features

- User registration and authentication.
- Expense and category CRUD operations.
- Dashboard with monthly expense summaries.
- Category-wise spending chart.
- Search and filter by title, category, and date range.
- Dynamic expense filtering.
- Pagination.
- CSV export with active filters.
- Client-side and server-side form validation.
- User-specific expense management.
- Login rate limiting.

## Technology Stack

- **Backend:** Python, Django
- **Database:** SQLite
- **Frontend:** HTML5, CSS3, JavaScript, Bootstrap 5.3
- **Charts:** Chart.js
- **Icons:** Font Awesome 6.4
- **Environment Configuration:** python-decouple
- **Version Control:** Git and GitHub

### Stack Choice and Database Trade-off

I chose Python and Django because they are part of my current professional technology stack. This project demonstrates my practical experience with Django, ORM, authentication, database operations, and backend development.

SQLite was selected because this is a small-scale assignment. It is lightweight, requires no separate database server, and is easy to configure.

For a larger production application with higher concurrency and growing data requirements, I would consider **PostgreSQL or MySQL**, depending on the application's needs.

## Run Locally

**1. Clone the repository**

```bash
git clone <YOUR_REPOSITORY_URL>
cd expense_tracker
```

**2. Create and activate a virtual environment**

Windows:

```bash
python -m venv venv
venv\Scripts\activate
```

macOS / Linux:

```bash
python -m venv venv
source venv/bin/activate
```

**3. Install dependencies**

```bash
pip install -r requirements.txt
```

**4. Configure environment variables**

Create a `.env` file in the project root using `.env.example` as a reference.

```env
SECRET_KEY=your-secret-key
DEBUG=True
ALLOWED_HOSTS=127.0.0.1,localhost
```

The project uses `python-decouple` to load environment variables. Keep `.env` private and never commit it.

**5. Apply migrations**

```bash
python manage.py migrate
```

**6. Create an admin account**

```bash
python manage.py createsuperuser
```

**7. Start the development server**

```bash
python manage.py runserver
```

Open http://127.0.0.1:8000/ in your browser.

## Run Tests

```bash
python manage.py check
python manage.py test
```

## Future Improvements

- PostgreSQL or MySQL integration for production.
- Additional financial reports and analytics.
- Automated deployment pipeline.
