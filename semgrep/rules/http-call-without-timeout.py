import urllib.request
from urllib.request import urlopen

import requests

url = "http://localhost"

# ruleid: http-call-without-timeout
requests.get(url)
# ruleid: http-call-without-timeout
requests.post(url, json={})
# ruleid: http-call-without-timeout
urllib.request.urlopen(url)
# ruleid: http-call-without-timeout
urlopen(url)

# ok: http-call-without-timeout
requests.get(url, timeout=10)
# ok: http-call-without-timeout
urllib.request.urlopen(url, timeout=10)
# ok: http-call-without-timeout
urlopen(url, None, 10)
