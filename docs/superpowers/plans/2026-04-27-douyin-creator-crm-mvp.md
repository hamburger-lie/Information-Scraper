# Douyin Creator CRM MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the README-defined compliant creator outreach MVP with FastAPI, PostgreSQL models, review workflows, scoring, risk checks, a simple admin UI, Docker, seed data, and API examples.

**Architecture:** The backend is a FastAPI app with SQLAlchemy models and Alembic migrations. Business rules live in focused service modules for scoring, contact extraction, risk classification, and Scrapfly URL safety. The admin UI is server-rendered with Jinja2 so the MVP can ship quickly without a separate frontend build.

**Tech Stack:** Python 3.12, FastAPI, SQLAlchemy 2, Alembic, Pydantic Settings, PostgreSQL, Jinja2, pytest, Docker Compose.

---

### File Structure

- `app/main.py`: FastAPI app factory, route registration, static/templates setup.
- `app/core/config.py`: environment-driven settings.
- `app/core/database.py`: SQLAlchemy engine/session/base.
- `app/models/*.py`: database models split by business area.
- `app/schemas/*.py`: Pydantic request/response schemas.
- `app/services/scoring.py`: creator score and grade calculation.
- `app/services/contact_extraction.py`: compliant business contact extraction.
- `app/services/risk.py`: contact risk classification.
- `app/services/scrapfly_client.py`: station-external scrape wrapper and Douyin URL refusal.
- `app/api/*.py`: JSON API routers.
- `app/web/routes.py`: simple HTML admin pages.
- `app/templates/*.html`: admin UI templates.
- `alembic/`: migration environment and initial schema migration.
- `scripts/seed.py`: minimum three rows per table where practical.
- `tests/`: focused pytest coverage for compliance-critical modules and API smoke tests.
- `docker-compose.yml`, `Dockerfile`, `.env.example`, `requirements.txt`: local startup.
- `examples/api.http`: API test examples.

### Task 1: Project Skeleton And Dependencies

- [ ] Create Python package directories, `requirements.txt`, `.env.example`, `Dockerfile`, and `docker-compose.yml`.
- [ ] Add FastAPI app bootstrapping and database configuration.
- [ ] Verify the app imports with `python -m compileall app`.

### Task 2: Compliance Services With TDD

- [ ] Write failing tests for Douyin URL refusal, allowed offsite URLs, score grade boundaries, business-context contact extraction, and risk classification.
- [ ] Implement `scoring.py`, `contact_extraction.py`, `risk.py`, and `scrapfly_client.py`.
- [ ] Run `pytest tests/test_services.py -v` and keep it green.

### Task 3: Models And Migration

- [ ] Create SQLAlchemy models for all README tables, including timestamps, foreign keys, consent flags, review/status fields, and enums as strings.
- [ ] Configure Alembic and add an initial migration matching the models.
- [ ] Verify metadata can create tables against SQLite in tests.

### Task 4: Core APIs

- [ ] Add routers for candidates, scrape tasks/pages, leads review, outreach, CRM intake, brand demands, matches, and do-not-contact entries.
- [ ] Add tests for candidate creation/listing, CRM consent separation, Douyin scrape refusal, and lead review gating.
- [ ] Run API tests with `pytest`.

### Task 5: Admin UI

- [ ] Add server-rendered pages for candidate list/create, scrape task list/create, lead review, outreach records, CRM entries, brand demands, matches, and do-not-contact list.
- [ ] Keep UI simple, dense, and operational; no marketing landing page.
- [ ] Verify templates render through FastAPI test client.

### Task 6: Seed Data And Examples

- [ ] Add `scripts/seed.py` with at least three representative rows for the main workflow tables.
- [ ] Add `examples/api.http` with local API calls.
- [ ] Update README with local startup commands while preserving the original project plan.

### Task 7: End-To-End Verification

- [ ] Run `python -m compileall app scripts`.
- [ ] Run `pytest`.
- [ ] If Docker is available, run `docker compose config`.
- [ ] Start the dev server and report the local URL.
