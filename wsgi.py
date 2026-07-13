import sys
import os

project_root = os.path.dirname(os.path.abspath(__file__))
backend_dir = os.path.join(project_root, 'backend')
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

if project_root not in sys.path:
    sys.path.insert(0, project_root)

from backend.app import app as application

if __name__ == '__main__':
    application.run()
