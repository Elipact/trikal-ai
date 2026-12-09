import os, sqlite3, json, re, hashlib, io, zipfile, math
from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager
from fastapi import FastAPI, HTTPException, UploadFile, File, Form
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from typing import Literal
from engine import chart
BASE=Path(__file__).parent; DB=os.environ.get('TRIKAL_DB',str(BASE/'trikal.sqlite3'))
app=FastAPI(title='TRIKAL AI Research Foundation',version='0.1.0')
def now(): return datetime.now(timezone.utc).isoformat()
@contextmanager
def db():
    c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; c.execute('PRAGMA foreign_keys=ON')
    try: yield c; c.commit()
    finally: c.close()
def init():
    with db() as c: c.executescript('''
CREATE TABLE IF NOT EXISTS persona(id INTEGER PRIMARY KEY, alias TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS persona_version(id INTEGER PRIMARY KEY, persona_id INTEGER REFERENCES persona(id) ON DELETE CASCADE, data TEXT NOT NULL, created TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS source(id INTEGER PRIMARY KEY, title TEXT, filename TEXT, hash TEXT UNIQUE, classification TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS chunk(id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES source(id) ON DELETE CASCADE, locator TEXT, body TEXT);
CREATE VIRTUAL TABLE IF NOT EXISTS chunk_fts USING fts5(body, content='chunk', content_rowid='id');
CREATE TRIGGER IF NOT EXISTS chunk_insert AFTER INSERT ON chunk BEGIN INSERT INTO chunk_fts(rowid,body) VALUES(new.id,new.body); END;
CREATE TRIGGER IF NOT EXISTS chunk_delete AFTER DELETE ON chunk BEGIN INSERT INTO chunk_fts(chunk_fts,rowid,body) VALUES('delete',old.id,old.body); END;
CREATE TABLE IF NOT EXISTS edge(id INTEGER PRIMARY KEY, source_id INTEGER REFERENCES source(id) ON DELETE CASCADE, subject TEXT, predicate TEXT, object TEXT, locator TEXT, status TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS forecast(id INTEGER PRIMARY KEY, persona_id INTEGER REFERENCES persona(id) ON DELETE CASCADE, persona_version INTEGER REFERENCES persona_version(id) ON DELETE CASCADE, question TEXT, criteria TEXT, deadline TEXT, probability REAL, baseline REAL, category TEXT, basis TEXT, created TEXT);
CREATE TABLE IF NOT EXISTS outcome(forecast_id INTEGER PRIMARY KEY REFERENCES forecast(id) ON DELETE CASCADE, occurred INTEGER, evidence TEXT, created TEXT);
''')
init()
def rows(c,sql,args=()): return [dict(r) for r in c.execute(sql,args)]
class Persona(BaseModel):
    alias:str=Field(min_length=1,max_length=100)
    context:dict=Field(default_factory=dict)
    consent:bool=False
class Birth(BaseModel):
    date:str; time:str; tz:str; lat:float; lon:float; fold:Literal[0,1]|None=None
class Edge(BaseModel):
    source_id:int; subject:str=Field(min_length=1); predicate:str=Field(min_length=1); object:str=Field(min_length=1); locator:str=Field(min_length=1)
class Forecast(BaseModel):
    persona_id:int; question:str=Field(min_length=1); criteria:str=Field(min_length=1); deadline:str
    category:Literal['traditional','empirical','experimental','scenario']='experimental'
    probability:float|None=Field(default=None,ge=0,le=1); baseline:float|None=Field(default=None,ge=0,le=1); basis:str=Field(min_length=1)
class Outcome(BaseModel):
    occurred:bool; evidence:str=Field(min_length=1)
@app.get('/')
def home(): return FileResponse(BASE/'static/index.html')
@app.get('/api/status')
def status():
    with db() as c: return {'counts':{t:c.execute('SELECT COUNT(*) FROM '+t).fetchone()[0] for t in ['persona','source','chunk','edge','forecast','outcome']},'mode':'local single-user research prototype','not_implemented':['external AI calls','semantic embeddings','GraphRAG traversal retrieval','automatic rule extraction','palm and Vastu analysis','full Vargas and Dashas','authentication and encryption','calibrated prediction models']}
@app.post('/api/chart')
def make_chart(b:Birth):
    try: return chart(**b.model_dump())
    except Exception as e: raise HTTPException(422,str(e))
@app.post('/api/personas')
def create_persona(p:Persona):
    if not p.consent: raise HTTPException(400,'Consent required')
    with db() as c:
        i=c.execute('INSERT INTO persona(alias,created) VALUES(?,?)',(p.alias,now())).lastrowid
        v=c.execute('INSERT INTO persona_version(persona_id,data,created) VALUES(?,?,?)',(i,json.dumps(p.context,ensure_ascii=False),now())).lastrowid
    return {'id':i,'version':v}
@app.get('/api/personas')
def list_personas():
    with db() as c: return rows(c,'SELECT * FROM persona ORDER BY id DESC')
@app.get('/api/personas/{i}')
def persona(i:int):
    with db() as c: return rows(c,'SELECT * FROM persona_version WHERE persona_id=? ORDER BY id DESC',(i,))
@app.post('/api/personas/{i}/versions')
def update_persona(i:int,p:Persona):
    if not p.consent: raise HTTPException(400,'Consent required')
    with db() as c:
        if not c.execute('SELECT 1 FROM persona WHERE id=?',(i,)).fetchone(): raise HTTPException(404,'Persona not found')
        v=c.execute('INSERT INTO persona_version(persona_id,data,created) VALUES(?,?,?)',(i,json.dumps(p.context,ensure_ascii=False),now())).lastrowid
    return {'id':i,'version':v}
@app.delete('/api/personas/{i}')
def delete_persona(i:int):
    with db() as c: c.execute('DELETE FROM persona WHERE id=?',(i,))
    return {'deleted':i}
def extract(name,data):
    suffix=Path(name).suffix.lower()
    if suffix=='.pdf':
        from pypdf import PdfReader
        reader=PdfReader(io.BytesIO(data)); return [(f'page {i+1}',p.extract_text() or '') for i,p in enumerate(reader.pages)]
    if suffix=='.docx':
        from docx import Document
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            if sum(x.file_size for x in z.infolist())>40_000_000: raise ValueError('Expanded document too large')
        doc=Document(io.BytesIO(data)); return [('paragraphs','\n'.join(p.text for p in doc.paragraphs))]+[(f'table {i+1}','\n'.join(' | '.join(cell.text for cell in r.cells) for r in t.rows)) for i,t in enumerate(doc.tables)]
    if suffix in {'.txt','.md','.csv','.json','.tsv','.srt','.vtt'}: return [('text',data.decode('utf-8-sig'))]
    raise ValueError('Unsupported format in this release. Upload UTF-8 text or transcript instead.')
@app.post('/api/knowledge')
async def upload(file:UploadFile=File(...),title:str=Form(...),classification:str=Form('unreviewed')):
    data=await file.read(10_000_001)
    if len(data)>10_000_000: raise HTTPException(413,'Maximum upload 10 MB')
    digest=hashlib.sha256(data).hexdigest()
    try: sections=extract(file.filename or '',data)
    except Exception as e: raise HTTPException(422,str(e))
    chunks=[]; empty=[]
    for loc,body in sections:
        if not body.strip(): empty.append(loc); continue
        for start in range(0,len(body),1000): chunks.append((f'{loc}; chars {start+1}-{min(start+1200,len(body))}',body[start:start+1200]))
    if not chunks: raise HTTPException(422,'No text extracted. OCR not implemented.')
    with db() as c:
        existing=c.execute('SELECT id FROM source WHERE hash=?',(digest,)).fetchone()
        if existing: return {'id':existing[0],'duplicate':True}
        i=c.execute('INSERT INTO source(title,filename,hash,classification,created) VALUES(?,?,?,?,?)',(title,file.filename,digest,classification,now())).lastrowid
        c.executemany('INSERT INTO chunk(source_id,locator,body) VALUES(?,?,?)',[(i,l,b) for l,b in chunks])
    return {'id':i,'chunks':len(chunks),'empty_sections':empty,'status':'indexed; not fact-checked','raw_file_retained':False}
@app.get('/api/knowledge')
def sources():
    with db() as c: return rows(c,'SELECT * FROM source ORDER BY id DESC')
@app.delete('/api/knowledge/{i}')
def delete_source(i:int):
    with db() as c: c.execute('DELETE FROM source WHERE id=?',(i,))
    return {'deleted':i}
@app.get('/api/search')
def search(q:str):
    tokens=re.findall(r'[^\W_]+',q,flags=re.UNICODE)[:20]
    if not tokens: return []
    query=' OR '.join('"'+t+'"' for t in tokens)
    with db() as c: return rows(c,'''SELECT source.id AS source_id,source.title,source.classification,chunk.locator,chunk.body,bm25(chunk_fts) AS rank FROM chunk_fts JOIN chunk ON chunk.id=chunk_fts.rowid JOIN source ON source.id=chunk.source_id WHERE chunk_fts MATCH ? ORDER BY rank LIMIT 12''',(query,))
@app.post('/api/graph')
def add_edge(e:Edge):
    with db() as c:
        if not c.execute('SELECT 1 FROM source WHERE id=?',(e.source_id,)).fetchone(): raise HTTPException(404,'Source missing')
        i=c.execute('INSERT INTO edge(source_id,subject,predicate,object,locator,status,created) VALUES(?,?,?,?,?,?,?)',(e.source_id,e.subject,e.predicate,e.object,e.locator,'user-entered, unverified',now())).lastrowid
    return {'id':i}
@app.get('/api/graph')
def graph():
    with db() as c: return rows(c,'SELECT edge.*,source.title FROM edge JOIN source ON source.id=edge.source_id ORDER BY edge.id DESC')
@app.post('/api/forecasts')
def register(f:Forecast):
    try:
        end=datetime.fromisoformat(f.deadline.replace('Z','+00:00'))
        if end.tzinfo is None or end<=datetime.now(timezone.utc): raise ValueError()
    except ValueError: raise HTTPException(422,'Deadline must be future ISO timestamp with offset')
    if f.probability is not None and f.category in ('traditional','scenario'): raise HTTPException(422,'No probabilities for symbolic interpretations or conditional scenarios')
    if f.category=='empirical': raise HTTPException(422,'Validated empirical model not implemented; use experimental for manual forecasts')
    with db() as c:
        v=c.execute('SELECT id FROM persona_version WHERE persona_id=? ORDER BY id DESC LIMIT 1',(f.persona_id,)).fetchone()
        if not v: raise HTTPException(404,'Persona missing')
        i=c.execute('INSERT INTO forecast(persona_id,persona_version,question,criteria,deadline,probability,baseline,category,basis,created) VALUES(?,?,?,?,?,?,?,?,?,?)',(f.persona_id,v[0],f.question,f.criteria,end.isoformat(),f.probability,f.baseline,f.category,f.basis,now())).lastrowid
    return {'id':i,'status':'registered; manual entry, not AI-validated'}
@app.get('/api/forecasts')
def forecasts():
    with db() as c: return rows(c,'SELECT forecast.*, outcome.occurred, outcome.evidence, outcome.created AS resolved_at FROM forecast LEFT JOIN outcome ON forecast.id=outcome.forecast_id ORDER BY forecast.id DESC')
@app.post('/api/forecasts/{i}/outcome')
def resolve(i:int,o:Outcome):
    with db() as c:
        f=c.execute('SELECT * FROM forecast WHERE id=?',(i,)).fetchone()
        if not f: raise HTTPException(404,'Forecast missing')
        if not o.occurred and datetime.fromisoformat(f['deadline'])>datetime.now(timezone.utc): raise HTTPException(422,'Cannot resolve negative outcome before deadline')
        try: c.execute('INSERT INTO outcome VALUES(?,?,?,?)',(i,int(o.occurred),o.evidence,now()))
        except sqlite3.IntegrityError: raise HTTPException(409,'Already resolved')
    return {'status':'user-reported outcome recorded; not independently verified'}
@app.get('/api/metrics')
def metrics():
    data=forecasts(); scored=[x for x in data if x['probability'] is not None and x['occurred'] is not None]; paired=[x for x in scored if x['baseline'] is not None]
    def avg(xs,key): return sum((x[key]-x['occurred'])**2 for x in xs)/len(xs) if xs else None
    return {'resolved_scored':len(scored),'brier':avg(scored,'probability'),'paired_n':len(paired),'paired_brier':avg(paired,'probability'),'baseline_brier':avg(paired,'baseline'),'note':'Manual user-reported outcomes; not an independent accuracy benchmark.'}
