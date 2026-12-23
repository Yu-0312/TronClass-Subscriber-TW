"""Check the real public course-entry user interface, without submitting a login."""
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from os import environ

URL="https://elearn2.fju.edu.tw/user/courses#/?pageIndex=1"


def sign_in_state(page):
    url=urlsplit(page.url)
    if url.scheme!="https" or url.netloc!="elearn2.fju.edu.tw":
        return "UNRECOGNISED_SIGN_IN"
    challenge=page.locator('input#captcha:visible,input[name=captcha]:visible,input[autocomplete=one-time-code]:visible,iframe[src*="captcha"]:visible')
    if challenge.count():
        return "INTERACTIVE_VERIFICATION_REQUIRED"
    if url.path.startswith('/cas/') or page.locator("input[type=password]:visible").count():
        return "SCHOOL_SIGN_IN_REQUIRED"
    if url.path.rstrip("/")=="/user/courses" and page.locator(".course-name a[href*='/course/']:visible").count():
        return "COURSES_VISIBLE"
    return "UNRECOGNISED_SIGN_IN"


def check():
    try:
        with sync_playwright() as pw:
            with pw.chromium.launch(channel="chrome",headless=True) as browser:
                tab=browser.new_page(locale="zh-TW",accept_downloads=False)
                response=tab.goto(URL,wait_until="domcontentloaded",timeout=45000)
                if not response or response.status>=400:return "SCHOOL_UNAVAILABLE"
                tab.wait_for_timeout(3500)
                return sign_in_state(tab)
    except Exception:
        return "SCHOOL_UNAVAILABLE"


if __name__=="__main__":
    result=check()
    print("FJU course sign-in check:",result)
    if "GITHUB_STEP_SUMMARY" in environ:
        with open(environ["GITHUB_STEP_SUMMARY"],"a") as f:
            f.write("### TronClass login readiness\n\n"+result+"\n\nFresh Chrome, no credentials, session imports or form submission. This result only checks the sign-in screen.\n")
    if result=="SCHOOL_UNAVAILABLE":raise SystemExit(1)
