import unittest
from app import app
import rbac

class GhostUrlSecurityTest(unittest.TestCase):
    def setUp(self):
        self.app = app
        self.app.config['TESTING'] = True
        self.app.config['SECRET_KEY'] = 'test_secret_key'
        self.client = self.app.test_client()
        
    def test_fail_secure_on_ghost_url(self):
        """
        Verify that accessing restricted system routes (Ghost URLs)
        is intercepted and blocked by the Fail-Secure middleware.
        """
        print("\n--- Running Fail-Secure Ghost URL Test ---")
        with self.client as c:
            # Simulate a logged-in non-admin user
            with c.session_transaction() as sess:
                sess['user_id'] = 9999
                sess['username'] = 'test_viewer'
                sess['role'] = 'viewer'
                sess['role_id'] = 4
                sess['permissions'] = ['dashboard:view']
                sess['permissions_version'] = rbac.RBAC_SYSTEM_VERSION
            
            # Access a restricted settings route (Ghost URL bypass attempt)
            response = c.get('/add_partner')
            
            # Since the user lacks permission for this route,
            # request should trigger Fail-Secure (redirecting back to dashboard)
            print(f"Status Code: {response.status_code}")
            print(f"Redirect Target: {response.headers.get('Location')}")
            
            # Assert redirection back to dashboard
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.headers.get('Location').endswith('/dashboard') or response.headers.get('Location').endswith('/'))
            print("✓ Fail-Secure Interceptor successfully blocked access to the Ghost URL.")

    def test_dynamic_versioning_and_re_cache(self):
        """
        Verify that changing global RBAC_SYSTEM_VERSION triggers session permission re-caching.
        """
        print("\n--- Running Dynamic Versioning Cache Sync Test ---")
        with self.client as c:
            # Simulate a logged-in user with an older permissions version
            with c.session_transaction() as sess:
                sess['user_id'] = 1  # Standard admin/user id that exists in db
                sess['username'] = 'admin'
                sess['role'] = 'admin'
                sess['role_id'] = 1
                sess['permissions_version'] = rbac.RBAC_SYSTEM_VERSION - 1
            
            # Make a request to trigger the before_request middleware
            response = c.get('/dashboard')
            
            # Check if permissions_version in session was updated to match current global version
            with c.session_transaction() as sess:
                current_ver = sess.get('permissions_version')
                print(f"Session Version: {current_ver} | Global System Version: {rbac.RBAC_SYSTEM_VERSION}")
                self.assertEqual(current_ver, rbac.RBAC_SYSTEM_VERSION)
            print("✓ Session permissions version successfully synchronized with global system version.")

if __name__ == '__main__':
    unittest.main()
