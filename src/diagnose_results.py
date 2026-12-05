"""Read-only result-list diagnostics; never opens the race database."""
import argparse
import json
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright

from .config import HEADERS, REQUEST_TIMEOUT, RESULTS_URL
from .parser import extract_result_links


def summarize(html):
    soup = BeautifulSoup(html, 'html.parser')
    return {
        'bytes': len(html.encode('utf-8')),
        'title': soup.title.get_text() if soup.title else None,
        'result_links': len(extract_result_links(html)),
        'body_excerpt': soup.get_text(' ', strip=True)[:1800],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--date', required=True)
    parser.add_argument('--output', required=True)
    args = parser.parse_args()
    from datetime import date
    target = date.fromisoformat(args.date)
    url = RESULTS_URL + '/' + target.strftime('%Y%m%d')
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    report = {'url': url}
    try:
        response = requests.get(url, headers=HEADERS, timeout=REQUEST_TIMEOUT)
        (output / 'http.html').write_text(response.text, encoding='utf-8')
        report['http'] = {'status': response.status_code, 'final_url': response.url, **summarize(response.text)}
    except Exception as exc:
        report['http'] = {'error': str(exc)}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(user_agent=HEADERS['User-Agent'], viewport={'width': 1366, 'height': 900})
        errors, failed, responses = [], [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('requestfailed', lambda req: failed.append({'url': req.url.split('?')[0], 'error': req.failure}))
        page.on('response', lambda res: responses.append({'status': res.status, 'url': res.url.split('?')[0]}) if res.status >= 400 else None)
        try:
            response = page.goto(url, wait_until='networkidle', timeout=REQUEST_TIMEOUT * 1000)
            report['browser'] = {'status': response.status if response else None}
            if response and response.status < 400:
                try:
                    page.wait_for_selector('a[href*="/raceresult/"]', timeout=10000)
                except Exception as exc:
                    report['browser']['selector_error'] = str(exc)
        except Exception as exc:
            report.setdefault('browser', {})['error'] = str(exc)
        html = page.content()
        (output / 'browser.html').write_text(html, encoding='utf-8')
        report['browser'].update(final_url=page.url, **summarize(html), page_errors=errors[:20], failed_requests=failed[:20], error_responses=responses[:20])
        browser.close()
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
