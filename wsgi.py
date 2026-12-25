"""生产环境入口：gunicorn --workers 1 --threads 4 wsgi:app。"""

from app import app, bootstrap_data

bootstrap_data()
