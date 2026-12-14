"""Check generated PPTX geometry and editable text, then convert it to an actual PDF with LibreOffice."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
from xml.etree import ElementTree as ET
from zipfile import ZipFile

NS={'p':'http://schemas.openxmlformats.org/presentationml/2006/main','a':'http://schemas.openxmlformats.org/drawingml/2006/main'}

def verify(path:Path,out:Path):
    problems=[]
    with ZipFile(path) as archive:
        presentation=ET.fromstring(archive.read('ppt/presentation.xml'))
        size=presentation.find('p:sldSz',NS)
        width,height=int(size.get('cx')),int(size.get('cy'))
        slides=[n for n in archive.namelist() if n.startswith('ppt/slides/slide') and n.endswith('.xml')]
        editable=0
        for name in slides:
            slide=ET.fromstring(archive.read(name))
            editable+=len(slide.findall('.//a:t',NS))
            for transform in slide.findall('.//a:xfrm',NS):
                off,ext=transform.find('a:off',NS),transform.find('a:ext',NS)
                if off is None or ext is None:
                    continue
                x,y,cx,cy=(int(off.get('x')),int(off.get('y')),int(ext.get('cx')),int(ext.get('cy')))
                if min(x,y)<-2000 or x+cx>width+2000 or y+cy>height+2000:
                    problems.append({'slide':name,'box':[x,y,cx,cy],'page':[width,height]})
        assert len(slides)>=2 and editable>0,'Slides must contain actual scenes and editable text'
    executable=shutil.which('libreoffice')
    if not executable:
        raise SystemExit('LibreOffice is not installed; actual open/conversion checks were not performed')
    with tempfile.TemporaryDirectory(prefix='signaldesk-lo-') as profile:
        result=subprocess.run([executable,'-env:UserInstallation='+Path(profile).as_uri(),'--headless',
            '--convert-to','pdf','--outdir',str(out),str(path)],capture_output=True,text=True,timeout=120)
        if result.returncode:
            raise RuntimeError(result.stderr[-500:])
    pdf=out/(path.stem+'.pdf')
    assert pdf.is_file() and pdf.stat().st_size>0,'LibreOffice did not generate an actual PDF'
    return {'pptx':path.name,'slides':len(slides),'editable_text_runs':editable,'overflow':problems,'pdf':str(pdf)}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory',type=Path)
    args=parser.parse_args()
    root=args.directory.resolve()
    out=root/'verification'
    out.mkdir(exist_ok=False)
    results=[verify(root/'presentation'/name,out) for name in ['landscape.pptx','portrait.pptx']]
    print(json.dumps(results,ensure_ascii=False))
    if any(item['overflow'] for item in results):
        raise SystemExit(1)

if __name__=='__main__':
    main()
