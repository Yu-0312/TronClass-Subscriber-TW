"""Offline QA with intercepted HTTP fixtures. No running subscriber is contacted."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json

ROOT = Path(__file__).resolve().parent
PAGE = (ROOT/"core/panel.html").read_text(encoding='utf8')
courses = [dict(id=str(400000+i), name=n) for i,n in enumerate([
    "普通心理學", "心理與教育統計學", "社會心理學", "認知心理學", "實驗設計與研究方法",
    "英文閱讀與寫作", "哲學概論", "健康與生活", "<img src=x onerror=alert(1)>"])]
CAMPUS='https://course.example.edu.tw'
SECOND='https://'+('a'*55)+'.example.edu.tw'
state=dict(campus=CAMPUS,logged_in=False, busy=False, phase="idle", message="", error="", courses=[],
           selected=[], time="21:00", enabled=True, visits=False, last_run="",created=0,
           cached=0,pending=0,failed=0,has_notes=False,has_review=False)
calls=[]; errors=[]
def route(req):
    path=req.request.url
    if path=='http://localhost.test/control/':
        req.fulfill(status=200,content_type='text/html; charset=utf-8',body=PAGE)
    elif path=='http://localhost.test/control/state':
        req.fulfill(status=200,json=state)
    elif path=='http://localhost.test/control/action':
        assert req.request.method=='POST' and req.request.headers['x-panel']=='1'
        data=req.request.post_data_json
        action=data.pop('action')
        assert data.pop('expected_campus')==state['campus']
        calls.append(action)
        if action=='save':state.update(data)
        elif action=='login':
            assert data['campus'] in (CAMPUS,SECOND,SECOND+'/user/courses#/?pageIndex=1')
            if state["campus"]!=data["campus"].split("/user/")[0]:
                assert not state['enabled']
                state.update(campus=data["campus"].split("/user/")[0],logged_in=False,courses=[],selected=[],has_notes=False,has_review=False)
            state.update(busy=True,phase='login')
        elif action=='sync':state.update(busy=True,phase='sync',message='正在解析新教材')
        elif action=='cancel':state.update(busy=False,phase='idle',message='')
        elif action=='logout':state.update(logged_in=False,enabled=False,selected=[])
        elif action=='pause':
            assert not data and state['enabled']
            state.update(enabled=False)
        req.fulfill(status=200,json={'ok':True})
    else:
        errors.append(path);req.abort()

with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True)
    ctx=browser.new_context(viewport={'width':1280,'height':850},locale='zh-TW')
    ctx.route('**/*',route)
    p=ctx.new_page()
    p.on('pageerror',lambda err:errors.append(str(err)))
    p.set_default_timeout(3500)
    p.goto('http://localhost.test/control/')
    p.wait_for_selector('#login:enabled')
    assert p.input_value('#campus')==CAMPUS and p.locator('#campus').evaluate('el=>el.readOnly')
    intro=p.locator('#intro').inner_text()
    assert all(t in intro for t in ('專用的 Google Chrome','勾選','每天或每週指定日'))
    assert p.locator('#pause').is_enabled() and p.locator('#logout').is_visible()
    p.click('#logout');p.wait_for_selector('#logoutDialog');p.click('#stay')
    p.click('#pause')
    # The pause button also hides while the POST is in flight. Wait for its committed result.
    p.wait_for_selector('#logout',state='hidden');p.wait_for_selector('#login:enabled')
    assert not state['enabled'] and calls==['pause']
    assert p.locator('#logout').is_hidden() and p.locator('#pause').is_hidden()
    p.click('#login');p.wait_for_selector('#cancel');p.click('#cancel');p.wait_for_selector('#login:enabled')
    p.click('#login');p.wait_for_selector('#cancel')
    state.update(logged_in=True,enabled=True,busy=False,courses=courses,phase='idle',selected=['400000','400001','400003'],
                 created=3,cached=18,pending=2,has_notes=True,has_review=True,last_run='12/22 21:00')
    p.evaluate('poll(true)');p.wait_for_selector('#sync:enabled')
    assert p.locator('#pause').is_hidden()
    assert p.locator('.course').count()==len(courses)
    assert not p.locator('img').count()
    assert not p.is_checked('#visits')
    assert p.get_by_role("button",name="每天").get_attribute("aria-pressed")=="true"
    p.click('#weekly')
    assert p.locator('#day1').get_attribute("aria-pressed")=="true"
    p.click('#day1')
    assert p.locator('#save').is_disabled() and p.locator('#dayError').is_visible()
    p.click('#weekend')
    assert p.locator('#weekdays button[aria-pressed=true]').count()==2
    p.click('#workdays')
    assert p.locator('#weekdays button[aria-pressed=true]').count()==5
    p.click('#day4');p.click('#day2')
    p.click('#daily');p.click('#weekly')
    p.evaluate('poll(true)')
    assert p.locator('#weekdays button[aria-pressed=true]').all_text_contents()==['一','三','五']
    p.click('#save');p.wait_for_selector('#sync:enabled')
    assert state['frequency']=='weekly' and state['weekdays']==[1,3,5]
    p.reload();p.wait_for_selector('#sync:enabled')
    assert '每週一、三、五 21:00' in p.locator('#headline').inner_text()
    p.screenshot(path=str(ROOT/'build/panel_preview.png'),full_page=True)
    p.click('#enabled');p.click('#save');p.wait_for_selector('#sync:enabled')
    assert not state['enabled'] and state['weekdays']==[1,3,5] and p.locator('#schedule').is_hidden()
    p.click('#enabled');p.click('#daily');p.click('#save');p.wait_for_selector('#sync:enabled')
    assert state['frequency']=='daily' and state['weekdays']==[1,3,5] and state['enabled']
    p.click('#weekly');p.click('#weekend')
    p.fill('#search','社會')
    p.click('#all')
    p.click('#visits')
    p.fill('#time','19:45')
    p.wait_for_timeout(2150)
    assert p.is_checked('#visits') and p.input_value('#time')=='19:45'
    assert p.locator('#courses input:checked').count()==4
    p.click('#none')
    assert p.locator('#courses input:checked').count()==3
    p.click('#all');p.click('#save');p.wait_for_selector('#sync:enabled')
    assert state['frequency']=='weekly' and state['weekdays']==[6,7]
    assert state['time']=='19:45' and state['visits'] and len(state['selected'])==4
    p.click('#sync');p.wait_for_selector('#progress');p.locator('#message').filter(has_text='正在解析新教材').wait_for()
    assert p.locator('#cancel').is_hidden()
    state.update(busy=False,phase='idle',message='')
    p.evaluate('poll(true)')
    for action in ['refresh','notes','review']:
        p.click('#'+action)
    for size in [1280,930,760,390,320]:
        p.set_viewport_size({'width':size,'height':850})
        assert p.evaluate('document.documentElement.scrollWidth<=innerWidth'),size
    p.click('#logout');p.wait_for_selector('#logoutDialog')
    assert '已儲存的筆記會保留' in p.locator('#logoutDetails').inner_text()
    p.click('#stay');assert 'logout' not in calls
    p.click('#logout');p.click('#leave');p.wait_for_selector('#login:enabled')
    state.update(logged_in=False, enabled=True)
    p.evaluate('poll(true)')
    assert p.evaluate('document.documentElement.scrollWidth<=innerWidth')
    p.click('#logout');p.click('#leave');p.wait_for_selector('#logout',state='hidden')
    assert calls.count('logout')==2 and not state['enabled']
    assert set(calls)==set(['login','refresh','save','sync','cancel','notes','review','logout','pause'])
    # A fresh user must enter an address. The first page reloads with the
    # canonical origin, and further polls must not reset an unfinished entry.
    state.update(campus='',courses=[],selected=[],has_notes=False,has_review=False)
    p.reload();p.wait_for_selector('#login:enabled')
    before=len(calls)
    p.click('#login')
    assert len(calls)==before and p.locator('#campus:invalid').count()
    url=SECOND+'/user/courses#/?pageIndex=1'
    p.fill('#campus',url);p.evaluate('poll(true)')
    assert p.input_value('#campus')==url
    p.press('#campus','Enter');p.wait_for_selector('#cancel')
    p.click('#cancel');p.wait_for_selector('#login:enabled')
    assert p.input_value('#campus')==SECOND
    state.update(logged_in=True,courses=courses,selected=['400000'],enabled=True,has_notes=True)
    p.evaluate('poll(true)');p.wait_for_selector('#switchCampus:enabled')
    p.fill('#search','普通心理學')
    p.click('#switchCampus');p.wait_for_selector('#campusDialog')
    assert p.locator('#nextCampus').is_hidden()
    assert p.locator('#currentCampus').inner_text()==SECOND
    p.click('#pauseCampus');p.wait_for_selector('#nextCampus:enabled')
    assert not state['enabled']
    p.click('#keepCampus')
    assert state['campus']==SECOND and state['logged_in']
    for size in [320,390,596,760,930,1010,1280]:
        p.set_viewport_size({'width':size,'height':850})
        assert p.evaluate('document.documentElement.scrollWidth<=innerWidth'),size
    p.click('#switchCampus');p.fill('#nextCampus',CAMPUS)
    p.click('#confirmCampus');p.wait_for_selector('#cancel')
    p.click('#cancel');p.wait_for_selector('#login:enabled')
    assert p.input_value('#campus')==CAMPUS
    assert p.input_value('#search')==''
    assert not errors,errors
    print("PASS",calls)
    browser.close()
