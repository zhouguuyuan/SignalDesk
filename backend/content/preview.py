"""Generate previews from actual PPTX files rather than browser approximations of the final layout."""
import asyncio
from pathlib import Path
import shutil
import subprocess
import tempfile


def _render_previews(root:Path)->dict:
    office,poppler=shutil.which('libreoffice'),shutil.which('pdftoppm')
    missing=[name for name,value in [('libreoffice',office),('pdftoppm',poppler)] if not value]
    if missing:
        return {'status':'not_configured','missing':missing,'files':[]}
    files=[]
    with tempfile.TemporaryDirectory(prefix='signaldesk-preview-') as temporary:
        temp=Path(temporary)
        profile=temp/'profile'
        for orientation in ('landscape','portrait'):
            deck=root/'presentation'/f'{orientation}.pptx'
            subprocess.run([office,'-env:UserInstallation='+profile.as_uri(),'--headless','--convert-to',
                'pdf','--outdir',str(temp),str(deck)],check=True,capture_output=True,timeout=120)
            pdf=temp/f'{orientation}.pdf'
            if not pdf.is_file():
                raise RuntimeError('LibreOffice did not generate an actual PDF; slide preview is unavailable')
            target=root/'previews'/orientation
            target.mkdir(parents=True,exist_ok=False)
            subprocess.run([poppler,'-png','-scale-to','1280','-r','96',str(pdf),str(target/'slide')],
                check=True,capture_output=True,timeout=120)
            pages=list(target.glob('slide-*.png'))
            if not pages:
                raise RuntimeError('The PDF did not produce actual page images')
            for page in sorted(pages):
                index=int(page.stem.rsplit('-',1)[1])-1
                files.append({'kind':f'preview_{orientation}:{index}','path':str(page.resolve()),
                    'media_type':'image/png','size':page.stat().st_size})
    return {'status':'ready','variant':'90s','files':files}

async def render_previews(root:Path)->dict:
    return await asyncio.to_thread(_render_previews,root)
