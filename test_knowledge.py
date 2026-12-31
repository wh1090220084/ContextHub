"""Real offline parser, OCR and BGE tests, isolated DB and browser."""
import tempfile, threading, io, base64
from pathlib import Path
import app
import knowledge as kb
from playwright.sync_api import sync_playwright,expect
from docx import Document
from openpyxl import Workbook
from PIL import Image,ImageDraw,ImageFont
import fitz


def fixtures():
    doc=Document()
    doc.add_paragraph("红外与可见光特征对齐可改善夜间行人检测。")
    doc.add_table(rows=1,cols=1).cell(0,0).text="WFUSE"
    buf=io.BytesIO()
    doc.save(buf)
    yield "paper.docx",buf.getvalue(),"段落 1"
    book=Workbook()
    sheet=book.active
    sheet.title="Experiments"
    sheet.append(["model","PSNR"])
    sheet.append(["WFUSE",34.2])
    buf=io.BytesIO()
    book.save(buf)
    yield "scores.xlsx",buf.getvalue(),"Experiments · 行 2"
    im=Image.new("RGB",(620,130),"white")
    ImageDraw.Draw(im).text((16,12),"ContextHub 2026",fill="black",font=ImageFont.truetype("arial.ttf",55))
    buf=io.BytesIO()
    im.save(buf,"PNG")
    yield "figure.png",buf.getvalue(),"图片 · OCR"
    with fitz.open() as pdf:
        pdf.new_page().insert_text((60,100),"Visible light fusion improves contrast.")
        page=pdf.new_page(width=620,height=130)
        page.insert_image(page.rect,stream=buf.getvalue())
        yield "fusion.pdf",pdf.tobytes(),"第 2 页 · OCR"


with tempfile.TemporaryDirectory() as tmp,sync_playwright() as pw:
    app.DATA=Path(tmp)/"data"
    def call(action,**kw):return kb.handle(app.DATA,dict(action=action,**kw))
    data=list(fixtures())
    assert kb.vector_model()
    for name,raw,locator in data:
        args=dict(owner="p1",name=name,content=base64.b64encode(raw))
        assert call("ingest",**args)["count"]>0
        assert call("ingest",**args)["duplicate"]
        row=next(r for r in call("list",owner="p1")["items"] if r["name"]==name)
        parts=call("view",owner="p1",id=row["id"])
        assert any(p["loc"]==locator for p in parts),name
        if "OCR" in locator:assert "2026" in parts[-1]["text"]
    q='黑暗环境中如何发现路人'
    assert call("search",scope=["p1"],query=q)[0]["name"]=="paper.docx"
    assert not call("search",scope=["p1"],query=q,semantic=False)
    assert not call("search",scope=["p2"],query=q)
    app.route('/save',dict(rev=0,state=dict(models={},i=0,j=0,projects=[
        dict(name="library",kbId="p1",files=[],memory="实验采用 WFUSE",tasks=[
            dict(name="fusion",platform="Gemini",messages=[],notes="",status="进行中")])])))
    server=app.ThreadingHTTPServer(('127.0.0.1',0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    b=pw.chromium.launch(channel='chrome')
    page=b.new_page()
    page.set_default_timeout(7000)
    errors=[]
    page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(f'http://127.0.0.1:{server.server_port}/')
    page.wait_for_selector('#startImport')
    click=page.click
    click('#advanced summary')
    click('#knowledge')
    expect(page.locator('.kbDoc')).to_have_count(4)
    page.set_input_files('#kbFiles',dict(name='more.txt',mimeType='text/plain',buffer=b'experiment.txt comparison'))
    expect(page.locator('.kbDoc')).to_have_count(5)
    page.get_by_text('联合检索',exact=True).click()
    page.fill('#kbQuery','WFUSE')
    click('#kbGo')
    page.locator('#kbHits .kbPassage').filter(has_text='34.2').get_by_text('＋ 引用').click()
    page.check('#rag')
    click('#ok')
    page.wait_for_selector('dialog',state='hidden')
    page.fill('#input','WFUSE')
    page.wait_for_selector('#suggestion button')
    click('#channelManual')
    prompt=page.input_value('#preview')
    assert '[K1]' in prompt and 'PSNR=34.2' in prompt and 'Experiments · 行 2' in prompt
    click('#cancel')
    click('#collab')
    for name in ['Gemini','Qwen']:page.check('.participant[data-name="'+name+'"] .pick')
    assert page.locator('#payloads pre').count()==2
    assert all('[K1]' in v for v in page.locator('#payloads pre').all_text_contents())
    click('#exitStudio')
    click('#record')
    page.fill('#reply','验证结果 [K1]')
    click('#ok')
    page.wait_for_selector('dialog',state='hidden')
    page.reload()
    click('.citation')
    page.wait_for_selector('#ref-1')
    click('#ref-1 button.selected')
    click('#ok')
    page.wait_for_selector('dialog',state='hidden')
    click('.citation')
    assert '34.2' in page.inner_text('#fields')
    click('#close')
    click('#channelManual')
    assert 'PSNR=34.2' not in page.input_value('#preview')
    click('#cancel')
    click('#add')
    page.fill('#name','other')
    page.fill('#title','trial')
    click('#ok')
    page.wait_for_selector('dialog',state='hidden')
    click('#knowledge')
    page.get_by_text('联合检索',exact=True).click()
    page.fill('#kbQuery','WFUSE')
    click('#kbGo')
    page.get_by_text('没有匹配结果，试试缩短关键词。',exact=True).wait_for()
    page.check('#allProjects')
    page.locator('#kbHits .kbPassage').filter(has_text='34.2').first.wait_for()
    assert not errors,errors
    b.close()
    server.shutdown()
    print('PASS real BGE, OCR, four formats, project scope, references, dynamic suggestions and multi-model input')
