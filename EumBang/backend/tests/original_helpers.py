import json
import re


def frontend_data(response):
    return json.loads(re.search(r'<script id="original-backend-data" type="application/json">(.*?)</script>', response.text, re.S)[1])
