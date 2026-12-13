import os

os.environ.setdefault('DJANGO_DEBUG', '1')

from .base import *  # noqa: F403,E402

DEBUG = True
