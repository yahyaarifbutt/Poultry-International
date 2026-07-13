import sys
import os

# Ensure backend folder is in the system path so all internal imports work
backend_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'backend')
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from backend.app import app

if __name__ == '__main__':
    app.run(debug=True)
