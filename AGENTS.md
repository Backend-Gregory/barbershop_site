# Repository Guidelines

## Project Structure

FastAPI entry point is main:app. Models live in database.py and Alembic revisions in migrations/versions. The public page is index.html and the owner sign-in page is admin.html. CSS, ES modules, and local assets live in styles/, scripts/, and assets/. PWA entry points are manifest.json and sw.js.

## Local Development

Use Python 3.11+, venv, pip, and PostgreSQL. From the project root run `python3 -m venv .venv`, `source .venv/bin/activate`, and `python -m pip install -r requirements-dev.txt`. Copy .env.example to .env if absent and configure DATABASE_URL and ADMIN_PASSWORD as described in README.md. Run `alembic upgrade head` and `python -m uvicorn main:app --host 127.0.0.1 --port 8000`. Preview / and /admin on that server. Never serve the project root as a static directory because it contains .env.

## Coding Style and Naming

Use two spaces for HTML, CSS, and JavaScript indentation. Choose lowercase, hyphenated filenames such as `service-card.css` and `shop-interior.webp`. Use semantic HTML, give informative photos descriptive alt text, and keep keyboard focus visible.

## Testing

Use a test database with schema creation privileges. Run `alembic check` and `python -m pytest -q`. Before submitting a page change, check mobile and desktop layouts, navigate by keyboard, and verify that images load. Check any phone or booking links against their intended destinations without placing a call or submitting a booking.

## Commits and Pull Requests

There is no Git history to establish a commit convention. Use short, imperative subjects such as `Add opening hours to the homepage`. Keep each commit focused on one change.

In each pull request, describe the user-visible effect, link any related issue, and list the checks you ran. Include mobile and desktop screenshots for layout changes.
