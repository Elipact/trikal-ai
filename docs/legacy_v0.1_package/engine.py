from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
import threading
import swisseph as swe
LOCK=threading.Lock()
SIGNS='Mesha Vrishabha Mithuna Karka Simha Kanya Tula Vrischika Dhanu Makara Kumbha Meena'.split()
NAK='Ashwini Bharani Krittika Rohini Mrigashira Ardra Punarvasu Pushya Ashlesha Magha Purva_Phalguni Uttara_Phalguni Hasta Chitra Swati Vishakha Anuradha Jyeshtha Mula Purva_Ashadha Uttara_Ashadha Shravana Dhanishtha Shatabhisha Purva_Bhadrapada Uttara_Bhadrapada Revati'.split()
LORDS=['Ketu','Venus','Sun','Moon','Mars','Rahu','Jupiter','Saturn','Mercury']; YEARS=[7,20,6,10,7,18,16,19,17]
PLANETS={'Sun':swe.SUN,'Moon':swe.MOON,'Mars':swe.MARS,'Mercury':swe.MERCURY,'Jupiter':swe.JUPITER,'Venus':swe.VENUS,'Saturn':swe.SATURN,'Rahu':swe.MEAN_NODE}
def utc_time(date,time,tz,fold=None):
    local=datetime.fromisoformat(date+'T'+time); z=ZoneInfo(tz)
    if local.tzinfo is not None: raise ValueError('Use local time without offset')
    opts=[local.replace(tzinfo=z,fold=f) for f in (0,1)]
    valid=[d for d in opts if d.astimezone(timezone.utc).astimezone(z).replace(tzinfo=None)==local]
    if not valid: raise ValueError('Nonexistent local time (DST transition)')
    if len(valid)==2 and valid[0].utcoffset()!=valid[1].utcoffset() and fold is None: raise ValueError('Ambiguous local time: specify fold 0 or 1')
    return local.replace(tzinfo=z,fold=fold or 0).astimezone(timezone.utc)
def position(lon,asc):
    lon=lon%360; i=int(lon/30); n=min(26,int(lon/(40/3)))
    return {'longitude':round(lon,8),'rashi':SIGNS[i],'degree':round(lon%30,6),'house':(i-int(asc/30))%12+1,'nakshatra':NAK[n],'pada':int(lon/(10/3))%4+1,'d9_rashi':SIGNS[int(lon/(10/3))%12]}
def chart(date,time,tz,lat,lon,fold=None):
    if not (-66<=lat<=66 and -180<=lon<=180): raise ValueError('Prototype latitude supported -66 to 66; longitude -180 to 180')
    dt=utc_time(date,time,tz,fold)
    if not 1800<=dt.year<=2200: raise ValueError('Prototype date range: 1800–2200')
    jd=swe.julday(dt.year,dt.month,dt.day,dt.hour+dt.minute/60+dt.second/3600+dt.microsecond/3.6e9)
    with LOCK:
        swe.set_sid_mode(swe.SIDM_LAHIRI)
        _, angles=swe.houses_ex(jd,lat,lon,b'W',swe.FLG_SIDEREAL); asc=angles[0]%360
        positions={}
        for name,num in PLANETS.items():
            vals,flags=swe.calc_ut(jd,num,swe.FLG_MOSEPH|swe.FLG_SIDEREAL|swe.FLG_SPEED)
            positions[name]=position(vals[0],asc)|{'speed':vals[3],'retrograde':vals[3]<0,'return_flags':flags}
        positions['Ketu']=position(positions['Rahu']['longitude']+180,asc)|{'retrograde':positions['Rahu']['retrograde']}
        ayan=swe.get_ayanamsa_ut(jd)
    moon=positions['Moon']['longitude']; idx=int(moon/(40/3)); frac=moon/(40/3)-idx; start=dt; periods=[]
    for k in range(9):
        j=(idx+k)%9; duration=YEARS[j]*(1-frac if k==0 else 1); end=start+timedelta(days=365.25*duration)
        periods.append({'lord':LORDS[j],'start':start.isoformat(),'end':end.isoformat(),'years':round(duration,5)}); start=end
    return {'utc':dt.isoformat(),'julian_day':jd,'settings':{'ayanamsha':'Lahiri','ayanamsha_degrees':ayan,'houses':'whole sign','node':'mean','ephemeris':'Swiss Ephemeris / Moshier','version':swe.version,'dasha_year_days':365.25},'ascendant':position(asc,asc),'planets':positions,'vimshottari_from_birth':periods,'limitations':'D1 and D9 only. Dasha year convention stated; not a forecast or lifespan. External benchmark not yet completed.'}
