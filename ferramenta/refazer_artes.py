"""Refaz as artes (post, story, reels e capa) de itens AINDA NÃO PUBLICADOS da agenda, com outra escala de fonte.
Mantém frase, legenda, tema e modelo; só troca as imagens/vídeos.
Uso: python3 ferramenta/refazer_artes.py AAAA-MM-DD AAAA-MM-DD ESCALA [--so-um DATA:TURNO]
  ESCALA: 1 = tamanho original; 0.55 = letra bem menor."""
import asyncio, base64, json, re, subprocess, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from playwright.async_api import async_playwright
ROOT = pathlib.Path(__file__).resolve().parent.parent
FER = ROOT/"ferramenta"
ini, fim, escala = sys.argv[1], sys.argv[2], float(sys.argv[3])
so = sys.argv[5] if len(sys.argv) > 5 and sys.argv[4] == "--so-um" else None
CHROME = "/usr/bin/google-chrome"
FONT_CSS = f"""
@font-face{{font-family:"Instrument Serif";font-style:normal;font-weight:400;src:url(file://{FER}/fontes/InstrumentSerif-Regular.ttf)}}
@font-face{{font-family:"Instrument Serif";font-style:italic;font-weight:400;src:url(file://{FER}/fontes/InstrumentSerif-Italic.ttf)}}
@font-face{{font-family:"Newsreader";font-weight:200 800;src:url(file://{FER}/fontes/Newsreader.ttf)}}
@font-face{{font-family:"Newsreader";font-style:italic;font-weight:200 800;src:url(file://{FER}/fontes/Newsreader-Italic.ttf)}}
"""
plain = lambda t: re.sub(r"\s*\n\s*", " ", t.replace("*", "")).strip()

# frases com marcação (*destaque*) e autor, achadas pela frase limpa da legenda
banco = {}
for f in sorted((FER/"frases").glob("*.json")):
    d = json.load(open(f))
    for k, v in d.items():
        if k == "_datas":
            for turnos in v.values():
                for x in turnos.values(): banco.setdefault(plain(x[0]), (x[0], x[1] or ""))
        elif isinstance(v, list):
            for x in v: banco.setdefault(plain(x[0]), (x[0], x[1] or ""))

JS_BANK = "() => { const R=window.__rumo; const o=[]; for (const k in R.BANK) R.BANK[k].forEach(p=>o.push(p)); return o; }"
JS_STATIC = r"""
async (it) => { const R=window.__rumo; const [y,m,d]=it.iso.split('-').map(Number);
  const S={date:new Date(y,m-1,d), cat:it.cat, text:it.text, author:it.author, template:it.template, bg:it.bg, escala:it.escala};
  R.draw(S); return {img:R.cv.toDataURL('image/jpeg',0.93), cap:R.captionFor(S)}; }"""
JS_REEL = r"""
async (it) => { const R=window.__rumo; const [y,m,d]=it.iso.split('-').map(Number);
  const S={date:new Date(y,m-1,d), cat:it.cat, text:it.text, author:it.author, template:it.template, bg:it.bg, escala:it.escala};
  const r=await R.recordReel(S); const dur=R.draw.duration;
  R.draw(S,{t:1e6}); const cover=R.cv.toDataURL('image/jpeg',0.92);
  const u8=new Uint8Array(await r.blob.arrayBuffer()); let bin='';
  for (let i=0;i<u8.length;i+=0x8000) bin+=String.fromCharCode.apply(null,u8.subarray(i,i+0x8000));
  return {vid:btoa(bin), ext:r.ext, dur, cover, cap:R.captionFor(S)}; }"""

async def main():
    ag_path = ROOT/"agenda.json"
    agenda = json.load(open(ag_path))
    alvo = [x for x in agenda if ini <= x["data"] <= fim and not x.get("publicado")
            and (not so or f"{x['data']}:{x['turno']}" == so)]
    async with async_playwright() as p:
        b = await p.chromium.launch(executable_path=CHROME, args=["--allow-file-access-from-files"])
        pg = await b.new_page(viewport={"width":1200,"height":900})
        await pg.goto(f"file://{FER}/estudio.html")
        await pg.add_style_tag(content=FONT_CSS)
        await pg.evaluate("Promise.all([document.fonts.load('400 100px \"Instrument Serif\"'),document.fonts.load('italic 400 100px \"Instrument Serif\"'),document.fonts.load('600 100px \"Newsreader\"'),document.fonts.load('italic 600 100px \"Newsreader\"')])")
        for x in await pg.evaluate(JS_BANK): banco.setdefault(plain(x[0]), (x[0], x[1] or ""))
        for x in alvo:
            linhas = x["legenda"].split("\n\n")[1].split("\n— ")
            frase, autor_leg = linhas[0], (linhas[1] if len(linhas) > 1 else "")
            if frase not in banco: raise SystemExit(f"frase não achada: {x['data']} {x['turno']}: {frase}")
            texto, autor = banco[frase]
            tpl, bg = x["modelo"].split("-")
            it = {"iso":x["data"], "cat":x["tema"], "text":texto, "author":autor or autor_leg, "template":tpl, "bg":bg, "escala":escala}
            if x["tipo"] == "post":
                r = await pg.evaluate(JS_STATIC, it)
                assert r["cap"] == x["legenda"], f"legenda mudaria em {x['data']} {x['turno']}"
                (ROOT/x["arquivo"]).write_bytes(base64.b64decode(r["img"].split(",")[1]))
                if x.get("story"):
                    from PIL import Image
                    im = Image.open(ROOT/x["arquivo"]).convert("RGB"); St = Image.new("RGB",(1080,1920),im.getpixel((5,5)))
                    St.paste(im,(0,(1920-im.height)//2)); St.save(ROOT/x["story"], quality=92)
            elif x["tipo"] == "reels":
                r = await pg.evaluate(JS_REEL, it)
                assert r["cap"] == x["legenda"], f"legenda mudaria em {x['data']} {x['turno']}"
                raw = ROOT/(x["arquivo"].replace(".mp4", "-raw."+r["ext"])); raw.write_bytes(base64.b64decode(r["vid"]))
                subprocess.run(["ffmpeg","-loglevel","error","-y","-i",str(raw),"-f","lavfi","-i","anullsrc=r=44100:cl=stereo","-shortest",
                    "-c:v","libx264","-profile:v","high","-pix_fmt","yuv420p","-r","30","-preset","veryfast","-crf","20",
                    "-c:a","aac","-b:a","128k","-movflags","+faststart",str(ROOT/x["arquivo"])], check=True)
                raw.unlink()
                (ROOT/x["capa"]).write_bytes(base64.b64decode(r["cover"].split(",")[1]))
                x["thumb_offset_ms"] = int((r["dur"]-1)*1000)
            else:
                print("pulado (tipo", x["tipo"], ")", x["data"], x["turno"]); continue
            x["escala"] = escala
            print(x["data"], x["turno"], x["tipo"], x["modelo"], flush=True)
        await b.close()
    json.dump(agenda, open(ag_path,"w"), ensure_ascii=False, indent=2)
asyncio.run(main())
