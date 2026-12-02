import json, os, hashlib, re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote
import requests, phonenumbers
from phonenumbers import carrier, geocoder, timezone as ptz
from flask import Flask, request, jsonify

app = Flask(__name__)
SITES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sites.json")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/120 Safari/537.36"}

# check: "status" (200 = मिला) | "absent:TEXT" (TEXT दिखे तो नहीं मिला) | "present:TEXT" (TEXT दिखे तो मिला)
DEFAULT = [
 {"name":"GitHub","type":"user","url":"https://api.github.com/users/{q}","check":"status"},
 {"name":"GitLab","type":"user","url":"https://gitlab.com/api/v4/users?username={q}","check":"jsonfull"},
 {"name":"Reddit","type":"user","url":"https://www.reddit.com/user/{q}/about.json","check":"status"},
 {"name":"Dev.to","type":"user","url":"https://dev.to/api/users/by_username?username={q}","check":"status"},
 {"name":"HackerNews","type":"user","url":"https://hacker-news.firebaseio.com/v0/user/{q}.json","check":"jsonfull"},
 {"name":"Keybase","type":"user","url":"https://keybase.io/_/api/1.0/user/lookup.json?usernames={q}","check":"absent:\"them\":[null]"},
 {"name":"Chess.com","type":"user","url":"https://api.chess.com/pub/player/{q}","check":"status"},
 {"name":"Lichess","type":"user","url":"https://lichess.org/api/user/{q}","check":"status"},
 {"name":"Telegram","type":"user","url":"https://t.me/{q}","check":"present:tgme_page_title"},
 {"name":"Medium","type":"user","url":"https://medium.com/@{q}","check":"status"},
 {"name":"Pinterest","type":"user","url":"https://www.pinterest.com/{q}/","check":"status"},
 {"name":"Replit","type":"user","url":"https://replit.com/@{q}","check":"status"},
 {"name":"Linktree","type":"user","url":"https://linktr.ee/{q}","check":"status"},
]

EXTRA = [
 {"name":"Codeforces","type":"user","url":"https://codeforces.com/api/user.info?handles={q}","check":"status"},
 {"name":"Codeberg","type":"user","url":"https://codeberg.org/api/v1/users/{q}","check":"status"},
 {"name":"Docker Hub","type":"user","url":"https://hub.docker.com/v2/users/{q}/","check":"status"},
 {"name":"PyPI","type":"user","url":"https://pypi.org/user/{q}/","check":"status"},
 {"name":"Scratch","type":"user","url":"https://api.scratch.mit.edu/users/{q}","check":"status"},
 {"name":"Mastodon.social","type":"user","url":"https://mastodon.social/api/v1/accounts/lookup?acct={q}","check":"status"},
 {"name":"Bluesky","type":"user","url":"https://public.api.bsky.app/xrpc/app.bsky.actor.getProfile?actor={q}.bsky.social","check":"status"},
 {"name":"Duolingo","type":"user","url":"https://www.duolingo.com/2017-06-30/users?username={q}","check":"absent:\"users\":[]"},
 {"name":"Wikipedia","type":"user","url":"https://en.wikipedia.org/w/api.php?action=query&list=users&ususers={q}&format=json","check":"absent:\"missing\""},
 {"name":"Vimeo","type":"user","url":"https://vimeo.com/{q}","check":"status"},
 {"name":"About.me","type":"user","url":"https://about.me/{q}","check":"status"},
 {"name":"Gravatar (नाम)","type":"user","url":"https://gravatar.com/{q}.json","check":"status"},
 {"name":"GitHub कमिट (ईमेल)","type":"email","url":"https://api.github.com/search/commits?q=author-email:{q}","check":"absent:\"total_count\": 0"},
 {"name":"XposedOrNot ब्रीच","type":"email","url":"https://api.xposedornot.com/v1/check-email/{q}","check":"status"},
 {"name":"LeakCheck पब्लिक","type":"all","url":"https://leakcheck.io/api/public?check={q}","check":"absent:\"found\":0"},
 # सिर्फ़ लिंक (खुद खोलकर देखो — लॉगिन/कैप्चा/ब्लॉक वाली साइटें)
 {"name":"Truecaller","type":"phone","url":"https://www.truecaller.com/search/in/{digits}","check":"link"},
 {"name":"Sync.me","type":"phone","url":"https://sync.me/search/?number={digits}","check":"link"},
 {"name":"Epieos","type":"email","url":"https://epieos.com/?q={q}&t=email","check":"link"},
 {"name":"IntelX","type":"all","url":"https://intelx.io/?s={q}","check":"link"},
 {"name":"HIBP (मैन्युअल)","type":"email","url":"https://haveibeenpwned.com/account/{q}","check":"link"},
 {"name":"WhatsMyName","type":"user","url":"https://whatsmyname.app/?q={q}","check":"link"},
 {"name":"Instagram","type":"user","url":"https://www.instagram.com/{q}/","check":"link"},
 {"name":"X / Twitter","type":"user","url":"https://x.com/{q}","check":"link"},
 {"name":"TikTok","type":"user","url":"https://www.tiktok.com/@{q}","check":"link"},
 {"name":"Google exact","type":"all","url":"https://www.google.com/search?q=%22{q}%22","check":"link"},
 {"name":"Bing exact","type":"all","url":"https://www.bing.com/search?q=%22{q}%22","check":"link"},
 {"name":"Pastebin (Google)","type":"all","url":"https://www.google.com/search?q=site:pastebin.com+%22{q}%22","check":"link"},
 {"name":"Wayback Machine","type":"all","url":"https://web.archive.org/web/*/{q}","check":"link"},
]
DEFAULT += EXTRA

MORE = [
 # यूज़रनेम - ऑटो चेक
 {"name":"Steam","type":"user","url":"https://steamcommunity.com/id/{q}","check":"absent:The specified profile could not be found"},
 {"name":"Hugging Face","type":"user","url":"https://huggingface.co/api/users/{q}/overview","check":"status"},
 {"name":"npm","type":"user","url":"https://registry.npmjs.org/-/v1/search?text=maintainer:{q}","check":"absent:\"total\":0"},
 {"name":"SourceForge","type":"user","url":"https://sourceforge.net/u/{q}/profile","check":"status"},
 {"name":"Tumblr","type":"user","url":"https://{q}.tumblr.com","check":"status"},
 {"name":"WordPress","type":"user","url":"https://{q}.wordpress.com","check":"status"},
 {"name":"Substack","type":"user","url":"https://{q}.substack.com","check":"status"},
 {"name":"Itch.io","type":"user","url":"https://{q}.itch.io","check":"status"},
 {"name":"Newgrounds","type":"user","url":"https://{q}.newgrounds.com","check":"status"},
 {"name":"Gumroad","type":"user","url":"https://{q}.gumroad.com","check":"status"},
 {"name":"Mixcloud","type":"user","url":"https://api.mixcloud.com/{q}/","check":"status"},
 {"name":"SoundCloud","type":"user","url":"https://soundcloud.com/{q}","check":"status"},
 {"name":"Last.fm","type":"user","url":"https://www.last.fm/user/{q}","check":"status"},
 {"name":"Letterboxd","type":"user","url":"https://letterboxd.com/{q}/","check":"status"},
 {"name":"Imgur","type":"user","url":"https://imgur.com/user/{q}","check":"status"},
 {"name":"Ko-fi","type":"user","url":"https://ko-fi.com/{q}","check":"status"},
 {"name":"Patreon","type":"user","url":"https://www.patreon.com/{q}","check":"status"},
 {"name":"Buy Me a Coffee","type":"user","url":"https://www.buymeacoffee.com/{q}","check":"status"},
 {"name":"VK","type":"user","url":"https://vk.com/{q}","check":"status"},
 {"name":"HackerRank","type":"user","url":"https://www.hackerrank.com/profile/{q}","check":"status"},
 {"name":"GeeksforGeeks","type":"user","url":"https://auth.geeksforgeeks.org/user/{q}/","check":"status"},
 {"name":"CodeChef","type":"user","url":"https://www.codechef.com/users/{q}","check":"status"},
 {"name":"Kaggle","type":"user","url":"https://www.kaggle.com/{q}","check":"status"},
 {"name":"LeetCode","type":"user","url":"https://leetcode.com/{q}/","check":"status"},
 {"name":"Snapchat","type":"user","url":"https://www.snapchat.com/add/{q}","check":"status"},
 # यूज़रनेम - सिर्फ़ लिंक
 {"name":"Facebook","type":"user","url":"https://www.facebook.com/{q}","check":"link"},
 {"name":"LinkedIn","type":"user","url":"https://www.linkedin.com/in/{q}","check":"link"},
 {"name":"Threads","type":"user","url":"https://www.threads.net/@{q}","check":"link"},
 {"name":"YouTube","type":"user","url":"https://www.youtube.com/@{q}","check":"link"},
 {"name":"Twitch","type":"user","url":"https://www.twitch.tv/{q}","check":"link"},
 {"name":"Namechk","type":"user","url":"https://namechk.com/","check":"link"},
 # ईमेल
 {"name":"OpenPGP कीज़","type":"email","url":"https://keys.openpgp.org/vks/v1/by-email/{q}","check":"status"},
 {"name":"ProtonMail की","type":"email","url":"https://api.protonmail.ch/pks/lookup?op=get&search={q}","check":"status"},
 {"name":"GitHub यूज़र (पब्लिक ईमेल)","type":"email","url":"https://api.github.com/search/users?q={q}+in:email","check":"absent:\"total_count\": 0"},
 {"name":"Hunter वेरिफ़ाई","type":"email","url":"https://hunter.io/email-verifier/{q}","check":"link"},
 {"name":"BreachDirectory","type":"email","url":"https://breachdirectory.org/","check":"link"},
 # फ़ोन
 {"name":"Signal","type":"phone","url":"https://signal.me/#p/+{digits}","check":"link"},
 {"name":"Tellows (स्पैम रिपोर्ट)","type":"phone","url":"https://www.tellows.in/num/{digits}","check":"link"},
 {"name":"Google: who called","type":"phone","url":"https://www.google.com/search?q=%22{digits}%22+who+called","check":"link"},
 {"name":"Sanchar Saathi (अपने नाम के नंबर)","type":"phone","url":"https://sancharsaathi.gov.in/","check":"link"},
 # सब पर - सर्च इंजन और डॉर्क
 {"name":"DuckDuckGo exact","type":"all","url":"https://duckduckgo.com/?q=%22{q}%22","check":"link"},
 {"name":"Yandex exact","type":"all","url":"https://yandex.com/search/?text=%22{q}%22","check":"link"},
 {"name":"Brave exact","type":"all","url":"https://search.brave.com/search?q=%22{q}%22","check":"link"},
 {"name":"Google: LinkedIn","type":"all","url":"https://www.google.com/search?q=site:linkedin.com+%22{q}%22","check":"link"},
 {"name":"Google: Facebook","type":"all","url":"https://www.google.com/search?q=site:facebook.com+%22{q}%22","check":"link"},
 {"name":"Google: Instagram","type":"all","url":"https://www.google.com/search?q=site:instagram.com+%22{q}%22","check":"link"},
 {"name":"Google: X/Twitter","type":"all","url":"https://www.google.com/search?q=site:x.com+%22{q}%22","check":"link"},
 {"name":"Google: PDF/Docs","type":"all","url":"https://www.google.com/search?q=%22{q}%22+filetype:pdf+OR+filetype:doc+OR+filetype:xls","check":"link"},
 {"name":"GitHub कोड सर्च","type":"all","url":"https://github.com/search?q=%22{q}%22&type=code","check":"link"},
 {"name":"Reddit सर्च","type":"all","url":"https://www.reddit.com/search/?q=%22{q}%22","check":"link"},
]
DEFAULT += MORE

# अपने खुद के अकाउंट वापस ढूँढने के लिए (लॉगिन करके खुद देखना होता है)
MINE = [
 {"name":"XposedOrNot: किन साइटों के ब्रीच में आया","type":"email","url":"https://api.xposedornot.com/v1/breach-analytics?email={q}","check":"status"},
 {"name":"[मेरा] Google: जुड़े थर्ड-पार्टी ऐप/साइट","type":"all","url":"https://myaccount.google.com/connections","check":"link"},
 {"name":"[मेरा] Google: सेव पासवर्ड वाली साइटें","type":"all","url":"https://passwords.google.com/","check":"link"},
 {"name":"[मेरा] Google: Takeout (सारा डेटा)","type":"all","url":"https://takeout.google.com/","check":"link"},
 {"name":"[मेरा] Google: अकाउंट रिकवरी (नंबर/ईमेल से)","type":"phone","url":"https://accounts.google.com/signin/v2/usernamerecovery","check":"link"},
 {"name":"[मेरा] Gmail: साइन-अप/वेरिफ़ाई मेल खोजो","type":"email","url":"https://mail.google.com/mail/u/0/#search/subject%3A%28welcome+OR+verify+OR+confirm+OR+%22password+reset%22+OR+%22your+account%22%29","check":"link"},
 {"name":"[मेरा] Microsoft: जुड़े ऐप","type":"all","url":"https://account.live.com/consent/Manage","check":"link"},
 {"name":"[मेरा] Facebook: जुड़े ऐप","type":"all","url":"https://www.facebook.com/settings?tab=applications","check":"link"},
 {"name":"[मेरा] GitHub: जुड़े ऐप","type":"all","url":"https://github.com/settings/applications","check":"link"},
]
DEFAULT += MINE

DOMAIN_IMG = [
 {"name":"who.is WHOIS","type":"domain","url":"https://who.is/whois/{q}","check":"link"},
 {"name":"VirusTotal","type":"domain","url":"https://www.virustotal.com/gui/domain/{q}","check":"link"},
 {"name":"urlscan.io","type":"domain","url":"https://urlscan.io/domain/{q}","check":"link"},
 {"name":"SecurityTrails","type":"domain","url":"https://securitytrails.com/domain/{q}/dns","check":"link"},
 {"name":"BuiltWith (टेक स्टैक)","type":"domain","url":"https://builtwith.com/{q}","check":"link"},
 {"name":"Wayback Machine","type":"domain","url":"https://web.archive.org/web/*/{q}","check":"link"},
 {"name":"Google: site:","type":"domain","url":"https://www.google.com/search?q=site:{q}","check":"link"},
 {"name":"Google Lens","type":"image","url":"https://lens.google.com/uploadbyurl?url={q}","check":"link"},
 {"name":"TinEye","type":"image","url":"https://tineye.com/search?url={q}","check":"link"},
 {"name":"Yandex Images","type":"image","url":"https://yandex.com/images/search?rpt=imageview&url={q}","check":"link"},
 {"name":"Bing Visual Search","type":"image","url":"https://www.bing.com/images/search?view=detailv2&iss=sbi&q=imgurl:{q}","check":"link"},
]
DEFAULT += DOMAIN_IMG

OSINTSEARCH = [
 {"name":"OSINTsearch.org (होमपेज पर खुद डालो, फ्री 5 स्कैन/दिन)","type":"user","url":"https://osintsearch.org/","check":"link"},
 {"name":"OSINTsearch.org (ईमेल/फ़ोन: साइन-अप चाहिए)","type":"email","url":"https://osintsearch.org/reverse-email-lookup","check":"link"},
 {"name":"OSINTsearch.org (ईमेल/फ़ोन: साइन-अप चाहिए)","type":"phone","url":"https://osintsearch.org/phone-number-lookup","check":"link"},
 {"name":"[मेरा] OSINTsearch: अपनी जानकारी हटवाओ (opt-out)","type":"all","url":"https://osintsearch.org/opt-out","check":"link"},
]
DEFAULT += OSINTSEARCH

# API वाली साइटों के लिए इंसानों वाला पेज (क्लिक करके देखने के लिए)
VIEW = {
 "GitHub":"https://github.com/{q}","GitLab":"https://gitlab.com/{q}","Reddit":"https://www.reddit.com/user/{q}",
 "Dev.to":"https://dev.to/{q}","HackerNews":"https://news.ycombinator.com/user?id={q}","Keybase":"https://keybase.io/{q}",
 "Chess.com":"https://www.chess.com/member/{q}","Lichess":"https://lichess.org/@/{q}","Codeforces":"https://codeforces.com/profile/{q}",
 "Codeberg":"https://codeberg.org/{q}","Docker Hub":"https://hub.docker.com/u/{q}","Scratch":"https://scratch.mit.edu/users/{q}/",
 "Mastodon.social":"https://mastodon.social/@{q}","Bluesky":"https://bsky.app/profile/{q}.bsky.social",
 "Duolingo":"https://www.duolingo.com/profile/{q}","Wikipedia":"https://en.wikipedia.org/wiki/User:{q}",
 "Gravatar (नाम)":"https://gravatar.com/{q}","Hugging Face":"https://huggingface.co/{q}","npm":"https://www.npmjs.com/~{q}",
 "Mixcloud":"https://www.mixcloud.com/{q}/","GitHub कमिट (ईमेल)":"https://github.com/search?q=author-email%3A{q}&type=commits",
 "GitHub यूज़र (पब्लिक ईमेल)":"https://github.com/search?q={q}+in%3Aemail&type=users",
 "XposedOrNot ब्रीच":"https://xposedornot.com/","LeakCheck पब्लिक":"https://leakcheck.io/",
 "OpenPGP कीज़":"https://keys.openpgp.org/search?q={q}",
}
def fmt(t, q): return t.replace("{q}", quote(q)).replace("{digits}", re.sub(r"\\D", "", q))

def custom():
    if not os.path.exists(SITES): return []
    return json.load(open(SITES))

def load():
    return DEFAULT + custom()

def detail(r):
    try:
        return json.dumps(r.json(), indent=1, ensure_ascii=False)[:3000]
    except Exception:
        t = re.search(r"<title[^>]*>(.*?)</title>", r.text, re.S | re.I)
        d = re.search(r'<meta[^>]+(?:name|property)=["\'](?:og:)?description["\'][^>]+content=["\'](.*?)["\']', r.text, re.I | re.S)
        out = []
        if t: out.append("शीर्षक: " + re.sub(r"\s+", " ", t.group(1)).strip())
        if d: out.append("विवरण: " + re.sub(r"\s+", " ", d.group(1)).strip())
        return "\n".join(out)[:1000]

def generic(s, q):
    url = s["url"].replace("{q}", quote(q)).replace("{digits}", re.sub(r"\D", "", q))
    try:
        c = s.get("check", "status")
        if c == "link":
            return {"name": s["name"], "status": "link", "url": url, "view": url, "info": "खुद खोलकर देखो"}
        h = dict(UA)
        if "api.github.com" in url and os.environ.get("GITHUB_TOKEN"):
            h["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
        r = requests.get(url, headers=h, timeout=10, allow_redirects=True)
        if c == "jsonfull":
            try: ok = r.status_code == 200 and bool(r.json())
            except Exception: ok = False
        elif c == "status": ok = r.status_code == 200
        elif c.startswith("absent:"): ok = r.status_code == 200 and c[7:] not in r.text
        elif c.startswith("present:"): ok = r.status_code == 200 and c[8:] in r.text
        else: ok = r.status_code == 200
        st = "found" if ok else ("error" if r.status_code in (403, 429) else "no")
        return {"name": s["name"], "status": st, "url": url, "info": f"HTTP {r.status_code}",
                "view": fmt(VIEW.get(s["name"], s["url"]), q),
                "detail": detail(r) if ok else ""}
    except Exception as e:
        return {"name": s["name"], "status": "error", "url": url, "info": str(e)[:80]}

def email_checks(q):
    out = []
    if not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", q, re.I):
        return [{"name": "सिंटैक्स", "status": "no", "url": "", "info": "ईमेल फ़ॉर्मेट गलत"}]
    dom = q.split("@")[1]
    try:
        import dns.resolver
        mx = [str(x.exchange) for x in dns.resolver.resolve(dom, "MX")]
        out.append({"name": "MX रिकॉर्ड", "status": "found", "url": "", "info": ", ".join(mx[:2])})
    except Exception:
        out.append({"name": "MX रिकॉर्ड", "status": "no", "url": "", "info": "डोमेन मेल नहीं लेता"})
    try:  # Gravatar
        h = hashlib.md5(q.strip().lower().encode()).hexdigest()
        r = requests.get(f"https://gravatar.com/{h}.json", headers=UA, timeout=10)
        if r.status_code == 200:
            e = r.json()["entry"][0]
            acc = ", ".join(a.get("shortname", "") for a in e.get("accounts", []))
            out.append({"name": "Gravatar", "status": "found", "url": e.get("profileUrl", ""),
                        "info": f"नाम: {e.get('displayName','')} | अकाउंट: {acc or '-'}"})
        else:
            out.append({"name": "Gravatar", "status": "no", "url": "", "info": "प्रोफ़ाइल नहीं"})
    except Exception as e:
        out.append({"name": "Gravatar", "status": "error", "url": "", "info": str(e)[:80]})
    try:  # EmailRep (फ्री, लिमिटेड)
        r = requests.get(f"https://emailrep.io/{quote(q)}", headers=UA, timeout=10)
        if r.status_code == 200:
            d = r.json(); det = d.get("details", {})
            info = (f"रेप्युटेशन: {d.get('reputation')} | संदिग्ध: {d.get('suspicious')} | "
                    f"ब्रीच: {det.get('data_breach')} | प्रोफ़ाइल्स: {', '.join(det.get('profiles', [])) or '-'}")
            out.append({"name": "EmailRep", "status": "found", "url": f"https://emailrep.io/{quote(q)}", "info": info})
        else:
            out.append({"name": "EmailRep", "status": "error", "url": "", "info": f"HTTP {r.status_code} (लिमिट?)"})
    except Exception as e:
        out.append({"name": "EmailRep", "status": "error", "url": "", "info": str(e)[:80]})
    key = os.environ.get("HIBP_KEY")  # वैकल्पिक, पेड API
    if key:
        r = requests.get(f"https://haveibeenpwned.com/api/v3/breachedaccount/{quote(q)}?truncateResponse=false",
                         headers={"hibp-api-key": key, "user-agent": "osint-tool"}, timeout=10)
        if r.status_code == 200:
            out.append({"name": "HIBP ब्रीच", "status": "found", "url": "",
                        "info": ", ".join(b["Name"] for b in r.json())})
        elif r.status_code == 404:
            out.append({"name": "HIBP ब्रीच", "status": "no", "url": "", "info": "कोई ब्रीच नहीं"})
    return out

def phone_checks(q):
    try:
        n = phonenumbers.parse(q, "IN")
    except Exception as e:
        return [{"name": "पार्स", "status": "error", "url": "", "info": str(e)}]
    ok = phonenumbers.is_valid_number(n)
    e164 = phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.E164)
    tp = {0:"फिक्स्ड",1:"मोबाइल",2:"फिक्स्ड/मोबाइल",3:"टोल-फ्री",4:"प्रीमियम",6:"VoIP"}.get(phonenumbers.number_type(n), "अन्य")
    d = e164.lstrip("+")
    return [
        {"name": "नंबर जाँच", "status": "found" if ok else "no", "url": "",
         "info": f"{e164} | टाइप: {tp} | क्षेत्र: {geocoder.description_for_number(n,'en') or '-'} | "
                 f"कैरियर: {carrier.name_for_number(n,'en') or '-'} | टाइमज़ोन: {', '.join(ptz.time_zones_for_number(n))}"},
        *[{"name": "Google: " + f, "status": "link", "url": "https://www.google.com/search?q=%22" + quote(f) + "%22",
           "view": "https://www.google.com/search?q=%22" + quote(f) + "%22", "info": "इस फ़ॉर्मेट में पब्लिक मेंशन"}
          for f in dict.fromkeys([phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.NATIONAL),
                                  phonenumbers.format_number(n, phonenumbers.PhoneNumberFormat.INTERNATIONAL), d[-10:]])],
        {"name": "WhatsApp", "status": "link", "url": f"https://wa.me/{d}", "info": "चैट खोलकर देखो (नंबर वहाँ है या नहीं, ये ऐप बताएगा)"},
        {"name": "Telegram", "status": "link", "url": f"https://t.me/+{d}", "info": "चैट खोलकर देखो"},
    ]

import threading, uuid
JOBS = {}
LOCK = threading.Lock()
WMN_URL = "https://raw.githubusercontent.com/WebBreacher/WhatsMyName/main/wmn-data.json"
WMN_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "wmn-cache.json")
_wmn = []

def wmn_sites():
    """WhatsMyName (CC BY-SA 4.0, Micah Hoffman व साथी): 600+ यूज़रनेम साइटें। NSFW, डेटिंग, POST वाली और क्लाउडफ्लेयर-सुरक्षित साइटें छोड़ दी गई हैं।"""
    global _wmn
    if _wmn: return _wmn
    data = None
    try:
        r = requests.get(WMN_URL, timeout=20); r.raise_for_status(); data = r.json()
        json.dump(data, open(WMN_FILE, "w"))
    except Exception:
        if os.path.exists(WMN_FILE): data = json.load(open(WMN_FILE))
    out = []
    for x in (data or {}).get("sites", []):
        if x.get("post_body") or x.get("protection"): continue
        if x.get("cat") in ("xx NSFW xx", "dating"): continue
        if "{account}" not in x.get("uri_check", ""): continue
        out.append(x)
    _wmn = out
    return out

def wmn_check(x, q):
    acc = quote(q)
    url = x["uri_check"].replace("{account}", acc)
    view = (x.get("uri_pretty") or x["uri_check"]).replace("{account}", acc)
    name = x["name"] + " (WMN)"
    try:
        r = requests.get(url, headers=UA, timeout=8, allow_redirects=True)
        t = r.text; ms, es = x.get("m_string"), x.get("e_string")
        if ms and ms in t: st = "no"
        elif r.status_code == x.get("e_code") and (not es or es in t): st = "found"
        elif r.status_code in (403, 429): st = "error"
        else: st = "no"
        return {"name": name, "status": st, "url": url, "view": view,
                "info": f"HTTP {r.status_code} · {x.get('cat', '')}", "detail": detail(r) if st == "found" else ""}
    except Exception as e:
        return {"name": name, "status": "error", "url": url, "view": view, "info": str(e)[:80]}

def variants(q):
    b = q.strip()
    out = []
    for v in (b + "_", b + "01", b + "123", b.replace("_", "."), b.replace(".", "_"), b.replace("_", "").replace(".", "")):
        if v and v != b and v not in out: out.append(v)
    return out[:5]

def clean_domain(q):
    return re.sub(r"^https?://", "", q.strip().lower()).split("/")[0]

def domain_checks(q):
    d = clean_domain(q); out = []
    try:
        import dns.resolver
        for rt in ("A", "MX", "NS", "TXT"):
            try:
                ans = [str(a) for a in dns.resolver.resolve(d, rt, lifetime=6)]
                out.append({"name": "DNS " + rt, "status": "found", "url": "", "info": " | ".join(ans)[:500]})
            except Exception:
                out.append({"name": "DNS " + rt, "status": "no", "url": "", "info": "नहीं मिला"})
        try:
            dm = [str(a) for a in dns.resolver.resolve("_dmarc." + d, "TXT", lifetime=6)]
            out.append({"name": "DMARC", "status": "found", "url": "", "info": " | ".join(dm)[:300]})
        except Exception:
            out.append({"name": "DMARC", "status": "no", "url": "", "info": "DMARC नहीं लगा (ईमेल स्पूफ़िंग का जोखिम)"})
    except ImportError:
        pass
    try:
        r = requests.get(f"https://rdap.org/domain/{d}", headers=UA, timeout=12, allow_redirects=True)
        if r.status_code == 200:
            j = r.json()
            ev = {e.get("eventAction"): e.get("eventDate") for e in j.get("events", [])}
            ns = [n.get("ldhName") for n in j.get("nameservers", [])]
            reg = "-"
            for e in j.get("entities", []):
                if "registrar" in e.get("roles", []):
                    for it in (e.get("vcardArray") or [None, []])[1]:
                        if it[0] == "fn": reg = it[3]
            out.append({"name": "WHOIS (RDAP)", "status": "found", "url": "", "view": f"https://rdap.org/domain/{d}",
                        "info": f"रजिस्ट्रार: {reg} | बनी: {ev.get('registration', '-')} | खत्म: {ev.get('expiration', '-')} | NS: {', '.join(ns)}"})
        else:
            out.append({"name": "WHOIS (RDAP)", "status": "no", "url": "", "info": f"HTTP {r.status_code}"})
    except Exception as e:
        out.append({"name": "WHOIS (RDAP)", "status": "error", "url": "", "info": str(e)[:80]})
    try:
        r = requests.get(f"https://crt.sh/?q=%25.{d}&output=json", headers=UA, timeout=25)
        names = set()
        for row in r.json():
            for n in row.get("name_value", "").split("\n"): names.add(n.strip().lower())
        out.append({"name": "सबडोमेन (crt.sh)", "status": "found" if names else "no", "url": "", "view": f"https://crt.sh/?q=%25.{d}",
                    "info": f"{len(names)} नाम मिले", "detail": "\n".join(sorted(names)[:80])})
    except Exception as e:
        out.append({"name": "सबडोमेन (crt.sh)", "status": "error", "url": "", "info": str(e)[:80]})
    return out

def start_job(t, q, deep, var):
    jid = uuid.uuid4().hex[:10]
    job = {"res": [], "done": False, "total": 0, "n": 0}
    with LOCK:
        if len(JOBS) > 30:
            for k in list(JOBS)[:10]: JOBS.pop(k, None)
        JOBS[jid] = job
    def add(items):
        with LOCK:
            job["res"].extend(items); job["n"] += 1
    def wrap(fn, *a):
        try: items = fn(*a)
        except Exception as e: items = [{"name": "एरर", "status": "error", "url": "", "info": str(e)[:80]}]
        add([items] if isinstance(items, dict) else items)
    def gv(site, v, q0):
        r = generic(site, v)
        if v != q0: r["name"] += f" [{v}]"
        return r
    if t == "domain": q = clean_domain(q)
    qs = [q] + (variants(q) if (t == "user" and var) else [])
    tasks = []
    if t == "email": tasks.append((email_checks, q))
    if t == "phone": tasks.append((phone_checks, q))
    if t == "domain": tasks.append((domain_checks, q))
    for site in load():
        if site["type"] != t and not (site["type"] == "all" and t in ("user", "email", "phone")): continue
        for v in qs:
            if v != q and site.get("check") == "link": continue
            tasks.append((gv, site, v, q))
    job["total"] = len(tasks)
    def runner():
        with ThreadPoolExecutor(24) as ex:
            for tk in tasks: ex.submit(wrap, *tk)
            if t == "user" and deep:
                known = {x["name"].lower() for x in load()}
                extra = [x for x in wmn_sites() if x["name"].lower() not in known]
                with LOCK: job["total"] += len(extra)
                for x in extra: ex.submit(wrap, wmn_check, x, q)
        job["done"] = True
    threading.Thread(target=runner, daemon=True).start()
    return jid

@app.before_request
def auth():
    pw = os.environ.get("APP_PASSWORD")
    if pw:
        a = request.authorization
        if not a or a.password != pw:
            return ("लॉगिन चाहिए", 401, {"WWW-Authenticate": 'Basic realm="osint"'})

@app.post("/api/start")
def api_start():
    j = request.json; t, q = j["type"], j["q"].strip()
    if not q: return jsonify({"error": "कुछ डालो"})
    if t == "phone" and len(re.sub(r"\D", "", q)) < 7: return jsonify({"error": "फ़ोन नंबर में कम से कम 7 अंक चाहिए"})
    return jsonify({"id": start_job(t, q, bool(j.get("deep")), bool(j.get("var")))})

@app.get("/api/poll/<jid>")
def api_poll(jid):
    job = JOBS.get(jid)
    if not job: return jsonify({"res": [], "len": 0, "n": 0, "total": 0, "done": True})
    since = int(request.args.get("since", 0))
    with LOCK:
        return jsonify({"res": job["res"][since:], "len": len(job["res"]), "n": job["n"], "total": job["total"], "done": job["done"]})

@app.get("/api/sites")
def get_sites():
    return jsonify([dict(x, builtin=(i < len(DEFAULT))) for i, x in enumerate(load())])

@app.post("/api/sites")
def add_site():
    s = request.json
    if not s.get("name") or "{q}" not in s.get("url", "") and "{digits}" not in s.get("url", ""):
        return jsonify({"error": "URL में {q} चाहिए"}), 400
    d = custom(); d.append({k: s.get(k, "") for k in ("name", "type", "url", "check")})
    json.dump(d, open(SITES, "w"), indent=1, ensure_ascii=False); return jsonify(load())

@app.delete("/api/sites/<int:i>")
def del_site(i):
    d = custom(); j = i - len(DEFAULT)
    if j >= 0: d.pop(j); json.dump(d, open(SITES, "w"), indent=1, ensure_ascii=False)
    return jsonify(load())

HTML = r"""<!DOCTYPE html><html lang=hi><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>OSINT टूल</title><style>
:root{--bg:#f6f7f9;--c:#fff;--t:#14161a;--m:#6a7280;--a:#2f6df6;--b:#e3e6ea}
@media(prefers-color-scheme:dark){:root{--bg:#101216;--c:#1a1d23;--t:#eceef2;--m:#98a0ad;--a:#6f9bff;--b:#2a2e36}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--t);font:15px system-ui,sans-serif}
.w{max-width:760px;margin:auto;padding:14px}.c{background:var(--c);border:1px solid var(--b);border-radius:12px;padding:12px;margin-bottom:12px}
input,select,button{font:inherit;padding:10px;border-radius:8px;border:1px solid var(--b);background:var(--bg);color:var(--t);width:100%;margin-bottom:8px}
input[type=checkbox]{width:auto;margin:0 6px 0 0}label{display:block;margin-bottom:6px;font-size:14px}
button{background:var(--a);color:#fff;border:0;cursor:pointer}button.g{background:transparent;color:var(--a);border:1px solid var(--b)}
.r{padding:8px 0;border-top:1px solid var(--b)}.f{color:#1a8f4c}.n{color:var(--m)}.e{color:#c77700}
small{color:var(--m);display:block;word-break:break-all}a{color:var(--a)}.two{display:flex;gap:8px}.two button{margin:0}</style></head><body><div class=w>
<h2>🔎 OSINT टूल</h2><div class=c>
<select id=t onchange=tc()><option value=user>यूज़रनेम</option><option value=email>ईमेल</option><option value=phone>फ़ोन</option><option value=domain>डोमेन / वेबसाइट</option><option value=image>फ़ोटो (इमेज का URL)</option></select>
<input id=q placeholder="यहाँ डालो">
<label id=l1><input type=checkbox id=deep checked>गहरी सर्च: 600+ अतिरिक्त साइटें (1-2 मिनट लगते हैं)</label>
<label id=l2><input type=checkbox id=var>यूज़रनेम के रूप भी आज़माओ (नाम_, नाम01, नाम123…)</label>
<label><input type=checkbox id=showno>❌ नहीं मिला वाले भी दिखाओ</label>
<button onclick=go()>सर्च करो</button></div>
<div class=c><div id=prog>—</div><div class=two style="margin:8px 0"><button class=g onclick=cp()>✅ लिंक कॉपी</button><button class=g onclick=csv()>⬇️ CSV</button></div><div id=res></div></div>
<div class=c><details><summary><b>🕘 पिछली सर्च</b></summary><div id=hist></div></details></div>
<div class=c><b>➕ नई साइट जोड़ो</b><input id=sn placeholder=नाम><select id=st><option value=user>यूज़रनेम</option><option value=email>ईमेल</option><option value=phone>फ़ोन</option><option value=domain>डोमेन</option><option value=all>सब</option></select>
<input id=su placeholder="https://site.com/u/{q}"><input id=sc value=status placeholder="status | absent:TEXT | present:TEXT | link">
<button onclick=add()>जोड़ो</button><div id=ls></div></div>
<p style="color:var(--m);font-size:12px">यूज़रनेम की गहरी सर्च का डेटा: WhatsMyName प्रोजेक्ट (Micah Hoffman व साथी, CC BY-SA 4.0)। सिर्फ़ अपनी या अनुमति वाली जानकारी की जाँच करो।</p></div><script>
const $=i=>document.getElementById(i);let last=[],timer=null;const ORD={found:0,error:1,link:2,no:3};
function tc(){const u=$('t').value=='user';$('l1').style.display=$('l2').style.display=u?'block':'none'}
function show(){const r=$('res');r.innerHTML='';const sn=$('showno').checked;
last.slice().sort((a,b)=>ORD[a.status]-ORD[b.status]).filter(x=>sn||x.status!='no').forEach(x=>{const d=document.createElement('div');d.className='r';
const b=document.createElement('b');b.className={found:'f',no:'n',error:'e',link:'n'}[x.status];b.textContent=({found:'✅ ',no:'❌ ',error:'⚠️ ',link:'🔗 '}[x.status])+x.name;d.appendChild(b);
const s=document.createElement('small');s.textContent=x.info||'';d.appendChild(s);
if(x.detail){const dt=document.createElement('details');const sm=document.createElement('summary');sm.textContent='📄 पूरा रिकॉर्ड देखो';const pr=document.createElement('pre');pr.style.cssText='white-space:pre-wrap;word-break:break-word;font-size:12px;max-height:260px;overflow:auto';pr.textContent=x.detail;dt.append(sm,pr);d.appendChild(dt)}
const lk=x.view||x.url;if(lk&&x.status!='no'){const a=document.createElement('a');a.href=lk;a.target='_blank';a.rel='noopener noreferrer';a.textContent='🔗 साइट पर खोलकर देखो';a.style.cssText='display:inline-block;margin-top:4px;font-weight:600';d.appendChild(a)}
r.appendChild(d)})}
async function go(){const t=$('t').value,q=$('q').value.trim();if(!q)return;last=[];show();$('prog').textContent='शुरू हो रही है…';
const r=await fetch('/api/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({type:t,q:q,deep:$('deep').checked,var:$('var').checked})});
const j=await r.json();if(j.error){$('prog').textContent=j.error;return}
let since=0;clearInterval(timer);
timer=setInterval(async()=>{try{const p=await(await fetch('/api/poll/'+j.id+'?since='+since)).json();since=p.len;last=last.concat(p.res);show();
const f=last.filter(x=>x.status=='found').length;$('prog').textContent=(p.done?'✔ पूरा':'⏳ जारी')+' — जाँचा '+p.n+'/'+p.total+' | ✅ '+f+' मिला';
if(p.done){clearInterval(timer);save(t,q,f)}}catch(e){}},1500)}
function save(t,q,f){try{const h=JSON.parse(localStorage.getItem('h')||'[]');h.unshift({t:t,q:q,f:f,d:new Date().toLocaleString()});localStorage.setItem('h',JSON.stringify(h.slice(0,30)));hist()}catch(e){}}
function hist(){let h=[];try{h=JSON.parse(localStorage.getItem('h')||'[]')}catch(e){}$('hist').innerHTML='';h.forEach(x=>{const p=document.createElement('div');p.className='r';p.textContent=x.d+' · '+x.t+' · '+x.q+' · ✅ '+x.f+' ';const a=document.createElement('a');a.href='#';a.textContent='दोबारा';a.onclick=e=>{e.preventDefault();$('t').value=x.t;$('q').value=x.q;tc();go()};p.appendChild(a);$('hist').appendChild(p)})}
function cp(){const t=last.filter(x=>x.status=='found').map(x=>x.name+': '+(x.view||x.url||'')).join('\n');if(!t){alert('अभी कोई ✅ नहीं');return}
(navigator.clipboard?navigator.clipboard.writeText(t):Promise.reject()).then(()=>alert('कॉपी हो गया')).catch(()=>prompt('कॉपी करो:',t))}
function csv(){if(!last.length){alert('पहले सर्च करो');return}const rows=[['नाम','स्थिति','लिंक','जानकारी']].concat(last.map(x=>[x.name,x.status,x.view||x.url||'',(x.info||'').replace(/\n/g,' ')]));
const t='\ufeff'+rows.map(r=>r.map(c=>'"'+String(c).replace(/"/g,'""')+'"').join(',')).join('\n');
const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([t],{type:'text/csv;charset=utf-8'}));a.download='osint-'+Date.now()+'.csv';a.click()}
async function sites(){const d=await(await fetch('/api/sites')).json();$('ls').innerHTML='';d.forEach((s,i)=>{if(s.builtin)return;const p=document.createElement('div');p.className='r';p.textContent=s.name+' ('+s.type+') ';
const x=document.createElement('a');x.href='#';x.textContent='हटाओ';x.onclick=async e=>{e.preventDefault();await fetch('/api/sites/'+i,{method:'DELETE'});sites()};p.appendChild(x);$('ls').appendChild(p)})}
async function add(){const r=await fetch('/api/sites',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:$('sn').value,type:$('st').value,url:$('su').value,check:$('sc').value})});
if(!r.ok)alert('URL में {q} चाहिए');else{$('sn').value=$('su').value='';sites()}}
tc();sites();hist();</script></body></html>"""

@app.get("/")
def index(): return HTML

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
