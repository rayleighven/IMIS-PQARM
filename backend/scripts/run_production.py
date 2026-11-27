"""
Waitress WSGI runner for production deployment on Windows.
"""

import os
import sys
from waitress import serve
from pathlib import Path

# Add backend directory to sys.path
BASE_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE_DIR))

# Load WSGI application
from records_system.wsgi import application

if __name__ == '__main__':
    from documents.maintenance import start_maintenance
    start_maintenance()
    port = 8081
    host = os.environ.get('HOST', '127.0.0.1')
    print(f"Serving Office Records Management System on http://{host}:{port}")
    serve(application, host=host, port=port, threads=6)
