"""Verify pinned SCARE and install its separately distributed SQLite databases."""
import argparse
import hashlib
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
COMMIT='ee26606edb32b1a8fe3ef1603b8d1dc78e024e3b'
DATABASES=('mimic_iv','eicu','mimicsql')
ARCHIVE_ID='1k_k8CGV2zMdbaeYcTWdJwbF4yfC2AXat'

def install_archive(archive,force=False):
    # Only recognized assets are copied; archive paths never become destinations.
    with zipfile.ZipFile(archive) as bundle:
        for dataset in DATABASES:
            candidates=[n for n in bundle.namelist() if Path(n).name==dataset+'.sqlite' and '__MACOSX' not in n]
            if len(candidates)!=1:
                raise ValueError('Expected exactly one '+dataset+'.sqlite in archive')
            target=ROOT/'data/databases'/dataset/(dataset+'.sqlite')
            if target.exists() and not force:
                print('Kept existing',target.relative_to(ROOT));continue
            target.parent.mkdir(parents=True,exist_ok=True)
            with bundle.open(candidates[0]) as source, tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as output:
                temp=Path(output.name)
                try:
                    shutil.copyfileobj(source,output)
                    output.close()
                    with temp.open('rb') as header:
                        valid=header.read(16)==b'SQLite format 3\x00'
                    if not valid:
                        raise ValueError('Not a SQLite database: '+candidates[0])
                    temp.replace(target)
                finally:
                    temp.unlink(missing_ok=True)
            print('Installed',target.relative_to(ROOT))

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    group=parser.add_mutually_exclusive_group()
    group.add_argument('--database-archive',type=Path)
    group.add_argument('--download-databases',action='store_true')
    parser.add_argument('--force',action='store_true',help='Replace existing local databases')
    args=parser.parse_args()
    vendor=ROOT/'vendor/SCARE'
    if not (vendor/'correction-data/mimic_iv_test_set_correction_data.json').exists():
        subprocess.run(['git','submodule','update','--init','--recursive'],cwd=ROOT.parent,check=True)
    actual=subprocess.check_output(['git','rev-parse','HEAD'],cwd=vendor,text=True).strip()
    if actual!=COMMIT:
        raise SystemExit('Unexpected SCARE revision: '+actual+'; expected '+COMMIT)
    if args.database_archive:
        install_archive(args.database_archive,args.force)
    elif args.download_databases:
        try: import gdown
        except ImportError: raise SystemExit('Install optional download support: pip install -r requirements-data.txt')
        with tempfile.TemporaryDirectory() as directory:
            archive=Path(directory)/'databases.zip'
            gdown.download(id=ARCHIVE_ID,output=str(archive),quiet=False)
            install_archive(archive,args.force)
    missing=[]
    for dataset in DATABASES:
        path=ROOT/'data/databases'/dataset/(dataset+'.sqlite')
        if not path.exists():
            missing.append(dataset);continue
        with path.open('rb') as stream:
            digest=hashlib.file_digest(stream,'sha256').hexdigest()
        print(dataset,path.stat().st_size,'bytes; sha256='+digest)
    if missing:
        raise SystemExit('Missing databases: '+', '.join(missing)+'. Supply --database-archive PATH or --download-databases.')
    print('Pinned SCARE and all databases ready.')

if __name__=='__main__':main()
