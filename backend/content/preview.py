"""从实际 PPTX 生成预览，而不是让浏览器猜测最终排版。"""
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
                raise RuntimeError('LibreOffice 未生成实际 PDF，不能提供 PPT 预览')
            target=root/'previews'/orientation
            target.mkdir(parents=True,exist_ok=False)
            subprocess.run([poppler,'-png','-scale-to','1280','-r','96',str(pdf),str(target/'slide')],
                check=True,capture_output=True,timeout=120)
            pages=list(target.glob('slide-*.png'))
            if not pages:
                raise RuntimeError('PDF 未能生成实际页面图片')
            for page in sorted(pages):
                index=int(page.stem.rsplit('-',1)[1])-1
                files.append({'kind':f'preview_{orientation}:{index}','path':str(page.resolve()),
                    'media_type':'image/png','size':page.stat().st_size})
    return {'status':'ready','variant':'90s','files':files}

async def render_previews(root:Path)->dict:
    return await asyncio.to_thread(_render_previews,root)
