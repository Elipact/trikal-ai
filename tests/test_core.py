import os,tempfile
os.environ['TRIKAL_DB']=tempfile.mktemp(suffix='.sqlite3')
from fastapi.testclient import TestClient
from app import app
from engine import chart,utc_time
from datetime import datetime,timedelta,timezone
import pytest
c=TestClient(app)
def test_chart():
    a=chart('2000-01-01','12:00','Asia/Kolkata',28.61,77.21)
    assert a['utc'].startswith('2000-01-01T06:30')
    assert len(a['planets'])==9
    assert abs((a['planets']['Ketu']['longitude']-a['planets']['Rahu']['longitude'])%360-180)<1e-6
    assert all(1<=p['house']<=12 and 1<=p['pada']<=4 for p in a['planets'].values())
    assert a['ascendant']['house']==1
    assert a['vimshottari_from_birth'][0]['start']==a['utc']
def test_dst():
    with pytest.raises(ValueError): utc_time('2024-11-03','01:30','America/New_York')
    with pytest.raises(ValueError): utc_time('2024-03-10','02:30','America/New_York')
def test_knowledge_graph():
    args={'files':{'file':('test.txt',b'Jupiter and education traditional hypothesis')},'data':{'title':'Test note'}}
    a=c.post('/api/knowledge',**args); assert a.status_code==200; i=a.json()['id']
    assert c.post('/api/knowledge',**args).json()['duplicate']
    assert c.get('/api/search',params={'q':'Jupiter'}).json()[0]['source_id']==i
    assert c.post('/api/graph',json={'source_id':i,'subject':'Jupiter','predicate':'associated in tradition','object':'Education','locator':'text'}).status_code==200
    assert c.get('/api/graph').json()[0]['status']=='user-entered, unverified'
    c.delete(f'/api/knowledge/{i}'); assert c.get('/api/search',params={'q':'Jupiter'}).json()==[]
def test_prediction():
    assert c.post('/api/personas',json={'alias':'Test'}).status_code==400
    p=c.post('/api/personas',json={'alias':'Test','consent':True}).json(); i=p['id']
    assert c.post(f'/api/personas/{i}/versions',json={'alias':'Test','consent':True,'context':{'goal':'study'}}).status_code==200
    f={'persona_id':i,'question':'Will X occur?','criteria':'Documented X','deadline':(datetime.now(timezone.utc)+timedelta(days=30)).isoformat(),'category':'experimental','probability':0.7,'baseline':0.5,'basis':'Manual test'}
    r=c.post('/api/forecasts',json=f); assert r.status_code==200; k=r.json()['id']
    assert c.post(f'/api/forecasts/{k}/outcome',json={'occurred':False,'evidence':'not yet'}).status_code==422
    assert c.post(f'/api/forecasts/{k}/outcome',json={'occurred':True,'evidence':'Fictional example'}).status_code==200
    assert c.post(f'/api/forecasts/{k}/outcome',json={'occurred':True,'evidence':'duplicate'}).status_code==409
    assert c.get('/api/metrics').json()['brier']==pytest.approx(.09)
    assert c.post('/api/forecasts',json=f|{'category':'traditional'}).status_code==422
    c.delete(f'/api/personas/{i}'); assert c.get('/api/forecasts').json()==[]
def test_ui(): assert 'TRIKAL AI' in c.get('/').text
