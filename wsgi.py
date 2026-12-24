"""Entry point for hosting services. They run:  gunicorn wsgi:app

Use only one worker process. The blockchain is kept in memory and protected by a lock,
so two processes would not see each other's new blocks. Threads are fine.
"""
from web.app import DATA_FOLDER, create_app
from web.demo import create_demo

if not DATA_FOLDER.exists():
    create_demo(DATA_FOLDER)

app = create_app()
# Hosting services use HTTPS, so the login cookie must never travel over plain HTTP.
app.config["SESSION_COOKIE_SECURE"] = True
