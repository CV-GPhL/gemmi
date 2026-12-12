
import gzip
import http.client
import os
import urllib.request
import urllib.error
import time
from typing import Optional

import gemmi

def get_url_for_code(pdb_id: str, use_cif: bool = True, pdb_site: str = 'R') -> str:
    pdb_site = pdb_site.upper()[0]
    if pdb_site == 'R':
        url_prefix = f"https://files.rcsb.org/download/{pdb_id.upper()}"
        if use_cif:
            return f"{url_prefix}.cif"
        else:
            return f"{url_prefix}.pdb"
    elif pdb_site == 'E':
        url_prefix = "https://www.ebi.ac.uk/pdbe/entry-files/download"
        if use_cif:
            return f"{url_prefix}/{pdb_id.lower()}.cif"
        else:
            return f"{url_prefix}/pdb{pdb_id.lower()}.ent"
    elif pdb_site == 'U': # also 'E', but _updated cif file
        url_prefix = "https://www.ebi.ac.uk/pdbe/entry-files/download"
        if use_cif:
            return f"{url_prefix}/{pdb_id.lower()}_updated.cif"
        else:
            raise RuntimeError(f"updated PDBe files must be in mmCIF not PDB format")
    elif pdb_site == 'J':
        filetype = ('M' if use_cif else 'P')
        return f"https://data.pdbj.org/pub/pdb/data/{gemmi.path_in_pdb_dir(pdb_id, filetype)}"
    else:
        raise RuntimeError(f"{pdb_site=}; expected 'R', 'E','U', or 'J' (RCSB/Europe/E-updated/Japan)")

def _check_pdb_code(pdb_id: str) -> None:
    if not gemmi.is_pdb_code(pdb_id):
        raise ValueError(f"not a PDB code: {pdb_id!r}")

def _decompress_if_gzipped(content: bytes) -> bytes:
    # files from PDBj are gzipped (the URL ends with .gz)
    if content[:2] == b'\x1f\x8b':
        return gzip.decompress(content)
    return content

def read_structure_with_code(pdb_id: str, use_cif: bool = True, pdb_site: str = 'R') -> Optional[gemmi.Structure]:
    """Read the structure of a PDB entry from $PDB_DIR or from a PDB site.

    If $PDB_DIR is set and has the file (4-character codes only), it is
    read from there. Otherwise it is downloaded from RCSB (pdb_site='R'),
    PDBe ('E', or 'U' for the updated mmCIF) or PDBj ('J').
    Raises ValueError if pdb_id is not a PDB code. A failed download is
    tried three times in total, except for HTTP errors 4xx other than 429
    (e.g. 404); then the error (urllib.error.URLError, OSError or
    http.client.HTTPException) is raised.
    """
    _check_pdb_code(pdb_id)
    # this also checks pdb_site
    url = get_url_for_code(pdb_id, use_cif, pdb_site)
    # $PDB_DIR layout is defined only for 4-character codes
    if os.getenv('PDB_DIR') and len(pdb_id) == 4:
        local_path = gemmi.expand_if_pdb_code(pdb_id, 'M' if use_cif else 'P')
        if os.path.isfile(local_path):
            return gemmi.read_structure(local_path)
    for i in range(3):
        try:
            with urllib.request.urlopen(url, timeout=10) as response:
                content = _decompress_if_gzipped(response.read())
                if use_cif:
                    doc = gemmi.cif.read_string(content)
                    return gemmi.make_structure_from_block(doc[0])
                else:
                    return gemmi.read_pdb_string(content)
        # URLError is a subclass of OSError, which also covers timeouts and
        # connection errors while the response is read
        except (OSError, http.client.HTTPException) as e:
            # do not retry if the file is not there (HTTP 404, etc)
            client_error = (isinstance(e, urllib.error.HTTPError) and
                            e.code < 500 and e.code != 429)
            if i == 2 or client_error:
                raise
            print(f"Retrying {url} after error: {e}")
            time.sleep(2 * (i + 1))
    return None

def main():
    import sys
    import argparse
    parser = argparse.ArgumentParser(description='Fetch PDB/CIF files.')
    parser.add_argument('-p', '--pdb', action='store_true',
                        help='fetch PDB format (default: mmCIF)')
    site_group = parser.add_mutually_exclusive_group()
    site_group.add_argument('-e', '--pdbe', action='store_const', const='E', dest='pdb_site',
                            help='fetch from PDBe')
    site_group.add_argument('-u', '--udpated', action='store_const', const='u', dest='pdb_site',
                            help='fetch "updated" file from PDBe')
    site_group.add_argument('-j', '--pdbj', action='store_const', const='J', dest='pdb_site',
                            help='fetch from PDBj')
    parser.set_defaults(pdb_site='R')
    parser.add_argument('pdb_ids', nargs='+', help='PDB IDs')
    args = parser.parse_args()

    use_cif = not args.pdb

    for pdb_id in args.pdb_ids:
        if not gemmi.is_pdb_code(pdb_id):
            parser.error(f'not a PDB code: {pdb_id}')
    for pdb_id in args.pdb_ids:
        url = get_url_for_code(pdb_id, use_cif=use_cif, pdb_site=args.pdb_site)
        print(f'get {url}...')
        with urllib.request.urlopen(url, timeout=5) as response:
            content = _decompress_if_gzipped(response.read())
            ext = ('.cif' if use_cif else '.pdb')
            if args.pdb_site == 'u':
                ext = '_updated.cif'
            output_path = pdb_id + ext
            print(f'write {output_path}...')
            with open(output_path, 'wb') as output_file:
                output_file.write(content)

if __name__ == '__main__':
    main()
