"""Run with python -m unittest discover -s tests -v"""
import json
import re
import shutil
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from bibliography import clean_tex, load_publications, normalize_entry, parse_bibtex, parse_ris, safe_url
from build import build
from photography import (collect_photos, parse_date, fallback_title, format_exposure, is_camera_filename,
                         render_photo_variants)
from PIL import Image


class BibtexTests(unittest.TestCase):
    def test_nested_braces_quoted_macros_and_concatenation(self):
        txt = r'''
        @string{conf = "Proceedings of " # {the Neat Conference}}
        @inproceedings{entry1,
          title={How {AI} Can Be Gentle: {A} Study},
          author={Doe, Jane and {Zhang Wei}},
          booktitle=conf,
          year=2026, month=sep,
          abstract="Nested {braces} and commas, okay.",
          code={https://github.com/somewhere/example}
        }
        '''
        items = parse_bibtex(txt)
        self.assertEqual(len(items), 1)
        p = normalize_entry(items[0])
        self.assertEqual(p['title'], 'How AI Can Be Gentle: A Study')
        self.assertEqual(p['authors'], 'Jane Doe, Zhang Wei')
        self.assertEqual(p['venue'], 'Proceedings of the Neat Conference')
        self.assertEqual(p['sort_key'], '2026-09-00')
        self.assertEqual(p['category'], 'Conference')
        self.assertTrue(any(x['label'] == 'Code' for x in p['links']))

    def test_arxiv_classification(self):
        src = '@misc{pre, title={A Gentle Arxiv Paper}, author={Y, X}, year={2026}, month={1}, eprint={2601.12345}, archivePrefix={arXiv}}'
        item = normalize_entry(parse_bibtex(src)[0])
        self.assertEqual(item['category'], 'Preprint')
        self.assertEqual(item['url'], 'https://arxiv.org/abs/2601.12345')
        self.assertEqual(item['links'][0]['label'], 'arXiv')

    def test_ris_continuations(self):
        txt = '''TY  - JOUR
TI  - An Example Title
  with a second line
AU  - Doe, Jane
AU  - Zhang, Wei
DA  - 2025/05/12
JO  - Example Journal
DO  - 10.9999/example
ER  -
'''
        r = normalize_entry(parse_ris(txt)[0])
        self.assertEqual(r['title'], 'An Example Title with a second line')
        self.assertEqual(r['authors'], 'Jane Doe, Wei Zhang')
        self.assertEqual(r['sort_key'], '2025-05-12')
        self.assertEqual(r['category'], 'Journal')
        self.assertTrue(r['url'].startswith('https://doi.org/'))

    def test_duplicate_preprint_and_published_record(self):
        with TemporaryDirectory() as temp:
            Path(temp, '1.bib').write_text('@misc{x,title={Same Great Idea},author={Doe, Jane},year={2024},eprint={2401.12345},archivePrefix={arXiv}}')
            Path(temp, '2.bib').write_text('@article{y,title={Same Great Idea},author={Doe, Jane},journal={Research Journal},year={2025}}')
            pubs = load_publications(Path(temp))
        self.assertEqual(len(pubs), 1)
        self.assertEqual(pubs[0]['category'], 'Journal')

    def test_publications_are_sorted_and_not_demo(self):
        pubs = load_publications(ROOT / 'data/publications')
        self.assertTrue(all('demo' not in p['id'].lower() for p in pubs))
        self.assertEqual([p['sort_key'] for p in pubs], sorted([p['sort_key'] for p in pubs], reverse=True))

    def test_url_safety_and_title_escaping(self):
        self.assertEqual(safe_url('javascript:alert(1)'), '')
        self.assertEqual(safe_url('https://example.edu/test'), 'https://example.edu/test')
        self.assertEqual(clean_tex('Nested {brace} groups'), 'Nested brace groups')


class BuildTests(unittest.TestCase):
    def test_author_order_and_accepted_publication(self):
        from build import home_page, publications_page
        pubs = load_publications(ROOT / 'data/publications')
        profile = json.loads((ROOT / 'data/profile.json').read_text(encoding='utf-8'))
        aaai = next(p for p in pubs if p['title'] == 'Fair Division with Convertible Resources')
        pmms = next(p for p in pubs if p['id'] == 'BeiLinLiuLuanTao2026PMMS')
        self.assertEqual(aaai['authors'], 'Rong Luan, Minming Li, Xiaohui Bei')
        self.assertEqual(aaai['status'], 'Accepted')
        self.assertEqual(aaai['category'], 'Conference')
        self.assertFalse(aaai['alphabetical_authors'])
        full_version_url = 'https://arxiv.org/abs/2612.18418'
        self.assertEqual(aaai['links'], [{'label': 'Full Version', 'url': full_version_url}])
        self.assertTrue(pmms['alphabetical_authors'])
        sharing = next(p for p in pubs if p['id'] == 'WongLuanBiswas2027CostSensitiveSharing')
        self.assertEqual(sharing['authors'], 'Kai Jie Wong, Rong Luan, Arpita Biswas')
        self.assertEqual(sharing['equal_contributors'], ['Kai Jie Wong', 'Rong Luan'])
        self.assertFalse(sharing['highlight'])
        marker = '<sup aria-hidden="true">*</sup><span class="sr-only"> (equal contribution)</span>'
        for markup in (home_page(profile, pubs, '/'), publications_page(pubs)):
            self.assertIn('Papers marked (α-β) list authors in alphabetical order by surname.', markup)
            self.assertIn('Fair Division with Convertible Resources', markup)
            self.assertIn('<strong class="author-self">Rong Luan</strong>, Minming Li, Xiaohui Bei', markup)
            self.assertIn('AAAI 2027 <span class="paper-status">· Accepted</span>', markup)
            self.assertIn(f'<a class="paper-link" href="{full_version_url}" '
                          'target="_blank" rel="noopener noreferrer">Full Version</a>', markup)
            self.assertIn('AAMAS 2027 <span class="paper-status">· Accepted</span>', markup)
            self.assertEqual(markup.count('class="author-order"'), 1)
            # (α-β) opens the author list, and the note explains why with a link.
            self.assertIn('<p class="paper-authors"><span class="author-order" title="Authors listed alphabetically by surname">'
                          '(α-β)</span> Xiaohui Bei, ', markup)
            self.assertEqual(markup.count('href="https://www.ams.org/learning-careers/leaders/CultureStatement04.pdf" '
                                          'target="_blank" rel="noopener noreferrer">Why?'), 1)
            self.assertIn('</a><br><span aria-hidden="true">*</span> Authors marked with an asterisk contributed equally.', markup)
            self.assertIn(f'Kai Jie Wong{marker}, <strong class="author-self">Rong Luan</strong>{marker}, Arpita Biswas', markup)
            self.assertEqual(markup.count(marker), 2)
            self.assertNotIn('A little archive', markup)

    def test_root_and_project_base(self):
        path = ROOT / 'dist-test-only'
        try:
            build('/some-repository/', path)
            main = (path / 'index.html').read_text()
            sub = (path / 'publications/index.html').read_text()
            self.assertIn('href="/some-repository/assets/site.css?v=', main)
            self.assertIn('src="/some-repository/assets/site.js?v=', main)
            self.assertIn('<title>Rong Luan</title>', main)
            for page in ('index.html', 'publications/index.html', 'services/index.html', 'photography/index.html'):
                self.assertEqual((path / page).read_text(encoding='utf-8').count('<h1'), 1, page)
            self.assertIn('src="/some-repository/assets/window-watercolor.webp"', main)
            avatar = re.search(r'class="portrait" src="/some-repository/(assets/avatar-[0-9a-f]+\.webp)"', main)
            self.assertIsNotNone(avatar)
            with Image.open(path / avatar.group(1)) as portrait:
                self.assertLessEqual(max(portrait.size), 480)
            self.assertIn('href="/some-repository/assets/fonts/source-serif-4-latin.woff2"', main)
            self.assertIn('href="/some-repository/publications/"', main)
            self.assertIn('href="/some-repository/"', sub)
            self.assertIn('id="publication-list"', sub)
            self.assertEqual(len(json.loads((path / 'publications.json').read_text())),
                             len(load_publications(ROOT / 'data/publications')))
            self.assertTrue((path / 'assets/window-watercolor.webp').exists())
            self.assertIn('href="/some-repository/services/"', main)
            self.assertNotIn('href="/some-repository/peer-review/"', main)
            service_data = json.loads((ROOT / 'data/services.json').read_text(encoding='utf-8'))
            service_html = (path / 'services/index.html').read_text(encoding='utf-8')
            self.assertIn('<title>Services | ', service_html)
            self.assertIn('href="/some-repository/services/" class="nav-link is-active" aria-current="page"', service_html)
            self.assertIn('service-layout--stacked', service_html)
            sections = [('peer_review', 'R', 'Peer Review'), ('student_volunteers', 'V', 'Student Volunteer')]
            for key, marker, label in sections:
                heading = f'id="{marker}-title">{label}</h2>'
                if service_data.get(key):
                    self.assertIn(heading, service_html)
                    panel = service_html.split(heading, 1)[1].split('</section>', 1)[0]
                    for item in service_data[key]:
                        self.assertIn(item['name'], panel)
                        self.assertIn(item['years'], panel)
                else:
                    self.assertNotIn(heading, service_html)
            if all(service_data.get(key) for key, _, _ in sections):
                self.assertLess(service_html.index('id="R-title"'), service_html.index('id="V-title"'))
            self.assertNotIn('Add entries to data/services.json to begin.', service_html)
            legacy_review = (path / 'peer-review/index.html').read_text(encoding='utf-8')
            self.assertIn('content="0;url=/some-repository/services/"', legacy_review)
            self.assertIn('href="/some-repository/services/"', legacy_review)
            sitemap = (path / 'sitemap.xml').read_text(encoding='utf-8')
            self.assertIn('/services/</loc>', sitemap)
            self.assertNotIn('/peer-review/</loc>', sitemap)
            self.assertTrue((path / 'photography/index.html').exists())
            gallery_html = (path / 'photography/index.html').read_text(encoding='utf-8')
            self.assertIn('id="photo-gallery"', gallery_html)
            self.assertIn('id="photo-lightbox"', gallery_html)
            self.assertIn('href="/some-repository/photography/"', main)
            uploaded_photos = collect_photos(ROOT / 'public/photos', {'photos': []})
            self.assertEqual(gallery_html.count('class="photo-card photo-card--'), len(uploaded_photos))
            self.assertIn('assets/photo-thumbs/', gallery_html)
            self.assertIn('assets/photo-display/', gallery_html)
            self.assertIn('data-photo-preview=', gallery_html)
            self.assertIn('style="aspect-ratio:', gallery_html)
            self.assertIn('id="lightbox-original"', gallery_html)
            thumb_files = list((path / 'assets/photo-thumbs').glob('*.webp'))
            display_files = list((path / 'assets/photo-display').glob('*.webp'))
            self.assertEqual(len(thumb_files), len(uploaded_photos))
            self.assertEqual(len(display_files), len(uploaded_photos))
            with Image.open(thumb_files[0]) as thumbnail:
                self.assertLessEqual(max(thumbnail.size), 900)
            self.assertNotIn('data-photo-filter=', gallery_html)
            self.assertNotIn('data-photo-album=', gallery_html)
            self.assertNotIn('COLLECTED MOMENTS', gallery_html)
            self.assertNotIn('SAMPLE', gallery_html)
            self.assertIn('say cheese, kaccha!', gallery_html)
            self.assertIn('just some random snapshots as I travel around.', gallery_html)
            self.assertIn('capturing the moments.', gallery_html)
            self.assertNotIn('Links worth keeping', gallery_html)
            self.assertNotIn('Beyond the papers', gallery_html)
            self.assertIn('class="photo-hero', gallery_html)
            self.assertEqual(gallery_html.count('class="print print--'), min(3, len(uploaded_photos)))
            self.assertIn('class="photo-facts"', gallery_html)
            self.assertIn('id="photo-shuffle" type="button" hidden>', gallery_html)
            self.assertIn('id="lightbox-settings"', gallery_html)
            # Camera file names (IMG_6434) are not shown as titles or alt text.
            self.assertNotRegex(gallery_html, r'(?i)"Img[ _]\d')
            self.assertFalse(any(photo['demo'] for photo in uploaded_photos))
            for photo in uploaded_photos:
                self.assertTrue((path / 'photos' / photo['file']).exists())
            gallery_js = (path / 'assets/site.js').read_text(encoding='utf-8')
            self.assertIn('Math.random()', gallery_js)
            self.assertIn('gallery.append(...cards)', gallery_js)
            # Legacy deep links should lead to the new photography page.
            old_html = (path / 'interests/index.html').read_text()
            self.assertIn('/some-repository/photography/', old_html)
        finally:
            if path.exists():
                shutil.rmtree(path)


class DesignTests(unittest.TestCase):
    def test_venue_badge_abbreviations(self):
        from build import short_name, venue_abbr
        self.assertEqual(venue_abbr({'venue': 'AAAI 2027', 'category': 'Conference'}), 'AAAI')
        self.assertEqual(venue_abbr({'venue': 'arXiv preprint', 'category': 'Preprint', 'arxiv_id': '2609.10493'}), 'arXiv')
        self.assertEqual(venue_abbr({'venue': 'ACM-SIAM Symposium on Discrete Algorithms (SODA)', 'category': 'Conference'}), 'SODA')
        self.assertEqual(venue_abbr({'venue': "Proceedings of the 27th ACM Conference on Economics and Computation (EC '26)",
                                     'category': 'Conference'}), 'EC')
        self.assertEqual(venue_abbr({'venue': 'Mathematical Programming', 'category': 'Journal'}), 'Journal')
        self.assertEqual(venue_abbr({'venue': 'Games and Economic Behavior', 'category': 'Journal', 'abbr': 'GEB'}), 'GEB')
        self.assertEqual(short_name('ACM-SIAM Symposium on Discrete Algorithms (SODA)'), 'SODA')
        self.assertEqual(short_name('APORS Youth Forum'), 'APORS Youth Forum')
        entry = normalize_entry(parse_bibtex('@article{g, title={T}, author={A, B}, journal={Games and Economic Behavior}, year={2026}, abbr={GEB}}')[0])
        self.assertEqual(entry['abbr'], 'GEB')

    def test_home_prefers_newest_featured_papers(self):
        from build import home_papers
        pubs = [{'title': f'P{i}', 'sort_key': f'2026-{12 - i:02d}-00', 'featured': i in (3, 4)} for i in range(6)]
        self.assertEqual([p['title'] for p in home_papers(pubs)], ['P0', 'P3', 'P4'])
        self.assertEqual([p['title'] for p in home_papers(pubs[:2])], ['P0', 'P1'])

    def test_home_puts_research_first(self):
        from build import home_page
        profile = json.loads((ROOT / 'data/profile.json').read_text(encoding='utf-8'))
        services = json.loads((ROOT / 'data/services.json').read_text(encoding='utf-8'))
        markup = home_page(profile, load_publications(ROOT / 'data/publications'), '/', services)
        self.assertIn('class="intro-scene" aria-hidden="true"><img src="/assets/window-watercolor.webp"', markup)
        self.assertIn('<span>School of Physical and Mathematical Sciences</span><span>Nanyang Technological University</span>', markup)
        for tag in profile['research_tags']:
            self.assertIn(f'<li>{tag}</li>', markup)
        self.assertIn('paper-badge--conference" aria-hidden="true">AAAI</span>', markup)
        self.assertIn('paper-badge--conference" aria-hidden="true">AAMAS</span>', markup)
        self.assertIn('<dt>Peer Review</dt><dd><a href="https://www.siam.org/conferences-events/siam-conferences/soda27/"', markup)
        self.assertIn('>SODA 2027</a>', markup)
        self.assertIn('<dt>Student Volunteer</dt><dd>COCOON 2026, APORS Youth Forum 2026</dd>', markup)
        self.assertIn('href="/photography/">photography</a>', markup)
        self.assertLess(markup.index('id="papers-title"'), markup.index('id="service-title"'))

    def test_service_rows_follow_publications(self):
        from build import service_abbr, services_page
        self.assertEqual(service_abbr({'name': 'ACM-SIAM Symposium on Discrete Algorithms (SODA)'}), 'SODA')
        self.assertEqual(service_abbr({'name': 'International Computing and Combinatorics Conference (COCOON)'}), 'COCOON')
        self.assertEqual(service_abbr({'name': 'APORS Youth Forum'}), 'APORS')
        self.assertEqual(service_abbr({'name': 'Workshop on Fair Division'}), '')
        self.assertEqual(service_abbr({'name': 'Conference on Web and Internet Economics', 'abbr': 'WINE'}), 'WINE')
        markup = services_page({
            'intro': 'Service.',
            'peer_review': [{'name': 'ACM-SIAM Symposium on Discrete Algorithms (SODA)', 'years': '2027',
                             'url': 'https://example.org/soda27/'},
                            {'name': 'ACM Conference on Economics and Computation (EC)', 'years': '2026', 'role': 'Sub-reviewer'}],
            'student_volunteers': [{'name': 'Workshop on Fair Division', 'years': '2026'}],
        })
        self.assertIn('<span class="service-badge service-badge--review" aria-hidden="true"><span class="service-badge__abbr">SODA'
                      '</span><span class="service-badge__year">2027</span></span>', markup)
        self.assertIn('<h3 class="service-title"><a href="https://example.org/soda27/" target="_blank" rel="noopener noreferrer">'
                      'ACM-SIAM Symposium on Discrete Algorithms (SODA)</a></h3>', markup)
        self.assertIn('<span class="service-role">Reviewer</span> <span class="service-date">· 2027</span>', markup)
        self.assertIn('<span class="service-role">Sub-reviewer</span>', markup)
        self.assertEqual(markup.count('class="paper-link"'), 1)
        self.assertIn('<span class="service-badge service-badge--volunteer" aria-hidden="true"><span class="service-badge__year">2026', markup)
        self.assertIn('<span class="service-role">Student volunteer</span>', markup)
        self.assertLess(markup.index('id="R-title">Peer Review</h2>'), markup.index('id="V-title">Student Volunteer</h2>'))

    def test_header_brand_icon(self):
        import build as site_build
        from unittest import mock
        with TemporaryDirectory() as tmp:
            (Path(tmp) / 'public/assets').mkdir(parents=True)
            (Path(tmp) / 'public/assets/pet.webp').write_bytes(b'')
            with mock.patch.object(site_build, 'ROOT', Path(tmp)):
                markup = site_build.nav_header({'name_short': 'Rong Luan', 'brand_icon': '/assets/pet.webp'},
                                                '/some-repository/', 'home')
                self.assertIn('<a class="brand brand--icon" href="/some-repository/" aria-label="Rong Luan, home">'
                              '<img class="brand-icon" src="/some-repository/assets/pet.webp" alt="" width="48" height="48" />'
                              '<span class="brand-name">Rong Luan</span></a>', markup)
                for missing in ('', None, 'assets/missing.webp'):
                    plain = site_build.nav_header({'name_short': 'Rong Luan', 'brand_icon': missing}, '/', 'home')
                    self.assertIn('<a class="brand" href="/" aria-label="Rong Luan, home">'
                                  '<span class="brand-name">Rong Luan</span></a>', plain)
                    self.assertNotIn('brand-icon', plain)

    def test_self_hosted_fonts_resolve(self):
        css = (ROOT / 'public/assets/site.css').read_text(encoding='utf-8')
        font_urls = re.findall(r"url\('([^']+)'\)", css)
        self.assertGreaterEqual(len(font_urls), 9)
        for url in font_urls:
            self.assertTrue((ROOT / 'public/assets' / url).is_file(), url)
        self.assertNotIn('-webkit-font-smoothing', css)
        self.assertNotRegex(css, r'@import|https?://')
        for license_file in ('OFL-SourceSerif4.txt', 'OFL-Inter.txt'):
            self.assertIn('SIL Open Font License', (ROOT / 'public/assets/fonts' / license_file).read_text(encoding='utf-8'))
        layout = (ROOT / 'templates/layout.html').read_text(encoding='utf-8')
        for preload in re.findall(r'href="\{\{BASE\}\}assets/(fonts/[^"]+)" as="font"', layout):
            self.assertIn(f"url('{preload}')", css)


class PhotographyTests(unittest.TestCase):
    def test_date_parsing_and_filename_fallback(self):
        self.assertEqual(parse_date('2026-07-12'), ('2026-07-12', 'Jul 2026'))
        self.assertEqual(parse_date('2025-02'), ('2025-02-01', 'Feb 2025'))
        self.assertEqual(parse_date('2025'), ('2025-01-01', '2025'))
        self.assertEqual(parse_date('2025-02-30'), ('', ''))
        self.assertEqual(fallback_title('2026-05-12-blue-hour'), 'Blue Hour')

    def test_new_photos_detected_without_metadata_and_ordered(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / '2026-05-02-autumn-light.jpg').write_bytes(b'mock')
            (folder / '2025-04-18-sunset.webp').write_bytes(b'mock')
            (folder / '2026-05-04-blue-sky.png').write_bytes(b'mock')
            (folder / 'readme.txt').write_text('not a photo')
            photos = collect_photos(folder, {'photos': []})
        self.assertEqual(len(photos), 3)
        self.assertEqual(photos[0]['title'], 'Blue Sky')
        self.assertEqual(photos[0]['album'], 'Moments')
        self.assertEqual(photos[0]['date'], '2026-05-04')
        self.assertEqual(photos[-1]['title'], 'Sunset')

    def test_metadata_overrides_and_safe_url(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'space image.webp').write_bytes(b'mock')
            photos = collect_photos(folder, {'photos': [{
                'file': 'space image.webp', 'title': '<Moon>', 'date': '2024-01',
                'location': 'Hong Kong', 'album': 'City', 'orientation': 'portrait',
            }]})
        self.assertEqual(photos[0]['url'], 'photos/space%20image.webp')
        self.assertEqual(photos[0]['title'], '<Moon>')
        self.assertEqual(photos[0]['album'], 'City')
        self.assertEqual(photos[0]['orientation'], 'portrait')

    def test_camera_file_names_stay_untitled(self):
        for stem in ('IMG_6434', 'DSC01234', '_MG_1234', 'PXL_20230101_123456789', '20230806_091949', 'P1012345'):
            self.assertTrue(is_camera_filename(stem), stem)
        for stem in ('blue-hour', '2026-05-12-blue-hour', 'Kyoto', 'IMG', 'IMG_6434 edit'):
            self.assertFalse(is_camera_filename(stem), stem)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / 'IMG_6434.JPG').write_bytes(b'mock')
            (folder / 'IMG_6435.JPG').write_bytes(b'mock')
            photos = collect_photos(folder, {'photos': [{'file': 'IMG_6435.JPG', 'title': 'Skytree'}]})
        titles = {p['file']: p['title'] for p in photos}
        self.assertEqual(titles, {'IMG_6434.JPG': '', 'IMG_6435.JPG': 'Skytree'})

    def test_exposure_formatting(self):
        cases = {0.00125: '1/800s', 1 / 60: '1/60s', 0.000125: '1/8000s', 0.5: '1/2s', 0.3: '0.3s', 2.0: '2s', 30: '30s'}
        for seconds, label in cases.items():
            self.assertEqual(format_exposure(seconds), label)

    def test_exif_details_and_dates_but_never_gps(self):
        from PIL import ExifTags
        exif = Image.Exif()
        exif[ExifTags.Base.Make] = 'Canon'
        exif[ExifTags.Base.Model] = 'Canon EOS 90D'
        shot = exif.get_ifd(ExifTags.IFD.Exif)
        shot[ExifTags.Base.DateTimeOriginal] = '2023:01:06 08:35:13'
        shot[ExifTags.Base.FNumber] = 5.6
        shot[ExifTags.Base.ExposureTime] = 0.00125
        shot[ExifTags.Base.ISOSpeedRatings] = 100
        shot[ExifTags.Base.FocalLength] = 85.0
        shot[ExifTags.Base.LensModel] = 'EF-S18-135mm f/3.5-5.6 IS USM'
        gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
        gps[ExifTags.GPS.GPSLatitudeRef] = 'N'
        gps[ExifTags.GPS.GPSLatitude] = (1.0, 20.0, 47.0)
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            Image.new('RGB', (300, 200), 'white').save(folder / 'IMG_1026.JPG', exif=exif)
            Image.new('RGB', (200, 300), 'white').save(folder / '2024-05-01-dated-by-name.jpg', exif=exif)
            photos = render_photo_variants(folder, folder / 'out', collect_photos(folder, {'photos': []}))
        by_file = {p['file']: p for p in photos}
        camera = by_file['IMG_1026.JPG']
        self.assertEqual((camera['date'], camera['date_label']), ('2023-01-06', 'Jan 2023'))
        self.assertEqual(camera['camera'], 'Canon EOS 90D')
        self.assertEqual(camera['lens'], 'EF-S18-135mm f/3.5-5.6 IS USM')
        self.assertEqual(camera['settings'], '85mm · f/5.6 · 1/800s · ISO 100')
        self.assertEqual(camera['settings_brief'], '85mm · f/5.6 · 1/800s')
        # A date in the file name wins over the camera clock; newest first.
        self.assertEqual(by_file['2024-05-01-dated-by-name.jpg']['date'], '2024-05-01')
        self.assertEqual([p['file'] for p in photos], ['2024-05-01-dated-by-name.jpg', 'IMG_1026.JPG'])
        for photo in photos:
            self.assertFalse([key for key in photo if 'gps' in key.lower() or 'lat' in key.lower()])
            self.assertNotIn('47.0', json.dumps(photo))
        from build import photography_page
        page = photography_page({'cover_photos': ['IMG_1026.JPG']}, photos, '/')
        self.assertIn('<span class="photo-caption__title">Jan 2023</span><span class="photo-caption__meta">85mm · f/5.6 · 1/800s</span>', page)
        self.assertIn('data-photo-settings="85mm · f/5.6 · 1/800s · ISO 100" data-photo-gear="Canon EOS 90D · EF-S18-135mm', page)
        self.assertIn('alt="Photograph from Jan 2023"', page)
        self.assertIn('<dt>Camera</dt><dd>Canon EOS 90D</dd>', page)
        self.assertIn('<dt>Years</dt><dd>2023–2024</dd>', page)
        quiet = photography_page({'show_exif': False}, photos, '/')
        self.assertNotIn('Canon', quiet)
        self.assertNotIn('1/800s', quiet)

    def test_cover_photos(self):
        from build import cover_photos
        photos = [{'file': f'{i}.jpg', 'orientation': shape} for i, shape in
                  enumerate(['portrait', 'portrait', 'landscape', 'wide', 'portrait', 'square'])]
        self.assertEqual([p['file'] for p in cover_photos({}, photos)], ['2.jpg', '0.jpg', '1.jpg'])
        chosen = cover_photos({'cover_photos': ['4.jpg', 'missing.jpg', '3.jpg', '4.jpg']}, photos)
        self.assertEqual([p['file'] for p in chosen], ['3.jpg', '4.jpg'])
        self.assertEqual([p['file'] for p in cover_photos({}, photos[:1])], ['0.jpg'])
        self.assertEqual(cover_photos({}, []), [])


    def test_webp_variants_keep_original_orientation_and_proportions(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            originals = folder / 'originals'
            originals.mkdir()
            Image.new('RGB', (400, 800), (160, 180, 200)).save(originals / 'portrait.JPG')
            Image.new('RGB', (800, 400), (160, 180, 200)).save(originals / 'landscape.JPG')
            photos = collect_photos(originals, {'photos': []})
            variants = render_photo_variants(originals, folder / 'dist/assets', photos)
            self.assertEqual(len(variants), 2)
            by_filename = {p['file']: p for p in variants}
            self.assertEqual((by_filename['portrait.JPG']['width'], by_filename['portrait.JPG']['height']), (400, 800))
            self.assertEqual(by_filename['portrait.JPG']['orientation'], 'portrait')
            self.assertEqual(by_filename['landscape.JPG']['orientation'], 'wide')
            for item in variants:
                for key in ('thumb_url', 'display_url'):
                    output = folder / 'dist' / item[key]
                    self.assertTrue(output.exists())
                    with Image.open(output) as rendered:
                        self.assertEqual(rendered.format, 'WEBP')
                        self.assertAlmostEqual(rendered.width / rendered.height,
                                               item['width'] / item['height'], places=2)


if __name__ == '__main__':
    unittest.main()
