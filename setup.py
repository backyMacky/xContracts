from setuptools import setup, find_packages

setup(
    name="rizz",
    version="0.1",
    packages=find_packages(),
    install_requires=[
        'django',
        'celery',
        'redis',
    ],
) 