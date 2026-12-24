# gunicorn.conf.py
import os

bind = '0.0.0.0:5000'
workers = int(os.environ.get('WEB_CONCURRENCY') or 2)
threads = int(os.environ.get('WEB_THREADS') or 4)  # worker gthread : tolère les clients lents
timeout = 60
worker_tmp_dir = '/dev/shm'  # heartbeat en mémoire plutôt que sur overlayfs
max_requests = 1000
max_requests_jitter = 100
accesslog = '-'
