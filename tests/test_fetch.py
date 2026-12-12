#!/usr/bin/env python

import contextlib
import gzip
import io
import os
import tempfile
import unittest
from unittest import mock
import urllib.error
import http.client

import gemmi

# for some reasons, importing common.py here gives me leak warnings
def full_path(filename):
    return os.path.join(os.path.dirname(__file__), filename)

class TestFetch(unittest.TestCase):
    def fetch(self, site):
        cell = gemmi.read_structure(full_path('5i55.cif')).cell
        import gemmi.fetch
        for use_cif in [True, False]:
            try:
                st = gemmi.fetch.read_structure_with_code('5i55', pdb_site=site,
                                                          use_cif=use_cif)
                self.assertEqual(cell, st.cell)
            except urllib.error.URLError as e:
                self.skipTest(f"Cannot connect to {site} ({e})")
            except http.client.RemoteDisconnected as e:
                self.skipTest(f"Couldn't fetch file form {site}: ({e})")
    @unittest.skipIf(__name__ != '__main__', "Skip during unittest discover")
    def test_rcsb(self):
        self.fetch('R')
    @unittest.skipIf(__name__ != '__main__', "Skip during unittest discover")
    def test_pdbe(self):
        self.fetch('E')
    @unittest.skipIf(__name__ != '__main__', "Skip during unittest discover")
    def test_pdbj(self):
        self.fetch('J')

# These tests do not connect to any server: urlopen() is mocked.
class TestFetchOffline(unittest.TestCase):
    def setUp(self):
        import gemmi.fetch
        self.read = gemmi.fetch.read_structure_with_code
        with open(full_path('5i55.cif'), 'rb') as f:
            self.cif_content = f.read()
        self.cell = gemmi.read_structure(full_path('5i55.cif')).cell

    def test_invalid_code(self):
        with mock.patch('urllib.request.urlopen') as urlopen:
            with self.assertRaises(ValueError):
                self.read('../x')
            urlopen.assert_not_called()

    def test_main_with_invalid_code(self):
        import gemmi.fetch
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp_dir, \
             mock.patch('urllib.request.urlopen') as urlopen, \
             mock.patch('sys.argv', ['fetch', 'x/../y']), \
             contextlib.redirect_stdout(io.StringIO()), \
             contextlib.redirect_stderr(io.StringIO()):
            os.chdir(tmp_dir)
            try:
                os.mkdir('x')
                with self.assertRaises(SystemExit):
                    gemmi.fetch.main()
                urlopen.assert_not_called()
                self.assertEqual(os.listdir('.'), ['x'])
            finally:
                os.chdir(cwd)

    def test_copy_in_pdb_dir(self):
        with tempfile.TemporaryDirectory() as pdb_dir:
            path = pdb_dir + gemmi.path_in_pdb_dir('5i55', 'M')
            os.makedirs(os.path.dirname(path))
            with gzip.open(path, 'wb') as f:
                f.write(self.cif_content)
            with mock.patch.dict(os.environ, {'PDB_DIR': pdb_dir}), \
                 mock.patch('urllib.request.urlopen') as urlopen:
                st = self.read('5i55')
                urlopen.assert_not_called()
        self.assertEqual(st.cell, self.cell)

    def test_errors_are_raised(self):
        cwd = os.getcwd()
        with tempfile.TemporaryDirectory() as tmp_dir, \
             mock.patch.dict(os.environ), \
             mock.patch('time.sleep'), \
             contextlib.redirect_stdout(io.StringIO()):
            os.environ.pop('PDB_DIR', None)
            # a file named after the first character of the code is not used
            os.chdir(tmp_dir)
            try:
                with open('5', 'w') as f:
                    f.write('not a structure')
                err = urllib.error.URLError('test')
                with mock.patch('urllib.request.urlopen',
                                side_effect=err) as urlopen:
                    with self.assertRaises(urllib.error.URLError):
                        self.read('5i55')
                    self.assertEqual(urlopen.call_count, 3)
                # error while the response is read
                response = mock.MagicMock()
                response.__enter__.return_value.read.side_effect = \
                        ConnectionResetError('test')
                with mock.patch('urllib.request.urlopen',
                                return_value=response) as urlopen:
                    with self.assertRaises(ConnectionResetError):
                        self.read('5i55')
                    self.assertEqual(urlopen.call_count, 3)
                err = urllib.error.HTTPError('url', 404, 'Not Found', {}, None)
                with mock.patch('urllib.request.urlopen',
                                side_effect=err) as urlopen:
                    with self.assertRaises(urllib.error.HTTPError):
                        self.read('5i55')
                    self.assertEqual(urlopen.call_count, 1)
            finally:
                os.chdir(cwd)

    def test_gzipped_download(self):
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = \
                gzip.compress(self.cif_content)
        with mock.patch.dict(os.environ), \
             mock.patch('urllib.request.urlopen', return_value=response):
            os.environ.pop('PDB_DIR', None)
            st = self.read('5i55', pdb_site='J')
        self.assertEqual(st.cell, self.cell)

if __name__ == '__main__':
    unittest.main()
