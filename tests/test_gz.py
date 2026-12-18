#!/usr/bin/env python

import gzip
import os
import random
import struct
import unittest
import zlib
import gemmi
from common import full_path, get_path_for_tempfile

def make_cif(nrows):
    # one value per row, so that a cut-off file can still be parsed
    rng = random.Random(1)
    lines = ['data_t', 'loop_', '_t.value']
    for _ in range(nrows):
        lines.append('%.3f' % (rng.random() * 1000))
    return ('\n'.join(lines) + '\n').encode()

def make_pdb(natoms):
    # ATOM lines end with the B-factor (column 66), i.e. the blank columns
    # after it are stripped, as the format allows
    rng = random.Random(2)
    lines = ['CRYST1   50.000   60.000   70.000  90.00  90.00  90.00 P 1']
    for i in range(1, natoms + 1):
        lines.append('ATOM  %5d  CA  ALA A%4d    %8.3f%8.3f%8.3f  1.00%6.2f' % (
            i, i % 10000, rng.uniform(-50, 50), rng.uniform(-50, 50),
            rng.uniform(-50, 50), rng.uniform(5, 80)))
    # No END record, so that the reader reads to the end of the stream
    # (the reader stops at END - see test_early_stop()).
    return ('\n'.join(lines) + '\n').encode()

def with_bad_crc(data):
    gz = bytearray(gzip.compress(data))
    gz[-8] ^= 0xff  # the first byte of CRC-32 in the gzip trailer
    return bytes(gz)

def truncated(data):
    # gemmi estimates the uncompressed size from the last 4 bytes of the file
    # and rejects values that are far off. Cut the file where these bytes
    # pass that check, and where the data that can be decompressed ends with
    # a complete line (with or without its newline), so that a reader can
    # tell that data is missing only from zlib.
    # Such a place does not exist in every compressed stream, so try other
    # compression levels if needed.
    for level in range(9, 0, -1):
        gz = gzip.compress(data, level)
        dec = zlib.decompressobj(wbits=31)
        pos = 0
        out_len = 0  # length of data decompressed from gz[:pos]
        for cut in range(len(gz) // 2, len(gz) - 8):
            isize = struct.unpack('<I', gz[cut-4:cut])[0]
            if cut <= isize + 100 and isize <= 100 * cut:
                out_len += len(dec.decompress(gz[pos:cut]))
                pos = cut
                if b'\n' in (data[out_len-1:out_len], data[out_len:out_len+1]):
                    return gz[:cut]
    raise AssertionError('no suitable place to cut the file')


class TestGz(unittest.TestCase):
    def write_tmp(self, content, suffix):
        path = get_path_for_tempfile(suffix=suffix)
        self.addCleanup(os.remove, path)
        with open(path, 'wb') as f:
            f.write(content)
        return path

    def test_complete_files(self):
        path = self.write_tmp(gzip.compress(make_cif(100)), '.cif.gz')
        block = gemmi.cif.read(path).sole_block()
        self.assertEqual(len(block.find_values('_t.value')), 100)
        path = self.write_tmp(gzip.compress(make_pdb(100)), '.pdb.gz')
        self.assertEqual(gemmi.read_structure(path)[0].count_atom_sites(), 100)

    # The error is found only after all data was read. Before, it was
    # ignored at the end of file.
    def test_bad_crc(self):
        # read into memory at once
        path = self.write_tmp(with_bad_crc(make_cif(100)), '.cif.gz')
        with self.assertRaisesRegex(RuntimeError, 'incorrect data check'):
            gemmi.cif.read(path)
        # read line by line
        path = self.write_tmp(with_bad_crc(make_pdb(100)), '.pdb.gz')
        with self.assertRaisesRegex(RuntimeError, 'incorrect data check'):
            gemmi.read_structure(path)

    def test_truncated(self):
        # check the message: a cut-off last line can also make the parser fail
        path = self.write_tmp(truncated(make_cif(100000)), '.cif.gz')
        with self.assertRaisesRegex(RuntimeError, 'unexpected end of file'):
            gemmi.cif.read(path)
        path = self.write_tmp(truncated(make_pdb(20000)), '.pdb.gz')
        with self.assertRaisesRegex(RuntimeError, 'unexpected end of file'):
            gemmi.read_structure(path)

    # Readers that stop before the end of the stream (PDB at END, XDS_ASCII
    # at !END_OF_DATA, CCP4 maps after the data). Since version 1.4, zlib
    # first delivers all data decompressed before an error, and until the
    # next read only gzerror() knows about the error. MTZ reads to the end
    # (appended text), but with a pending error zlib 1.4 refuses gzseek(),
    # which the MTZ reader uses.
    def test_early_stop(self):
        for filename, reader in [('1orc.pdb', gemmi.read_structure),
                                 ('INTEGRATE-tiny.HKL', gemmi.read_xds_ascii),
                                 ('5i55_tiny.ccp4', gemmi.read_ccp4_map),
                                 ('5e5z.mtz', gemmi.read_mtz_file)]:
            with open(full_path(filename), 'rb') as f:
                data = f.read()
            suffix = '.' + filename.split('.', 1)[1] + '.gz'
            path = self.write_tmp(gzip.compress(data), suffix)
            reader(path)
            path = self.write_tmp(with_bad_crc(data), suffix)
            with self.assertRaisesRegex(RuntimeError, 'incorrect data check',
                                        msg=filename):
                reader(path)

if __name__ == '__main__':
    unittest.main()
