# ============================================================
# TESTS: PUBLIC LANDING PAGE
# ============================================================
# These tests use Flask's built-in test client. They only make
# GET requests to public pages, so they never write to the
# database or the CSV files.
#
# What they protect:
#   - "/" serves the new landing page and its calls to action
#   - the CTA links point at routes that really exist
#   - every local CSS / JS / image / font the page references loads
#   - no VPN wording anywhere in the landing page files
#   - only the team's real LinkedIn URLs appear (no invented links)
#   - the other public pages and the login page still work
# ============================================================

import re
from pathlib import Path

import pytest

from backend.app import app

STATIC = Path(app.static_folder)
LANDING_ASSETS = [
    STATIC / 'css' / 'landing.css',
    STATIC / 'css' / 'landing-sections.css',
    STATIC / 'css' / 'landing-responsive.css',
    STATIC / 'js' / 'landing-core.js',
    STATIC / 'js' / 'landing-carousels.js',
]


@pytest.fixture(scope='module')
def client():
    app.config['TESTING'] = True
    return app.test_client()


@pytest.fixture(scope='module')
def landing_html(client):
    response = client.get('/')
    assert response.status_code == 200
    return response.get_data(as_text=True)


def test_root_serves_the_new_landing_page(landing_html):
    assert 'class="lp"' in landing_html
    assert 'Support. Solve. Grow with INTRA.' in landing_html


def test_hero_and_topics_ctas_use_the_new_labels(landing_html):
    assert 'Know More About INTRA' in landing_html
    assert 'Explore INTRA' in landing_html
    # the old labels were replaced
    assert 'Get Started with INTRA' not in landing_html
    assert 'Try NOVA' not in landing_html


def test_cta_links_point_to_existing_routes(client, landing_html):
    assert 'href="/about"' in landing_html      # Know More About INTRA
    assert 'href="/overview"' in landing_html   # Explore INTRA
    assert 'href="/login"' in landing_html      # Get Started
    for path in ('/about', '/overview', '/login', '/how-it-works', '/technologies', '/team'):
        assert client.get(path).status_code == 200, path


def test_get_started_offers_employee_and_admin_sign_in(client, landing_html):
    assert 'href="/login?role=employee"' in landing_html
    assert 'href="/login?role=admin"' in landing_html
    login = client.get('/login?role=admin').get_data(as_text=True)
    assert 'data-role="employee"' in login and 'data-role="admin"' in login
    # the login form itself is unchanged
    assert 'name="employee_id"' in login and 'name="password"' in login


def test_every_local_asset_referenced_by_the_page_loads(client, landing_html):
    urls = set(re.findall(r'(?:src|href)="(/static/[^"]+)"', landing_html))
    assert len(urls) >= 20   # css, js, fonts, illustrations, screenshots
    for url in sorted(urls):
        assert client.get(url).status_code == 200, url


def test_urls_inside_landing_css_resolve():
    for css in LANDING_ASSETS[:3]:
        text = css.read_text(encoding='utf-8')
        for ref in re.findall(r'url\("?([^")]+)"?\)', text):
            target = (css.parent / ref).resolve()
            assert target.exists(), f'{css.name} references missing {ref}'


def test_all_images_have_alt_text(landing_html):
    imgs = re.findall(r'<img\b[^>]*>', landing_html)
    assert len(imgs) >= 20
    for tag in imgs:
        match = re.search(r'\balt="([^"]*)"', tag)
        assert match and match.group(1).strip(), f'image without alt text: {tag[:80]}'


def test_no_vpn_references_in_landing_page_or_its_assets(landing_html):
    pattern = re.compile(r'\bvpn\b', re.IGNORECASE)
    assert not pattern.search(landing_html)
    for path in LANDING_ASSETS:
        assert not pattern.search(path.read_text(encoding='utf-8')), path.name
    for path in (STATIC / 'images' / 'landing').rglob('*.svg'):
        assert not pattern.search(path.read_text(encoding='utf-8')), path.name


def test_only_the_real_team_linkedin_urls_are_used(client, landing_html):
    team_page = client.get('/team').get_data(as_text=True)
    real = set(re.findall(r'https://www\.linkedin\.com/in/[^"\s]+', team_page))
    assert len(real) == 2
    used = set(re.findall(r'https://www\.linkedin\.com/in/[^"\s]+', landing_html))
    assert used == real
    # no invented social/code-hosting links
    for banned in ('github.com', 'twitter.com', 'instagram.com', 'facebook.com'):
        assert banned not in landing_html


def test_rotating_scenarios_have_no_previous_next_buttons(landing_html):
    section = landing_html.split('id="scenarios"')[1].split('id="team"')[0]
    assert 'data-prev' not in section and 'data-next' not in section
    assert 'Previous' not in section and 'Next' not in section
    assert 'data-pause' in section   # pause control for accessibility


def test_page_is_honest_about_unbuilt_features(landing_html):
    for label in ('Implemented', 'Basic', 'UI only', 'Planned'):
        assert label in landing_html
    assert 'not a commercial product' in landing_html
    assert 'not embedding-based' in landing_html
    for claim in ('customers', 'awards', 'trusted by', 'partners'):
        assert claim not in landing_html.lower(), claim


def test_landing_page_does_not_call_the_backend_api(landing_html):
    for asset in LANDING_ASSETS[3:]:
        text = asset.read_text(encoding='utf-8')
        assert 'fetch(' not in text and 'XMLHttpRequest' not in text, asset.name
